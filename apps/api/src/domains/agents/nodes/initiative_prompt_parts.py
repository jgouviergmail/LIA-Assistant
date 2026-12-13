"""What the initiative evaluator's prompt says of the turn, the person and the tools (ADR-062).

The evaluator reads text: these helpers render it. A card is read by the fields its
producer gives a meaning, and a tool by what it is for and the words of the parameters a
check is anchored by (amendment 2026-12-07, ``test_initiative_meaning_rendering.py``); a
card no producer declares renders as it always has (``test_initiative_prompt_parts.py``).
They count nothing — the omission bookkeeping fed only the JEV gate ADR-374 retired.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.core.constants import (
    INITIATIVE_INTERESTS_LIMIT,
    INITIATIVE_PARAMETER_DESCRIPTION_MAX_CHARS,
    INITIATIVE_SUMMARY_CONTAINED_MIN_CHARS,
    INITIATIVE_SUMMARY_LIST_ITEM_MAX_CHARS,
    INITIATIVE_SUMMARY_LIST_MAX_ITEMS,
    INITIATIVE_SUMMARY_LONG_TEXT_MAX_CHARS,
    INITIATIVE_SUMMARY_STEP_RESULT_MAX_CHARS,
    INITIATIVE_SUMMARY_TEXT_MAX_CHARS,
    INITIATIVE_TOOL_PURPOSE_MAX_CHARS,
    SEMANTIC_CANDIDATES_MAX_TOOLS_PER_TYPE,
)
from src.domains.agents.registry.closed_lists import NAMEABLE_LIST_MAX, closed_values

# Parameters whose name alone does not say what the evaluator must write.
_NEEDS_DESCRIPTION = frozenset({"travel_mode", "units", "date", "user_message", "fields"})
#: Value types whose text IS the matter (a mail's body): kept past a label's length.
_LONG_TEXT_TYPES = frozenset({"email_body", "message_snippet"})
#: A parameter of these types takes an item's time: its words say which one it takes.
_TIME_TYPES = frozenset({"event_start_datetime", "datetime", "Date"})
#: Value types that say what a card IS (a title, a body, a name), not only how to find it.
_READABLE_TYPES = frozenset({"Text", "email_body", "message_snippet", "person_name"})
_TOOL_LABEL = re.compile(r"^\*\*[^*]+\*\*\s*-?\s*")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s")
_SCALAR = (str, int, float, bool)


def _leaves(node: Any, parts: list[str]) -> list[Any]:
    """The scalar values a dotted path reaches in ``node``, ``x[]`` walking a list."""
    if not parts:
        return [node] if isinstance(node, _SCALAR) and node != "" else []
    head, rest = parts[0], parts[1:]
    value = node.get(head.removesuffix("[]")) if isinstance(node, Mapping) else None
    if head.endswith("[]"):
        if not isinstance(value, list):
            return []
        return [leaf for item in value for leaf in _leaves(item, rest)]
    return [] if value is None else _leaves(value, rest)


def _located(payload: Mapping[str, Any], path: str) -> tuple[str, list[Any]]:
    """The name an output's field takes in one card, and the values it holds there.

    An output is spelled from the tool's result: under the key its cards are filed under
    (``events[].where``) or its container (``route.destination``), whose item the card's
    payload is — else from the payload's own root (``location.display``).
    """
    parts = path.split(".")
    for start in (1, 0):
        values = _leaves(payload, parts[start:])
        if values:
            return ".".join(parts[start:]).replace("[]", ""), values
    return "", []


def _shown(values: list[Any], semantic_type: str) -> str:
    """A field's values as text: each bounded by its kind, a list bounded and counted."""
    limit = (
        INITIATIVE_SUMMARY_LONG_TEXT_MAX_CHARS
        if semantic_type in _LONG_TEXT_TYPES
        else INITIATIVE_SUMMARY_TEXT_MAX_CHARS
    )
    texts = list(
        dict.fromkeys(str(v) if len(str(v)) <= limit else str(v)[:limit] + "…" for v in values)
    )
    shown = ", ".join(texts[:INITIATIVE_SUMMARY_LIST_MAX_ITEMS])
    left = len(texts) - INITIATIVE_SUMMARY_LIST_MAX_ITEMS
    return f"{shown} (+{left} more)" if left > 0 else shown


@dataclass(frozen=True, slots=True)
class DeclaredFields:
    """What a card's producer declares of it, and whether that says what the card is.

    Attributes:
        parts: ``field: value`` texts, in the manifest's order.
        readable: Whether one of them is a text the card says (a title, a body, a name),
            not only identifiers, codes and figures.
    """

    parts: list[str]
    readable: bool


def card_fields_by_meaning(payload: Mapping[str, Any], producer: Any) -> DeclaredFields:
    """The fields of a card its producer gives a meaning, in its manifest's order.

    ADR-062 amendment 2026-12-07: the raw summary kept a card's first eight payload fields,
    skipped nested objects and cut every text at a label's length — a Google event's own
    fields pushed its place and time past the cut, and the date a mail proposes was gone
    before any model read it. A card is now read by what its producer declares: every typed
    field it holds, nested values included, a value already shown (an alias, a snippet its
    body holds) once.

    Args:
        payload: The card's payload.
        producer: The manifest of the tool that read it.

    Returns:
        The declared fields; none when the producer declares none (a dynamic MCP card).
    """
    found: list[tuple[str, str, str]] = []
    for output in getattr(producer, "outputs", None) or ():
        is_value = output.type not in ("object", "array") or output.path.endswith("[]")
        if not output.semantic_type or not is_value:
            continue
        name, values = _located(payload, output.path)
        if values:
            found.append((name, _shown(values, output.semantic_type), output.semantic_type))
    kept = [
        (name, shown, kind)
        for index, (name, shown, kind) in enumerate(found)
        if not _said_elsewhere(shown, index, found)
    ]
    return DeclaredFields(
        parts=[f"{name}: {shown}" for name, shown, _ in kept],
        readable=any(kind in _READABLE_TYPES for _, _, kind in kept),
    )


def _said_elsewhere(shown: str, index: int, found: list[tuple[str, str, str]]) -> bool:
    """Whether another field already says this value: the same text earlier, or a long text
    another field holds whole (a snippet in its body); a short value is never dropped so."""
    for other_index, (_, other, _) in enumerate(found):
        if other_index == index:
            continue
        if other == shown and other_index < index:
            return True
        if len(shown) >= INITIATIVE_SUMMARY_CONTAINED_MIN_CHARS and len(other) > len(shown):
            if shown.removesuffix("…") in other:
                return True
    return False


def is_technical_field(key: str, technical: frozenset[str]) -> bool:
    """A provider identifier, transport field or private (``_``-prefixed) key."""
    return key in technical or key.startswith("_")


def truncate_text(value: str) -> str:
    """A text field, cut with an ellipsis past ``INITIATIVE_SUMMARY_TEXT_MAX_CHARS``."""
    if len(value) <= INITIATIVE_SUMMARY_TEXT_MAX_CHARS:
        return value
    return value[:INITIATIVE_SUMMARY_TEXT_MAX_CHARS] + "…"


def list_preview(values: list[object]) -> str:
    """The first item of a non-empty list, cut, then how many more there are."""
    preview = str(values[0])[:INITIATIVE_SUMMARY_LIST_ITEM_MAX_CHARS]
    if len(values) > 1:
        preview += f" (+{len(values) - 1} more)"
    return preview


def step_summary(result: object) -> str:
    """A step's own message when it has one, else its text cut."""
    if isinstance(result, dict):
        supplied = result.get("message") or result.get("result")
        if supplied:
            return str(supplied)
    return str(result)[:INITIATIVE_SUMMARY_STEP_RESULT_MAX_CHARS]


def format_memory_facts(facts: list[str] | None) -> str:
    """The person's relevant memories, one per line."""
    if not facts:
        return "No relevant memories."
    return "Relevant user context:\n" + "\n".join(f"- {f}" for f in facts)


def tool_purpose(description: str) -> str:
    """What a tool is for: its description's first sentence, its leading ``**label**`` gone."""
    text = _TOOL_LABEL.sub("", " ".join(description.split()), count=1)
    return _SENTENCE_END.split(text, maxsplit=1)[0][:INITIATIVE_TOOL_PURPOSE_MAX_CHARS]


def _parameter_line(parameter: Any) -> str:
    """A parameter's name, ``*`` when required, its type, and the words it needs.

    A closed list is written with its values and its whole description, which says
    what each value means: the values alone are chosen blind (ADR-184 amendment
    2026-12-13). Another parameter keeps its words when it is anchored on a time or
    a place, or when its name alone says too little (ADR-062 amendment 2026-12-07).
    """
    semantic_type = getattr(parameter, "semantic_type", None)
    kind = semantic_type or getattr(parameter, "type", None)
    line = f"{parameter.name}{'*' if parameter.required else ''}" + (f":{kind}" if kind else "")
    words = " ".join((parameter.description or "").split())
    values = closed_values(parameter)
    if values and len(values) <= NAMEABLE_LIST_MAX:
        return f"{line}{{{'|'.join(values)}}}" + (f" ({words})" if words else "")
    anchored = semantic_type in _TIME_TYPES or getattr(parameter, "semantic_role", None) is not None
    if (anchored or parameter.name in _NEEDS_DESCRIPTION) and words:
        line += f" ({words[:INITIATIVE_PARAMETER_DESCRIPTION_MAX_CHARS]})"
    return line


def format_tools_for_prompt(manifests: list[Any]) -> str:
    """Each adjacent read-only tool: what it is for, then its parameters.

    ADR-062 amendment 2026-12-07: the tools' whole descriptions were half the prompt
    (~19k characters after a calendar turn). A tool is said by its first sentence; a
    parameter anchored on a time or a place keeps its words, which say which value of an
    item it takes (« for routes to calendar events, the event's start »), as does one
    whose name alone says too little.
    """
    lines = []
    for manifest in manifests:
        params = "; ".join(_parameter_line(parameter) for parameter in manifest.parameters)
        tail = f" | {params}" if params else ""
        lines.append(f"- {manifest.name}: {tool_purpose(manifest.description)}{tail}")
    return "\n".join(lines)


def format_interests(profile: dict[str, Any]) -> str:
    """The person's active interests among the first ``INITIATIVE_INTERESTS_LIMIT``."""
    interests = profile.get("interests", [])
    active = [
        f"{i['topic']} ({i['category']})"
        for i in interests[:INITIATIVE_INTERESTS_LIMIT]
        if i.get("status") == "active"
    ]
    if not active:
        return "No known interests."
    return "User interests: " + ", ".join(active)


def semantic_bridge_line(type_name: str, providers: list[str], consumers: list[str]) -> str:
    """One connection candidate: a type a result provides that a read-only tool consumes."""
    providers_str = ", ".join(providers) if providers else "execution"
    tools_str = ", ".join(consumers[:SEMANTIC_CANDIDATES_MAX_TOOLS_PER_TYPE])
    omitted = len(consumers) - SEMANTIC_CANDIDATES_MAX_TOOLS_PER_TYPE
    if omitted > 0:
        tools_str += f" (+{omitted} more)"
    return f"- {type_name} (from {providers_str} results) → consumable by: {tools_str}"
