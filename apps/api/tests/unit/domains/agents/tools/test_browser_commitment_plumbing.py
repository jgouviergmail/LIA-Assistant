"""A held browser act reaches the person's card, and their « yes » reaches its executor (ADR-059).

Each piece was proven alone — the task hands up its drafts, the executor replays on a real
browser. Between them stand three pieces of shared plumbing that know nothing of the browser,
and each would fail SILENTLY (a turn where no card shows, a « yes » that runs nothing):

  1. the plan executor turns the task's output into the step's drafts (``drafts_of``);
  2. the orchestrator routes a ``browser_commitment`` draft to the card the person answers;
  3. the confirmation runs the registered executor, through the effect gate, under the
     discussion's run context — the one that names the browser session the act waits in.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.tools import StructuredTool

from src.domains.agents.drafts.models import DraftType
from src.domains.agents.effects import runtime as gate_runtime
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.orchestration.parallel_executor import PendingDraftInfo
from src.domains.agents.tools import browser_commitments
from src.domains.agents.tools.browser_commitments import drafts_for
from src.domains.agents.tools.output import UnifiedToolOutput
from src.infrastructure.browser.commitments import Commitment
from tests.helpers.runtime_context import installed_runtime_context, make_runtime_context

pytestmark = pytest.mark.unit

_RUNTIME_ID = uuid.uuid4()


class _SilentLedger:
    """Records nothing, refuses nothing — the ledger is not what is under test."""

    async def claim(self, request: Any) -> Any:
        return None

    async def close(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def refuse(self, request: Any, *, error_code: str) -> None:
        return None


def _commitment() -> Commitment:
    return Commitment(
        url="https://shop.example/panier",
        label="Payer",
        method="post",
        action="https://shop.example/api/order",
        fields=(("Quantité", "2"),),
        enter=False,
        fingerprint="f" * 64,
        kind="send",
    )


@pytest.fixture(autouse=True)
def _discussion_run() -> Any:
    """A live pipeline turn of one discussion, its dependencies present."""
    gate_runtime.reset_policy_cache()
    context = make_runtime_context(
        user_id=uuid.uuid4(),
        thread_id=str(_RUNTIME_ID),
        runtime_id=_RUNTIME_ID,
        execution_mode="pipeline",
        is_automated_source=False,
        deps=MagicMock(),
    )
    with (
        installed_runtime_context(context),
        patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=context,
        ),
        treatment_collector(run_id="browser-commitment-plumbing"),
        patch.object(gate_runtime, "_LEDGER", _SilentLedger()),
    ):
        yield


async def test_the_plan_executor_turns_the_tasks_output_into_its_draft() -> None:
    from src.domains.agents.orchestration.parallel_executor import _execute_tool
    from src.domains.agents.tools import tool_registry

    (draft,), items = drafts_for([("e12", _commitment())], "fr")

    async def _task(task: str = "pay") -> UnifiedToolOutput:
        return UnifiedToolOutput.data_success(
            message="Cart ready; payment awaits.",
            registry_updates=items,
            metadata={"requires_confirmation": True, "pending_drafts": [draft]},
        )

    tool_registry.register_external_tool(
        StructuredTool.from_function(
            coroutine=_task, name="browser_plumbing_probe_tool", description="p"
        )
    )
    with patch.object(gate_runtime, "resolve_policy", lambda _name: "read"):
        outcome = await _execute_tool(
            tool_name="browser_plumbing_probe_tool",
            args={"task": "pay"},
            config={"configurable": {"thread_id": str(_RUNTIME_ID)}, "metadata": {"run_id": "r1"}},
            store=None,
            step_id="s1",
        )

    (info,) = outcome.draft_infos
    assert info["draft_type"] == DraftType.BROWSER_COMMITMENT.value
    assert info["draft_content"]["kind"] == "send"
    assert info["draft_content"]["fingerprint"] == "f" * 64
    assert info["step_id"] == "s1"


async def test_the_orchestrator_routes_it_to_the_card_the_person_answers() -> None:
    from src.domains.agents.nodes.task_orchestrator_node import _handle_execution_plan
    from src.domains.agents.orchestration.parallel_executor import ParallelExecutionResult
    from src.domains.agents.orchestration.plan_schemas import (
        ExecutionPlan,
        ExecutionStep,
        StepType,
    )

    draft = PendingDraftInfo(
        draft_id="draft_1",
        draft_type=DraftType.BROWSER_COMMITMENT.value,
        draft_content={"site": "shop.example", "label": "Payer"},
        draft_summary="summary",
        registry_ids=["draft_1"],
        tool_name="browser_task_tool",
        step_id="s1",
    )
    plan = ExecutionPlan(
        plan_id="plan_browser",
        user_id="u",
        session_id="s",
        steps=[
            ExecutionStep(
                step_id="s1",
                step_type=StepType.TOOL,
                agent_name="a",
                tool_name="browser_task_tool",
                parameters={},
            )
        ],
    )
    outcome = ParallelExecutionResult(
        completed_steps={"s1": {"success": True}},
        registry={},
        pending_draft=draft,
        pending_drafts=[draft],
    )
    with patch(
        "src.domains.agents.orchestration.parallel_executor.execute_plan_parallel",
        new=AsyncMock(return_value=outcome),
    ):
        result = await _handle_execution_plan(
            execution_plan=plan,
            state={"messages": []},  # type: ignore[arg-type]
            run_id="r1",
            config={"configurable": {"thread_id": str(_RUNTIME_ID)}},
        )

    card = result["pending_draft_critique"]
    assert card["draft_type"] == DraftType.BROWSER_COMMITMENT.value


async def test_the_persons_yes_runs_the_executor_in_the_discussions_browser_session() -> None:
    from src.domains.agents.services.draft_executor import execute_draft_if_confirmed

    (draft,), _items = drafts_for([("e12", _commitment())], "fr")
    session = MagicMock(task_lock=asyncio.Lock(), action_lock=asyncio.Lock())
    pool = MagicMock(acquire_session=AsyncMock(return_value=session))
    replay = AsyncMock(return_value=MagicMock(url="https://shop.example/merci", title="Merci"))
    with (
        patch("src.infrastructure.browser.pool.get_browser_pool", AsyncMock(return_value=pool)),
        patch.object(browser_commitments, "_replay", replay),
    ):
        result = await execute_draft_if_confirmed(
            {
                "action": "confirm",
                "draft_id": draft["draft_id"],
                "draft_type": DraftType.BROWSER_COMMITMENT.value,
                "draft_content": draft["draft_content"],
            },
            config={"configurable": {"thread_id": str(_RUNTIME_ID)}, "metadata": {"run_id": "r1"}},
            run_id="r1",
            user_language="fr",
        )

    assert result is not None and result.success is True
    replay.assert_awaited_once()
    (scope, *_), _kwargs = pool.acquire_session.call_args
    assert scope.runtime_id == _RUNTIME_ID  # the discussion's session, where the page waits
    session.await_person.assert_called_once_with(0)  # answered: the page waits no more
