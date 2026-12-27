# ADR-346 — The advisory re-planner is retired: a pipeline failure is said, never replayed

- **Status**: Accepted
- **Date**: 2026-10-14
- **Supersedes**: [ADR-128](ADR-128-Adaptive-Replanner-Advisory-Only.md) (the
  advisory-only contract and the recovery loop « D4 » it deferred)
- **Amends**: [ADR-303](ADR-303-Tool-Failure-Restitution.md) (one failure
  predicate — the FOR_EACH aggregate it excludes is now marked by its producer)
- **Scope**: `orchestration/adaptive_replanner.py` (deleted),
  `nodes/task_orchestrator_node.py`, `orchestration/step_failure_metrics.py`,
  `infrastructure/observability/metrics_pipeline.py`,
  `diagnostics/failure_context.py`, `orchestration/parallel_executor.py`
  (`_aggregate_for_each_results`), `core/config/agents.py`, dashboard 07, the
  gettext catalogs, the public surfaces that described a recovery

## Context

ADR-128 kept an analyzer that ran after every failed pipeline plan, computed a
recovery decision (retry, re-plan, escalate, abort) and acted on none of it,
waiting for a recovery loop that was deferred. Measured before deciding, read
only, on production (2026-10-14):

| Fact | Value |
|---|---|
| Pipeline turns / ReAct turns, 30 days | 79 / 871 |
| Pipeline turns that executed a plan, 30 days | 47 |
| … with a recorded failure | 6, all on three days of connector testing; none on the 30 plans of the other days |
| Analyzer decisions, 7 days | 4, all `partial_failure → retry_same` (« transient ») |
| Their real causes, correlated by request id | two inactive connectors, one parameter the tool refused, one `$steps` reference unresolved before the call |
| Truly transient among them | 0 |

Why the analyzer was wrong, and why the loop it waited for would have been worse:

1. **It classified by the words of the error message**, never by the typed
   code the executor stores on every failed step. The substring-classification
   guard reads `str(e)` only, so it could not see these markers; the typed
   rewrite planned with ADR-303 was never shipped.
2. **Most of its vocabulary could not be produced.** With the attempt fixed at
   0, `ESCALATE_USER`, `ABORT` and `REPLAN_NEW` were unreachable, so were the
   reference, dependency, timeout and semantic triggers, and its seven user
   messages (in six languages) were never shown.
3. **It read success its own way** (a missing `success` key counted as one): a
   skipped conditional branch read as an empty result, and a clean plan whose
   step carries no data was advised to « broaden the search ».
4. **A transient provider failure is already retried where it happens**: the
   OAuth and API-key clients retry with backoff behind a circuit breaker. A
   plan-level retry would have been the fourth to sixth attempt on a service
   already failing.
5. **A failed act is not replayed under its key** (ADR-263): its claim is
   served, « not retried automatically ».
6. **An empty result is an answer** (the failures directive's first rule), and
   an account refusal cannot be planned away.
7. **The surfaces promised what never ran**: the FAQ, the How guide, two blog
   articles, the README and seven technical documents described a recovery, or
   metrics audit F017 had already deleted.

## Decision

1. **The analyzer goes**, with its two metrics, its two settings
   (`ADAPTIVE_REPLANNING_*`), its seven messages and its two test files. The
   orchestrator hands a failed step to the response, which states it through
   the runtime failures directive (ADR-303) — one channel.
2. **Each kind of failure is handled where it can be:**
   - transient (`TIMEOUT`, `EXTERNAL_API_ERROR`, `RATE_LIMIT_EXCEEDED`):
     retried inside the client that called the provider, within the step's own
     time limit, then said as the provider's failure (a rate limit with « try
     again in a few minutes »);
   - an account or a site refusing (`CONNECTOR_NOT_ACTIVATED`, `UNAUTHORIZED`,
     `FORBIDDEN`): said, with what fixes it when the directive knows;
   - caused by the plan: caught BEFORE execution where it can be, by the
     semantic validator's bounded re-plan loop (`planner_max_replans`); the
     ReAct mode, the person's choice, remains the self-correcting one (ADR-310);
   - empty: an answer.
3. **`pipeline_step_failures_total{error_code}`** (`metrics_pipeline.py`)
   counts every failed step of an executed plan through the directive's own
   predicate (`failed_step_codes`), its label a `ToolErrorCode` member or
   `unclassified`. It is the only Prometheus view of a failure that happens
   before the tool is called (no tool metric and no register row sees one).
   Dashboard 07, row « Pipeline Step Failures ».
4. **The FOR_EACH aggregate is marked by its producer**
   (`FIELD_FOR_EACH_AGGREGATE`). Its reader excluded it while no writer wrote
   it: the aggregate inherits `success: false` from a failed item, and the
   directive announced one failure more than happened (measured on the real
   aggregation: one failed item read as two, two as three).

## Consequences

- `_handle_execution_plan` falls from a cyclomatic complexity of 71 to 58, the
  orchestrator from 659 to 581 logical lines (out of the frozen list), and one
  function at or above complexity 15 disappears.
- No state key, register, migration or prompt changes; no model is called, so
  no token or quota changes either.
- An `ADAPTIVE_REPLANNING_*` line left in an operator's `.env` is ignored
  (`extra="ignore"`).
- The metric count published on the public surfaces moves with the code
  (`task release:sync-counts`).

### Reopening an automatic recovery after execution

A « correct and exploit » design was drawn up and weighed with the owner on
2026-10-14, then deferred for want of failures to repair. Reopening needs all
of these:

- `pipeline_step_failures_total` shows plan-caused failures the validator could
  not see before execution, at a rate that justifies a model call;
- a decision by typed code, never by message;
- repairs limited to read and draft steps — an act would otherwise run again
  with parameters a model changed and no card to show them;
- one pass, bounded by its own setting and reset every turn
  (`react_turn_reset()` is the pattern); successful steps carried over, never
  re-run; the repaired plan validated again.

## Amendment 2026-10-14 — the plan DSL declares only the step types that run

The same doctrine reached the plan language. `StepType` declared four types and
the executor ran two (`_execute_single_step_async` dispatches `TOOL` and
`CONDITIONAL`; anything else fails as « Unsupported step type »):

- `REPLAN` (« Phase 2 ») was refused by the validator (`NOT_IMPLEMENTED`), and
  `HUMAN` accepted — it set `requires_hitl` on a pass-through gate — then failed
  at execution. The LLM planner never produced either (it builds every step as
  `TOOL`); only a skill template could carry one, and none does on production
  (16 skills, 7 templates, no `step_type` declared — read only).
- Four copies published four vocabularies: the skill guide offered `REPLAN` and
  `HUMAN` in six languages, the skill generator's specification and validator
  `PARALLEL` and `RESPONSE` (not even members), `SKILLS_INTEGRATION.md`
  `CONDITIONAL` and `REPLAN`, the blog all four. A template carries a TOOL
  step's fields alone (`condition`, `on_success`, `on_fail` are never read), so
  a CONDITIONAL template step could not run either.

Decision: `REPLAN` and `HUMAN` leave the enum, the validator and the tests; a
test holds `StepType` equal to the executor's dispatch. `TEMPLATE_STEP_TYPES`
(`skill_bypass.py`, `{TOOL}`) is the one statement of what a template runs: any
other type refuses the template before execution and the request falls through
to the LLM planner. The generator's validator and its specification are held
to that set (`test_name_contract_parity.py`), and so is the skill guide in six
languages — by its own guard, which compared it with the ENUM and is the very
reason it advertised `REPLAN` and `HUMAN` (`test_skill_guide_step_types_sync.py`).
`ToolErrorCode.NOT_IMPLEMENTED` stays: a member of the general taxonomy, worded
by `plan_blockers` and typed from a third party's code. Left open on purpose:
no production code produces a `CONDITIONAL` step either — the DSL keeps it, as
its executor exists.

## Alternatives considered

- **Wire « D4 » as ADR-128 described it** — rejected for the reasons above.
- **Correct and exploit** (a typed repair pass through the existing re-plan
  channel) — designed, deferred: see the reopening conditions.
- **Keep the analyzer advisory but typed** — rejected: advice nobody reads.

## Amendment 2026-10-15 — the aggregate is built from the items that succeeded (ADR-347)

The aggregate merged every item, so a single failed item made the whole loop a
failure and the mapper dropped every success with it. It is now built from the
items that succeeded and carries the failed ones (`FIELD_FOR_EACH_FAILED_ITEMS`);
only a loop whose every item failed is a failure ([ADR-347](ADR-347-Read-Tool-Data-Reaches-The-Pipeline-Answer-A-Declared-Failure-Is-Never-A-Success.md)). It is still
marked, and the failures directive still counts the items, never the aggregate.
The aggregation moved to `orchestration/for_each_aggregation.py`.

## Amendment 2026-12-25 — a loop runs when its turn comes, and what a plan never started is said

Read while the pipeline's loops were reviewed, then played through the real scheduler. The
executor unfolded EVERY loop as soon as one was ready: a loop whose source had not run yet found
nothing to walk and left the plan in silence; another ran before the step it was ordered after
(a deletion before its backup), or in a branch not taken. A loop over a failed step vanished
instead of failing. `on_item_error="stop"` stopped nothing: the items it skipped left with the
next wave. One step that read its own result, a `depends_on` naming no step, a plan written out of
order, or an exception that escaped one item of a loop played in turn brought the whole plan
down. When the plan's time ran
out, the steps never started were told by nobody.

**Decision.**

- **A loop is a step like any other.** It waits for its source, for whatever its parameters and
  condition read, and for what it is ordered after (`for_each_utils.steps_read_by`, one reader for
  the graph and for the held steps); it is unfolded alone, when its turn comes. An order after a
  step the plan does not have, or after itself, is no order; the sequential chain never closes a
  cycle.
- **Nothing found is no failure; nothing to READ is one.** An empty list runs nothing and holds
  nobody back. A failed source, a field it never returned, an unknown step: the loop fails and is
  told, and its tool is never called with the text `$item.id`.
- **The items run side by side** unless the loop spaces them, stops on an error, or holds a
  resource two calls cannot share (`step_scopes.exclusive_scope_of`); that last loop ends with the
  item that asked the person something.
- **An exception that escapes a step is that step's failure alone**, in a wave as in a loop, and
  its connector notice is offered in both.
- **A step the plan's time left unstarted is a `TIMEOUT` failure**, or goes to the pass that
  follows when one does: the person's answer is awaited, or the run only came first
  (`ParallelExecutionResult.out_of_time`). A plan that ended late with nothing left to start was
  not cut short, and is not counted as such.
- Played by `test_loops_of_one_plan.py` through the real scheduler, its tool alone replaced.

## Amendment 2026-12-25 (b) — an instant that has passed is a fault of the plan, met before it runs

Asked for a reminder « tomorrow at 9 » about records of an earlier year, the planner wrote it a
year off. It copied the year of the example in the parameter's own words
(`2025-12-29T10:00:00`), then the year the request named for the records. The semantic validator's
model approved the plan ten times in ten, and the tool refused it AFTER the person had confirmed,
with « Invalid reminder configuration. ».

Replayed on the instance's own planner slot (fictional records, several forms of the request),
the instants that were right:

| What the planner read | Right |
|---|---|
| the parameter with its example date | 4 of 28 |
| the format alone | 36 of 56 |
| the format, and a warning about the year the request names | 9 of 28 |
| the refusal below, on its second attempt | 60 of 60 |

**Decision.**

- **A tool's words show a date's FORMAT, never a whole date**, in the manifest the planner reads
  and in the `@tool` schema the loop binds (`test_descriptions_hold_no_whole_date_guard.py`). A
  warning about another year draws the model to it, so none is written.
- **A plan that fires in the past is planned again** (`orchestration/plan_instant_check.py`,
  before any model call of the validator). The rule reads the declared MEANING of the parameter
  (`trigger_datetime`), on the person's clock, and tells the planner the instant, the present and
  its year. Nothing is repaired: which instant was meant is not the code's to guess. A value only
  execution knows is left to the tool.
- **The tool's own refusal says as much** (`core/date_contract.require_ahead`): the instant, the
  present, the zone. An instant nobody can read gets the refusal of ADR-310.
- **`repeat="once"` beside an instant is one statement**, written so in a plan out of three, and
  no longer refused as two ways to say when. With hours of its own, it is a schedule.

**Rejected.** Giving the validator's model the present: it then refused right plans (« next
Friday », « yesterday's appointments »: 0 of 16 approved, against 14 of 16 without it).
