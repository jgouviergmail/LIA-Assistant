"""Bounded, explicit adapters for callback values; never introspect arbitrary objects.

They turn what a LangChain callback hands over (messages, generation results, a node's
state) into plain containers. The wire projection (``core.debug_projection``) then
applies the byte budget, cuts long texts fairly, masks credentials and marks every
object it cannot read, so an unknown value is said, never silently dropped.
"""

from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from itertools import chain, islice
from uuid import UUID

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from src.core.constants import (
    DEBUG_OBSERVATION_PROJECTION_DEPTH,
    DEBUG_OBSERVATION_PROJECTION_NODES,
)
from src.core.debug_projection import OMITTED_MARKER, OPAQUE_MARKER, SUMMARY_MARKER

ValueProjector = Callable[[object], object]

_TEXT_BLOCKS = frozenset({"text", "input_text", "output_text"})
_REASONING_BLOCKS = frozenset({"thinking", "reasoning", "reasoning_content"})
#: Where providers state why a generation stopped (OpenAI/Gemini, Anthropic, Ollama).
_FINISH_FIELDS = ("finish_reason", "stop_reason", "done_reason")
#: A text in a node's entry state shorter than this is shown; a longer one is sized.
_STATE_TEXT_CHARS = 500


def _reasoning_text(block: Mapping[str, object]) -> str | None:
    """The visible reasoning of a provider block; never its signature or encrypted body."""
    for name in ("thinking", "reasoning", "text"):
        value = block.get(name)
        if isinstance(value, str):
            return value
    summary = block.get("summary")
    if isinstance(summary, list):
        parts = [
            part["text"]
            for part in summary
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        return "\n\n".join(parts) if parts else None
    return None


def _block(block: object) -> object:
    """A content block: its text or reasoning; images, audio and files by their kind only."""
    if not isinstance(block, dict):
        return block
    kind = block.get("type")
    if kind in _TEXT_BLOCKS:
        return {"type": "text", "text": block.get("text")}
    if kind in _REASONING_BLOCKS:
        return {"type": "reasoning", "text": _reasoning_text(block)}
    return {"type": kind if isinstance(kind, str) else "unknown"}


def _finish_reason(metadata: object) -> str | None:
    """Why the provider stopped generating, as it said it (``max_tokens`` is a cut answer)."""
    if not isinstance(metadata, dict):
        return None
    for name in _FINISH_FIELDS:
        value = metadata.get(name)
        if isinstance(value, str) and value:
            return value
    return None


def _message(message: BaseMessage) -> dict[str, object]:
    """A message as the model read or wrote it: role, words, calls, reasoning and stop reason."""
    content: object = message.content
    if isinstance(message.content, list):
        content = [_block(block) for block in message.content[:DEBUG_OBSERVATION_PROJECTION_NODES]]
    fields: dict[str, object] = {"role": message.type, "content": content}
    if message.name:
        fields["name"] = message.name
    if isinstance(message, AIMessage):
        if message.tool_calls:
            fields["tool_calls"] = message.tool_calls
        reasoning = message.additional_kwargs.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning:
            fields["reasoning"] = reasoning
        if finish := _finish_reason(message.response_metadata):
            fields["finish_reason"] = finish
    if isinstance(message, ToolMessage):
        fields.update(tool_call_id=message.tool_call_id, status=message.status)
    return fields


_SCALARS = (bool, int, float, Enum, datetime, date, time, UUID, Decimal)


def _count(value: object) -> int | None:
    """A builtin collection's size, by the builtin's own method; None for anything else."""
    if isinstance(value, dict):
        return dict.__len__(value)
    if isinstance(value, list):
        return list.__len__(value)
    if isinstance(value, tuple):
        return tuple.__len__(value)
    if isinstance(value, frozenset):
        return frozenset.__len__(value)
    if isinstance(value, set):
        return set.__len__(value)
    return None


def _summary(value: object) -> object:
    """A state value at a node's entry: a scalar as itself, anything larger by its size."""
    if isinstance(value, str):
        size = str.__len__(value)
        return (
            value
            if size <= _STATE_TEXT_CHARS
            else {SUMMARY_MARKER: {"kind": "text", "count": size}}
        )
    if (count := _count(value)) is not None:
        return {SUMMARY_MARKER: {"kind": "items", "count": count}}
    if isinstance(value, _SCALARS):
        # The wire projector reads each through its own base class.
        return value
    return {SUMMARY_MARKER: {"kind": "object", "type": type(value).__name__}}


def state_overview(state: object, projector: ValueProjector | None = None) -> object:
    """A node's entry state as an index, never the whole checkpoint again.

    The messages are counted and the last one is shown whole (the question at a turn's
    start, the newest tool result inside a loop); every other present key reads as its
    value when it is a scalar, else as its size: what the node ran with, at a glance.
    Each value in it was produced by an earlier step, where it is shown whole.
    """
    if not isinstance(state, dict):
        return callback_value(state, projector)
    overview: dict[str, object] = {}
    messages = dict.get(state, "messages")
    if isinstance(messages, list):
        overview["message_count"] = len(messages)
        if messages and isinstance(messages[-1], BaseMessage):
            overview["last_message"] = _message(messages[-1])
    for key, value in islice(dict.items(state), DEBUG_OBSERVATION_PROJECTION_NODES):
        if key != "messages" and value is not None and isinstance(key, str):
            overview[key] = _summary(value)
    return overview


def callback_value(value: object, projector: ValueProjector | None = None) -> object:
    """Adapt messages and declared typed values; the wire projector does the rest."""
    return _ValueProjection(projector).visit(value, 0)


class _ValueProjection:
    """Own one traversal budget across messages, domain values and nested containers."""

    def __init__(self, projector: ValueProjector | None) -> None:
        self._projector = projector
        self._remaining = DEBUG_OBSERVATION_PROJECTION_NODES

    def _adapt(self, item: object) -> object:
        if isinstance(item, BaseMessage):
            return _message(item)
        if isinstance(item, LLMResult):
            return [
                generation.message if isinstance(generation, ChatGeneration) else generation.text
                for generation in islice(chain.from_iterable(item.generations), self._remaining)
            ]
        return self._projector(item) if self._projector is not None else item

    def visit(self, item: object, depth: int) -> object:
        """One value: adapted, then its builtin container's members in turn."""
        if depth > DEBUG_OBSERVATION_PROJECTION_DEPTH:
            return {OPAQUE_MARKER: "depth"}
        self._remaining -= 1
        item = self._adapt(item)
        # Builtin methods only: a subclass's own iterator never runs here.
        if isinstance(item, dict):
            return self._mapping(dict.items(item), dict.__len__(item), depth)
        if isinstance(item, list):
            return self._sequence(list.__iter__(item), list.__len__(item), depth)
        if isinstance(item, tuple) and not hasattr(type(item), "_fields"):
            return self._sequence(tuple.__iter__(item), tuple.__len__(item), depth)
        # Scalars, enumerations, instants, named tuples and unknown objects: the wire
        # projector reads or marks them.
        return item

    def _mapping(
        self, entries: Iterable[tuple[object, object]], total: int, depth: int
    ) -> dict[object, object]:
        result: dict[object, object] = {}
        for key, child in entries:
            if self._remaining <= 0:
                result[OMITTED_MARKER] = total - len(result)
                break
            result[key] = self.visit(child, depth + 1)
        return result

    def _sequence(self, members: Iterable[object], total: int, depth: int) -> list[object]:
        result: list[object] = []
        for child in members:
            if self._remaining <= 0:
                result.append({OMITTED_MARKER: total - len(result)})
                break
            result.append(self.visit(child, depth + 1))
        return result
