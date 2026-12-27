# BackupStale - Runbook

**Severity**: Critical
**Component**: Backup
**Impact**: A restore would lose everything written since the last good dump, or would give an empty database
**SLA Impact**: No — nobody is affected until a restore is needed

---

## Alert Definition

**Alert Name**: `BackupStale` (core tier, `alerts-core.yml` — ADR-119, amendment 2026-12-26)

Three problems, told apart by the label `problem`:

| `problem` | What is read | Meaning |
|---|---|---|
| `age` | `time() - max(lia_backup_last_success_timestamp_seconds)` | The last successful dump is older than `ALERT_CORE_BACKUP_STALE_SECONDS` |
| `size` | `min(lia_backup_last_size_bytes)` | The last dump weighs less than `ALERT_CORE_BACKUP_MIN_BYTES`: it finished and holds no data |
| `never` | the sidecar's age, when no record exists | The sidecar has run longer than the same delay without recording one success |

`for: 10m`. Values: `infrastructure/observability/prometheus/thresholds/*.env`.

**The chain it reads.** After each successful dump, the sidecar's own hook
(`infrastructure/observability/backup/90-lia-backup-metrics`, mounted as
`/hooks/90-lia-backup-metrics`) writes the instant and the weight in the volume
`backup_metrics`; node-exporter serves the file (textfile collector). The hook never fails
the backup: when it cannot write, the former record grows old and this alert reads it.

**Why beside `BackupFailed`.** That one reads the sidecar's health page, which holds the
result of the last run in memory: a restart forgets a failure, a schedule that no longer
runs never fails, and an empty dump is a success.

**Labels**: `severity: critical`, `component: backup`, `tier: core`

---

## Diagnosis

```bash
# The dumps themselves: this is what a restore would use
ls -lht <POSTGRES_BACKUP_HOST_DIR>/last | head
# What the sidecar did, the hook's own lines included (lia-backup-metrics: …)
docker logs --since 48h lia-postgres-backup-prod 2>&1 | tail -40
# The record node-exporter reads
docker exec lia-postgres-backup-prod cat /backup-metrics/lia_backup.prom
# run-parts skips, in silence, a hook it may not execute
docker exec lia-postgres-backup-prod ls -l /hooks/
```

| What you see | Cause |
|---|---|
| No recent dump, errors in the log | The dump fails: [BackupFailed](BackupFailed.md) lists the causes |
| No recent dump, no line in the log | The schedule does not run: `POSTGRES_BACKUP_SCHEDULE`, or the container started with another one |
| A recent and heavy dump, an old record | The hook did not write: its line says why, or the file is not executable |
| `never`, and dumps are there | The hook has never run: not executable, or not mounted |
| A tiny dump | `POSTGRES_DB` names an empty database, or the tables are excluded by `POSTGRES_BACKUP_EXTRA_OPTS` |

---

## Resolution

```bash
# A dump now, without waiting for the schedule; the hook runs after it
docker exec lia-postgres-backup-prod /backup.sh
```

- The hook is not executable: `chmod 755
  infrastructure/observability/backup/90-lia-backup-metrics` in the deployed directory, then
  recreate the sidecar. `prepare-prod.ps1` sets this bit in each bundle.
- **The instance dumps less often than daily, on purpose**: raise
  `ALERT_CORE_BACKUP_STALE_SECONDS` above that interval in `thresholds/production.env`,
  render (`./prepare_config.sh production`) and deploy.
- After any real gap, check that a dump can be restored:
  [DATABASE_BACKUP_RESTORE](../DATABASE_BACKUP_RESTORE.md).

---

## Verification

The age falls back to a few minutes after a manual dump, and the alert resolves.

---

## Related

- [BackupFailed](BackupFailed.md) — the last run failed, or the sidecar is down
- [ADR-109](../../architecture/ADR-109-PostgreSQL-Backup-Strategy.md)
