"""The response prompt's <AnswerSurface> section: how the answer reaches a person's own device.

Computed here from the run's own context (``api/run_origin.answer_surface`` and
``api/access_scope.concise_answers``), never passed by a caller: empty in the chat and on
Telegram, so nothing is emitted there (ADR-284) and their prompts are unchanged; for a person's own
device, the surface's line from ``answer_surface_lines.txt``, its concise form when the key asks
for concise answers.
"""

from __future__ import annotations

from src.core.prompt_store import parse_prompt_sections
from src.domains.agents.api.access_scope import concise_answers
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface
from src.domains.agents.prompts.prompt_loader import load_prompt


def answer_surface_line() -> str:
    """The section's value for this run.

    Returns:
        The device's line, or an empty string anywhere else.
    """
    if answer_surface() is not AnswerSurface.EXTERNAL:
        return ""
    key = "external_concise" if concise_answers() else "external"
    lines = dict(parse_prompt_sections(load_prompt("answer_surface_lines"), 2))
    return lines[key]
