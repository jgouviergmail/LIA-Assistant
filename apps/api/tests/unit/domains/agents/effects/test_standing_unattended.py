"""In a routine, the person's grants may answer the draft a tool builds (ADR-418).

Driven through the REAL effect gate installed on a draft tool (``runtime.gated``), in a
routine's scope (``source="scheduled"``: nobody answers). Doubled: the grants (the
account, what it holds, what covers a draft) and the release of what was built — what a
grant holds is proven on PostgreSQL in ``tests/integration/domains/agents/``.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.field_names import FIELD_STANDING_APPROVAL, FIELD_STANDING_APPROVALS
from src.domains.agents.authority.acts import Act
from src.domains.agents.authority.standing import StandingApproval
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.drafts.service import DraftService
from src.domains.agents.effects import runtime as gate_runtime
from src.domains.agents.effects import standing_unattended
from src.domains.agents.effects.gate import UNATTENDED_REFUSAL_MESSAGE
from src.domains.agents.effects.scope import EffectScope, effect_scope
from src.domains.agents.orchestration.step_results import drafts_of
from src.domains.agents.tools.output import UnifiedToolOutput

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

ACCOUNT = uuid4()
ROUTINE = EffectScope(run_id="run-1", idempotency_key="step:s1", source="scheduled")
MAIL = {"to": "alice@example.com", "subject": "Weekly", "body": "Hello"}


def _draft_output() -> UnifiedToolOutput:
    """What a draft tool returns, built by the drafts' own service."""
    return DraftService().create_draft(
        draft_type=DraftType.EMAIL, content=dict(MAIL), source_tool="send_email_tool"
    )


def _draft_id(output: UnifiedToolOutput) -> str:
    return str(output.tool_metadata["draft_id"])


class _Tool:
    """A draft tool that counts its runs."""

    def __init__(self, output: Any) -> None:
        self.output = output
        self.runs = 0

    async def __call__(self, **kwargs: Any) -> Any:
        self.runs += 1
        return self.output


class _Ledger:
    def __init__(self) -> None:
        self.refusals: list[str] = []

    async def refuse(self, request: Any, *, error_code: str) -> None:
        self.refusals.append(error_code)

    async def claim(self, request: Any) -> None:
        return None


async def _run(tool_name: str, tool: _Tool, **grants: Any) -> tuple[Any, _Ledger, dict[str, Any]]:
    """Run the gated tool in a routine; answer its output, the ledger and the doubles."""
    ledger = _Ledger()
    doubles = {
        "account": grants.get("account", ACCOUNT),
        "holds": AsyncMock(return_value=grants.get("holds", True)),
        "covers": AsyncMock(
            side_effect=grants.get("covers", lambda *a: StandingApproval(Act.MAIL))
        ),
        "release": AsyncMock(),
    }
    gated = gate_runtime.gated(tool_name, tool)
    with (
        patch.object(gate_runtime, "_LEDGER", ledger),
        patch.object(gate_runtime, "resolve_policy", lambda _n: "draft"),
        patch.object(standing_unattended, "acting_account", lambda: doubles["account"]),
        patch.object(standing_unattended, "_holds_any_of", doubles["holds"]),
        patch.object(standing_unattended, "standing_approval", doubles["covers"]),
        patch.object(standing_unattended, "_release", doubles["release"]),
        effect_scope(ROUTINE),
    ):
        result = await gated(to="alice@example.com")
    return result, ledger, doubles


def _refused(result: Any) -> bool:
    return UNATTENDED_REFUSAL_MESSAGE in str(result) or "confirmation_impossible" in str(result)


class TestTheGrantsAnswerARoutineDraft:
    async def test_a_covered_draft_is_built_and_stamped_with_its_act(self) -> None:
        output = _draft_output()
        tool = _Tool(output)

        result, ledger, doubles = await _run("send_email_tool", tool)

        assert tool.runs == 1 and not _refused(result)
        assert result.tool_metadata[FIELD_STANDING_APPROVALS] == {_draft_id(output): "mail"}
        [draft] = drafts_of(result, "send_email_tool", None)
        assert draft[FIELD_STANDING_APPROVAL] == "mail"
        assert draft["draft_content"]["to"] == MAIL["to"]
        doubles["covers"].assert_awaited_once()
        doubles["release"].assert_not_awaited()

    async def test_an_uncovered_draft_is_released_and_the_refusal_stands(self) -> None:
        tool = _Tool(_draft_output())

        result, ledger, doubles = await _run("send_email_tool", tool, covers=lambda *a: None)

        assert tool.runs == 1
        assert _refused(result)
        doubles["release"].assert_awaited_once()

    async def test_a_tool_that_built_nothing_is_refused(self) -> None:
        output = UnifiedToolOutput.failure(message="failed", error_code="INVALID_INPUT")
        tool = _Tool(output)

        result, ledger, _doubles = await _run("send_email_tool", tool)

        assert _refused(result)


class TestNothingIsBuiltForNothing:
    @pytest.mark.parametrize(
        ("tool_name", "grants"),
        [
            ("send_email_tool", {"holds": False}),
            ("send_email_tool", {"account": None}),
            ("delete_email_tool", {}),
            ("browser_act_tool", {}),
        ],
    )
    async def test_the_tool_never_runs_and_the_refusal_stands(
        self, tool_name: str, grants: dict[str, Any]
    ) -> None:
        tool = _Tool(_draft_output())

        result, ledger, _doubles = await _run(tool_name, tool, **grants)

        assert tool.runs == 0, "a routine runs nothing for a grant it does not hold"
        assert _refused(result)

    async def test_switched_off_the_tool_never_runs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from src.core.config import settings

        monkeypatch.setattr(settings, "act_authorizations_enabled", False)
        tool = _Tool(_draft_output())

        result, _ledger, _doubles = await _run("send_email_tool", tool)

        assert tool.runs == 0 and _refused(result)

    async def test_an_attended_draft_tool_runs_as_before(self) -> None:
        tool = _Tool(_draft_output())
        gated = gate_runtime.gated("send_email_tool", tool)
        holds = AsyncMock(return_value=True)
        with (
            patch.object(gate_runtime, "resolve_policy", lambda _n: "draft"),
            patch.object(standing_unattended, "_holds_any_of", holds),
            effect_scope(EffectScope(run_id="run-1", idempotency_key="step:s1", source="user")),
        ):
            result = await gated(to="alice@example.com")

        assert tool.runs == 1
        assert FIELD_STANDING_APPROVALS not in result.tool_metadata
        holds.assert_not_awaited()


class TestTheReleaseEndsWhatWasBuilt:
    async def test_a_command_is_withdrawn_and_a_held_page_released(self) -> None:
        withdraw = AsyncMock(return_value=True)
        release_page = AsyncMock()
        drafts = [
            {"draft_id": "cmd-1", "draft_type": DraftType.APPLICATION_ACTION.value},
            {"draft_id": "page-1", "draft_type": "held_page", "draft_content": {"ref": "x"}},
            {"draft_id": "mail-1", "draft_type": DraftType.EMAIL.value, "draft_content": {}},
        ]
        with (
            patch.object(standing_unattended, "withdraw_application_draft", withdraw),
            patch.dict(standing_unattended.REFUSAL_RELEASES, {"held_page": release_page}),
        ):
            await standing_unattended._release(drafts)

        withdraw.assert_awaited_once_with("cmd-1")
        release_page.assert_awaited_once_with({"ref": "x"})
