# ChatTurnsFailing - Runbook

**Severity**: Critical
**Component**: Agents
**Impact**: People read an error message where the answer should be; routines that run unattended fail with nobody to see it
**SLA Impact**: Yes — the assistant's core function is failing

---

## 📊 Alert Definition

**Alert Name**: `ChatTurnsFailing` (core tier, `alerts-core.yml` — ADR-119)

**Prometheus Expression**:
```promql
round(sum(increase(lia_decisions_total{outcome="failed", execution_mode=~"pipeline|react|auto"}[1h])))
  >= ALERT_CORE_CHAT_TURN_FAILURES_1H
and
100 * sum(increase(lia_decisions_total{outcome="failed", execution_mode=~"pipeline|react|auto"}[1h]))
  / sum(increase(lia_decisions_total{execution_mode=~"pipeline|react|auto"}[1h]))
  > ALERT_CORE_CHAT_TURN_FAILURE_PERCENT
```

Fires at once (`for: 0m`). `lia_decisions_total` is written by the decision register
(ADR-263) once per turn segment: its `outcome` is derived from what happened, never declared
by a caller — `failed` when the turn raised, `answered` when an answer was produced,
`interrupted` when it stopped for a question or was cancelled. The rule reads the turns run in
the conversation graph, by a person or by a routine (`execution_mode` pipeline, react, or
auto before the router settled the engine). Out-of-turn runs (`direct`, `subagent`) are
background work with failure modes and alerts of their own.

Two conditions, both needed: at least `ALERT_CORE_CHAT_TURN_FAILURES_1H` failures in the hour,
AND more than `ALERT_CORE_CHAT_TURN_FAILURE_PERCENT` % of that hour's turns. The floor is on the
failures, not on the volume: an instance serving a few turns an hour never fills a volume
floor, and three failures among a hundred turns are noise where three among four are an outage.
Every series the rule reads exists at zero from boot (`effects/decision_recorder.py`), so the
first failure after a restart counts.

**Thresholds**: `ALERT_CORE_CHAT_TURN_FAILURES_1H`, `ALERT_CORE_CHAT_TURN_FAILURE_PERCENT`
(`infrastructure/observability/prometheus/thresholds/`).

**Production baseline** (90 days to 2026-12-04, from `agent_decisions`): 13 failed turns out of
about 2,500, twelve in ReAct, all in five hours. The two incidents — 2026-09-11 (5 of 13 turns
in the hour) and 2026-09-14 (4 of 6, then 2 of 3) — reached three failures within the hour with
most turns failing; no other day held more than one failure in an hour. The rule fires on
both incidents and on nothing else.

**Labels**:
- `severity`: critical
- `component`: agents
- `tier`: core

---

## 🔍 Symptoms

- The person reads a classified error message in place of an answer
  (`SSEErrorMessages.stream_error`: a provider outage, a refused key, a timeout).
- A routine's run ends without its result; the morning briefing or a scheduled action is
  missing.
- Dashboard 28 (effect ledger), « Turns by outcome »: `failed` rising.

---

## 🎯 Possible Causes

### The model provider fails
The most frequent cause: the provider is down, refuses the key, or retired the model a slot
names. [LLMAPIFailureRateHigh](LLMAPIFailureRateHigh.md) firing beside this alert confirms it.

### A regression shipped
Every turn of one shape raises the same exception since a deployment. The failures start at
the API's start time (dashboard 03, container start) and share one `error_type`.

### The conversation's state cannot be read or written
A checkpoint that fails to load refuses the turn; one that fails to save fails it.
[CheckpointOperationsFailing](CheckpointOperationsFailing.md) fires beside it;
[DatabaseDown](DatabaseDown.md) or [PostgresConnectionsNearLimit](PostgresConnectionsNearLimit.md)
when the database itself is the cause.

### A context the model's window refuses
A turn whose history and context no longer fit is replayed once compacted; refused again, it
fails (`graph_context_overflow`). Several such failures in one discussion are one person's
long conversation, not an outage — the share condition keeps them silent on a busy instance.

---

## 🔧 Diagnosis

1. Which exception — Loki, over the alert's hour:
   ```logql
   {container="lia-api-prod"} |~ "new_service_architecture_error|chat_run_producer_error|graph_stream_error|graph_context_overflow" | json | line_format "{{.event}} {{.error_type}}"
   ```
   One `error_type` for every failure is one cause; read its first occurrence.
2. Which turns, without content — PostgreSQL, read-only:
   ```sql
   SELECT date_trunc('minute', started_at) AS minute, execution_mode, source, outcome, count(*)
   FROM agent_decisions
   WHERE started_at > now() - interval '2 hours'
     AND execution_mode IN ('pipeline', 'react', 'auto')
   GROUP BY 1, 2, 3, 4
   ORDER BY 1;
   ```
3. The evidence pack of the diagnostics subsystem collects the turns by outcome and mode, the
   model errors by kind and the checkpoint failures by type, with the lines above.

---

## 🛠️ Resolution

- Provider failing: follow [LLMAPIFailureRateHigh](LLMAPIFailureRateHigh.md) — the slot's model
  can be changed in the LLM configuration without a deployment.
- A regression: redeploy the previous release, then fix the exception the log names.
- State failing: follow [CheckpointOperationsFailing](CheckpointOperationsFailing.md).
- A context overflow in one discussion: nothing to restore; the person can start a new
  discussion, and the compaction settings decide how much history a turn carries.

---

## 🔗 Related

- [LLMAPIFailureRateHigh](LLMAPIFailureRateHigh.md) — most model calls failing
- [CheckpointOperationsFailing](CheckpointOperationsFailing.md) — the conversation's state failing
- [ChatFirstAnswerSlow](AgentsTTFTViolation.md) — turns answering, but slowly
- [ADR-263](../../architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md) — the decision register
- [ADR-119](../../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md), amendment 2026-12-04 (b)
