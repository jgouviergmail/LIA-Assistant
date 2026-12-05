# InstanceSpendCeilingReached - Runbook

**Severity**: Critical
**Component**: Billing (usage limits)
**Impact**: Every account is refused its model calls until the next UTC day, or until the ceiling is raised
**SLA Impact**: Yes for the people on the instance — by design when money explains it, by defect when it does not

---

## 📊 Alert Definition

**Alert Name**: `InstanceSpendCeilingReached` (core tier, `alerts-core.yml` — ADR-119)

**Prometheus Expression**:
```promql
sum(increase(usage_limit_check_total{result="blocked_instance_budget"}[15m])) > 0
```

The instance has ONE daily ledger for everybody (`instance_daily_budget`, one row per
UTC day, every cost family included) and a ceiling: the SMALLEST of the deployment's
bound (`INSTANCE_DAILY_BUDGET_EUR`) and the operator's setting (Settings >
Administration). With neither set there is no ceiling and this alert cannot fire.

Every platform-paid model call asks the same door first
(`UsageLimitService.instance_budget_block`, [ADR-272](../../architecture/ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md)).
It refuses in two cases, and counts both under the same verdict:

- the day's spend has reached the ceiling;
- the ledger could not be READ: the check fails closed
  (`instance_budget_unavailable`), because spending blind is the one thing a ceiling
  may not allow.

A request path tells the person; a background path skips and logs *skipped*.

**Threshold**: zero. One refusal is the pause.

**Labels**:
- `severity`: critical
- `component`: billing
- `tier`: core

---

## 🔍 Symptoms

- The chat answers that the instance is paused for the day; briefings, proactive runs
  and background writers skip their model call.
- The API log carries `instance_daily_budget_blocked` with `spent_eur`, `ceiling_eur`
  and `error_code`.
- Dashboard 16: « Usage Limit Checks (by result) » shows `blocked_instance_budget`.

---

## 🎯 Possible Causes

### The ceiling did its work
The day's spend reached it: a busy day, a routine or a proactive run spending more than
usual, or a ceiling set for fewer people than the instance now serves.

### A run spent far more than it should
One account, one routine or one background job burning the day's budget: read which
runs wrote the day's cost before raising anything.

### The ledger is unreadable
`error_code = instance_budget_unavailable` and no `spent_eur`: the database refused the
read. Nothing is wrong with the money; the pause ends when the database answers.
`instance_budget_check_failed` carries the error type.

---

## 🔧 Diagnosis

1. Which case: `instance_daily_budget_blocked` in Loki (`container="lia-api-prod"`).
   A `spent_eur` at or above `ceiling_eur` is the ceiling; an `error_code` with no spend
   is the ledger.
2. The ledger of the day (read-only):
   ```sql
   SELECT utc_day, spent_cost_eur, run_count
   FROM instance_daily_budget
   ORDER BY utc_day DESC
   LIMIT 7;
   ```
   A day far above the others is the second cause.
3. Who spent it: dashboard 05 (« Cost by Model (24h) », « Cost by Node (24h) ») and the
   usage page of the administration, sorted by cost.
4. For the unreadable ledger: [DatabaseDown](DatabaseDown.md),
   [PostgresConnectionsNearLimit](PostgresConnectionsNearLimit.md),
   [DatabaseBoundReached](DatabaseBoundReached.md).

---

## 🛠️ Resolution

- Waiting is a valid answer: the ledger starts again at 00:00 UTC.
- Raising the ceiling: the effective value is the SMALLEST of the two. The operator's
  setting can be raised from the administration up to the deployment's bound; past it,
  `INSTANCE_DAILY_BUDGET_EUR` must change and the API be restarted.
- A runaway run: stop it (disable the routine, block the account from the
  administration) BEFORE raising the ceiling, or the raise is spent the same way.
- Never bypass the door: a path that calls a model without asking it is the defect the
  ceiling exists to prevent
  (`apps/api/tests/unit/infrastructure/llm/test_every_spend_site_is_bounded.py`).

---

## 🔗 Related

- [ADR-272](../../architecture/ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md) — every platform-paid token answers to both ceilings
- [ADR-119](../../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md), amendment 2026-12-04
