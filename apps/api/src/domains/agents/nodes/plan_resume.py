"""The plan resumes once the person answered (spec 2026-10-29 D7).

The first pass ran every step it could; a step reading a result awaiting the
person's approval WAITED (``orchestration/held_steps``). When the confirmation
sequence settles, the graph comes back to the orchestrator (the FOR_EACH
confirmation's own way back): the decided drafts are executed once — through the
same executor the response would have used —, each confirmed act's REAL result
becomes its step's result, and the waiting steps run on it. A waiting step whose
act was refused or failed is left unrun and said (``held_not_run``), never run on
a placeholder nor reported failed — unless it waited by ORDER only (amended
2026-10-30): reading none of the act, it runs whatever the answer was. A resumed
step may ask again: a new round. A waiting step that is, or needs, ANOTHER task
on the resource of the step that asked is left unrun whatever the answer
(``ONE_PER_TURN``, ADR-059 amendment (k)). Work that ran BESIDE the acts (``told``) brings
the decision back here too, so the answer tells it beside the act's account —
answered by its card alone, a refusal read « OK, c'est annulé » over an archive
that did happen (measured 2026-10-30).

Owner rule (2026-10-31): a validated act runs to its end, and the person gets its
result. A confirmed TOOL CALL is reported like the step it is (``acted``): what it
returned — a dedicated agent's task, a read asked under « always ask » — is the
content the person asked for, which its card alone (« Action executed ») dropped.
So a plan that asked a tool call comes back here, and so does every answer to a
question a step of the plan asked: the step's result is then its act's, never the
draft it stood on — a resumed step that asked was reported « awaiting your
confirmation » after its act ran (measured on dev, 2026-10-31).

A step can be a journey (ADR-059 amendment (k)): a browsing task asks an act and
has more to do once it ran. Its call states a record with the act (``calls``,
``tools/call_resume``). Confirmed and performed, the step runs AGAIN in the resume
pass — as its next part, under a key of its own, the ledger serving the first
part otherwise — and its result is what that part returns: what waited for it
reads the END of the journey, never the act's own page. Refused or failed, the
step runs nothing more and tells what it had found and what the person decided.

The response then reads ``executed_drafts`` and executes nothing a second time
(the ledger would only serve a record anyway — probe Hb, 2026-10-29).
"""

from __future__ import annotations

from collections.abc import Collection, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

import structlog

from src.core.field_names import FIELD_RESULT
from src.core.tool_outcome import step_words_key
from src.domains.agents.analysis.query_intelligence_helpers import STATE_KEY_QUERY_INTELLIGENCE
from src.domains.agents.constants import (
    STATE_KEY_COMPLETED_STEPS,
    STATE_KEY_CURRENT_TURN_ID,
    STATE_KEY_EXECUTION_PLAN,
)
from src.domains.agents.data_registry.state import registry_as_dicts
from src.domains.agents.drafts.result_channel import reported_by_its_step
from src.domains.agents.effects.scope import later_parts
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.draft_decision import execute_decided_draft
from src.domains.agents.nodes.draft_sequence import (
    STATE_KEY_DRAFT_ACTION_RESULT,
    STATE_KEY_EXECUTED_DRAFTS,
    STATE_KEY_HELD_PLAN,
    executed_with,
)
from src.domains.agents.nodes.execution_state import state_after_execution
from src.domains.agents.orchestration.for_each_aggregation import (
    aggregate_for_each_results,
    loops_left_short,
)
from src.domains.agents.orchestration.held_steps import (
    ONE_PER_TURN,
    closed_for_the_turn,
    held_by_order_only,
    told_after_the_answer,
)
from src.domains.agents.orchestration.plan_schemas import FOR_EACH_ITEM_INFIX, for_each_parent_id
from src.domains.agents.semantic.param_guard import config_with_binding_evidence
from src.domains.agents.semantic.plan_proof_scope import plan_proof_config, plan_proof_scope
from src.domains.agents.tools.call_resume import (
    CallResume,
    records_by_draft,
    resumed_calls,
    settled_acts,
    stopped_notice,
)
from src.domains.agents.tools.mcp_task_record import settled_line

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

    from src.domains.agents.orchestration.parallel_executor import ParallelExecutionResult
    from src.domains.agents.orchestration.plan_schemas import ExecutionPlan

logger = structlog.get_logger(__name__)

#: Why a waiting step was left unrun: the person refused an act it needed, the
#: act failed when it was run, or it was approved and still awaits a step of its
#: own (an application command's interaction, ADR-339) — it has not happened yet.
REFUSED, FAILED, WAITING = "refused", "failed", "waiting"


def held_plan_of(
    plan: ExecutionPlan,
    outcome: ParallelExecutionResult,
    *,
    previous: dict[str, Any] | None,
    query_intelligence: object,
) -> dict[str, Any] | None:
    """The plan's waiting steps after a pass, carrying what earlier rounds settled.

    Args:
        plan: The plan that ran.
        outcome: What the pass returned.
        previous: The held plan of the round that resumed, None on a first pass.
        query_intelligence: The request's analysis: the number of items it gave says what a
            loop left out (``for_each_aggregation.loops_left_short``).

    Returns:
        ``{plan_id, held, ordered, pending, told, resumed, not_run, acted, calls}``
        — ``ordered`` the held steps that wait by order only, ``told`` the steps
        that ran beside the acts (computed on the first pass, then carried),
        ``acted`` the steps reported with what their confirmed tool calls
        returned (carried), ``calls`` the record of each step whose call goes on
        once its acts ran (ADR-059 amendment (k)) —, or None when nothing waits,
        nothing is to be told, no round resumed and no step asked an act it
        reports itself: a native draft's card says its act, and what its
        execution returned to be read follows the card (``drafts/result_channel``).
        A card says nothing of a step the pass had no time to start, which runs once the
        person answered, nor of what a loop left of its list: those bring the plan back too.
    """
    pending: dict[str, list[str]] = {}
    for draft in outcome.pending_drafts:
        if draft.step_id:
            pending.setdefault(draft.step_id, []).append(draft.draft_id)
    carried = previous or {}
    resumed = list(carried.get("resumed") or [])
    held, closed = _waiting_and_closed(plan, pending, outcome)
    not_run = {**(carried.get("not_run") or {}), **closed}
    acted = list(carried.get("acted") or [])
    told = (
        told_after_the_answer(plan, pending, outcome.completed_steps.keys())
        if previous is None
        else list(carried.get("told") or [])
    )
    asked_by_a_step = any(
        draft.step_id and reported_by_its_step(draft.draft_type) for draft in outcome.pending_drafts
    )
    untold = bool(pending) and bool(
        outcome.out_of_time or loops_left_short(outcome.completed_steps, query_intelligence)
    )
    if not any((held, resumed, not_run, told, acted, asked_by_a_step, untold)):
        return None
    return {
        "plan_id": plan.plan_id,
        "held": held,
        "ordered": sorted(held_by_order_only(plan, pending) & held.keys()),
        "pending": pending,
        "told": told,
        "resumed": resumed,
        "not_run": not_run,
        "acted": acted,
        "calls": _calls_asking(outcome),
    }


def _waiting_and_closed(
    plan: ExecutionPlan, pending: dict[str, list[str]], outcome: ParallelExecutionResult
) -> tuple[dict[str, list[str]], dict[str, str]]:
    """The steps the pass held, apart: those that wait, and those the turn closed.

    A held step that is, or needs, another journey than the one that asked waits for
    nothing the answer could bring (``held_steps.closed_for_the_turn``): it is said unrun
    from this pass on, whatever the person answers.

    Returns:
        The waiting steps with their blockers, then the closed ones with their reason,
        in plan order.
    """
    closed = closed_for_the_turn(plan, pending, outcome.held_steps)
    waiting = {step: drafts for step, drafts in outcome.held_steps.items() if step not in closed}
    return waiting, {s.step_id: ONE_PER_TURN for s in plan.steps if s.step_id in closed}


def _calls_asking(outcome: ParallelExecutionResult) -> dict[str, dict[str, Any]]:
    """The record each step's call stated with the acts it asks, by step.

    A FOR_EACH item is left out: its step is the lot's, which this pass cannot run
    again for one item — its act is told by its card, as before.
    """
    return {
        draft.step_id: draft.call_report
        for draft in outcome.pending_drafts
        if draft.step_id and draft.call_report and not for_each_parent_id(draft.step_id)
    }


def resume_due(state: MessagesState) -> bool:
    """Whether the orchestrator is entered to RESUME: the answers are in, and steps
    wait for them, work ran beside the acts for the answer to tell, or a step of the
    plan asked the question — its result becomes its act's."""
    held_plan = state.get(STATE_KEY_HELD_PLAN) or {}
    due = held_plan.get("held") or held_plan.get("told") or held_plan.get("pending")
    return bool(due) and state.get(STATE_KEY_DRAFT_ACTION_RESULT) is not None


async def resume_held_steps(
    state: MessagesState, config: RunnableConfig, run_id: str
) -> dict[str, Any]:
    """Execute the decided drafts, then run the steps that waited for them.

    Args:
        state: The graph state, the sequence settled (``draft_action_result``).
        config: The node's config.
        run_id: The run.

    Returns:
        The orchestrator's state update, with ``executed_drafts`` for the
        response and the next round's ``held_plan``.
    """
    from src.domains.agents.orchestration.parallel_executor import execute_plan_parallel

    held_plan: dict[str, Any] = dict(state.get(STATE_KEY_HELD_PLAN) or {})
    config = plan_proof_config(config_with_binding_evidence(config, state))
    with plan_proof_scope(config):
        decision, shown = await _settle_decision(state, config, run_id)
    records = records_by_draft(decision, shown)
    completed = dict(state.get(STATE_KEY_COMPLETED_STEPS) or {})
    pending: dict[str, list[str]] = held_plan.get("pending") or {}
    # A call whose acts all ran goes on: its step runs AGAIN, as its next part, and its
    # result is what that part returns — never the act's own page. A call the person
    # stopped runs nothing more: its step tells what it had found and what they decided
    # (ADR-059 amendment (k)).
    going_on, stopped = _calls_settled(held_plan, pending, decision, shown)
    beside = _asked_beside(pending, going_on, stopped, completed)
    injected = _inject(completed, beside, records, state)
    not_run = {
        **(held_plan.get("not_run") or {}),
        **_unrunnable(held_plan["held"], records, ordered=held_plan.get("ordered") or ()),
    }

    plan: ExecutionPlan = state[STATE_KEY_EXECUTION_PLAN]
    runnable = plan.model_copy(
        update={"steps": [s for s in plan.steps if s.step_id not in not_run]}
    )
    with _next_parts(going_on):
        outcome = await execute_plan_parallel(
            runnable,
            config,
            run_id,
            initial_registry=registry_as_dicts(state.get("registry")),
            turn_id=state.get(STATE_KEY_CURRENT_TURN_ID),
            initial_completed_steps=completed,
        )
    carried = _carried(
        held_plan,
        plan,
        outcome,
        completed=completed,
        pending=pending,
        injected=[*dict.fromkeys((*injected, *going_on, *stopped))],
        records=records,
    )
    reported = {*carried["resumed"], *carried["told"], *carried["acted"]}
    logger.info(
        "plan_resumed",
        run_id=run_id,
        plan_id=plan.plan_id,
        resumed=carried["resumed"],
        acted=carried["acted"],
        not_run_count=len(not_run),
        drafts_executed=len(records),
    )
    # The state keeps the WHOLE plan: what was left unrun is named from it.
    update = state_after_execution(
        plan,
        outcome,
        state,
        run_id,
        held_plan=held_plan_of(
            plan,
            outcome,
            previous={**carried, "not_run": not_run},
            query_intelligence=state.get(STATE_KEY_QUERY_INTELLIGENCE),
        ),
        reported_steps=[s for s in plan.steps if s.step_id in reported],
        counted_steps=[s for s in plan.steps if s.step_id in carried["resumed"]],
    )
    update[STATE_KEY_EXECUTED_DRAFTS] = executed_with(state, decision, shown)
    update[STATE_KEY_DRAFT_ACTION_RESULT] = None
    return update


async def _settle_decision(
    state: MessagesState, config: RunnableConfig, run_id: str
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Execute the person's decision once, through the response's own door.

    Returns:
        The decision, and the record its execution returned (None when it
        executed nothing; an error record when it failed — never a raise).
    """
    decision: dict[str, Any] = dict(state.get(STATE_KEY_DRAFT_ACTION_RESULT) or {})
    return decision, await execute_decided_draft(state, config, run_id)


def _resumed(
    held_plan: dict[str, Any],
    plan: ExecutionPlan,
    outcome: ParallelExecutionResult,
    *,
    already: dict[str, Any],
) -> list[str]:
    """Every step a round resumed: the earlier rounds', then this pass's, in plan order."""
    ran = [
        s.step_id
        for s in plan.steps
        if s.step_id in outcome.completed_steps and s.step_id not in already
    ]
    return [*(held_plan.get("resumed") or []), *ran]


def _carried(
    held_plan: dict[str, Any],
    plan: ExecutionPlan,
    outcome: ParallelExecutionResult,
    *,
    completed: dict[str, Any],
    pending: dict[str, list[str]],
    injected: list[str],
    records: dict[str, dict[str, Any]],
) -> dict[str, list[str]]:
    """The steps this round reports, and the next one carries: resumed, told, acted.

    A step whose question this decision answered stands on its act now: its
    draft is never reported again, and a tool call's result is (``acted``).

    Args:
        held_plan: The round's held plan.
        plan: The plan.
        outcome: What this round's pass returned.
        completed: The steps completed before the pass, real results injected.
        pending: The drafts this round asked, by step.
        injected: The steps given their real result.
        records: Each decided draft's record, by draft id.

    Returns:
        ``{"resumed", "told", "acted"}``, each in plan or asking order.
    """
    asked = {_plan_step(step_id) for step_id in pending}
    return {
        "resumed": [
            s for s in _resumed(held_plan, plan, outcome, already=completed) if s not in asked
        ],
        "told": list(held_plan.get("told") or []),
        "acted": _acted(held_plan, injected, pending, records),
    }


def _plan_step(step_id: str) -> str:
    """The plan's own step behind an id: a FOR_EACH item reports through its parent."""
    return for_each_parent_id(step_id) or step_id


def _acted(
    held_plan: dict[str, Any],
    injected: list[str],
    pending: dict[str, list[str]],
    records: dict[str, dict[str, Any]],
) -> list[str]:
    """Every round's steps reported with what their confirmed tool calls returned.

    A tool call's account says it ran (« Action executed »); what it returned is
    the step's real result, which only the step's report carries. So does the
    step of a call that went on after its act, or that the person stopped: where
    the journey led, or what it had found before they declined. A native
    draft's account says its act whole — an answer its execution returned
    included (``drafts/result_channel``: the declared ``BODY``) — so its step
    is never reported.
    """
    acted = list(held_plan.get("acted") or [])
    for step_id in injected:
        drafts = pending.get(step_id) or []
        reported = all(
            reported_by_its_step(str((records.get(draft) or {}).get("draft_type") or ""))
            for draft in drafts
        )
        if drafts and reported and _plan_step(step_id) not in acted:
            acted.append(_plan_step(step_id))
    return acted


def _calls_settled(
    held_plan: dict[str, Any],
    pending: dict[str, list[str]],
    decision: dict[str, Any],
    shown: dict[str, Any] | None,
) -> tuple[dict[str, CallResume], dict[str, CallResume]]:
    """The steps whose call goes on, and those whose call the person stopped.

    Only a call whose acts ALL ran goes on. One act refused or failed stops the call:
    nothing more runs for it, and what waited for it is said unrun.

    Args:
        held_plan: The round's held plan, with the records its calls stated.
        pending: The drafts this round asked, by step.
        decision: The settled decision.
        shown: The record its execution returned.

    Returns:
        The settled record of each call that goes on, then of each call that stopped,
        by step, in asking order. A call none of whose acts this decision covers is in
        neither: it still waits.
    """
    going_on: dict[str, CallResume] = {}
    stopped: dict[str, CallResume] = {}
    for step_id, stated in (held_plan.get("calls") or {}).items():
        acts = settled_acts(decision, shown, only=pending.get(step_id) or ())
        record = CallResume.from_state(stated).settled(acts)
        if record.went_through:
            going_on[step_id] = record
        elif not record.waiting:
            stopped[step_id] = record
    return going_on, stopped


def _asked_beside(
    pending: dict[str, list[str]],
    going_on: dict[str, CallResume],
    stopped: dict[str, CallResume],
    completed: dict[str, Any],
) -> dict[str, list[str]]:
    """The drafts of the steps that do NOT go on, once the calls are settled in place.

    A step whose call goes on leaves the completed steps — the pass runs it again — and
    takes no act's result for its own. A step whose call the person stopped takes the
    notice for result: what it had found, then what they decided, in place of a report
    that still says its act « awaits confirmation ». Every other step's drafts are
    settled as before.
    """
    for step_id in going_on:
        completed.pop(step_id, None)
    for step_id, record in stopped.items():
        completed[step_id] = {FIELD_RESULT: stopped_notice(record)}
    return {step: drafts for step, drafts in pending.items() if step not in going_on}


@contextmanager
def _next_parts(going_on: dict[str, CallResume]) -> Iterator[None]:
    """Run, inside, the pass in which these steps' calls run their next part.

    Each call finds its record (``resumed_calls``) and claims as the part it runs
    (``later_parts``): under its step's own key the ledger would serve the first part.
    """
    parts = {step_id: record.part for step_id, record in going_on.items()}
    with resumed_calls(going_on.values()), later_parts(parts):
        yield


def _unrunnable(
    held: dict[str, list[str]],
    records: dict[str, dict[str, Any]],
    *,
    ordered: Collection[str] = (),
) -> dict[str, str]:
    """The waiting steps an act they need did not happen for, and why.

    A step waiting by order only needs the act SETTLED, not done: it stays
    waiting while an approved act still waits on its own, and runs otherwise.
    """
    reasons: dict[str, str] = {}
    for step_id, blockers in held.items():
        statuses = [(records.get(draft) or {}).get("status") for draft in blockers]
        if step_id in ordered:
            if "waiting" in statuses:
                reasons[step_id] = WAITING
            continue
        if all(status == "success" for status in statuses):
            continue
        if "cancelled" in statuses:
            reasons[step_id] = REFUSED
        else:
            reasons[step_id] = WAITING if "waiting" in statuses else FAILED
    return reasons


def _inject(
    completed: dict[str, Any],
    pending: dict[str, list[str]],
    records: dict[str, dict[str, Any]],
    state: MessagesState,
) -> list[str]:
    """Give each step whose acts all ran its REAL result, in place.

    A step with one draft IS that act: its result is the act's (projected like
    a call of the step, Task 3's projection). A step with several — an
    iterative MCP task — keeps its own result, followed by a line the code
    writes stating each act's outcome: no single value of several acts stands
    for them all.

    Returns:
        The steps given their real result, in the order they were asked.
    """
    injected: list[str] = []
    for step_id, drafts in pending.items():
        settled = [records.get(draft) for draft in drafts]
        if not all(record and record.get("status") == "success" for record in settled):
            continue
        injected.append(step_id)
        if len(drafts) == 1 and settled[0] is not None:
            completed[step_id] = _step_result(settled[0], step_id, state)
            continue
        entry = dict(completed.get(step_id) or {})
        names = [_act_name(record or {}) for record in settled]
        # The line joins the step's WORDS, wherever the step keeps them (ADR-074
        # amendment 2026-12-12): a step's own result is never turned into text.
        words = step_words_key(entry)
        entry[words] = "\n".join(
            part for part in (str(entry.get(words) or ""), settled_line(names)) if part
        )
        completed[step_id] = entry
    _reaggregate(completed, injected)
    return injected


def _reaggregate(completed: dict[str, Any], injected: list[str]) -> None:
    """Aggregate again a FOR_EACH whose items were given their real results.

    Later steps read the PARENT's aggregate, which the first pass built from the
    items' drafts: left as it was, a waiting step would read the placeholders.
    """
    for parent in dict.fromkeys(p for p in map(for_each_parent_id, injected) if p):
        items = sorted((k for k in completed if for_each_parent_id(k) == parent), key=_item_index)
        aggregate_for_each_results(completed, parent, items)


def _item_index(step_id: str) -> int:
    """A FOR_EACH item's position, from its id (``step_2_item_3`` → 3; ``for_each_parent_id``)."""
    return int(step_id.rpartition(FOR_EACH_ITEM_INFIX)[2])


def _act_name(record: dict[str, Any]) -> str:
    """The registered name of the tool a record's act ran (sanitised, never an RPC name)."""
    content = (record.get("data") or {}).get("_draft_content") or {}
    return str(content.get("tool_name") or record.get("draft_type") or "")


def _step_result(record: dict[str, Any], step_id: str, state: MessagesState) -> dict[str, Any]:
    """What the step reads once its act ran: the act's own data."""
    from src.domains.agents.orchestration.step_results import project_tool_result
    from src.domains.agents.tools.output import UnifiedToolOutput

    data = {k: v for k, v in (record.get("data") or {}).items() if not str(k).startswith("_")}
    if {"success", "message", "registry_updates"} <= data.keys():
        projected = project_tool_result(
            UnifiedToolOutput.model_validate(data),
            tool_name=_act_name(record),
            step_id=step_id,
            turn_id=state.get(STATE_KEY_CURRENT_TURN_ID),
            correlation_parent_id=None,
            manifest=None,
            data_share=1,
        )
        result: dict[str, Any] = projected.result["data"]
        return result
    inner = data.get("data")
    return dict(inner) if isinstance(inner, dict) else data
