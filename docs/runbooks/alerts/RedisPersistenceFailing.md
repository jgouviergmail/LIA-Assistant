# RedisPersistenceFailing - Runbook

**Severity**: Critical
**Component**: Redis
**Impact**: Redis refuses every write: sign-ins, caches, rate limits and the scheduler's leadership fail
**SLA Impact**: Yes — availability

---

## Alert Definition

**Alert Name**: `RedisPersistenceFailing` (core tier, `alerts-core.yml` — ADR-119, amendment 2026-12-26)

**Prometheus Expression**:
```promql
redis_rdb_last_bgsave_status == 0 or redis_aof_last_write_status == 0
```

`for: 5m`. LIA's Redis keeps an append-only file (`--appendonly yes`) and Redis's default
snapshots. `stop-writes-on-bgsave-error` is on by default: once a snapshot fails, Redis
answers `MISCONF` to each write until one succeeds. A failed append-only write has the
same effect.

`RedisDown` stays silent: `PING` still answers.

**Labels**: `severity: critical`, `component: redis`, `tier: core`

---

## Diagnosis

`$REDIS_PASSWORD` is the value of `.env.prod`.

```bash
# Which of the two failed, and since when
docker exec lia-redis-prod redis-cli -a "$REDIS_PASSWORD" INFO persistence | \
  grep -E 'rdb_last_bgsave_status|rdb_last_save_time|aof_last_write_status|aof_last_bgrewrite_status'
# Why: Redis says it in its own log
docker logs --since 1h lia-redis-prod 2>&1 | tail -30
# The two usual causes
df -h /
free -m
```

| Redis log | Cause |
|---|---|
| `No space left on device` | The disk is full. `DiskSpaceCritical` fires beside it, or is about to |
| `Can't save in background: fork: Cannot allocate memory` | The host has no memory left for the copy, or refuses to promise it (`cat /proc/sys/vm/overcommit_memory`) |
| `Permission denied` | The volume's owner changed: a manual copy or restore of `redis_data` |

---

## Resolution

1. Remove the cause: free the disk ([DiskSpaceCritical](DiskSpaceCritical.md)), free the
   memory ([HighMemoryUsage](HighMemoryUsage.md)), or give the volume back to its owner.
2. Ask for a snapshot, which lifts the refusal as soon as it succeeds:
   ```bash
   docker exec lia-redis-prod redis-cli -a "$REDIS_PASSWORD" BGSAVE
   ```
   A refusal caused by the append-only file lifts by itself, at the first write that succeeds.
3. Do not turn `stop-writes-on-bgsave-error` off to make the errors stop: Redis would then
   accept writes that a restart loses, and nothing would say so.
4. Do not restart Redis while `aof_last_write_status` is `err`: what the file does not hold
   would be lost.

---

## Verification

Both gauges are 1 again, and the API log no longer carries `MISCONF`.

---

## Related

- [RedisDown](RedisDown.md) — Redis does not answer at all
- [DiskSpaceCritical](DiskSpaceCritical.md)
