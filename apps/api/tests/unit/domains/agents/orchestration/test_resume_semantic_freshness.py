"""Real draft decisions and resumed plans must not resurrect pre-act registry proof."""

from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID

import pytest
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool

from src.core.field_names import FIELD_RESOLVED_PERSON_NAMES
from src.domains.agents.context import runtime_context
from src.domains.agents.data_registry.models import RegistryItem, RegistryItemMeta, RegistryItemType
from src.domains.agents.effects.runtime import gated_executor
from src.domains.agents.models import create_initial_state
from src.domains.agents.nodes.execution_state import state_after_execution
from src.domains.agents.nodes.plan_resume import held_plan_of, resume_held_steps
from src.domains.agents.orchestration.parallel_executor import execute_plan_parallel
from src.domains.agents.places.catalogue_manifests import get_current_location_catalogue_manifest
from src.domains.agents.registry import get_global_registry
from src.domains.agents.services.draft_executor_registry import ensure_executors_registered
from src.domains.agents.services.draft_executor_types import EXECUTOR_REGISTRY
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.tool_registry import register_external_tool
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest
from tests.unit.domains.agents.nodes.react_execution_harness import state_result
from tests.unit.domains.agents.orchestration import test_plan_resume as resume_fixture

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("turn")]
turn = resume_fixture._turn


@pytest.mark.parametrize("fresh_read", [False, True])
@pytest.mark.parametrize("native_draft", [False, True])
@pytest.mark.parametrize("decision", ["confirm", "cancel", "batch"])
@pytest.mark.parametrize("checkpoint_replay", [False, True])
async def test_actual_confirmation_then_resume_requires_post_act_evidence(
    monkeypatch: pytest.MonkeyPatch,
    fresh_read: bool,
    native_draft: bool,
    decision: str,
    checkpoint_replay: bool,
) -> None:
    calls: list[str] = []

    async def read_location() -> UnifiedToolOutput:
        calls.append("read")
        item = RegistryItem(
            id="location_nancy",
            type=RegistryItemType.LOCATION,
            payload={"locality": "Nancy", "formatted_address": "Nancy, France"},
            meta=RegistryItemMeta(
                source="geocoding",
                domain="locations",
                tool_name="get_current_location_tool",
                timestamp=datetime.now(UTC),
            ),
        )
        return UnifiedToolOutput.data_success(message="Observed", registry_updates={item.id: item})

    async def weather(location: str) -> dict[str, object]:
        calls.append("weather")
        return {"success": True, "data": {"location": location}}

    async def commit(content: dict[str, object], user_id: UUID, deps: object) -> dict[str, object]:
        calls.append("native_commit")
        return {"success": True, "task_id": "committed"}

    register_external_tool(
        StructuredTool.from_function(
            coroutine=read_location, name="get_current_location_tool", description="Fixture"
        )
    )
    register_external_tool(
        StructuredTool.from_function(
            coroutine=weather, name="get_current_weather_tool", description="Fixture"
        )
    )
    for manifest in (
        get_current_location_catalogue_manifest,
        get_current_weather_catalogue_manifest,
    ):
        get_global_registry().register_tool_manifest(manifest, override=True)
    ensure_executors_registered()
    monkeypatch.setitem(EXECUTOR_REGISTRY, "task", gated_executor("task", commit))
    context = runtime_context.runtime_context_if_running()
    assert context is not None
    config: RunnableConfig = {
        "configurable": {"thread_id": "thread-resume", FIELD_RESOLVED_PERSON_NAMES: ["nancy"]},
        "metadata": {"run_id": "run-resume", "user_id": str(context.user_id)},
    }
    monkeypatch.setattr(resume_fixture, "_CONFIG", config)
    action = (
        resume_fixture._step("act", "probe_create_task_tool", title="Controlled draft")
        if native_draft
        else resume_fixture._step("act", "probe_delete_note_tool", note_id="n-1")
    )
    steps = [resume_fixture._step("read_before", "get_current_location_tool"), action]
    acts = ["act"]
    if decision == "batch":
        steps.append(resume_fixture._step("second", "probe_delete_note_tool", note_id="n-2"))
        acts.append("second")
    if fresh_read:
        steps.append(resume_fixture._after("read_after", "get_current_location_tool", acts))
    source = "read_after" if fresh_read else "read_before"
    steps.append(
        resume_fixture._after(
            "weather",
            "get_current_weather_tool",
            acts,
            location=f"$steps.{source}.locations[0].locality",
        )
    )
    plan = resume_fixture._plan(*steps)
    initial = create_initial_state(context.user_id, session_id="thread-resume", run_id="run-resume")
    initial["current_turn_id"] = 3
    outcome = await execute_plan_parallel(plan, config, "run-resume", turn_id=3)
    first = {
        **initial,
        **state_after_execution(
            plan,
            outcome,
            initial,
            "run-resume",
            held_plan=held_plan_of(plan, outcome, previous=None, query_intelligence=None),
        ),
        "pending_drafts": [draft.model_dump() for draft in outcome.pending_drafts],
    }
    assert calls == ["read"]
    assert resume_fixture.PERFORMED == []
    state = state_result(
        {
            **resume_fixture._decide(
                first,
                *("confirm" if decision == "batch" else decision for _ in outcome.pending_drafts),
            ),
        }
    )
    original_registry = deepcopy(state["registry"])
    old_checkpoint = deepcopy(state)
    update = await resume_held_steps(state, config, "run-resume")
    if checkpoint_replay:
        # The durable ledger survived a crash before the graph checkpoint did.
        # Returning its result must not run the act or restore pre-act proof.
        committed_calls = (calls.count("native_commit"), len(resume_fixture.PERFORMED))
        update = await resume_held_steps(old_checkpoint, config, "run-resume")
        assert (calls.count("native_commit"), len(resume_fixture.PERFORMED)) == committed_calls
    committed = decision != "cancel"
    performed = ("native_commit" in calls) if native_draft else bool(resume_fixture.PERFORMED)
    assert performed is committed
    usable = fresh_read or not committed
    assert ("weather" in calls) is usable
    assert (update.get("semantic_source_valid_after") is not None) is committed
    assert bool(update["completed_steps"]["weather"].get("error")) is not usable
    assert state["registry"] == original_registry
    assert "_semantic_plan_proof_clock" not in config["configurable"]
