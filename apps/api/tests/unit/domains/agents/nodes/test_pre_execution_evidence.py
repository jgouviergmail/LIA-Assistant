"""A plan resuming from an earlier pass of itself reads that pass's proofs (ADR-335).

ADR-335 amendment 2026-12-06, measured on the real replay: « the weather for each
of my meetings » planned ``location: $item.location_address``. The orchestrator ran
the events lookup first (the FOR_EACH count), then resumed the plan from its
results under a fresh proof clock: every event card was unproven and both weather
calls were refused, the chain being right. Each pass that runs a plan's lookups
first now hands its evidence to the plan that resumes from it.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.runnables import RunnableConfig

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.calendar.catalogue_manifests import get_events_catalogue_manifest
from src.domains.agents.nodes.for_each_hitl_prep import ForEachPreExecution
from src.domains.agents.nodes.plan_choice import ChoicePass
from src.domains.agents.nodes.task_orchestrator_node import _handle_execution_plan
from src.domains.agents.orchestration.dependency_graph import DependencyGraph
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.semantic.param_guard import VALUE_KIND_UNPROVEN_SOURCE
from src.domains.agents.semantic.plan_proof_scope import (
    ProofWindow,
    config_with_execution_evidence,
    effective_registry_proofs,
    execution_evidence,
    plan_proof_config,
    record_registry_proofs,
)
from src.domains.agents.semantic.proof_state import ProofClock
from src.domains.agents.semantic.reference_bindings import config_with_resolved_bindings
from src.domains.agents.semantic.source_freshness import selected_source_violation
from src.domains.agents.semantic.value_bindings import binding_scope_from_config
from src.domains.agents.weather.catalogue_manifests import (
    get_weather_forecast_catalogue_manifest,
)

pytestmark = pytest.mark.unit

ACCOUNT = "evidence-account"
WEATHER = get_weather_forecast_catalogue_manifest.name
CARD_ID = "event_first_pass"
EVENT = {"summary": "Dentist", "location": "Room 2", "where": "3 Venue Ave"}


@pytest.fixture(autouse=True)
def _offered() -> Any:
    token = request_tool_manifests_ctx.set(
        [get_events_catalogue_manifest, get_weather_forecast_catalogue_manifest]
    )
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _plan() -> ExecutionPlan:
    return ExecutionPlan(
        plan_id="two-passes",
        user_id=ACCOUNT,
        steps=[
            ExecutionStep(
                step_id="step_1",
                step_type=StepType.TOOL,
                agent_name=get_events_catalogue_manifest.agent,
                tool_name="get_events_tool",
                parameters={},
            ),
            ExecutionStep(
                step_id="step_2",
                step_type=StepType.TOOL,
                agent_name=get_weather_forecast_catalogue_manifest.agent,
                tool_name=WEATHER,
                parameters={"location": "$item.where"},
                depends_on=["step_1"],
                for_each="$steps.step_1.events",
                for_each_max=50,
            ),
        ],
    )


def _first_pass() -> tuple[dict[str, object], dict[str, object]]:
    """The lookup's own pass: its card, and the evidence its execution result carries."""
    card = {
        "id": CARD_ID,
        "type": "EVENT",
        "payload": EVENT,
        "meta": {"tool_name": "get_events_tool", "timestamp": datetime.now(UTC).isoformat()},
    }
    clock = ProofClock(valid_after=None, revision=None, active=0, proofs={})
    window = ProofWindow(clock, ACCOUNT, source_tool="get_events_tool")
    window.begin_read()
    record_registry_proofs(window, {CARD_ID: card}, result={"success": True})
    result = SimpleNamespace(
        semantic_registry_proofs=clock["proofs"],
        semantic_source_revision=clock["revision"],
        semantic_source_valid_after=clock["valid_after"],
    )
    return {CARD_ID: card}, execution_evidence(result)


def _item_verdict(resumed: RunnableConfig, registry: dict[str, object]) -> str | None:
    """The guard on the expanded item, under the resumed plan's own clock."""
    completed: dict[str, object] = {"step_1": {"events": [{**EVENT, "_registry_id": CARD_ID}]}}
    steps, _ = DependencyGraph(_plan()).expand_for_each_steps(completed)
    item = next(step for step in steps if step.step_id != "step_1")
    config = plan_proof_config(resumed, step_tools=_plan().step_tools())
    bound = config_with_resolved_bindings(
        config,
        tool_name=WEATHER,
        original_arguments=item.binding_parameters,
        resolved_arguments=dict(item.parameters),
        completed_steps=completed,
        context={},
        registry=registry,
    )
    violation = selected_source_violation(
        WEATHER, dict(item.parameters), bound, binding_scope_from_config(bound)
    )
    return None if violation is None else violation.value_kind


def test_an_item_of_a_lookup_run_first_is_proven_by_the_first_pass_evidence() -> None:
    registry, evidence = _first_pass()
    request: RunnableConfig = {"metadata": {"user_id": ACCOUNT}}
    assert _item_verdict(config_with_execution_evidence(request, evidence), registry) is None
    # Without it (the measured defect), the same right chain was refused.
    assert _item_verdict(request, registry) == VALUE_KIND_UNPROVEN_SOURCE


def test_no_evidence_leaves_the_config_as_it_was() -> None:
    request: RunnableConfig = {"metadata": {"user_id": ACCOUNT}, "configurable": {"x": 1}}
    assert config_with_execution_evidence(request, None) is request
    assert config_with_execution_evidence(request, {}) is request


async def _executed_config(
    *, choice: ChoicePass, pre_execution: ForEachPreExecution | None
) -> RunnableConfig:
    """Run the real orchestrator node; return the config the plan execution received."""
    executed = AsyncMock(side_effect=RuntimeError("synthetic stop: the config is captured"))
    state = {"messages": [], "current_turn_id": 1, "user_language": "fr"}
    config: RunnableConfig = {"metadata": {"user_id": ACCOUNT}, "configurable": {}}
    with (
        patch(
            "src.domains.agents.nodes.task_orchestrator_node.settle_plan_choice",
            AsyncMock(return_value=choice),
        ),
        patch(
            "src.domains.agents.nodes.task_orchestrator_node.pre_execute_for_each_providers",
            AsyncMock(return_value=pre_execution),
        ),
        patch("src.domains.agents.orchestration.parallel_executor.execute_plan_parallel", executed),
    ):
        try:
            await _handle_execution_plan(_plan(), state, "evidence-run", config)  # type: ignore[arg-type]
        except RuntimeError:
            pass
    executed.assert_awaited_once()
    call = executed.await_args
    assert call is not None
    received: RunnableConfig = call.kwargs["config"]
    return received


@pytest.mark.asyncio
async def test_the_for_each_count_pass_hands_its_proofs_to_the_plan() -> None:
    registry, evidence = _first_pass()
    pre_execution = ForEachPreExecution(
        {"step_1": {"success": True, "events": []}},
        {"$steps.step_1.events": 0},
        registry,
        evidence,
    )
    received = await _executed_config(choice=ChoicePass(), pre_execution=pre_execution)
    assert CARD_ID in effective_registry_proofs(received)


@pytest.mark.asyncio
async def test_the_which_one_pass_hands_its_proofs_to_the_plan() -> None:
    registry, evidence = _first_pass()
    choice = ChoicePass(
        completed={"step_1": {"success": True, "events": []}}, registry=registry, evidence=evidence
    )
    received = await _executed_config(
        choice=choice,
        pre_execution=ForEachPreExecution({}, {"$steps.step_1.events": 0}, {}),
    )
    assert CARD_ID in effective_registry_proofs(received)
