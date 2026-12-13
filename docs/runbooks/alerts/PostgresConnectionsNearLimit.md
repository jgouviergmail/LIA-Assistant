# PostgresConnectionsNearLimit - Runbook

**Severity**: Warning
**Component**: Database (PostgreSQL)
**Impact**: None yet — at 100 % PostgreSQL refuses every new connection and the API fails widely
**SLA Impact**: No — a warning ahead of an outage `DatabaseDown` would not see

---

## 📊 Alert Definition

**Alert Name**: `PostgresConnectionsNearLimit` (core tier, `alerts-core.yml` — ADR-119)

**Prometheus Expression**:
```promql
100 * sum(pg_stat_database_numbackends) / max(pg_settings_max_connections)
  > ALERT_CORE_POSTGRES_CONNECTIONS_PERCENT
```

Held for 10 minutes. The backends are counted over EVERY database, because
`max_connections` is the cluster's limit; both series come from postgres-exporter.

PostgreSQL answers a connection past the limit with `FATAL: sorry, too many clients
already`. The exporter keeps its own connection, so `pg_up` stays at 1 and
[DatabaseDown](DatabaseDown.md) says nothing while requests fail.

The application's own worst case is sized under the limit before it serves anything
(`infrastructure/database/connection_budget.py`): every worker's SQLAlchemy pool at
`DATABASE_POOL_SIZE + DATABASE_MAX_OVERFLOW`, plus the checkpointer and store pools at
their maximum, must fit under `DATABASE_MAX_CONNECTIONS - DATABASE_RESERVED_CONNECTIONS`.
Production refuses to boot on a profile that does not fit; development logs
`db_connection_budget_overcommit`. A count that stays above the threshold is therefore
one of two things: the pools held at their ceiling for ten minutes, or clients the
budget does not know.

**Threshold**: `ALERT_CORE_POSTGRES_CONNECTIONS_PERCENT`
(`infrastructure/observability/prometheus/thresholds/`).

**Labels**:
- `severity`: warning
- `component`: postgresql
- `tier`: core

---

## 🔍 Symptoms

- None for users below 100 %. Above it: requests failing with database errors, background
  jobs logging connection failures, a new worker unable to start.
- Dashboard 03, PostgreSQL row: « PostgreSQL connections open » climbing and staying up.

---

## 🎯 Possible Causes

### Clients outside the application's budget
A migration, a `psql` console left open, a backup, an operations run reading the database
(the Claude CLI on the host, ADR-408), a second
stack pointed at the same server. The budget reserves `DATABASE_RESERVED_CONNECTIONS`
for them and no more.

### Pools held at their ceiling
Every worker keeping its overflow open for ten minutes means requests are waiting on the
database: a slow query, a lock everyone queues behind, or sessions held across a network
call ([DatabaseBoundReached](DatabaseBoundReached.md) names those callers — ADR-304).

### Workers that were replaced without closing
A worker killed without its shutdown leaves its backends until PostgreSQL notices the
dead socket. They show as `idle` with an old `backend_start` and no live process behind.

---

## 🔧 Diagnosis

1. Who holds the connections (read-only, in the PostgreSQL container):
   ```sql
   SELECT datname, usename, application_name, state, count(*)
   FROM pg_stat_activity
   GROUP BY 1, 2, 3, 4
   ORDER BY 5 DESC;
   ```
2. Sessions sitting inside a transaction, oldest first:
   ```sql
   SELECT pid, usename, application_name, state, xact_start, state_change
   FROM pg_stat_activity
   WHERE state LIKE 'idle in transaction%'
   ORDER BY xact_start;
   ```
3. Compare the application's share with its budget: workers (`WEB_CONCURRENCY`) times the
   pool sizes above. A share at the budget's ceiling is the second cause; a total above
   it is the first or the third.
4. Read `database_bound_reached` in Loki over the same window: a bound reached beside
   this alert names the caller pinning a connection.

---

## 🛠️ Resolution

- A foreign client: close it. A leaked backend with no process behind it may be ended
  with `SELECT pg_terminate_backend(pid)`, after reading step 1 — never by pattern.
- Pools at their ceiling: fix what the sessions wait on (the slow statement, the caller
  holding a session across a wait). Raising the pool size moves the queue into
  PostgreSQL and brings the limit closer.
- Raising `max_connections` is a memory decision, not a relief: each backend holds
  private memory the kernel cannot reclaim (7 MB measured on production, 2026-09-12),
  and the PostgreSQL container's limit is sized against the persistent floor
  (`tests/unit/test_postgres_memory_floor_guard.py`, ADR-283). Change the compose
  `max_connections`, `DATABASE_MAX_CONNECTIONS` and the memory limit together.

---

## 🔗 Related

- [DatabaseDown](DatabaseDown.md) — the server unreachable
- [DatabaseBoundReached](DatabaseBoundReached.md) — a statement or a session ended by a bound
- [ADR-119](../../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md), amendment 2026-12-04
