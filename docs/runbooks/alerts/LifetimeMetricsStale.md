# LifetimeMetricsStale - Runbook

**Severity**: Warning
**Component**: Observability
**Impact**: Alerts and panels go on reading values that no longer move
**SLA Impact**: No

---

## Alert Definition

**Alert Name**: `LifetimeMetricsStale` (core tier, `alerts-core.yml` — ADR-119, amendment 2026-12-26)

**Prometheus Expression**:
```promql
(time() - max(lifetime_metrics_last_update_timestamp)) > 600
```

`for: 10m`. The threshold is `ALERT_CORE_LIFETIME_METRICS_STALE_SECONDS`.

Prometheus cannot see rows. A loop in each API worker reads them and sets the gauges
(`apps/api/src/infrastructure/observability/lifetime_metrics.py`), every
`LIFETIME_METRICS_UPDATE_INTERVAL` seconds, waiting up to five minutes after repeated
failures. The instant kept is the most recent of the workers', so this alert means that none
of them reads any more. When that happens, each gauge keeps its last value: `EffectLedgerClaimedOrphans`,
`LedgerNotaryStalled` and `TransparencyRegisterGrowth` read « nothing wrong » for ever, and
the token, cost and connection-pool panels stand still.

An API that is down has no such series: that is `ServiceDown`. While `DatabaseDown` fires,
this alert is not mailed.

**Its limit.** The instant moves when the loop reaches its end, and each reading that follows
the tokens is isolated: one that fails is logged on its own (`effect_orphans_sync_failed`,
`ledger_volume_sync_failed`, `ledger_chain_sync_failed`…) and leaves its gauges standing
without this alert.

**Labels**: `severity: warning`, `component: observability`, `tier: core`

---

## Diagnosis

```bash
docker logs --since 1h lia-api-prod 2>&1 | grep -E 'lifetime_metrics_update(_failed|r_)' | tail -20
```

| What you see | Cause |
|---|---|
| `lifetime_metrics_update_failed` over and over | The query fails: its `error_type` and traceback name it (a missing column after a deployment without its migration, a bound reached, a refused connection) |
| `lifetime_metrics_updater_cancelled` with the API still up | The loop was stopped with its worker and nothing started it again |
| Nothing at all | The loops are stuck on a wait: look for their sessions in `pg_stat_activity` (`state`, `xact_start`) |

---

## Resolution

- A missing migration: apply it (`task db:migrate` on the instance); the loops recover alone.
- Loops that are stopped or stuck: `docker restart lia-api-prod`.
- Until it is back, read the registers in the database rather than on the panels.

---

## Verification

`time() - max(lifetime_metrics_last_update_timestamp)` is back under a minute.

---

## Related

- [EffectLedgerClaimedOrphans](EffectLedgerClaimedOrphans.md), [LedgerNotaryStalled](LedgerNotaryStalled.md), [TransparencyRegisterGrowth](TransparencyRegisterGrowth.md) — the alerts it blinds
- [DatabaseBoundReached](DatabaseBoundReached.md)
