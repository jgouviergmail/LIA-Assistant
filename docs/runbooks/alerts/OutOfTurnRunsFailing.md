# OutOfTurnRunsFailing - Runbook

**Severity**: Warning
**Component**: Agents
**Impact**: One feature that works outside the conversation fails for everyone who uses it — an assist, a briefing, a coach's reply, a portrait, a call's debrief — and is paid for each time
**SLA Impact**: Partial — the conversation answers; the failing surface does not

---

## 📊 Alert Definition

**Alert Name**: `OutOfTurnRunsFailing` (core tier, `alerts-core.yml` — ADR-119)

**Prometheus Expression**:
```promql
round(sum by (surface) (increase(lia_out_of_turn_runs_total{outcome="failed"}[6h])))
  >= ALERT_CORE_OUT_OF_TURN_FAILURES_6H
and
100 * sum by (surface) (increase(lia_out_of_turn_runs_total{outcome="failed"}[6h]))
  / sum by (surface) (increase(lia_out_of_turn_runs_total[6h]))
  > ALERT_CORE_OUT_OF_TURN_FAILURE_PERCENT
```

Fires at once (`for: 0m`), once per failing surface. The decision register (ADR-263) files
every run LIA makes outside the conversation graph (`execution_mode` `direct`) under the
surface that ran it — a task type, an LLM slot or a route constant the code names — and
counts it in `lia_out_of_turn_runs_total{surface, outcome}`. `failed` means the run spent
and did not deliver: a generation refused after its model call, an answer cut, a write that
broke. An answer that says « nothing of the kind » (an assist asked for an event in a mail
that holds none) is an answer, filed `answered` (ADR-263 amendment 2026-12-04).

Two conditions, both needed, per surface: at least `ALERT_CORE_OUT_OF_TURN_FAILURES_6H`
failures in six hours, AND more than `ALERT_CORE_OUT_OF_TURN_FAILURE_PERCENT` % of that
surface's runs. A surface's series are exported at zero by its first filing after a boot, so
its next failure counts; a surface whose very first run after a restart fails is read from
its second failure. The counter counts FILINGS: a run filed in several segments (a proactive
discussion files each of its model calls) is counted at each, which dilutes that surface's
share and never inflates it.

**Thresholds**: `ALERT_CORE_OUT_OF_TURN_FAILURES_6H`, `ALERT_CORE_OUT_OF_TURN_FAILURE_PERCENT`
(`infrastructure/observability/prometheus/thresholds/`).

**Production baseline** (45 days to 2026-12-04, from `agent_decisions`, 37 surfaces): one
six-hour window met both conditions — the language coach on 2026-11-24, 6 runs of 6 refused
`training_invalid_answer` (an answer bound only the JSON schema published; fixed the next
day). Two windows of the tool assists did too (6 of 14, 4 of 5), but those runs had answered
« nothing of the kind » and were misfiled as failures until 2026-12-04. News title
translation failed 2 to 11 % of its runs: a defect of its own, under the share.

**Labels**:
- `severity`: warning
- `component`: agents
- `tier`: core
- `surface`: the failing surface

---

## 🔍 Symptoms

- A feature answers with its failure message (an assist's stable refusal, a generic call
  debrief) where it used to work.
- A background product is missing: no morning briefing card, no portrait update, a call
  returned with the generic debrief.
- Dashboard 28 (effect ledger), « Runs outside the conversation that failed, by surface »:
  one surface rising; « Runs outside the conversation by surface (24h) » gives its volume.

---

## 🎯 Possible Causes

### The model answers in a shape the surface refuses
Every surface holds the model's answer to a declared shape: a structured output whose fields
or bounds the model does not keep (`structured_output_retry` then
`structured_output_all_retries_failed`), a line longer than its bubble (`world_call_failed`
`reason=world_remarks_line_length`), a portrait reading its supports cannot carry
(`journal_consolidation_invalid_output`). A slot whose model was changed in the LLM
configuration is the usual trigger: the failures start at the change.

### The model provider fails
Counted here only where a run is filed though its call produced nothing: the World's door
files every call it makes, most surfaces file only what was billed, so a call refused before
its first token leaves no row at all. [LLMAPIFailureRateHigh](LLMAPIFailureRateHigh.md) is
the alert for a failing provider; `llm_errors_by_kind` names its errors.

### A regression shipped
Every run of the surface raises the same exception since a deployment: the failures start
at the API's start time (dashboard 03, container start) and share one `error_type`.

---

## 🔧 Diagnosis

1. Why, without content — Loki, over the alert's six hours (seven days kept):
   ```logql
   {container="lia-api-prod"} |~ "structured_output_retry|structured_output_all_retries_failed|tool_assist_failed|world_call_failed|journal_consolidation_invalid_output|journal_consolidation_failed|telephony_synthesis_failed|training_answer_invalid" | json | line_format "{{.event}} {{.assist}}{{.call}}{{.call_kind}}{{.schema}} {{.reason}}{{.error_type}}{{.fields}}"
   ```
   One reason for every failure is one cause; read its first occurrence. Each line names its
   surface's part (`assist`, `call`, `call_kind`, `schema`) and why (`reason`, `error_type`,
   or the refused `fields` of a coach's answer), never the words of an answer.
2. Which runs, without content — PostgreSQL, read-only (`route` is the alert's `surface`):
   ```sql
   SELECT date_trunc('hour', started_at) AS hour, outcome, count(*)
   FROM agent_decisions
   WHERE execution_mode = 'direct'
     AND route = '<surface>'
     AND started_at > now() - interval '12 hours'
   GROUP BY 1, 2
   ORDER BY 1;
   ```
   The model calls of those runs say whether the provider answered: `token_usage_logs`
   joined on `run_id`, `status` and `failure_kind`. A failed run whose calls all succeeded
   broke after the model answered.
3. The evidence pack of the diagnostics subsystem collects the runs by surface and outcome,
   the model errors by kind, and the lines above.

---

## 🛠️ Resolution

- A refused shape after a model change: put the slot back on the model it ran on, in the LLM
  configuration (no deployment), then fix the prompt or the bound the new model does not keep.
- Provider failing: follow [LLMAPIFailureRateHigh](LLMAPIFailureRateHigh.md).
- A regression: redeploy the previous release, then fix the exception the log names.
- The logs are kept seven days: read them before they go, even when the alert has resolved.

---

## 🔗 Related

- [ChatTurnsFailing](ChatTurnsFailing.md) — the same register, for the conversation's turns
- [LLMAPIFailureRateHigh](LLMAPIFailureRateHigh.md) — most model calls failing
- [ADR-263](../../architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md) — the decision register
- [ADR-119](../../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md), amendment 2026-12-04 (b)
