"""The initiative evaluator sees every eligible tool turn, whatever the turn brought back.

ADR-062: after an execution, one evaluation decides which read-only cross-domain checks
would enrich the answer (the weather on a route, the journey to an appointment, a
conflict with a proposed meeting) and writes the suggestion; acting or not, it hands the
call that writes the follow-up chips beside the answer what it read (amendment
2026-12-26). An e-mail-only gate (ADR-374, withdrawn on 2026-11-08) would have taken all
of that away from every other turn.
"""

from contextlib import ExitStack
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.constants import STATE_KEY_INITIATIVE_SKIPPED_REASON, STATE_KEY_INITIATIVE_SUGGESTION
from src.domains.agents.nodes import initiative_node as node
from src.domains.agents.nodes.initiative_schemas import (
    InitiativeAction,
    InitiativeDecision,
    InitiativeDecisionWithCategory,
)
from src.domains.agents.services.streaming.followup_call import FollowupInputs, PlannedCheck

pytestmark = pytest.mark.unit

TURN = 3


def _awaited(mock: AsyncMock) -> Any:
    """The call a mock was awaited with: a test that reads it first holds that it was."""
    assert mock.await_args is not None, "the mock was never awaited"
    return mock.await_args


def _item(item_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": f"{item_type.lower()}_{uuid4().hex[:8]}",
        "type": item_type,
        "payload": payload,
        "meta": {"source": "synthetic", "domain": item_type.lower(), "turn_id": TURN},
    }


def _common(stack: ExitStack, manifests: list[Any]) -> None:
    """Everything around the evaluation, held still: only its own decisions are under test."""
    stack.enter_context(patch.object(node.settings, "initiative_enabled", True))
    stack.enter_context(
        patch("src.domains.agents.services.response_context.start_response_context_prefetch")
    )
    stack.enter_context(patch.object(node, "runtime_user_id_str", return_value=str(uuid4())))
    stack.enter_context(
        patch.object(node, "_get_adjacent_read_only_manifests", return_value=manifests)
    )
    stack.enter_context(patch.object(node, "_format_tools_for_prompt", return_value="Tools"))
    stack.enter_context(
        patch.object(node, "_build_semantic_context", return_value=("Deps", "Candidates"))
    )
    stack.enter_context(patch.object(node, "_load_memory_facts", AsyncMock(return_value=[])))
    stack.enter_context(patch.object(node, "_load_user_interests", AsyncMock(return_value={})))
    stack.enter_context(patch.object(node, "get_llm", return_value=MagicMock()))


async def _invoke(registry: dict[str, Any]) -> tuple[dict[str, Any], AsyncMock, AsyncMock]:
    decision = InitiativeDecision(analysis="Checked", should_act=False, reasoning="Nothing to add")
    evaluator = AsyncMock(return_value=decision)
    chips = AsyncMock()
    state = {
        "initiative_iteration": 0,
        "current_turn_id": TURN,
        "current_turn_registry": registry,
    }
    with ExitStack() as stack:
        _common(stack, [MagicMock()])
        stack.enter_context(patch.object(node, "get_structured_output", evaluator))
        stack.enter_context(patch.object(node, "start_followup_call", chips))
        result = await node.initiative_node(state, {})
    return result, evaluator, chips


@pytest.mark.parametrize(
    "registry",
    [
        {},
        {
            "route": _item(
                "ROUTE",
                {"origin": "Synthetic Station", "destination": "12 Synthetic Street, Lyon"},
            )
        },
        {
            "event": _item(
                "EVENT",
                {"summary": "Synthetic review", "location": "12 Synthetic Street, Lyon"},
            )
        },
        {"email": _item("EMAIL", {"subject": "Synthetic", "snippet": "Synthetic body"})},
    ],
    ids=["no-item", "a-route", "an-appointment", "an-ordinary-email"],
)
async def test_every_eligible_tool_turn_reaches_the_evaluator(registry: dict[str, Any]) -> None:
    result, evaluator, chips = await _invoke(registry)
    evaluator.assert_awaited_once()
    assert result.get(STATE_KEY_INITIATIVE_SKIPPED_REASON) == "Nothing to add"
    # Not acting, the evaluation still hands the chips' call what it read, nothing under way.
    chips.assert_awaited_once()
    inputs = _awaited(chips).args[1]
    assert isinstance(inputs, FollowupInputs)
    assert inputs.checks == ()
    assert inputs.suggestion is None
    assert inputs.execution_summary == node._format_execution_summary(
        {}, registry=registry, current_turn_id=TURN
    )
    # The decision no longer writes chips: the blocking call is the shorter one.
    assert "followup_suggestions" not in InitiativeDecision.model_fields


async def test_an_acting_evaluation_starts_the_chips_before_its_checks_run() -> None:
    action = InitiativeAction(
        tool_name="get_route_tool", parameters=[], rationale="Journey to the review"
    )
    decision = InitiativeDecision(
        analysis="An appointment at an address",
        should_act=True,
        reasoning="The journey says when to leave",
        actions=[action],
        suggestion="Shall I block travel time before it?",
    )
    order: list[str] = []

    async def chips(*_: object, **__: object) -> None:
        order.append("chips")

    async def checks(**_: object) -> SimpleNamespace:
        order.append("checks")
        return SimpleNamespace(completed_steps={}, registry={})

    chips_call = AsyncMock(side_effect=chips)
    state = {
        "initiative_iteration": 0,
        "current_turn_id": TURN,
        "current_turn_registry": {
            "event": _item("EVENT", {"summary": "Synthetic review", "location": "12 Rue X"})
        },
    }
    with ExitStack() as stack:
        _common(stack, [SimpleNamespace(name="get_route_tool", agent="routes_agent")])
        stack.enter_context(
            patch.object(node, "get_structured_output", AsyncMock(return_value=decision))
        )
        stack.enter_context(patch.object(node, "start_followup_call", chips_call))
        stack.enter_context(
            patch.object(
                node, "_build_initiative_plan", return_value=SimpleNamespace(steps=[], plan_id="p")
            )
        )
        stack.enter_context(
            patch(
                "src.domains.agents.orchestration.parallel_executor.execute_plan_parallel",
                AsyncMock(side_effect=checks),
            )
        )
        stack.enter_context(
            patch("src.domains.agents.orchestration.mappers.build_execution_result")
        )
        stack.enter_context(
            patch(
                "src.domains.agents.orchestration.mappers.map_execution_result_to_agent_result",
                return_value={},
            )
        )
        stack.enter_context(
            patch(
                "src.domains.agents.semantic.param_guard.config_with_person_names",
                side_effect=lambda config, _state: config,
            )
        )
        result = await node.initiative_node(state, {})

    assert order == ["chips", "checks"]  # beside the checks and the answer, never after them
    inputs = _awaited(chips_call).args[1]
    assert inputs.checks == (PlannedCheck("get_route_tool", "Journey to the review"),)
    assert inputs.suggestion == "Shall I block travel time before it?"
    assert result["initiative_results"][-1]["actions_executed"] == 1
    assert "followup_suggestions" not in result["initiative_results"][-1]


async def _evaluate_with(
    unserved: frozenset[str], decision: InitiativeDecision
) -> tuple[dict[str, Any], AsyncMock, AsyncMock]:
    """One evaluation in a turn whose catalogue marks ``unserved`` provider categories."""
    evaluator = AsyncMock(return_value=decision)
    chips = AsyncMock()
    state = {"initiative_iteration": 0, "current_turn_id": TURN, "current_turn_registry": {}}
    with ExitStack() as stack:
        _common(stack, [MagicMock()])
        stack.enter_context(patch.object(node, "_unserved_categories", return_value=unserved))
        stack.enter_context(patch.object(node, "get_structured_output", evaluator))
        stack.enter_context(patch.object(node, "start_followup_call", chips))
        result = await node.initiative_node(state, {})
    return result, evaluator, chips


def _sent_prompt(evaluator: AsyncMock) -> str:
    return "\n".join(str(message.content) for message in _awaited(evaluator).kwargs["messages"])


AGENDA = "Shall I add 'Budget review' on Thursday at 15:00 to your agenda?"


async def test_a_suggestion_whose_category_is_unserved_never_reaches_the_person() -> None:
    # ADR-062 amendment 2026-12-26 (b): with no calendar connected, « shall I add it to your
    # agenda? » is a promise the next turn cannot keep. Measured: 9 such suggestions in 9.
    decision = InitiativeDecisionWithCategory(
        analysis="A meeting proposed",
        should_act=False,
        reasoning="Nothing to check",
        suggestion=AGENDA,
        suggestion_category="calendar",
    )
    result, evaluator, chips = await _evaluate_with(frozenset({"calendar"}), decision)
    assert _awaited(evaluator).kwargs["schema"] is InitiativeDecisionWithCategory
    assert "<SuggestionCategory>" in _sent_prompt(evaluator)
    assert STATE_KEY_INITIATIVE_SUGGESTION not in result
    assert _awaited(chips).args[1].suggestion is None


async def test_a_suggestion_whose_category_is_served_is_kept() -> None:
    decision = InitiativeDecisionWithCategory(
        analysis="A meeting proposed",
        should_act=False,
        reasoning="Nothing to check",
        suggestion="Shall I reply to Julie that Thursday works?",
        suggestion_category="email",
    )
    result, _, chips = await _evaluate_with(frozenset({"calendar"}), decision)
    assert result[STATE_KEY_INITIATIVE_SUGGESTION] == "Shall I reply to Julie that Thursday works?"
    assert _awaited(chips).args[1].suggestion == "Shall I reply to Julie that Thursday works?"


async def test_every_provider_served_keeps_the_measured_prompt_and_schema() -> None:
    # The question costs the call about a second (measured): a turn that needs none asks none.
    decision = InitiativeDecision(
        analysis="A meeting proposed", should_act=False, reasoning="Nothing", suggestion=AGENDA
    )
    result, evaluator, _ = await _evaluate_with(frozenset(), decision)
    assert _awaited(evaluator).kwargs["schema"] is InitiativeDecision
    assert "SuggestionCategory" not in _sent_prompt(evaluator)
    assert result[STATE_KEY_INITIATIVE_SUGGESTION] == AGENDA
