"""The three registers of ADR-263, on the debug panel (B8).

The panel already showed what a turn PERFORMED, read back from `agent_effects`
after the fact. It showed nothing of the other two: what the turn CONSULTED
(`agent_treatments`) and the turn's own record (`agent_decisions`, the spine
both hang off). A turn that opened nine sources and answered from them looked,
on screen, like a turn that did nothing.

**The source here is the LIVE record, never the database.** The debug payload is
captured INSIDE `treatment_recorder` and `decision_recorder`, both of which write
on exit: a read of those tables at that instant returns an earlier segment, or
nothing for a new turn. Neither describes this segment's work. Both
registers publish their in-flight object precisely so a reader inside the turn
can see what is about to be written. The visible-only observer freezes this
snapshot before the scope exits; its asynchronous drain never re-reads expired
contexts. Durable records are read separately on explicit panel request.

Two consequences the payload states rather than hides:

- **the turn's outcome is « so far », not a persistence verdict.** It starts at
  ``interrupted`` and only an explicit success moves it, so the block carries
  ``settled: false``: this segment has not been written yet, and the panel must
  not claim that the register persisted it.
- **a consultation records the CAPABILITY, never the call.** The entries carry
  the tool name, its declared policy, the outcome and the duration — the field
  set IS the privacy contract, and no argument crosses it.
"""

from __future__ import annotations

from src.core.constants import DEBUG_OBSERVATION_PROJECTION_NODES
from src.domains.agents.effects.decisions import current_turn
from src.domains.agents.effects.treatments import (
    Treatment,
    collected_treatments,
    is_collecting,
)

__all__ = ["registers_debug"]


def _treatment_entry(row: Treatment) -> dict[str, object]:
    """One consultation, as the panel shows it.

    Args:
        row: The live row.

    Returns:
        The capability, its policy, what was observed and how long it took —
        and nothing else, by contract.
    """
    return {
        "tool_name": row.tool_name,
        "mutation_policy": row.mutation_policy,
        "outcome": row.outcome,
        "duration_ms": row.duration_ms,
    }


def _decision_block() -> dict[str, object] | None:
    """The turn's own record, or None outside a turn.

    Returns:
        The spine of the turn: who ran it, how, where the router sent it, how
        many steps the planner produced and how it stands SO FAR.
    """
    turn = current_turn()
    if turn is None:
        return None
    return {
        "run_id": turn.run_id,
        "source": turn.source,
        "execution_mode": turn.execution_mode,
        "requested_mode": turn.requested_mode,
        "resolution_reason": turn.resolution_reason,
        "route": turn.route,
        "plan_step_count": turn.plan_step_count,
        "outcome": turn.outcome.value,
        "stop_reason": turn.stop_reason,
        # This segment is written on exit from `decision_recorder`, which has
        # not happened yet: this is what is KNOWN, not what was recorded.
        "settled": False,
    }


def registers_debug() -> dict[str, object] | None:
    """What the two deferred registers hold for the turn in flight.

    Returns:
        ``{"decision": ..., "treatments": {...}}``, or None when neither
        register is active — emitting an empty block outside a turn would say
        « this turn consulted nothing and decided nothing » about a turn that
        is not there.
    """
    decision = _decision_block()
    # « Consulted nothing » is a fact about a turn; « no turn » is not, and
    # `collected_treatments` answers `()` for both — hence the predicate.
    if decision is None and not is_collecting():
        return None
    rows = collected_treatments()
    return {
        "decision": decision,
        "treatments": {
            "entries": [_treatment_entry(row) for row in rows[:DEBUG_OBSERVATION_PROJECTION_NODES]],
            "count": len(rows),
            "truncated": len(rows) > DEBUG_OBSERVATION_PROJECTION_NODES,
            "failed_count": sum(1 for row in rows if row.outcome != "ok"),
        },
    }
