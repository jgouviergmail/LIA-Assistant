"""The response prompt's <AnswerSurface> section: how the answer reaches the person outside the chat.

Computed here from the run's own context (``api/run_origin.answer_surface`` and
``api/access_scope.concise_answers``), never passed by a caller: empty in the chat and on
Telegram, so nothing is emitted there (ADR-284) and their prompts are unchanged; for a person's own
device, the surface's line from ``answer_surface_lines.txt``, its concise form when the key asks
for concise answers; for an e-mail from LIA's own mailbox, the e-mail's line; for the holder of a
lived-in account, the holder's line.
"""

from __future__ import annotations

from typing import assert_never

from src.core.prompt_store import parse_prompt_sections
from src.domains.agents.api.access_scope import concise_answers
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface
from src.domains.agents.prompts.prompt_loader import load_prompt


def _line_key() -> str | None:
    """Which line of the file this run's surface reads, if it reads one.

    Every surface is decided here, one arm each: a surface added without its decision
    is refused by the type checker, and by the turn that would run on it.
    """
    surface = answer_surface()
    match surface:
        case None | AnswerSurface.TELEGRAM:
            return None
        case AnswerSurface.EXTERNAL:
            return "external_concise" if concise_answers() else "external"
        case AnswerSurface.EMAIL:
            return "email"
        case AnswerSurface.RESIDENT:
            return "resident"
        case _:
            assert_never(surface)


def answer_surface_line() -> str:
    """The section's value for this run.

    Returns:
        The surface's line, or an empty string in the chat and on Telegram.
    """
    key = _line_key()
    if key is None:
        return ""
    lines = dict(parse_prompt_sections(load_prompt("answer_surface_lines"), 2))
    return lines[key]
