"""The seam through which the grants answer a routine's draft (ADR-418 C1-c).

The gate calls the seam; the grants' implementation installs itself there at import, and
the boot refuses to start when the seam does not hold it.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from src.domains.agents.effects import unattended_stand_in as seam
from src.domains.agents.effects.gate import (
    ERROR_CONFIRMATION_IMPOSSIBLE,
    UNATTENDED_REFUSAL_MESSAGE,
    GateAction,
    GateDecision,
)
from src.domains.agents.effects.standing_unattended import stand_in_by_grants

pytestmark = pytest.mark.unit

API_ROOT = Path(__file__).resolve().parents[5]


@pytest.fixture
def emptied_seam() -> Iterator[None]:
    """The seam as a process that never imported the implementation sees it."""
    installed = list(seam._INSTALLED)
    seam._INSTALLED.clear()
    yield
    seam._INSTALLED[:] = installed


def _refusal() -> GateDecision:
    return GateDecision(
        action=GateAction.REFUSE,
        error_code=ERROR_CONFIRMATION_IMPOSSIBLE,
        llm_message=UNATTENDED_REFUSAL_MESSAGE,
    )


@pytest.mark.asyncio
async def test_with_nothing_installed_the_refusal_stands(emptied_seam: None) -> None:
    build = AsyncMock()

    assert await seam.stand_in_unattended("send_email_tool", "draft", _refusal(), build) is None
    build.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_installed_implementation_answers(emptied_seam: None) -> None:
    answer: Any = object()
    implementation = AsyncMock(return_value=answer)
    build = AsyncMock()
    seam.install_unattended_stand_in(implementation)

    assert await seam.stand_in_unattended("send_email_tool", "draft", _refusal(), build) is answer
    implementation.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(("answer", "refused"), [(None, True), ("built", False)])
async def test_the_gate_refuses_only_when_the_grants_do_not_answer(
    emptied_seam: None, answer: str | None, refused: bool
) -> None:
    seam.install_unattended_stand_in(AsyncMock(return_value=answer))
    refuse = AsyncMock(return_value="refusal")

    result = await seam.stood_in_or_refused(
        "send_email_tool", "draft", _refusal(), AsyncMock(), refuse
    )

    assert result == ("refusal" if refused else answer)
    assert refuse.await_count == int(refused)


def test_importing_the_grants_installs_them() -> None:
    assert seam._INSTALLED == [stand_in_by_grants]
    seam.assert_unattended_stand_in_installed(stand_in_by_grants)


def test_the_boot_refuses_a_seam_without_the_grants(emptied_seam: None) -> None:
    with pytest.raises(AssertionError, match="ADR-418"):
        seam.assert_unattended_stand_in_installed(stand_in_by_grants)

    seam.install_unattended_stand_in(AsyncMock())
    with pytest.raises(AssertionError, match="ADR-418"):
        seam.assert_unattended_stand_in_installed(stand_in_by_grants)


def test_the_gate_never_imports_what_reads_a_tool_s_output() -> None:
    """Imported by every tool, the gate would close a cycle through the tools' package."""
    source = (
        "import sys\n"
        "import src.domains.agents.effects.runtime\n"
        "assert 'src.domains.agents.effects.standing_unattended' not in sys.modules\n"
    )
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", source],
        cwd=API_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        check=False,
    )

    assert result.returncode == 0, result.stderr[-2000:]
