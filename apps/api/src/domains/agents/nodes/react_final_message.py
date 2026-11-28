"""What the ReAct loop's final message holds, and what of it leaves the loop.

The loop's prompt (``react_agent_prompt.txt``, ``<FinalResponse>``) asks two things
of the final message besides its findings: an ``<unresolved>`` block for the facts
the loop could not obtain (ADR-310), read by the recovery pass and the metrics;
and the model's reasoning wrapped in ``<thought>`` blocks. Both grammars live
here, so the recovery and the history repairs read one definition each.

The reasoning never leaves the loop (ADR-310 amendment 2026-11-24). Written to
the thread as it was, every later model call read it back as earlier assistant
turns, and Claude refuses a conversation whose assistant turns reproduce
reasoning: ``stop_reason`` ``refusal``, ``stop_details.category``
``reasoning_extraction``. The refusal reaches LIA as an empty answer. Measured in
production on 2026-11-24: six morning routines of ten finished with nothing in
the chat; replayed on the vendor API, 8 refusals in 9 sends of four refused
turns as they were sent, none in 9 sends of the same turns without the blocks.

One function says what a scratchpad is and removes it (:func:`without_scratchpad`);
:func:`scratchpad_repairs` turns it into reducer operations, applied where the
loop's messages leave it: its exit (``react_finalize_node``), its draft hand-off
(``react_call_execution``) and, for a checkpoint an earlier version wrote, the
turn start (``router_node_v3``, through :func:`turn_start_history_repairs`).

An ``<unresolved>`` declaration written inside the reasoning is kept: it is the
loop's protocol, not its reasoning. Only an assistant message is touched: the
words a person or a tool wrote are theirs.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, Final

import structlog
from langchain_core.messages import AIMessage, BaseMessage, RemoveMessage

from src.domains.agents.utils.message_filters import (
    empty_answer_removals,
    sanitize_stale_dangling_tool_calls,
)
from src.infrastructure.observability.metrics_langgraph import langgraph_history_repairs_total

logger = structlog.get_logger(__name__)

__all__ = [
    "SCRATCHPAD_TAG",
    "UNRESOLVED_BLOCK",
    "scratchpad_repairs",
    "turn_start_history_repairs",
    "without_scratchpad",
]

#: A block runs from the LAST opening before its closing: a model that names the
#: tag in its reasoning (« declare it in <unresolved> ») opens nothing — read from
#: the first opening, the prose between the two became twelve « facts » (measured
#: on dev, 2026-09-24).
UNRESOLVED_BLOCK = re.compile(
    r"<unresolved>((?:(?!<unresolved>).)*?)</unresolved>", re.IGNORECASE | re.DOTALL
)

#: The tag the loop's prompt asks the reasoning to be wrapped in; a guard holds the
#: prompt file and this name equal.
SCRATCHPAD_TAG: Final = "thought"

#: The same rule as ``<unresolved>``. The tempered token stops at the next opening,
#: so one pass scans each stretch of text once whatever the input (ADR-326).
_SCRATCHPAD = re.compile(
    rf"<{SCRATCHPAD_TAG}>((?:(?!<{SCRATCHPAD_TAG}>).)*?)</{SCRATCHPAD_TAG}>",
    re.IGNORECASE | re.DOTALL,
)
_OPENING: Final = f"<{SCRATCHPAD_TAG}>"
#: A pass removes the innermost blocks; a block nested in a block goes on the next
#: one. Bounded, so a hostile nesting costs a few linear passes, never one per level.
_NESTING_PASSES: Final = 8


def _declarations_kept(block: re.Match[str]) -> str:
    """What remains of one removed block: the ``<unresolved>`` declarations it held."""
    return "\n".join(match.group(0) for match in UNRESOLVED_BLOCK.finditer(block.group(1)))


def without_scratchpad(text: str) -> str:
    """The text without its reasoning blocks, the declarations they held kept.

    An opening never closed is left alone: nothing says where it ends, and
    removing to the end could take the findings with it (a provider-cut output,
    the usual unclosed block, never enters the thread: ADR-275). Nothing else of
    the text changes but its two ends, trimmed.

    Args:
        text: An assistant message's text.

    Returns:
        The same object when there is nothing to remove, else the text with every
        closed block removed.
    """
    if _OPENING not in text.lower():
        return text
    stripped = text
    for _ in range(_NESTING_PASSES):
        stripped, removed = _SCRATCHPAD.subn(_declarations_kept, stripped)
        if not removed:
            break
    return text if stripped == text else stripped.strip()


def _cleaned_content(content: str | list[Any]) -> str | list[Any] | None:
    """The content without its reasoning, a text block left empty dropped; None if it held none."""
    if isinstance(content, str):
        cleaned = without_scratchpad(content)
        return None if cleaned is content else cleaned
    blocks: list[Any] = []
    changed = False
    for block in content:
        text = (
            block.get("text") if isinstance(block, dict) and block.get("type") == "text" else None
        )
        cleaned = without_scratchpad(text) if isinstance(text, str) else text
        if cleaned is text:
            blocks.append(block)
            continue
        changed = True
        if cleaned:
            blocks.append({**block, "text": cleaned})
    return blocks if changed else None


def scratchpad_repairs(messages: Sequence[BaseMessage]) -> dict[str, AIMessage | RemoveMessage]:
    """The reducer operations that take the reasoning out of the assistant messages.

    A message keeps everything but the reasoning: its calls, provider metadata and
    model view. One that held nothing else, and calls nothing, is removed — an
    empty assistant turn is one more thing a provider refuses. A message without an
    id cannot be repaired through the reducer and is left as it is (logged).

    Args:
        messages: A history, in order.

    Returns:
        A same-id replacement or a removal, by message id; empty when no message
        carries reasoning.
    """
    repairs: dict[str, AIMessage | RemoveMessage] = {}
    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        cleaned = _cleaned_content(message.content)
        if cleaned is None:
            continue
        if message.id is None:
            logger.warning("reasoning_scratchpad_message_without_id_skipped")
            continue
        if not cleaned and not message.tool_calls:
            repairs[message.id] = RemoveMessage(id=message.id)
        else:
            repairs[message.id] = message.model_copy(update={"content": cleaned})
    return repairs


def turn_start_history_repairs(
    messages: Sequence[BaseMessage],
) -> list[BaseMessage | RemoveMessage]:
    """Every repair the turn start owes the history, as ONE list of reducer operations.

    The loop's reasoning goes first; the dangling-call repair and the removal of
    the assistant turns that say nothing (``empty_answer_removals``, ADR-303
    amendment 2026-11-24) are computed on the history it leaves: two operations on
    one id would let the later undo the earlier. Only this path counts the
    scratchpad repairs: the loop's exits remove reasoning as a matter of course, so
    the count says how many messages reached a later turn with it — zero once the
    checkpoints written before the exits did are mended.

    Args:
        messages: The history at turn start (its last entry is the new question).

    Returns:
        Same-id replacements and removals; empty when the history is healthy.
    """
    repairs = scratchpad_repairs(messages)
    repaired: list[BaseMessage] = []
    for message in messages:
        repair = repairs.get(message.id) if message.id else None
        if not isinstance(repair, RemoveMessage):
            repaired.append(message if repair is None else repair)
    dangling = sanitize_stale_dangling_tool_calls(repaired)
    mended = frozenset(str(operation.id) for operation in dangling)
    operations = [*dangling, *empty_answer_removals(repaired, handled=mended)]
    handled = {operation.id for operation in operations}
    for repair in repairs.values():
        action = "removal" if isinstance(repair, RemoveMessage) else "replacement"
        langgraph_history_repairs_total.labels(shape="reasoning_scratchpad", action=action).inc()
    if repairs:
        logger.info("reasoning_scratchpad_repaired", messages=len(repairs))
    return [*operations, *(op for message_id, op in repairs.items() if message_id not in handled)]
