"""The measured count decides what the cap decided (FOR_EACH approval).

Measured 2026-11-15 (ADR-390 qualification, E13, « who are the people named in my
tickets? »): reading five tickets one by one asked a « bulk operation »
confirmation. Membership of the approval list is decided before the providers
run, on the cap (``for_each_max``, ten), the only number known then; the providers
then measured five, and the published rule asks a READ for approval only from
``FOR_EACH_WARNING_THRESHOLD`` items. The count was restated in the question and
the question was asked anyway. Once measured, the same rule decides again; a step
nothing measured keeps the decision its cap made, and a resumed approval narrows
the plan's list to the steps the person confirmed.

Read on 2026-12-25: the question said how many items the provider had FOUND, and the loop
stopped at its cap. « Delete the 25 newsletters » was asked, shown, approved, and ten went;
nothing said that fifteen had not. A cap nobody asked for now gives way to the count, up to
what a loop may hold; one the request gave (« the next five ») bounds the question, its
previews and the run alike.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.core.config import settings
from src.core.constants import CARDINALITY_ALL
from src.domains.agents.constants import (
    STATE_KEY_EXECUTION_PLAN,
    STATE_KEY_FOR_EACH_HITL_CTX,
)
from src.domains.agents.nodes.for_each_hitl_prep import (
    affected_count,
    confirmed_hitl_steps,
    still_requiring_approval,
    with_measured_caps,
)
from src.domains.agents.nodes.task_orchestrator_node import _handle_execution_plan
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.services.streaming.tool_step_outcomes import (
    OUTCOME_CALLS,
    pipeline_steps,
)

pytestmark = pytest.mark.unit

READ_SOURCE = "$steps.step_1.tickets"
NESTED_SOURCE = "$steps.step_2.tickets"
SEND_SOURCE = "$steps.step_1.contacts"


def _cap() -> int:
    return settings.for_each_warning_threshold + 5


def _step(step_id: str, tool_name: str, source: str, *, cap: int | None = None) -> dict[str, Any]:
    return {
        "step_id": step_id,
        "tool_name": tool_name,
        "for_each_max": cap if cap is not None else _cap(),
        "for_each_source": source,
    }


class TestTheMeasuredCountDecides:
    def test_a_read_measured_under_the_published_threshold_asks_nothing(self) -> None:
        steps = [_step("step_2", "get_ticket_tool", READ_SOURCE)]

        kept = still_requiring_approval(
            steps, {READ_SOURCE: settings.for_each_warning_threshold - 1}
        )

        assert kept == []

    def test_a_read_measured_at_the_threshold_still_asks(self) -> None:
        steps = [_step("step_2", "get_ticket_tool", READ_SOURCE)]

        kept = still_requiring_approval(steps, {READ_SOURCE: settings.for_each_warning_threshold})

        assert kept == steps

    def test_a_read_is_judged_on_what_it_will_do_never_on_what_was_found(self) -> None:
        """Asked for fewer than the threshold, a long list changes nothing: it reads those."""
        few = settings.for_each_warning_threshold - 1
        steps = [_step("step_2", "get_ticket_tool", READ_SOURCE, cap=few)]

        assert still_requiring_approval(steps, {READ_SOURCE: few + 30}) == []

    def test_an_act_still_asks(self) -> None:
        """Measured or not, an act over several items is confirmed first."""
        steps = [_step("step_2", "send_email_tool", SEND_SOURCE)]

        kept = still_requiring_approval(
            steps, {SEND_SOURCE: max(1, settings.for_each_mutation_threshold)}
        )

        assert kept == steps

    def test_a_step_nothing_measured_keeps_its_cap_s_decision(self) -> None:
        steps = [_step("step_3", "search_memories_tool", NESTED_SOURCE)]

        assert still_requiring_approval(steps, {READ_SOURCE: 2}) == steps


class TestTheCountTheQuestionStates:
    def test_only_the_steps_still_asked_are_counted(self) -> None:
        asked = [_step("step_3", "send_email_tool", SEND_SOURCE)]

        assert affected_count(asked, {READ_SOURCE: 4, SEND_SOURCE: 3}) == 3

    def test_it_never_exceeds_what_the_loops_may_do(self) -> None:
        """Two loops over one list touch the items of the longer one, and no other."""
        few = _step("step_3", "send_email_tool", SEND_SOURCE, cap=2)
        more = _step("step_4", "add_label_tool", SEND_SOURCE, cap=4)

        assert affected_count([few], {SEND_SOURCE: 9}) == 2
        assert affected_count([few, more], {SEND_SOURCE: 9}) == 4
        assert affected_count([few, more], {SEND_SOURCE: 3}) == 3

    def test_an_unmeasured_step_counts_its_cap(self) -> None:
        asked = [_step("step_3", "search_memories_tool", NESTED_SOURCE)]

        assert affected_count(asked, {READ_SOURCE: 4}) == _cap()

    def test_nothing_left_to_ask_counts_nothing(self) -> None:
        """The orchestrator's « nothing to confirm » path then runs the plan."""
        assert affected_count([], {READ_SOURCE: 4}) == 0


class TestAResumedApprovalNarrowsThePlan:
    def test_the_plan_s_list_keeps_the_steps_the_person_confirmed(self) -> None:
        read = _step("step_2", "get_ticket_tool", READ_SOURCE)
        nested = _step("step_3", "search_memories_tool", NESTED_SOURCE)

        assert confirmed_hitl_steps({"steps": [nested]}, [read, nested]) == [nested]

    def test_a_context_that_confirmed_every_step_keeps_them_all(self) -> None:
        steps = [_step("step_2", "get_ticket_tool", READ_SOURCE)]

        assert confirmed_hitl_steps({"steps": steps}, steps) == steps


#: The cap a loop gets when the request gave no number, and the most a loop may hold.
NET = settings.for_each_max_default
MOST = settings.for_each_max_hard_limit

HOW_MANY = pytest.mark.parametrize(
    ("cap", "found", "asked", "handled"),
    [
        pytest.param(NET, NET + 5, None, NET + 5, id="no number in the request"),
        pytest.param(NET, NET + 5, CARDINALITY_ALL, NET + 5, id="all of them"),
        pytest.param(NET, MOST + 20, CARDINALITY_ALL, MOST, id="more than a loop may hold"),
        pytest.param(NET, NET + 10, NET + 5, NET + 5, id="a number the plan forgot"),
        pytest.param(NET, NET + 5, NET, NET, id="the very number the net holds"),
        pytest.param(3, NET, 3, 3, id="the next three"),
        pytest.param(NET + 3, NET + 9, None, NET + 3, id="a cap the plan chose"),
        pytest.param(NET, 2, CARDINALITY_ALL, 2, id="fewer than the net"),
    ],
)


def _deletion_plan(cap: int) -> ExecutionPlan:
    look_up = ExecutionStep(
        step_id="look_up", step_type=StepType.TOOL, agent_name="a", tool_name="get_emails_tool"
    )
    delete = ExecutionStep(
        step_id="delete",
        step_type=StepType.TOOL,
        agent_name="a",
        tool_name="delete_email_tool",
        parameters={"message_id": "$item.id"},
        for_each="$steps.look_up.emails",
        for_each_max=cap,
    )
    return ExecutionPlan(plan_id="p", user_id="u", session_id="s", steps=[look_up, delete])


@HOW_MANY
def test_a_cap_nobody_asked_for_gives_way_to_the_count(
    cap: int, found: int, asked: int | None, handled: int
) -> None:
    plan = _deletion_plan(cap)
    asked_steps = [_step("delete", "delete_email_tool", "$steps.look_up.emails", cap=cap)]

    raised = with_measured_caps(
        plan, asked_steps, {"$steps.look_up.emails": found}, {"cardinality_magnitude": asked}
    )

    assert min(found, raised.steps[1].for_each_max) == handled
    assert asked_steps[0]["for_each_max"] == raised.steps[1].for_each_max >= cap
    # The plan it was given is the state's: never changed under its feet.
    assert plan.steps[1].for_each_max == cap
    assert raised.steps[0] == plan.steps[0]


def test_a_loop_nothing_measured_keeps_its_cap() -> None:
    plan = _deletion_plan(NET)
    asked_steps = [_step("delete", "delete_email_tool", "$steps.look_up.emails", cap=NET)]

    kept = with_measured_caps(plan, asked_steps, {}, {"cardinality_magnitude": CARDINALITY_ALL})

    assert (kept.steps[1].for_each_max, asked_steps[0]["for_each_max"]) == (NET, NET)


@HOW_MANY
async def test_what_is_approved_is_what_runs(
    cap: int, found: int, asked: int | None, handled: int
) -> None:
    """Question, approval, run: one number, on the real road between them."""
    deleted: list[object] = []

    async def _call(*, step: ExecutionStep, **_: Any) -> pe.StepResult:
        mails = [{"id": f"m{n}", "subject": f"Letter {n}"} for n in range(found)]
        if step.step_id != "look_up":
            deleted.append(step.parameters["message_id"])
        return pe.StepResult(
            step_id=step.step_id,
            step_type=StepType.TOOL,
            tool_name=step.tool_name,
            success=True,
            result={
                "success": True,
                "data": {"emails": mails} if step.step_id == "look_up" else {},
            },
        )

    state: Any = {
        "messages": [],
        "current_turn_id": 1,
        "query_intelligence": {"cardinality_magnitude": asked},
    }
    with (
        patch(
            "src.domains.agents.context.store.get_tool_context_store",
            new=AsyncMock(return_value=None),
        ),
        patch.object(pe, "_execute_single_step_async", new=_call),
        patch.object(pe, "_load_execution_contexts", new=AsyncMock(return_value={})),
        patch.object(pe, "_auto_save_wave_contexts", new=AsyncMock()),
    ):
        asking = await _handle_execution_plan(_deletion_plan(cap), state, "r", {})
        ctx = asking[STATE_KEY_FOR_EACH_HITL_CTX]
        assert deleted == []

        done = await _handle_execution_plan(
            asking[STATE_KEY_EXECUTION_PLAN],
            {**state, **asking, STATE_KEY_FOR_EACH_HITL_CTX: {**ctx, "approved": True}},
            "r",
            {},
        )

    shown = [preview["subject"] for preview in ctx["item_previews"]]
    assert ctx["total_affected"] == handled
    assert ctx["steps"][0]["item_count"] == handled
    assert ctx["steps"][0]["reason"].endswith(f"will execute {handled} times")
    assert shown == [f"Letter {n}" for n in range(handled)]
    assert deleted == [f"m{n}" for n in range(handled)]
    # The live trace counts a loop by its items, through the plan the state keeps.
    outcomes = {
        chunk.metadata["step_name"]: chunk.metadata["outcome"]
        for chunk, _ in pipeline_steps({}, done)
    }
    assert outcomes["delete_email_tool"][OUTCOME_CALLS] == handled
