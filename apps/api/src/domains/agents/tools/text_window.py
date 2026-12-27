"""A long text read by stated windows, sized to the slot that reads it (owner request 2026-11-26).

``read_document_tool`` cut every document at 20 000 characters and said « truncated »: the model read
the flag as « the file stops here » and summarised a PV as ending mid-resolution, although the file
went on. A window says where it starts, where it ends, how long the whole text is, and where the next
window starts: the model reads on, or says it read part, never a cut taken for an end (ADR-185).

A window is as large as ONE tool result may be in the prompt of the model that reads it
(``slot_tool_result_budget``: the loop's model in ReAct, the response's in the pipeline, the smaller
of the two), less the envelope its fields take. It is cut at a line break, else at a blank, never
inside a word, and never over its budget.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from src.core.constants import TEXT_WINDOW_ENVELOPE_TOKENS, TEXT_WINDOW_MIN_TOKENS
from src.domains.agents.orchestration.tool_data_projection import LOOP_SLOT, RESPONSE_SLOT
from src.domains.agents.utils.react_budget import slot_tool_result_budget
from src.domains.agents.utils.token_utils import count_tokens

#: How many times a cut is narrowed to fit its budget: token density varies along a text.
_FIT_ATTEMPTS: Final = 6


@dataclass(frozen=True, slots=True)
class TextWindow:
    """One stretch of a text, and where it lies in the whole."""

    content: str
    offset: int
    end: int
    total_chars: int
    #: Where the next window starts; None once the end is reached.
    next_offset: int | None


def read_window_budget() -> int:
    """Tokens one window of a document may take: the smaller slot's result budget, less its envelope."""
    budget = min(slot_tool_result_budget(LOOP_SLOT), slot_tool_result_budget(RESPONSE_SLOT))
    return max(TEXT_WINDOW_MIN_TOKENS, budget - TEXT_WINDOW_ENVELOPE_TOKENS)


def _fitting_length(rest: str, budget: int) -> int:
    used = count_tokens(rest)
    keep = len(rest)
    for _ in range(_FIT_ATTEMPTS):
        if used <= budget:
            break
        keep = max(1, int(keep * budget / used))
        used = count_tokens(rest[:keep])
    return keep


def _boundary(rest: str, keep: int) -> int:
    """Back to the last line break, else the last blank, within a tenth of the cut."""
    floor = keep - max(1, keep // 10)
    for mark in ("\n", " "):
        at = rest.rfind(mark, floor, keep)
        if at >= 0:
            return at + 1
    return keep


def window_of(text: str, offset: int, budget_tokens: int) -> TextWindow:
    """The window of ``text`` that starts at ``offset`` and fits ``budget_tokens``.

    Args:
        text: The whole text.
        offset: Where the window starts, in characters; clamped into the text.
        budget_tokens: The tokens the window may take.

    Returns:
        The window: the whole rest when it fits, else a cut at a line or a blank, with the offset
        the next window starts at.
    """
    total = len(text)
    start = min(max(offset, 0), total)
    rest = text[start:]
    keep = _fitting_length(rest, max(budget_tokens, 1))
    if keep < len(rest):
        keep = _boundary(rest, keep)
    end = start + keep
    return TextWindow(
        content=rest[:keep],
        offset=start,
        end=end,
        total_chars=total,
        next_offset=end if end < total else None,
    )


def window_fields(window: TextWindow) -> dict[str, int | None]:
    """What a tool's structured data carries of a window, beside its text."""
    return {
        "offset": window.offset,
        "end": window.end,
        "total_chars": window.total_chars,
        "next_offset": window.next_offset,
    }


def window_message(title: str, window: TextWindow) -> str:
    """The header a tool result carries (technical English, ADR-256): where this text lies."""
    where = f"Document '{title}': characters {window.offset}-{window.end} of {window.total_chars}"
    if window.next_offset is None:
        return f"{where}; the text ends here."
    return (
        f"{where}; the text continues: call again with offset={window.next_offset} to read on. "
        "Never treat this window as the whole document."
    )


def windows_message(count: int, window: TextWindow) -> str:
    """The header of a window over SEVERAL documents read as one text, one after the other.

    Reading on takes the same documents in the same order: the offsets count in their
    joined text.
    """
    where = (
        f"{count} documents, one after the other, each announced by a line naming it: "
        f"characters {window.offset}-{window.end} of {window.total_chars}"
    )
    if window.next_offset is None:
        return f"{where}; the text ends here."
    return (
        f"{where}; the text continues: call again with the same document_ids and "
        f"offset={window.next_offset} to read on. Never treat this window as the whole of "
        "these documents."
    )


__all__ = [
    "TextWindow",
    "read_window_budget",
    "window_fields",
    "window_message",
    "window_of",
    "windows_message",
]
