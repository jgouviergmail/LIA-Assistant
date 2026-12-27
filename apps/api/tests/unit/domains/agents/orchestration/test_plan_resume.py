"""After the person's answers, the plan resumes with the REAL results (spec D7).

A step that read a result awaiting approval waited (``test_held_steps``). Once
the confirmation sequence settles, the graph comes back to the orchestrator: the
confirmed drafts are executed once, their real results become their steps'
results, and the waiting steps run on them — never on a placeholder. A refused
or failed blocker leaves its waiting steps unrun, and says so.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool

from src.domains.agents.effects import runtime as gate_runtime
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.nodes.draft_sequence import decision_entry
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.orchestration.tool_data_projection import without_tool_data
from src.domains.agents.registry import agent_registry
from src.domains.agents.services.runtime_failure_directive import held_not_run_block
from src.domains.agents.tools.output import UnifiedToolOutput
from tests.helpers.draft_executors import real_draft_executors
from tests.helpers.runtime_context import make_runtime_context

pytestmark = [pytest.mark.unit]

PERFORMED: list[tuple[str, str]] = []
RECEIVED: list[str] = []
FAIL_ON_REPLAY: set[str] = set()


class _WinningLedger:
    def __init__(self) -> None:
        self.keys: list[str] = []

    async def claim(self, request: Any) -> Any:
        if request.idempotency_key in self.keys:
            return gate_runtime.ClaimTicket(
                effect_id=uuid.uuid4(),
                claim_token=None,
                served_result={"success": True, "data": {"served": True}},
            )
        self.keys.append(request.idempotency_key)
        return gate_runtime.ClaimTicket(
            effect_id=uuid.uuid4(), claim_token=uuid.uuid4(), served_result=None
        )

    async def close(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def abandon(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def refuse(self, *args: Any, **kwargs: Any) -> None:
        return None


def _register(
    name: str, coroutine: Any, parameter: str, policy: str, *, scope: str | None = None
) -> None:
    from src.domains.agents.registry import get_global_registry
    from src.domains.agents.registry.catalogue import (
        CostProfile,
        ParameterSchema,
        PermissionProfile,
        ToolManifest,
    )
    from src.domains.agents.tools import tool_registry

    tool_registry.register_external_tool(
        StructuredTool.from_function(coroutine=coroutine, name=name, description=name)
    )
    get_global_registry().register_tool_manifest(
        ToolManifest(
            name=name,
            agent="probe_agent",
            description=name,
            parameters=[
                ParameterSchema(name=parameter, type="string", required=True, description="p")
            ],
            outputs=[],
            cost=CostProfile(est_tokens_in=10, est_tokens_out=10),
            permissions=PermissionProfile(required_scopes=[]),
            mutation_policy=policy,  # type: ignore[arg-type]
            exclusive_scope=scope,
        ),
        override=True,
    )


async def _delete(note_id: str) -> Any:
    if note_id in FAIL_ON_REPLAY:
        return {"success": False, "error": "The server refused", "error_code": "EXTERNAL_API_ERROR"}
    PERFORMED.append(("delete", note_id))
    return {"success": True, "data": {"deleted_id": note_id}}


async def _archive(note_id: str) -> Any:
    """An MCP-like answer: a UnifiedToolOutput, not a dict."""
    PERFORMED.append(("archive", note_id))
    return UnifiedToolOutput.data_success(
        message=f"archived {note_id}", structured_data={"archived_id": f"{note_id}-archived"}
    )


async def _notify(text: str = "") -> Any:
    RECEIVED.append(text)
    return {"success": True, "data": {"sent": True, "text": text}}


async def _create_task(title: str) -> Any:
    """A tool that builds its OWN draft (a native one): its card says the act."""
    from src.domains.agents.drafts.models import DraftType
    from src.domains.agents.drafts.service import DraftService

    return DraftService().create_draft(
        DraftType.TASK, content={"title": title}, source_tool="probe_create_task_tool"
    )


@pytest.fixture(autouse=True)
def _turn(monkeypatch: pytest.MonkeyPatch) -> Iterator[_WinningLedger]:
    from src.domains.agents.tools import tool_registry

    # A registry of this test's own: the probe tools of another module share these names.
    monkeypatch.setattr(agent_registry, "_global_registry", agent_registry.AgentRegistry())
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    PERFORMED.clear()
    RECEIVED.clear()
    FAIL_ON_REPLAY.clear()
    gate_runtime.reset_policy_cache()
    _register("probe_delete_note_tool", _delete, "note_id", "confirm")
    _register("probe_archive_note_tool", _archive, "note_id", "confirm")
    _register("probe_notify_tool", _notify, "text", "read")
    _register("probe_create_task_tool", _create_task, "title", "draft")
    ledger = _WinningLedger()
    sink = AsyncMock()
    run = make_runtime_context(
        user_id=uuid.uuid4(),
        thread_id="thread-resume",
        execution_mode="pipeline",
        is_automated_source=False,
        deps=object(),
        side_channel_queue=None,
    )
    with (
        patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=run,
        ),
        patch(
            "src.domains.agents.services.draft_executor.runtime_context_if_running",
            return_value=run,
        ),
        patch("src.domains.agents.effects.runtime.record_integrity_event", sink),
        patch("src.domains.agents.effects.treatments.record_integrity_event", sink),
        patch.object(gate_runtime, "_LEDGER", ledger),
        patch(
            "src.domains.agents.context.store.get_tool_context_store",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.domains.agents.orchestration.parallel_executor._load_execution_contexts",
            new=AsyncMock(return_value={}),
        ),
        treatment_collector(run_id="resume"),
    ):
        yield ledger
    gate_runtime.reset_policy_cache()


_CONFIG: RunnableConfig = {
    "configurable": {"thread_id": "thread-resume"},
    "metadata": {"run_id": "run-resume"},
}


def _step(step_id: str, tool: str, **parameters: Any) -> ExecutionStep:
    return ExecutionStep(
        step_id=step_id,
        step_type=StepType.TOOL,
        agent_name="probe_agent",
        tool_name=tool,
        parameters=parameters,
    )


def _after(step_id: str, tool: str, after: list[str], **parameters: Any) -> ExecutionStep:
    """A step the planner ORDERED after others, reading none of their results."""
    return _step(step_id, tool, **parameters).model_copy(update={"depends_on": after})


def _plan(*steps: ExecutionStep) -> ExecutionPlan:
    return ExecutionPlan(
        plan_id="plan-resume",
        user_id="u",
        session_id="s",
        steps=list(steps),
        execution_mode="parallel",
    )


async def _first_pass(plan: ExecutionPlan, *, asked: int | None = None) -> dict[str, Any]:
    """The orchestrator's first pass, as the state carries it into the resume.

    ``asked`` is the number of items the request gave, when it gave one.
    """
    from src.domains.agents.nodes.plan_resume import held_plan_of
    from src.domains.agents.orchestration.parallel_executor import execute_plan_parallel

    outcome = await execute_plan_parallel(plan, _CONFIG, "run-resume", turn_id=3)
    request = {"cardinality_magnitude": asked}
    return {
        "execution_plan": plan,
        "completed_steps": without_tool_data(outcome.completed_steps),
        "held_plan": held_plan_of(plan, outcome, previous=None, query_intelligence=request),
        "query_intelligence": request,
        "pending_drafts": [draft.model_dump() for draft in outcome.pending_drafts],
        "current_turn_id": 3,
        "user_language": "en",
        "registry": dict(outcome.registry),
        "agent_results": {},
        "messages": [],
    }


def _decide(state: dict[str, Any], *actions: str) -> dict[str, Any]:
    """What the confirmation sequence settles: one decision, or a batch."""
    entries = [
        decision_entry(draft, action)
        for draft, action in zip(state["pending_drafts"], actions, strict=True)
    ]
    decision = entries[0] if len(entries) == 1 else {"action": "confirm_batch", "batch": entries}
    return {**state, "draft_action_result": decision}


def _due(state: dict[str, Any]) -> bool:
    from src.domains.agents.nodes.plan_resume import resume_due

    return resume_due(state)  # type: ignore[arg-type]


async def _resume(state: dict[str, Any]) -> dict[str, Any]:
    from src.domains.agents.nodes.plan_resume import resume_held_steps

    update: dict[str, Any] = await resume_held_steps(state, _CONFIG, "run-resume")  # type: ignore[arg-type]
    return update


class TestAConfirmedBlockerResumesThePlan:
    @pytest.mark.parametrize("reference", ["$steps.s1.deleted_id", "{{ steps.s1.deleted_id }}"])
    async def test_confirmed_blocker_resumes_with_the_real_result(self, reference: str) -> None:
        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-42"),
            _step("s2", "probe_notify_tool", text=reference),
        )
        state = await _first_pass(plan)
        assert PERFORMED == [] and RECEIVED == [], "nothing before the answer"

        update = await _resume(_decide(state, "confirm"))

        assert PERFORMED == [("delete", "n-42")], "the confirmed act ran once"
        assert RECEIVED == ["n-42"], "the waiting step read the REAL result"
        assert update["draft_action_result"] is None, "the response executes nothing again"
        assert list(update["executed_drafts"]) == [state["pending_drafts"][0]["draft_id"]]
        assert update["held_plan"]["resumed"] == ["s2"]
        assert update["held_plan"]["held"] == {}

    async def test_a_tool_answering_with_a_model_feeds_the_waiting_step(self) -> None:
        """An MCP-like answer is projected like a step's own call (Task 3's projection)."""
        plan = _plan(
            _step("s1", "probe_archive_note_tool", note_id="n-7"),
            _step("s2", "probe_notify_tool", text="$steps.s1.archived_id"),
        )
        state = await _first_pass(plan)

        await _resume(_decide(state, "confirm"))

        assert PERFORMED == [("archive", "n-7")]
        assert RECEIVED == ["n-7-archived"]


class TestARefusedOrFailedBlockerIsSaid:
    async def test_refused_or_failed_blocker_leaves_the_step_unrun_and_said(self) -> None:
        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-1"),
            _step("s2", "probe_notify_tool", text="$steps.s1.deleted_id"),
            _step("s3", "probe_delete_note_tool", note_id="n-2"),
            _step("s4", "probe_notify_tool", text="$steps.s3.deleted_id"),
        )
        FAIL_ON_REPLAY.add("n-2")
        state = await _first_pass(plan)

        update = await _resume(_decide(state, "cancel", "confirm"))

        assert RECEIVED == [], "neither waiting step ran"
        assert update["held_plan"]["not_run"] == {"s2": "refused", "s4": "failed"}
        assert update["held_plan"]["resumed"] == []
        assert PERFORMED == [], "the refused act never ran; the failed one did not happen"
        block = held_not_run_block({**state, **update})
        assert "- probe_notify_tool: refused" in block, "the answer names what was not done"
        assert "- probe_notify_tool: failed" in block


class TestAStepOrderedAfterAnActRunsOnTheDecision:
    """Spec D7, amended 2026-10-30: it waits for the answer, then runs whatever it was."""

    async def test_it_runs_after_the_act_once_confirmed(self) -> None:
        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-1"),
            _after("s2", "probe_notify_tool", ["s1"], text="listed after"),
        )
        state = await _first_pass(plan)
        assert RECEIVED == [], "it waited for the answer"
        assert state["held_plan"]["ordered"] == ["s2"]

        update = await _resume(_decide(state, "confirm"))

        assert PERFORMED == [("delete", "n-1")]
        assert RECEIVED == ["listed after"], "it ran AFTER the act"
        assert update["held_plan"]["resumed"] == ["s2"]
        assert update["held_plan"]["not_run"] == {}

    @pytest.mark.parametrize("failing", [False, True], ids=["refused", "failed"])
    async def test_it_runs_after_a_refused_or_failed_act_too(self, failing: bool) -> None:
        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-1"),
            _after("s2", "probe_notify_tool", ["s1"], text="listed after"),
        )
        if failing:
            FAIL_ON_REPLAY.add("n-1")
        state = await _first_pass(plan)

        update = await _resume(_decide(state, "confirm" if failing else "cancel"))

        assert PERFORMED == []
        assert RECEIVED == ["listed after"], "nothing it reads was missing: it ran"
        assert update["held_plan"]["resumed"] == ["s2"]
        assert update["held_plan"]["not_run"] == {}

    def test_it_keeps_waiting_while_the_approved_act_waits(self) -> None:
        from src.domains.agents.nodes.plan_resume import WAITING, _unrunnable

        records = {"d1": {"status": "waiting"}}

        assert _unrunnable({"s2": ["d1"]}, records, ordered={"s2"}) == {"s2": WAITING}

    @pytest.mark.parametrize("status", ["success", "cancelled", "error", None])
    def test_it_is_never_refused_nor_failed(self, status: str | None) -> None:
        from src.domains.agents.nodes.plan_resume import _unrunnable

        records = {"d1": {"status": status}} if status else {}

        assert _unrunnable({"s2": ["d1"]}, records, ordered={"s2"}) == {}


class TestWorkBesideTheActIsToldAfterTheAnswer:
    """Spec D5 (2026-10-30): the decision comes back to the plan when work ran beside it."""

    async def test_the_first_pass_keeps_what_to_tell(self) -> None:
        plan = _plan(
            _step("s1", "probe_notify_tool", text="beside"),
            _step("s2", "probe_delete_note_tool", note_id="n-1"),
        )
        state = await _first_pass(plan)

        assert RECEIVED == ["beside"], "the work ran before the card"
        assert state["held_plan"]["told"] == ["s1"]
        assert state["held_plan"]["held"] == {}
        assert _due(_decide(state, "confirm"))

    @pytest.mark.parametrize("action", ["confirm", "cancel"])
    async def test_the_answer_reads_it_after_either_decision(self, action: str) -> None:
        plan = _plan(
            _step("s1", "probe_notify_tool", text="beside"),
            _step("s2", "probe_delete_note_tool", note_id="n-1"),
        )
        state = await _first_pass(plan)

        update = await _resume(_decide(state, action))

        assert RECEIVED == ["beside"], "nothing ran twice"
        assert PERFORMED == ([("delete", "n-1")] if action == "confirm" else [])
        assert update["held_plan"]["told"] == ["s1"], "the answer tells it"
        assert len(update["executed_drafts"]) == 1, "the decision is the answer's account"
        assert update["draft_action_result"] is None

    async def test_work_told_again_is_never_counted_again(self) -> None:
        """The first pass counted its steps' failures; a resume counts what IT ran only."""
        plan = _plan(
            _step("s1", "probe_notify_tool", text="beside"),
            _step("s2", "probe_delete_note_tool", note_id="n-1"),
        )
        state = await _first_pass(plan)

        with patch(
            "src.domains.agents.nodes.execution_state.record_pipeline_step_failures"
        ) as counted:
            await _resume(_decide(state, "confirm"))

        (steps,) = counted.call_args.args
        assert steps == {}, "nothing ran in this resume: nothing new to count"

    async def test_a_lookup_alone_keeps_the_card(self) -> None:
        plan = _plan(
            _step("s1", "probe_notify_tool", text="find"),
            _step("s2", "probe_create_task_tool", title="$steps.s1.text"),
        )
        state = await _first_pass(plan)

        assert state["pending_drafts"][0]["draft_type"] == "task", "a native draft"
        assert state["held_plan"] is None, "the card says the act; nothing else to tell"
        assert not _due(_decide(state, "confirm"))


def _summary(update: dict[str, Any]) -> str:
    """What the response model reads of the steps the update reports."""
    from src.domains.agents.formatters.agent_results import format_agent_results_for_prompt

    formatted = format_agent_results_for_prompt(
        update["agent_results"], current_turn_id=3, user_language="en"
    )
    assert isinstance(formatted, str)
    return formatted


def _asks_for_an_answer(summary: str) -> bool:
    """Whether the summary still carries a draft awaiting the person's answer.

    A draft's summary ends on its « action required » line, written in the run's
    declared language (the probe tools pass none).
    """
    from src.core.i18n import resolve_language
    from src.core.i18n_drafts import get_draft_summary_label

    return get_draft_summary_label("action_required", resolve_language(None)) in summary


class TestAConfirmedToolCallIsAnsweredFromWhatItReturned:
    """Owner rule (2026-10-31): a validated act runs to its end, and the person gets its result.

    A tool call asked before it ran — a dedicated agent's task, a read under « always
    ask » — returns the very content the person asked for: its card alone (« Action
    executed ») dropped it, and an act a resumed step asked was reported « awaiting
    confirmation » after it ran (measured on dev, 2026-10-31).
    """

    async def test_a_tool_call_alone_comes_back_to_the_plan(self) -> None:
        plan = _plan(_step("s1", "probe_archive_note_tool", note_id="n-7"))
        state = await _first_pass(plan)
        assert PERFORMED == [], "asked before it ran"
        assert _due(_decide(state, "confirm")), "the decision comes back to the plan"

        update = await _resume(_decide(state, "confirm"))

        assert PERFORMED == [("archive", "n-7")], "the act ran once"
        assert update["held_plan"]["acted"] == ["s1"]
        assert "archived n-7" in _summary(update), "what the tool returned reaches the answer"

    async def test_an_act_a_resumed_step_asked_is_reported_done_never_pending(self) -> None:
        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-42"),
            _step("s2", "probe_archive_note_tool", note_id="$steps.s1.deleted_id"),
        )
        state = await _first_pass(plan)
        first = await _resume(_decide(state, "confirm"))
        assert _asks_for_an_answer(_summary(first)), "the resumed step asked"
        second_state = {**state, **first, "pending_drafts": [first["pending_draft_critique"]]}
        assert _due(_decide(second_state, "confirm")), "its answer comes back to the plan"

        second = await _resume(_decide(second_state, "confirm"))

        assert PERFORMED == [("delete", "n-42"), ("archive", "n-42")], "each act once"
        summary = _summary(second)
        assert "archived n-42" in summary
        assert not _asks_for_an_answer(summary), "a decided act is never reported pending"
        assert second["held_plan"]["acted"] == ["s1", "s2"], "both tool calls report"
        assert second["held_plan"]["resumed"] == [], "s2 stands on its act now"

    async def test_a_refused_act_a_resumed_step_asked_is_never_reported_pending(self) -> None:
        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-42"),
            _step("s2", "probe_create_task_tool", title="$steps.s1.deleted_id"),
        )
        state = await _first_pass(plan)
        first = await _resume(_decide(state, "confirm"))
        second_state = {**state, **first, "pending_drafts": [first["pending_draft_critique"]]}
        assert _due(_decide(second_state, "cancel"))

        second = await _resume(_decide(second_state, "cancel"))

        assert not _asks_for_an_answer(_summary(second)), "its account says it was refused"
        assert second["held_plan"]["acted"] == ["s1"], "a native act is said by its account"
        assert len(second["executed_drafts"]) == 2, "both decisions reach the answer"


class TestWhatEachDecisionRecordGivesItsStep:
    def test_a_native_draft_gives_its_step_its_result_data(self) -> None:
        """A native executor returns top-level fields (``event_id``), not a tool answer."""
        from src.domains.agents.nodes.plan_resume import _inject

        record = {
            "status": "success",
            "draft_id": "d1",
            "draft_type": "event",
            "data": {"event_id": "e-1", "html_link": "https://x", "_draft_content": {"a": 1}},
        }
        completed: dict[str, Any] = {"s1": {"draft_id": "d1"}}

        _inject(completed, {"s1": ["d1"]}, {"d1": record}, {})  # type: ignore[typeddict-item]

        assert completed["s1"] == {"event_id": "e-1", "html_link": "https://x"}

    def test_an_approved_act_still_waiting_is_said_waiting_never_failed(self) -> None:
        from src.domains.agents.nodes.plan_resume import WAITING, _unrunnable

        assert _unrunnable({"s2": ["d1"]}, {"d1": {"status": "waiting"}}) == {"s2": WAITING}


class TestTheResumeReadsTheRegistryAsTheFirstPassDoes:
    async def test_an_item_the_state_holds_as_an_object_still_resolves(self) -> None:
        """The state holds RegistryItem objects or dicts (``merge_registry``); the executor dicts."""
        from src.domains.agents.data_registry.models import (
            RegistryItem,
            RegistryItemMeta,
            RegistryItemType,
        )

        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-1"),
            _step("s2", "probe_notify_tool", text="$steps.s1.deleted_id"),
            ExecutionStep(
                step_id="s3",
                step_type=StepType.TOOL,
                agent_name="probe_agent",
                tool_name="probe_notify_tool",
                parameters={"text": "items[0].title"},
                depends_on=["s2"],
            ),
        )
        state = await _first_pass(plan)
        state["registry"] = {
            "note_abc": RegistryItem(
                id="note_abc",
                type=RegistryItemType.NOTE,
                payload={"title": "Groceries"},
                meta=RegistryItemMeta(source="probe"),
            )
        }

        await _resume(_decide(state, "confirm"))

        assert RECEIVED == ["n-1", "Groceries"]


class TestAResumeIsNoNewPlan:
    async def test_the_plan_metrics_count_the_plan_once(self) -> None:
        from src.infrastructure.observability.metrics_agents import (
            task_orchestrator_plans_created,
        )

        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-3"),
            _step("s2", "probe_notify_tool", text="$steps.s1.deleted_id"),
        )
        state = await _first_pass(plan)
        created = task_orchestrator_plans_created.labels(
            intention="execution_plan_phase5.2b_asyncio", agents_count="2"
        )
        before = created._value.get()

        await _resume(_decide(state, "confirm"))

        assert created._value.get() == before, "a resume runs the same plan"


class TestAnExecutorThatRaisesIsSaidNeverACrash:
    async def test_the_resume_degrades_like_the_response(self) -> None:
        """The executor raising leaves the waiting step unrun and said — the turn survives."""
        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-9"),
            _step("s2", "probe_notify_tool", text="$steps.s1.deleted_id"),
        )
        state = await _first_pass(plan)
        draft_id = state["pending_drafts"][0]["draft_id"]

        with patch(
            "src.domains.agents.services.draft_executor.execute_draft_if_confirmed",
            new=AsyncMock(side_effect=RuntimeError("executor registry unavailable")),
        ):
            update = await _resume(_decide(state, "confirm"))

        assert RECEIVED == [] and PERFORMED == []
        assert update["held_plan"]["not_run"] == {"s2": "failed"}
        assert update["executed_drafts"][draft_id]["status"] == "error"
        assert "executor registry unavailable" not in str(update["executed_drafts"])


class TestEveryStepRunsOnce:
    async def test_new_drafts_in_a_resume_start_a_new_round_and_each_step_runs_once(
        self,
    ) -> None:
        plan = _plan(
            _step("s1", "probe_delete_note_tool", note_id="n-42"),
            _step("s2", "probe_archive_note_tool", note_id="$steps.s1.deleted_id"),
            _step("s3", "probe_notify_tool", text="$steps.s2.archived_id"),
        )
        state = await _first_pass(plan)
        assert state["held_plan"]["held"] == {
            "s2": [state["pending_drafts"][0]["draft_id"]],
            "s3": [state["pending_drafts"][0]["draft_id"]],
        }

        first = await _resume(_decide(state, "confirm"))
        assert PERFORMED == [("delete", "n-42")]
        assert RECEIVED == [], "s3 now waits for the second question"
        assert first["pending_draft_critique"]["tool_name"] == "probe_archive_note_tool"
        assert not first.get("pending_drafts_queue"), "one new question: s2's"
        assert first["held_plan"]["held"] == {"s3": [first["pending_draft_critique"]["draft_id"]]}
        second_state = {
            **state,
            **first,
            "pending_drafts": [first["pending_draft_critique"]],
        }

        second = await _resume(_decide(second_state, "confirm"))

        assert PERFORMED == [("delete", "n-42"), ("archive", "n-42")], "each act once"
        assert RECEIVED == ["n-42-archived"]
        assert second["held_plan"]["resumed"] == ["s3"], "s2 stands on its act now"
        assert second["held_plan"]["acted"] == ["s1", "s2"]
        assert set(second["executed_drafts"]) == {
            state["pending_drafts"][0]["draft_id"],
            first["pending_draft_critique"]["draft_id"],
        }


async def _list(text: str = "") -> Any:
    return {"success": True, "data": {"notes": [{"id": "n1"}, {"id": "n2"}]}}


async def _tidy(text: str = "") -> Any:
    """What an iterative MCP task hands up: its narrative and TWO queued confirmations."""
    from src.domains.agents.effects.confirmation import confirmation_draft
    from src.domains.agents.orchestration.step_results import drafts_of

    first = confirmation_draft("probe_delete_note_tool", {"note_id": "t-1"})
    second = confirmation_draft("probe_delete_note_tool", {"note_id": "t-2"})
    return UnifiedToolOutput.data_success(
        message="Tidied the notes.",
        registry_updates={**first.registry_updates, **second.registry_updates},
        metadata={
            "requires_confirmation": True,
            "pending_drafts": [
                *drafts_of(first, "probe_delete_note_tool", None),
                *drafts_of(second, "probe_delete_note_tool", None),
            ],
        },
    )


async def _tidy_with_answer(text: str = "") -> Any:
    """The same task, publishing an answer of its own beside its words (ADR-074, 2026-12-12)."""
    tidied: UnifiedToolOutput = await _tidy(text)
    return tidied.model_copy(update={"structured_data": {"result": {"tidied": "two notes"}}})


class TestWhatAStepReadsAfterTheAnswers:
    async def test_a_for_each_aggregate_is_rebuilt_from_the_real_results(self) -> None:
        """The waiting step reads the PARENT's aggregate: it must carry the acts, not drafts."""
        _register("probe_list_notes_tool", _list, "text", "read")
        plan = ExecutionPlan(
            plan_id="plan-resume",
            user_id="u",
            session_id="s",
            execution_mode="parallel",
            steps=[
                _step("list", "probe_list_notes_tool", text="all"),
                ExecutionStep(
                    step_id="drop",
                    step_type=StepType.TOOL,
                    agent_name="probe_agent",
                    tool_name="probe_delete_note_tool",
                    parameters={"note_id": "$item.id"},
                    for_each="$steps.list.notes",
                    depends_on=["list"],
                ),
                _step("tell", "probe_notify_tool", text="$steps.drop.deleted_id"),
            ],
        )
        state = await _first_pass(plan)
        assert "tell" in state["held_plan"]["held"]

        update = await _resume(_decide(state, "confirm", "confirm"))

        assert PERFORMED == [("delete", "n1"), ("delete", "n2")]
        assert RECEIVED == ["n2"], "the aggregate of the REAL results (last scalar wins)"
        assert not update.get("pending_draft_critique"), "no item is asked about again"
        assert update["held_plan"]["held"] == {}

    async def test_a_task_with_several_acts_states_their_outcome_to_its_readers(self) -> None:
        from src.core.prompt_store import parse_prompt_sections, read_prompt_file

        _register("probe_tidy_tool", _tidy, "text", "read")
        plan = _plan(
            _step("tidy", "probe_tidy_tool", text="tidy"),
            _step("tell", "probe_notify_tool", text="$steps.tidy.result"),
        )
        state = await _first_pass(plan)
        assert state["held_plan"]["held"] == {
            "tell": [draft["draft_id"] for draft in state["pending_drafts"]]
        }

        await _resume(_decide(state, "confirm", "confirm"))

        lines = dict(parse_prompt_sections(read_prompt_file("mcp_sub_loop_lines"), 2))
        settled = lines["record_settled"].format(
            actions=lines["record_repeated"].format(action="probe_delete_note_tool", count=2)
        )
        assert PERFORMED == [("delete", "t-1"), ("delete", "t-2")]
        assert RECEIVED == [f"Tidied the notes.\n{settled}"], "the reader learns what was done"

    async def test_a_task_with_an_answer_of_its_own_keeps_it_and_its_words_learn_the_acts(
        self,
    ) -> None:
        """The outcome line joins the step's WORDS; its own answer is never turned into text."""
        from src.core.prompt_store import parse_prompt_sections, read_prompt_file
        from src.core.tool_outcome import step_words

        _register("probe_tidy_answer_tool", _tidy_with_answer, "text", "read")
        plan = _plan(
            _step("tidy", "probe_tidy_answer_tool", text="tidy"),
            _step("tell", "probe_notify_tool", text="$steps.tidy.result.tidied"),
        )
        state = await _first_pass(plan)

        update = await _resume(_decide(state, "confirm", "confirm"))

        lines = dict(parse_prompt_sections(read_prompt_file("mcp_sub_loop_lines"), 2))
        settled = lines["record_settled"].format(
            actions=lines["record_repeated"].format(action="probe_delete_note_tool", count=2)
        )
        tidy = update["completed_steps"]["tidy"]
        assert RECEIVED == ["two notes"], "the waiting step read the tool's own answer"
        assert tidy["result"] == {"tidied": "two notes"}
        assert step_words(tidy) == f"Tidied the notes.\n{settled}", "the words learn the acts"


def _lot(tool: str, **fields: Any) -> ExecutionPlan:
    """One act per note of a list of two."""
    _register("probe_list_notes_tool", _list, "text", "read")
    lot = _step("lot", tool, **fields.pop("parameters"))
    return _plan(
        _step("list", "probe_list_notes_tool", text="all"),
        lot.model_copy(update={"for_each": "$steps.list.notes", **fields}),
    )


class TestALotThatLeavesSomeSaysSoOnceAnswered:
    """The card tells the acts that ran. What the lot left would be told by nobody."""

    async def test_it_comes_back_to_the_plan_and_keeps_what_it_left(self) -> None:
        plan = _lot("probe_create_task_tool", parameters={"title": "$item.id"}, for_each_max=1)
        state = await _first_pass(plan)
        assert _due(_decide(state, "confirm"))

        update = await _resume(_decide(state, "confirm"))

        said = held_not_run_block({**state, **update})
        assert "- probe_create_task_tool (1 of the 2 items of its list): limit" in said

    async def test_the_very_number_asked_for_is_answered_by_its_card(self) -> None:
        plan = _lot("probe_create_task_tool", parameters={"title": "$item.id"}, for_each_max=1)

        state = await _first_pass(plan, asked=1)

        assert state["held_plan"] is None
        assert not _due(_decide(state, "confirm"))

    async def test_a_whole_lot_is_answered_by_its_card(self) -> None:
        plan = _lot("probe_create_task_tool", parameters={"title": "$item.id"})

        assert (await _first_pass(plan))["held_plan"] is None

    async def test_a_lot_that_asked_nothing_brings_no_plan_back(self) -> None:
        """No card was shown: this turn's own answer says what the lot left."""
        plan = _lot("probe_notify_tool", parameters={"text": "$item.id"}, for_each_max=1)

        state = await _first_pass(plan)

        assert RECEIVED == ["n1"] and "(1 of the 2 items" in held_not_run_block(state)
        assert state["held_plan"] is None


class TestAStepThePlanHadNoTimeToStartRunsAfterTheAnswer:
    @pytest.mark.parametrize("action", ["confirm", "cancel"])
    async def test_whatever_the_answer_was(self, action: str) -> None:
        """Every step that ran served the act: nothing but the missing one brings the plan back."""
        from types import SimpleNamespace

        from src.core.config import settings
        from src.domains.agents.orchestration import parallel_executor as pe

        clock = SimpleNamespace(now=0.0)

        async def _create_slowly(title: str) -> Any:
            clock.now += settings.task_orchestrator_execution_timeout_seconds * 2
            return await _create_task(title)

        _register("probe_create_slowly_tool", _create_slowly, "title", "draft")
        plan = _plan(
            _step("s1", "probe_create_slowly_tool", title="Call back"),
            _step("s2", "probe_notify_tool", text="late"),
        ).model_copy(update={"execution_mode": "sequential"})
        with patch.object(pe, "time", SimpleNamespace(time=lambda: clock.now)):
            state = await _first_pass(plan)
        assert RECEIVED == [] and _due(_decide(state, action))

        update = await _resume(_decide(state, action))

        assert RECEIVED == ["late"]
        assert update["held_plan"]["resumed"] == ["s2"]
        assert update["held_plan"]["not_run"] == {}


JOURNEY_PARTS: list[Any] = []
JOURNEY_ASKS: list[int] = [1]
#: What a part asks: an act LIA performs once confirmed (False), or the person's own hands
#: on the page — a takeover (True, ADR-403).
JOURNEY_HANDS: list[bool] = [False]
_HANDED_CARD = {
    "takeover_id": "t-1",
    "site": "shop.example",
    "reason": "sign_in",
    "expires_at": "2999-01-01T00:00:00+00:00",
}


async def _journey(task: str) -> Any:
    """A call in parts (ADR-059 (k)): each part asks one act until every act was asked."""
    from src.domains.agents.drafts.models import DraftType
    from src.domains.agents.drafts.service import DraftService
    from src.domains.agents.orchestration.step_results import drafts_of
    from src.domains.agents.tools.call_resume import CALL_REPORT_KEY, asking, resume_for

    record = resume_for({"task": task})
    JOURNEY_PARTS.append(record)
    part = record.part if record is not None else 1
    if part > JOURNEY_ASKS[0]:
        receipt = f"Receipt after {part - 1} act(s)."
        return UnifiedToolOutput.data_success(message=receipt, structured_data={"content": receipt})
    draft = DraftService().create_draft(
        DraftType.BROWSER_TAKEOVER if JOURNEY_HANDS[0] else DraftType.BROWSER_COMMITMENT,
        content=(
            dict(_HANDED_CARD)
            if JOURNEY_HANDS[0]
            else {"label": f"Act {part}", "site": "shop.example"}
        ),
        source_tool="probe_journey_tool",
    )
    return UnifiedToolOutput.data_success(
        message=f"Part {part} ran; act {part} awaits the person.",
        structured_data={"content": f"Part {part} ran."},
        registry_updates=draft.registry_updates,
        metadata={
            "requires_confirmation": True,
            "pending_drafts": drafts_of(draft, "probe_journey_tool", None),
            CALL_REPORT_KEY: asking({"task": task}, f"Report of part {part}."),
        },
    )


@pytest.fixture
def journey(monkeypatch: pytest.MonkeyPatch) -> None:
    """A journey tool, and an executor that performs the act the person confirmed."""
    from src.domains.agents.effects.runtime import gated_executor
    from src.domains.agents.services.draft_executor_registry import ensure_executors_registered
    from src.domains.agents.services.draft_executor_types import EXECUTOR_REGISTRY

    async def performed(content: dict[str, Any], user_id: Any, deps: Any) -> dict[str, Any]:
        PERFORMED.append(("act", str(content["label"])))
        return {"success": True, "url": "https://shop.example/next", "title": "Next"}

    ensure_executors_registered()
    monkeypatch.setitem(
        EXECUTOR_REGISTRY, "browser_commitment", gated_executor("browser_commitment", performed)
    )
    _register("probe_journey_tool", _journey, "task", "reversible")
    JOURNEY_PARTS.clear()
    JOURNEY_ASKS[0] = 1
    JOURNEY_HANDS[0] = False


@pytest.mark.usefixtures("journey")
class TestACallThatGoesOnRunsItsNextPart:
    """ADR-059 (k): once its act ran, the step that asked runs again and reports the end."""

    async def test_the_first_pass_keeps_the_calls_record_and_comes_back(self) -> None:
        from src.domains.agents.tools.call_resume import CallResume, Round

        state = await _first_pass(_plan(_step("s1", "probe_journey_tool", task="Order")))

        (record,) = state["held_plan"]["calls"].values()
        assert CallResume.from_state(record) == CallResume(
            {"task": "Order"}, (Round("Report of part 1."),)
        )
        assert "call_report" not in state["pending_drafts"][0], "never on a card's draft"
        assert _due(_decide(state, "confirm")), "the answer comes back to the plan"

    async def test_confirmed_the_step_runs_its_next_part_and_is_reported(self) -> None:
        state = await _first_pass(_plan(_step("s1", "probe_journey_tool", task="Order")))

        update = await _resume(_decide(state, "confirm"))

        assert PERFORMED == [("act", "Act 1")], "the confirmed act ran once"
        assert (
            len(JOURNEY_PARTS) == 2
        ), "the next part RAN: it was not served the first one's record"
        resumed = JOURNEY_PARTS[1]
        assert resumed.reports == ("Report of part 1.",)
        assert [act.outcome for act in resumed.last_acts] == ["done"]
        assert resumed.last_acts[0].result["url"] == "https://shop.example/next"
        assert update["completed_steps"]["s1"]["content"] == "Receipt after 1 act(s)."
        assert update["held_plan"]["acted"] == ["s1"], "the response tells what it returned"
        assert "Receipt after 1 act(s)." in _summary(update)
        assert not _asks_for_an_answer(_summary(update))
        assert not update.get("pending_draft_critique"), "nothing more is asked"
        assert update["draft_action_result"] is None, "the response executes nothing again"

    async def test_a_step_that_waited_reads_what_the_journey_returned_in_the_end(self) -> None:
        plan = _plan(
            _step("s1", "probe_journey_tool", task="Order"),
            _step("s2", "probe_notify_tool", text="$steps.s1.content"),
        )
        state = await _first_pass(plan)
        assert RECEIVED == [], "s2 waits: what s1 found is not final"

        await _resume(_decide(state, "confirm"))

        assert RECEIVED == ["Receipt after 1 act(s)."], "never the first part, never the act's page"

    async def test_a_part_that_asks_again_starts_a_new_round(self) -> None:
        JOURNEY_ASKS[0] = 2
        plan = _plan(
            _step("s1", "probe_journey_tool", task="Order"),
            _step("s2", "probe_notify_tool", text="$steps.s1.content"),
        )
        state = await _first_pass(plan)

        first = await _resume(_decide(state, "confirm"))
        assert RECEIVED == [], "what waits for the journey waits for its END, not its next part"
        assert first["pending_draft_critique"]["draft_content"]["label"] == "Act 2"
        (record,) = first["held_plan"]["calls"].values()
        assert len(record["rounds"]) == 2 and record["rounds"][0]["acts"][0]["outcome"] == "done"
        second = await _resume(
            _decide(
                {**state, **first, "pending_drafts": [first["pending_draft_critique"]]}, "confirm"
            )
        )

        assert PERFORMED == [("act", "Act 1"), ("act", "Act 2")], "each act once"
        assert [len(part.rounds) if part else 0 for part in JOURNEY_PARTS] == [0, 1, 2]
        assert second["completed_steps"]["s1"]["content"] == "Receipt after 2 act(s)."
        assert len(second["executed_drafts"]) == 2
        assert RECEIVED == ["Receipt after 2 act(s)."], "the waiting step ran once, on the end"

    async def test_refused_the_step_is_not_run_again_and_what_waited_is_said(self) -> None:
        plan = _plan(
            _step("s1", "probe_journey_tool", task="Order"),
            _step("s2", "probe_notify_tool", text="$steps.s1.content"),
        )
        state = await _first_pass(plan)

        update = await _resume(_decide(state, "cancel"))

        assert PERFORMED == [] and len(JOURNEY_PARTS) == 1, "nothing ran after the person's no"
        assert RECEIVED == []
        assert update["held_plan"]["not_run"] == {"s2": "refused"}

    async def test_refused_the_answer_tells_what_the_step_had_found_and_what_was_decided(
        self,
    ) -> None:
        """Answered by its card alone, a refusal lost everything the first part had found."""
        state = await _first_pass(_plan(_step("s1", "probe_journey_tool", task="Order")))

        update = await _resume(_decide(state, "cancel"))

        summary = _summary(update)
        assert "Report of part 1." in summary, "what it found is not lost with the act"
        assert summary.index("Report of part 1.") < summary.index("REFUSED"), "the verdict last"
        assert not _asks_for_an_answer(summary), "nothing awaits the person any more"
        assert update["held_plan"]["acted"] == ["s1"]

    async def test_a_later_act_refused_keeps_the_earlier_one_told_as_done(self) -> None:
        JOURNEY_ASKS[0] = 2
        state = await _first_pass(_plan(_step("s1", "probe_journey_tool", task="Order")))
        first = await _resume(_decide(state, "confirm"))

        second = await _resume(
            _decide(
                {**state, **first, "pending_drafts": [first["pending_draft_critique"]]}, "cancel"
            )
        )

        summary = _summary(second)
        assert PERFORMED == [("act", "Act 1")] and len(JOURNEY_PARTS) == 2
        assert "it was performed" in summary and "REFUSED" in summary
        assert summary.index("Report of part 1.") < summary.index("Report of part 2.")


@pytest.fixture
def one_page(journey: None) -> None:
    """Journeys that share ONE page: their tool declares an exclusive resource."""
    _register("probe_journey_tool", _journey, "task", "reversible", scope="probe_page")


def _two_journeys() -> ExecutionPlan:
    """Two journeys, what reads the second, what reads the first."""
    return _plan(
        _step("s1", "probe_journey_tool", task="Order"),
        _step("s2", "probe_journey_tool", task="Compare"),
        _step("s3", "probe_notify_tool", text="$steps.s2.content"),
        _step("s4", "probe_notify_tool", text="$steps.s1.content"),
    )


@pytest.mark.usefixtures("one_page")
class TestNoOtherJourneyStartsOnceOneAsked:
    """ADR-059 (k), owner decision: one task that asks per turn.

    The page an act stands on must stay as the person is shown it, and once they answered
    no other journey begins: the second task never runs in the turn — before the answer or
    after it, confirmed or refused — and the answer says it was not done.
    """

    async def test_the_second_journey_does_not_run_beside_the_first_ones_act(self) -> None:
        from src.domains.agents.orchestration.held_steps import ONE_PER_TURN

        state = await _first_pass(_two_journeys())

        assert JOURNEY_PARTS == [None], "one journey ran, once"
        assert [draft["step_id"] for draft in state["pending_drafts"]] == ["s1"], "one card"
        assert state["held_plan"]["not_run"] == {"s2": ONE_PER_TURN, "s3": ONE_PER_TURN}
        assert state["held_plan"]["held"].keys() == {"s4"}, "what reads the first one's end waits"
        assert "s2" not in state["held_plan"]["ordered"]

    async def test_confirmed_the_first_goes_on_and_the_second_still_does_not_start(self) -> None:
        from src.domains.agents.orchestration.held_steps import ONE_PER_TURN

        state = await _first_pass(_two_journeys())

        update = await _resume(_decide(state, "confirm"))

        assert PERFORMED == [("act", "Act 1")]
        assert [part.arguments for part in JOURNEY_PARTS[1:]] == [
            {"task": "Order"}
        ], "the journey that asked went on — and no other one began"
        assert RECEIVED == [
            "Receipt after 1 act(s)."
        ], "what read its end ran; what read s2 did not"
        assert update["held_plan"]["not_run"] == {"s2": ONE_PER_TURN, "s3": ONE_PER_TURN}
        assert "s2" not in update["completed_steps"]

    async def test_refused_the_second_does_not_start_either(self) -> None:
        from src.domains.agents.orchestration.held_steps import ONE_PER_TURN

        state = await _first_pass(_two_journeys())

        update = await _resume(_decide(state, "cancel"))

        assert PERFORMED == [] and len(JOURNEY_PARTS) == 1 and RECEIVED == []
        assert update["held_plan"]["not_run"] == {
            "s2": ONE_PER_TURN,
            "s3": ONE_PER_TURN,
            "s4": "refused",
        }

    async def test_the_answer_is_told_what_was_not_started_and_why(self) -> None:
        from src.domains.agents.orchestration.held_steps import ONE_PER_TURN

        state = await _first_pass(_two_journeys())
        update = await _resume(_decide(state, "confirm"))

        block = held_not_run_block({**state, **update})

        assert f"- probe_journey_tool: {ONE_PER_TURN}" in block
        assert (
            f'"{ONE_PER_TURN}" means' in block
        ), "a reason the directive never explains is guessed"

    @pytest.mark.parametrize("action", ["confirm", "cancel"])
    async def test_nor_the_next_one_of_the_same_lot(self, action: str) -> None:
        """« For each of these shops »: the first asked, and the others were lost in silence."""
        state = await _first_pass(_lot("probe_journey_tool", parameters={"task": "$item.id"}))
        assert len(JOURNEY_PARTS) == 1, "one journey ran, once"
        assert state["held_plan"]["held"] == {}, "the others wait for nothing the answer brings"

        update = await _resume(_decide(state, action))

        assert len(JOURNEY_PARTS) == 1
        said = held_not_run_block({**state, **update})
        assert "- probe_journey_tool (1 of the 2 items of its list): one per turn" in said

    async def test_journeys_that_ask_nothing_all_run(self) -> None:
        """The rule bounds a task that ASKS: reading two sites in one turn stays possible."""
        JOURNEY_ASKS[0] = 0

        state = await _first_pass(_two_journeys())

        assert len(JOURNEY_PARTS) == 2 and state["held_plan"] is None
        assert sorted(RECEIVED) == ["Receipt after 0 act(s).", "Receipt after 0 act(s)."]


class TestAPageHandedToThePersonIsAPauseOfItsStep:
    """ADR-403 as a pause (ADR-059 (k)): given back, the step goes on; nothing is LIA's act."""

    @pytest.fixture(autouse=True)
    def _the_real_door(self, journey: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[AsyncMock]:
        """The takeover's own executor and release, as registered — the request's store doubled.

        After ``journey``: that fixture sets the probe to ask an act, this one a takeover.
        """
        from src.domains.agents.tools import browser_handover

        JOURNEY_HANDS[0] = True
        with real_draft_executors():
            closed = AsyncMock()
            monkeypatch.setattr(browser_handover, "close_request", closed)
            yield closed

    @pytest.fixture(autouse=True)
    def _live_view(self, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
        """What the server saw of the page: given back through the live view, unless a test
        says the answer came as a word alone."""
        from src.domains.agents.browser import takeover

        given_back = AsyncMock(return_value=True)
        monkeypatch.setattr(takeover, "given_back", given_back)
        return given_back

    async def test_a_yes_no_live_view_backs_stops_the_step_and_never_says_the_person_acted(
        self, _turn: _WinningLedger, _the_real_door: AsyncMock, _live_view: AsyncMock
    ) -> None:
        """The door's own net, should a word ever reach it: no resumption on an unattested act."""
        from src.core.prompt_store import parse_prompt_sections, read_prompt_file

        _live_view.return_value = False
        state = await _first_pass(_plan(_step("s1", "probe_journey_tool", task="Read my orders")))

        update = await _resume(_decide(state, "confirm"))

        lines = dict(parse_prompt_sections(read_prompt_file("call_resume_lines"), 2))
        _live_view.assert_awaited_once_with("t-1")
        _the_real_door.assert_awaited_once_with("t-1")
        assert len(JOURNEY_PARTS) == 1, "the step did not go on"
        summary = _summary(update)
        assert "Report of part 1." in summary and lines["not_taken"] in summary
        assert len(_turn.keys) == 1, "the step's one part; nothing for the page"

    async def test_given_back_the_step_runs_its_next_part_and_no_effect_is_claimed_for_the_page(
        self, _turn: _WinningLedger, _the_real_door: AsyncMock
    ) -> None:
        state = await _first_pass(_plan(_step("s1", "probe_journey_tool", task="Read my orders")))
        assert state["pending_drafts"][0]["draft_type"] == "browser_takeover"

        update = await _resume(_decide(state, "confirm"))

        _the_real_door.assert_awaited_once_with("t-1")
        assert len(JOURNEY_PARTS) == 2, "the same step went on"
        assert JOURNEY_PARTS[1].last_acts[0].draft_type == "browser_takeover"
        assert JOURNEY_PARTS[1].went_through
        assert update["completed_steps"]["s1"]["content"] == "Receipt after 1 act(s)."
        assert not any(
            key.startswith("draft:") for key in _turn.keys
        ), "the person acted with their own hands: the register holds LIA's acts"
        assert len(_turn.keys) == 2, "the step's two parts, each claimed once"

    async def test_declined_the_step_stops_and_says_what_it_had_found(
        self, _turn: _WinningLedger, _the_real_door: AsyncMock
    ) -> None:
        from src.core.prompt_store import parse_prompt_sections, read_prompt_file

        state = await _first_pass(_plan(_step("s1", "probe_journey_tool", task="Read my orders")))

        update = await _resume(_decide(state, "cancel"))

        lines = dict(parse_prompt_sections(read_prompt_file("call_resume_lines"), 2))
        _the_real_door.assert_awaited_once_with("t-1")
        assert len(JOURNEY_PARTS) == 1, "nothing ran after the person's no"
        summary = _summary(update)
        assert "Report of part 1." in summary and lines["not_taken"] in summary
        assert lines["refused"] not in summary, "no act of LIA's was refused"
        assert len(_turn.keys) == 1
