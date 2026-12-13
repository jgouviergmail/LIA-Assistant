# SemanticLinkRefusedAtExecution — Runbook

**Severity**: warning
**Component**: agents
**Impact**: a plan step was refused by the runtime semantic guard because the
value chained into one of its parameters does not mean what the parameter
accepts (an event's free location label chained into a weather location). The
step is lost: the turn, or the routine run, answers without its data, and the
failures directive tells the person so.
**SLA Impact**: no. The turn completes; one step of it did not run.

---

## Definition

```promql
sum(increase(semantic_link_refusals_total{door="runtime"}[1h])) > 0
```

**Firing duration**: `for: 0m` — **Labels**: `severity: warning`,
`component: agents`, `tier: core`.

`semantic_link_refusals_total` counts the chained values refused because the
ontology does not relate their source field to what the consuming parameter
accepts (ADR-335 amendment 2026-12-06), by the door that refused them:

| `door` | Who refused | What it means |
|---|---|---|
| `pre_execution` | the plan check (`orchestration/plan_link_check.py`), inside the semantic validator | the planner chained a wrong field; the plan was rejected and re-planned with the fields that pass. Nothing was lost. |
| `runtime` | the runtime guard (`semantic/source_freshness.py`, verdict `unrelated_source`) | the step was refused at execution. Expected value: zero. |

Both series are exported at zero from boot (ADR-119), so the first refusal is
read as a change.

### Why this alert exists

Measured 2026-12-02 → 06: a daily routine « today's weather at my current
position, else at home » lost its only data step four mornings out of five. The
planner chained the position's full address into the weather location; the
guard refused it because that field carried no hand-written role, although the
ontology relates a place to its postal address. The routine run was recorded,
the person read an answer without the weather, and no signal anywhere said a
chain had been refused.

Since the amendment, the meaning of a chained field is derived from the
ontology (the card's entity, then composed relations down to the field's
declared type); the linking hints, the planner's dependency examples, the
pre-execution check and the runtime guard read that one rule
(`semantic/source_grounding.chained_output_admitted`), held equal by
`tests/unit/domains/agents/semantic/test_link_agreement.py`. A refusal at the
runtime door therefore means the pre-execution net was missed.

---

## Diagnosis

### 1. Which tool, which parameter?

The guard logs every refusal at WARNING, with facts only (ADR-317: no value):

```logql
{container="lia-api-prod"} |= "semantic_param_guard_blocked" | json | value_kind="unrelated_source" | line_format "{{.tool_name}} {{.param_name}} {{.semantic_type}} {{.execution_mode}}"
```

`tool_name`, `param_name` and `semantic_type` name the consumer;
`execution_mode` says which engine ran the step.

### 2. Did the pre-execution check see the plan?

In the same turn (same `run_id`):

- `route_from_planner_to_approval_gate` with `validation_reason=unadmitted_link`,
  then `semantic_validation_unadmitted_link` (`link_count`): the check rejected
  the plan.
- `route_from_semantic_validator_max_iterations_bypass`: the planner kept
  chaining a refused field until the replan budget (`PLANNER_MAX_REPLANS`) was
  spent, and the routing let the plan run. **Cause A.**
- No `semantic_validation_unadmitted_link` at all: the plan the check read was
  admissible. The card read at execution is not the kind its tool's manifest
  declares (the check judges the manifests' declared outputs, the guard the
  card actually filed). **Cause B.**

### 3. What did the planner chain?

The replan feedback names each refused reference and the fields that would
pass (`step_2.location <- $steps.step_1.events[0].location (chain instead:
$steps.step_1.events[0].location_address)`). It is read in the debug panel of
the turn, not in the logs: a reference is the plan's own text.

---

## Resolution

**Cause A — the planner does not follow the feedback.** Read the replan prompt
the planner received (debug panel). If the alternatives were named and ignored,
the catalogue description of the producing field or of the consuming parameter
is contradicting the rule: fix the description at its source (a parameter
description is published to the planner, ADR-184). If no alternative was named
(`no field of step_N holds such a value`), the plan needs another read step:
check that a tool providing a related field is offered for the request.

**Cause B — a card filed under another kind.** Compare the `type` of the
registry item with the root key of the manifest output the plan referenced
(`data_registry/card_keys.py` maps each kind to its key). A tool filing a card
its manifest does not declare is a tool defect: fix the tool or its manifest,
never the guard.

**Never** silence the guard by adding a hand-written role to a producer field:
the meaning of a field is the ontology's. When a legitimate link is refused,
the ontology lacks the relation (`semantic/entity_types.py`,
`semantic/core_types.py`) or the card lacks its entity
(`semantic/card_entities.py`); add it there, and the agreement test proves the
three doors follow.

---

## References

- ADR-335 (amendment 2026-12-06): meaning derived from the ontology
- ADR-346: a plan-caused failure is caught before execution
- ADR-119: alerted series exported at zero
- `apps/api/src/domains/agents/orchestration/plan_link_check.py`
- `apps/api/src/domains/agents/semantic/source_grounding.py`
- `apps/api/src/infrastructure/observability/metrics_semantic_links.py`
