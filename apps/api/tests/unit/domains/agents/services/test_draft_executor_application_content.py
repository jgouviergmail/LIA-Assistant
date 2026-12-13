"""A confirmed draft's result carries what the person approved (ADR-410).

An application command's executor returns a strict outcome that may not hold
the draft, and a failed draft of any type carried nothing, so the card of the
outcome named nothing. Whatever the outcome — done, failed, cancelled too late,
alone or in a batch — the executor now hands the result what was approved, and
leaves the executor's own data untouched: the result's card is the card the
person confirmed (owner rule 2026-12-08).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.domains.agents.application.outcomes import ApplicationExecutionOutcome, ApplicationPhase
from src.domains.agents.drafts.models import DraftAction
from src.domains.agents.services import draft_executor
from src.domains.agents.services.draft_executor import (
    DraftExecutionResult,
    execute_draft_if_confirmed,
)

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

APPLICATION = "application_action"


def _decision(action: str, draft_id: str, draft_type: str = APPLICATION) -> dict[str, Any]:
    return {
        "action": action,
        "draft_id": draft_id,
        "draft_type": draft_type,
        "draft_content": {"operation_id": "reminder.create", "title": f"T {draft_id}"},
    }


def _outcome(*, success: bool) -> dict[str, Any]:
    phase = ApplicationPhase.COMMITTED if success else ApplicationPhase.CONFLICT
    return ApplicationExecutionOutcome(
        success=success,
        phase=phase,
        committed=success,
        error_code=None if success else "CONFLICT",
    ).model_dump(mode="json")


async def _decide(decision: dict[str, Any], *, success: bool = True) -> DraftExecutionResult:
    """Run one decision; the executor answers each draft with a strict outcome."""

    async def answer(single: dict[str, Any], *_: Any, **__: Any) -> DraftExecutionResult:
        return DraftExecutionResult(
            success=success,
            draft_id=single["draft_id"],
            draft_type=single["draft_type"],
            action="confirm",
            result_data=_outcome(success=success),
            error=None if success else "refused",
            user_language="fr",
        )

    with (
        patch.object(draft_executor, "_execute_confirmed_draft", AsyncMock(side_effect=answer)),
        patch.object(draft_executor, "ensure_executors_registered", lambda: None),
    ):
        result = await execute_draft_if_confirmed(decision, {}, "run-1", "fr")
    assert result is not None
    return result


@pytest.mark.parametrize("success", [True, False], ids=["done", "failed"])
async def test_a_confirmed_command_names_what_was_approved(success: bool) -> None:
    decision = _decision("confirm", "d1")
    result = await _decide(decision, success=success)
    assert result.draft_content == decision["draft_content"]
    assert result.to_agent_result()["data"]["_draft_content"] == decision["draft_content"]


async def test_the_executors_outcome_is_left_strict() -> None:
    result = await _decide(_decision("confirm", "d1"))
    assert result.result_data == _outcome(success=True)
    ApplicationExecutionOutcome.model_validate(result.result_data)


async def test_each_entry_of_a_batch_names_its_own() -> None:
    batch = [_decision("confirm", "d1"), _decision("confirm", "d2")]
    result = await _decide({"action": DraftAction.CONFIRM_BATCH.value, "batch": batch})
    entries = result.result_data["batch_results"]
    assert [entry["data"]["_draft_content"]["title"] for entry in entries] == ["T d1", "T d2"]


async def test_a_cancellation_that_came_too_late_names_what_it_could_not_cancel() -> None:
    decision = _decision("cancel", "d1")
    with patch(
        "src.domains.agents.application.cancellation.withdraw_application_draft",
        AsyncMock(return_value=False),
    ):
        result = await _decide(decision)
    assert (result.success, result.action) == (False, "cancel")
    assert result.draft_content == decision["draft_content"]


@pytest.mark.parametrize("success", [True, False], ids=["done", "failed"])
async def test_any_draft_s_result_names_what_was_approved(success: bool) -> None:
    # Its card is the card the person confirmed (owner rule 2026-12-08): a
    # failed e-mail's record carried nothing, so its card named nothing.
    decision = _decision("confirm", "d1", "email")
    result = await _decide(decision, success=success)
    assert result.to_agent_result()["data"]["_draft_content"] == decision["draft_content"]
