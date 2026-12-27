"""What the honesty directive has the model SAY of a failure (ADR-303 amendment 2026-12-12).

Measured on a real pipeline turn: a step that raised reached the directive as
``INTERNAL_ERROR`` with the executor's generic message — the code BOTH engines file for
any exception a call raised. The directive gave that code no meaning, so its catch-all,
« quote the typed message », had the answer show the person « INTERNAL_ERROR: The tool
failed. ». A code and a message are what the MODEL learns of a failure; the person
reads plain words in their language.
"""

from __future__ import annotations

import re

import pytest

from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.tools.common import ToolErrorCode

pytestmark = [pytest.mark.unit]


def _template() -> str:
    return str(load_prompt("runtime_failures_directive"))


def _meanings(template: str) -> list[str]:
    """The directive's lines saying what each code means."""
    section = template.split("What each code means", 1)[1].split("ABSOLUTE RULES", 1)[0]
    return [line for line in section.splitlines() if line.startswith("- ")]


def test_the_code_a_raised_call_is_filed_under_has_a_meaning() -> None:
    assert any(ToolErrorCode.INTERNAL_ERROR.value in line for line in _meanings(_template()))


def test_a_step_out_of_time_is_not_laid_at_the_provider_s_door() -> None:
    """The plan's own time may be what ran out: the message says which, the code does not."""
    (line,) = [line for line in _meanings(_template()) if ToolErrorCode.TIMEOUT.value in line]

    assert "provider failed" not in line


def test_no_line_has_the_model_quote_a_message_to_the_person() -> None:
    assert not re.search(r"\bquote the\b", _template(), re.IGNORECASE)


def test_the_codes_are_the_model_s_to_read_never_the_person_s() -> None:
    assert re.search(r"never write a code", _template(), re.IGNORECASE)
