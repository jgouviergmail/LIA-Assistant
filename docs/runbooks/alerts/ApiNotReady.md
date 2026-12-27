# ApiNotReady - Runbook

**Severity**: Critical
**Component**: API
**Impact**: The API runs and cannot serve: people see errors or endless waits
**SLA Impact**: Yes — availability

---

## Alert Definition

**Alert Name**: `ApiNotReady` (core tier, `alerts-core.yml` — ADR-119, amendment 2026-12-26)

**Prometheus Expression**:
```promql
probe_success{job="blackbox-api"} == 0
```

`for: 3m`, longer than a restart. blackbox-exporter asks the API `GET /ready` every 30
seconds on the port people use (`http://api:8000/ready` in production, written by the
Prometheus entrypoint from `BLACKBOX_API_READY_URL`). `/ready` answers 200 only when
PostgreSQL and Redis both answer the API's own probe (`apps/api/src/api/health.py`).

`ServiceDown` cannot say this: it reads the metrics port (9091), which a thread of its own
serves. An event loop that is stuck keeps that port answering while nobody is served.

While `ServiceDown`, `DatabaseDown` or `RedisDown` fires, this alert is not mailed: they
name the cause (Alertmanager's inhibitions).

**Labels**: `severity: critical`, `component: api`, `tier: core`

---

## Diagnosis

On the production host:

```bash
curl -s -m 10 -w '\n%{http_code}\n' http://localhost:8000/ready
curl -s -m 10 -w '\n%{http_code}\n' http://localhost:8000/health
```

| `/ready` | Meaning |
|---|---|
| 503, `database` unhealthy | The API cannot reach PostgreSQL although its exporter does: the pool is spent, or the credentials or the network changed. Read `health_check_database_failed` in the API log |
| 503, `redis` unhealthy | The same for Redis: `health_check_redis_failed` |
| No answer in 10 seconds, `/health` neither | The workers are stuck: the event loop is held by a synchronous call, or every worker waits |
| 200 | It recovered, or only the prober fails: `docker logs --tail 50 lia-blackbox-exporter-prod` |

```bash
docker logs --since 15m lia-api-prod 2>&1 | grep -E 'health_check_(database|redis)_failed|database_bound_reached' | tail -20
docker stats --no-stream lia-api-prod lia-postgres-prod lia-redis-prod
```

---

## Resolution

- A dependency refuses the API: follow [DatabaseDown](DatabaseDown.md),
  [PostgresConnectionsNearLimit](PostgresConnectionsNearLimit.md) or
  [RedisConnectionPoolExhaustion](RedisConnectionPoolExhaustion.md).
- The workers are stuck: keep the log first (`docker logs --since 30m lia-api-prod >
  /tmp/api-stuck.log 2>&1`), then `docker restart lia-api-prod`. The restart frees people,
  the log is what names the call that held the loop.
- It began with a deployment: go back to the previous release.

---

## Verification

`probe_success{job="blackbox-api"}` is 1 again, and `/ready` answers 200.

---

## Related

- [ServiceDown](ServiceDown.md) — the API process itself is gone
- [PublicEndpointDown](PublicEndpointDown.md) — the path from the internet is broken
- [HighErrorRate](HighErrorRate.md) — the API answers, with errors
