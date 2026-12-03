"""What started an unattended run: read by the model, never shown as the person's words.

A routine fired by its condition — or by the calls another system made to its
address — reads, after its instruction, the facts that started it: the new lines
of a watched page, the mails that matched, the calls received (ADR-322, ADR-386,
ADR-387). Those facts are the run's CONTEXT. Archived with the request, they
showed in the chat as if the person had written them — a page dump under their
instruction — and every reader of the thread met them in its place (found on
production 2026-11-30).

The out-of-turn engine composes what the model reads (:func:`with_trigger_note`)
and publishes the words the conversation shows (:func:`shown_request_scope`); the
archive door stores those (:func:`archived_request`). A ContextVar, the shape
``run_origin`` uses for the same reason: ``AgentService.stream_chat_response``
sits under its frozen size cap and cannot take one more parameter.

What the model reads keeps the note — the graph and its checkpoint too, so a
later turn of the thread can still be asked what started the run — introduced by
ONE line every trigger shares (``routine_trigger_lines``): the run is one of the
routine's own, its watch already runs. A routine's instruction is a standing
order; read as a new request, « tell me when the price changes » made the
pipeline plan the creation of the very routine that was running (production,
2026-11-30).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from typing import Final

from src.core.prompt_store import parse_prompt_sections, read_prompt_file

#: Where the model is told the run's context starts, after the instruction.
TRIGGER_NOTE_PREFIX: Final[str] = "[Trigger context]"

#: The words the conversation shows of the current turn's request, when the run
#: driving it published them; None everywhere else.
_SHOWN_REQUEST: ContextVar[str | None] = ContextVar("shown_request", default=None)


@cache
def _lines() -> dict[str, str]:
    """The one-line scaffolds every trigger shares (``routine_trigger_lines``), read once."""
    return dict(parse_prompt_sections(read_prompt_file("routine_trigger_lines"), 2))


def with_trigger_note(request: str, note: str | None) -> str:
    """The request as the model reads it: the instruction, then what started the run.

    Args:
        request: The run's instruction.
        note: What started the run; None or empty when nothing did.

    Returns:
        The instruction alone, or followed by the trigger's context: the line
        every trigger shares, then the note.
    """
    if not note:
        return request
    return f"{request}\n\n{TRIGGER_NOTE_PREFIX} {_lines()['started']}\n{note}"


@contextmanager
def shown_request_scope(shown: str | None) -> Iterator[None]:
    """Publish, for the whole run, the words its conversation shows of its request.

    Args:
        shown: The instruction alone, when the model reads more than it; None
            publishes nothing, and the archive stores what the model reads.
    """
    token = _SHOWN_REQUEST.set(shown)
    try:
        yield
    finally:
        _SHOWN_REQUEST.reset(token)


def archived_request(model_request: str) -> str:
    """What the archive stores for a request the model reads as ``model_request``.

    Args:
        model_request: The request as the graph receives it.

    Returns:
        The words the driving run published, else the request itself.
    """
    shown = _SHOWN_REQUEST.get()
    return model_request if shown is None else shown


__all__ = [
    "TRIGGER_NOTE_PREFIX",
    "archived_request",
    "shown_request_scope",
    "with_trigger_note",
]
