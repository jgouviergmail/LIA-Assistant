# CheckpointOperationsFailing - Runbook

**Severity**: Warning
**Component**: Conversations
**Impact**: A failed save loses what its turn did for the next one; a failed load refuses the turn
**SLA Impact**: Partial — the turns of the discussions concerned fail or forget

---

## 📊 Alert Definition

**Alert Name**: `CheckpointOperationsFailing` (core tier, `alerts-core.yml` — ADR-119)

**Prometheus Expression**:
```promql
sum by (operation) (
  increase(checkpoint_errors_total{error_type!~"retired_runtime|execution_revoked"}[15m])
) > 0
```

Fires at once (`for: 0m`), one alert per operation (`save`, `load`). A discussion's state is
checkpointed to PostgreSQL after every graph step and read back when its next turn starts
(`domains/conversations/instrumented_checkpointer.py`). A save that fails loses what the turn
did for the next one — a question it asked, the plan it built; a load that fails refuses the
turn rather than start it without its history (`checkpoint_read`, ADR-378). Both are raised to
the turn, which the person reads as an error message.

Two refusals are the fence working, not the store failing, and are left out: a write of a
discussion reset or deleted meanwhile (`retired_runtime`) and a write of a run that lost its
authority (`execution_revoked`). They are counted beside the others, on dashboard 14.

Zero is the honest threshold in every environment: no threshold file. Every
`(error_type, operation)` series exists at zero from boot, so the first failure after a restart
counts.

**Production baseline** (7 days to 2026-12-04): 1,355 saves and 454 loads, none failed — the
API log holds no `checkpoint_save_failed` or `checkpoint_load_failed` line either. A save's
95th percentile is 0.39 s, its 99th at the histogram's last bucket (1 s): with the graph's
asynchronous durability a slow save delays no answer, which is why the latency is not alerted.

**Labels**:
- `operation`: save | load
- `severity`: warning
- `component`: conversations
- `tier`: core

---

## 🔍 Symptoms

- Turns failing with a generic error, often with [ChatTurnsFailing](ChatTurnsFailing.md).
- A confirmation the person answered is not found again; a discussion that forgot its last
  exchange.
- Dashboard 14 (Data Registry & Checkpoints), « Checkpoint Errors » by type and operation.

---

## 🎯 Possible Causes

The `error_type` label names it (`_checkpoint_error_type`, by type and facts, never by message):

| `error_type` | What failed |
|---|---|
| `db_connection` | PostgreSQL unreachable or the connection dropped — see [DatabaseDown](DatabaseDown.md) |
| `timeout` | A statement waited past its bound, usually behind a lock — see [DatabaseBoundReached](DatabaseBoundReached.md) |
| `permission` | The role lost a privilege on the checkpoint tables (a migration, a restore) |
| `serialization` / `deserialization` | A state value that does not survive the round trip — a type added to the state without its `to_serializable_dict` pair |
| `unknown` | Anything else: read the log line |

---

## 🔧 Diagnosis

1. The failure lines — Loki, over the alert's window:
   ```logql
   {container="lia-api-prod"} |~ "checkpoint_save_failed|checkpoint_load_failed" | json | line_format "{{.event}} {{.error_type}} {{.db_error}} {{.sqlstate}} {{.table}}"
   ```
   `db_error`, `sqlstate` and `table` come from the driver, never from a message.
2. The database's state at the same time: [PostgresConnectionsNearLimit](PostgresConnectionsNearLimit.md),
   [DatabaseBoundReached](DatabaseBoundReached.md), [DatabaseDown](DatabaseDown.md). The
   diagnostics evidence pack collects the failures by type with the connections and the bounds.
3. A `serialization` failure names the node in `node_name`: the state key that node writes
   is the one to check.

---

## 🛠️ Resolution

- Database unreachable, saturated or locked: resolve that alert first; the saves recover with
  it, and the turns that failed meanwhile can simply be asked again.
- Permission: restore the application role's grants on the checkpoint tables
  (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`).
- Serialization: a defect — the value must be stored as a dict and rebuilt on read, with a
  round-trip test over every serialized field.

---

## 🔗 Related

- [ChatTurnsFailing](ChatTurnsFailing.md) — the turns these failures end
- [DatabaseDown](DatabaseDown.md), [DatabaseBoundReached](DatabaseBoundReached.md), [PostgresConnectionsNearLimit](PostgresConnectionsNearLimit.md)
- [ADR-378](../../architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md) — the fences on a discussion's runtime
- [ADR-119](../../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md), amendment 2026-12-04 (b)
