"""Chained values refused for their meaning, by the door that refused them (ADR-335).

A plan chains a card field into a role-bearing parameter (an address into a
weather location). The ontology decides whether the field means what the
parameter accepts, and two doors apply that one rule: the pre-execution check,
which rejects the plan and has the planner re-plan with the fields that pass
(``orchestration/plan_link_check``), and the runtime guard, which refuses the
call (``semantic/source_freshness``, verdict ``unrelated_source``).

Every refusal at the first door is a planner error caught at no cost to the
answer. A refusal at the second is a lost step: the check was bypassed (the
replan budget spent) or the plan reached the guard by a path the check does not
read. Its expected value is zero, so the series an alert reads exists from boot
(ADR-119).
"""

from prometheus_client import Counter

from src.infrastructure.observability.series_at_zero import export_at_zero

#: ``pre_execution``: the plan check rejected the plan before it ran.
#: ``runtime``: the guard refused the call at execution.
SEMANTIC_LINK_REFUSAL_DOORS: tuple[str, ...] = ("pre_execution", "runtime")

semantic_link_refusals_total = Counter(
    "semantic_link_refusals_total",
    "Chained values refused because the ontology does not relate their source field "
    "to what the consuming parameter accepts (ADR-335), by the door that refused them: "
    "pre_execution (the plan is re-planned) or runtime (the step is lost; expected 0).",
    ["door"],
)
export_at_zero(semantic_link_refusals_total, door=SEMANTIC_LINK_REFUSAL_DOORS)
