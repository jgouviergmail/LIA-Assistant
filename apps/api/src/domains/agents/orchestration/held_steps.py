"""Which steps of a plan wait for an answer the person has not given yet (spec 2026-10-29 D7).

A step that returned DRAFTS is pending: its act waits for the person's approval,
and what it returned is the draft, not the act's result. A step that READS that
result — through its parameters, its condition or the list it iterates over —
would run on a placeholder: it is HELD instead, as is a step ordered after a held
one (it cannot run before it). A step the planner explicitly ORDERS after a
pending step (``depends_on``) is held too, but by ORDER only: it reads no
placeholder, so it waits for the decision and then runs whatever it was (the
resume tells the two apart, ``held_by_order_only``). A step whose tool shares
the EXCLUSIVE RESOURCE of a pending step — the conversation's browser page — is
held as well: run before the answer, it would drive away the page the act
stands on. That one never runs in the turn (``closed_for_the_turn``, ADR-059
amendment (k)): once a journey asked the person, no other one starts. Implicit
sequential chaining holds nothing: only an order the planner wrote, or a
resource the tools declare, does.

Measured 2026-10-29 (probe « dependents »): the reading step ran on the draft's
preview, or the plan logged a dependency DEADLOCK. Measured 2026-10-30 (full turn
on Docker dev): « supprime la note n2, puis montre-moi la liste à jour » ordered
the second read after the deletion without reading it — it ran before the act.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

from src.domains.agents.orchestration.dependency_graph import DependencyGraph
from src.domains.agents.orchestration.for_each_utils import steps_read_by
from src.domains.agents.orchestration.plan_schemas import (
    ExecutionPlan,
    ExecutionStep,
    for_each_parent_id,
)
from src.domains.agents.orchestration.step_scopes import exclusive_scope_of

#: Why a step, or the next item of a loop, never runs in this turn: it is, or needs, a
#: second task on a resource whose first task asked the person. One such task runs per turn,
#: whatever they answer (ADR-059 amendment (k), :func:`closed_for_the_turn`).
ONE_PER_TURN = "one per turn"


def held_steps(plan: ExecutionPlan, pending: Mapping[str, list[str]]) -> dict[str, list[str]]:
    """Every step that must wait, with the drafts it waits for.

    Args:
        plan: The plan as it runs (FOR_EACH steps possibly expanded).
        pending: Each step that returned drafts, with their draft ids.

    Returns:
        Each held step mapped to the draft ids it waits for, in plan order;
        empty when nothing waits.
    """
    return _hold(plan, pending)[0]


def held_by_order_only(plan: ExecutionPlan, pending: Mapping[str, list[str]]) -> set[str]:
    """The held steps that read no pending result: they wait for the decision alone.

    Args:
        plan: The plan as it runs.
        pending: Each step that returned drafts, with their draft ids.

    Returns:
        The held steps whose every path to a pending step is an order the
        planner wrote, or a read of a step held that way.
    """
    held, by_data = _hold(plan, pending)
    return set(held) - by_data


def closed_for_the_turn(
    plan: ExecutionPlan, pending: Mapping[str, list[str]], held: Collection[str]
) -> set[str]:
    """The held steps that will not run in this turn, whatever the person answers.

    One task that asks per turn (ADR-059 amendment (k), owner decision): once a step whose
    tool holds an exclusive resource asked the person, no other step of that resource
    starts — before the answer its page must stay as shown, after it no other journey
    begins. Such a step is closed, and with it every held step that needs one: neither
    waits for anything the answer could bring.

    Args:
        plan: The plan as it runs.
        pending: Each step that returned drafts, with their draft ids.
        held: The steps the pass held (:func:`held_steps`).

    Returns:
        The held steps to leave unrun and say so.
    """
    sharing = _sharing_a_pending_resource(plan, pending)
    dependencies = DependencyGraph(plan).dependencies
    closed = {step_id for step_id in held if step_id in sharing}
    while True:
        # Grown until stable: a step may need a closed step listed after it.
        needing = {
            step_id
            for step_id in held
            if step_id not in closed and dependencies.get(step_id, set()) & closed
        }
        if not needing:
            return closed
        closed |= needing


def told_after_the_answer(
    plan: ExecutionPlan, pending: Mapping[str, list[str]], ran: Collection[str]
) -> list[str]:
    """The steps that ran BESIDE the pending acts: the answer tells them (spec D5).

    A step a pending act reads or follows — transitively — served that act alone
    (a lookup of the id it acts on): the act's own card says it. Every other step
    that ran is work the person asked for, which a decision answered by its card
    alone would never mention.

    Args:
        plan: The plan as it ran.
        pending: Each step that returned drafts, with their draft ids.
        ran: The ids of the steps that ran (FOR_EACH items included).

    Returns:
        Those steps, in plan order; empty when nothing is pending.
    """
    if not pending:
        return []
    acts = {for_each_parent_id(step_id) or step_id for step_id in pending}
    steps = {step.step_id: step for step in plan.steps}
    served: set[str] = set()
    frontier = [steps[act] for act in acts if act in steps]
    while frontier:
        step = frontier.pop()
        for source in (steps_read_by(step) | set(step.depends_on)) - served:
            if source in steps:
                served.add(source)
                frontier.append(steps[source])
    return [
        step.step_id
        for step in plan.steps
        if step.step_id in ran and step.step_id not in acts and step.step_id not in served
    ]


def _hold(
    plan: ExecutionPlan, pending: Mapping[str, list[str]]
) -> tuple[dict[str, list[str]], set[str]]:
    """The held steps with their blockers, and those held by a pending RESULT."""
    if not pending:
        return {}, set()
    waiting = _waiting_results(pending)
    dependencies = DependencyGraph(plan).dependencies
    position = {step.step_id: index for index, step in enumerate(plan.steps)}
    sharing = _sharing_a_pending_resource(plan, pending)
    held: dict[str, list[str]] = {}
    by_data: set[str] = set()
    while True:
        # Recomputed whole until stable: a step's class may depend on a step
        # listed after it, and both sets only grow, so this ends.
        now: dict[str, list[str]] = {}
        now_by_data: set[str] = set()
        for step in plan.steps:
            if step.step_id in pending:
                continue
            verdict = _step_hold(
                step,
                dependencies.get(step.step_id, set()),
                waiting,
                held,
                by_data,
                sharing.get(step.step_id, ()),
            )
            if verdict is None:
                continue
            ordered, by_result = verdict
            ordered.sort(key=lambda s: (position.get(s, -1), s))
            now[step.step_id] = _drafts_of(ordered, waiting, held)
            if by_result:
                now_by_data.add(step.step_id)
        if now == held and now_by_data == by_data:
            return held, by_data
        held, by_data = now, now_by_data


def _step_hold(
    step: ExecutionStep,
    depends: set[str],
    waiting: Mapping[str, list[str]],
    held: Mapping[str, list[str]],
    by_data: set[str],
    sharing: Collection[str] = (),
) -> tuple[list[str], bool] | None:
    """What one step waits on, and whether on a RESULT — None when on nothing.

    It waits on a pending result or a held step it READS, on a held step it
    follows, on a pending step the planner explicitly ordered it after, and on a
    pending step whose exclusive resource it shares (``sharing``).
    """
    reads = {s for s in steps_read_by(step) if s in waiting or s in held}
    follows = (
        {s for s in depends if s in held}
        | {s for s in step.depends_on if s in waiting}
        | set(sharing)
    )
    if not reads and not follows:
        return None
    by_result = bool(reads & (waiting.keys() | by_data) or follows & by_data)
    return list(reads | follows), by_result


def _sharing_a_pending_resource(
    plan: ExecutionPlan, pending: Mapping[str, list[str]]
) -> dict[str, set[str]]:
    """Each step that shares the exclusive resource of a pending step, with those steps.

    A tool's ``exclusive_scope`` names a resource two calls cannot share at once — the
    conversation's browser session and its one page. A pending act stands on that
    resource as the person is shown it (ADR-059 amendment (k)): a step of the same scope
    run before they answered would drive it elsewhere, and the act they then confirm
    would no longer be there to perform. Such a step is held in the pass — and left
    unrun for the turn (:func:`closed_for_the_turn`).

    Args:
        plan: The plan as it runs.
        pending: Each step that returned drafts, with their draft ids.

    Returns:
        The waiting steps, each with the steps of its scope that asked (a lot for its item).
    """
    scopes = {step.step_id: exclusive_scope_of(step) for step in plan.steps}
    # A lot's item stands on its lot's resource. The item names it once the lot has been
    # unfolded, its own step having left the plan; the lot's step does before.
    asked = {
        step_id
        for item_id in pending
        for step_id in (item_id, for_each_parent_id(item_id))
        if step_id is not None
    }
    taken: dict[str, set[str]] = {}
    for step_id in asked:
        scope = scopes.get(step_id)
        if scope is not None:
            taken.setdefault(scope, set()).add(step_id)
    return {
        step_id: taken[scope]
        for step_id, scope in scopes.items()
        if scope in taken and step_id not in asked
    }


def _drafts_of(
    sources: list[str], waiting: Mapping[str, list[str]], held: Mapping[str, list[str]]
) -> list[str]:
    """The draft ids the given sources wait for, each once, in their order."""
    drafts = [draft for source in sources for draft in (waiting.get(source) or held[source])]
    return list(dict.fromkeys(drafts))


def _waiting_results(pending: Mapping[str, list[str]]) -> dict[str, list[str]]:
    """The results that are drafts: each pending step's, and its FOR_EACH aggregate's."""
    waiting: dict[str, list[str]] = {}
    for step_id, drafts in pending.items():
        for source in (step_id, for_each_parent_id(step_id)):
            if source is not None:
                waiting[source] = list(dict.fromkeys([*waiting.get(source, []), *drafts]))
    return waiting


def held_now(
    plan: ExecutionPlan,
    drafts: list[dict[str, object]],
    completed: Mapping[str, object],
) -> dict[str, list[str]]:
    """The steps that must wait, given the drafts the run has collected so far.

    Args:
        plan: The plan as it runs.
        drafts: The drafts collected, each naming its step (``drafts_of``).
        completed: The steps that already ran — never held.

    Returns:
        The held steps not yet run, with the draft ids each waits for.
    """
    pending: dict[str, list[str]] = {}
    for draft in drafts:
        step_id, draft_id = draft.get("step_id"), draft.get("draft_id")
        if isinstance(step_id, str) and isinstance(draft_id, str):
            pending.setdefault(step_id, []).append(draft_id)
    return {
        step_id: blockers
        for step_id, blockers in held_steps(plan, pending).items()
        if step_id not in completed
    }
