# PrometheusDegraded - Runbook

**Severity**: Warning
**Component**: Observability
**Impact**: Some alerts cannot fire, or fired and reached nobody
**SLA Impact**: Indirect — the next incident may go unseen

---

## Alert Definition

**Alert Name**: `PrometheusDegraded` (core tier, `alerts-core.yml` — ADR-119, amendment 2026-12-26)

Prometheus is up and not doing its alerting job. Three faults, told apart by the label
`fault`:

| `fault` | What is read | Meaning |
|---|---|---|
| `rule_evaluation` | `increase(prometheus_rule_evaluation_failures_total[15m])` above `ALERT_CORE_PROMETHEUS_RULE_FAILURES_15M` | Rules raise an error when evaluated: they cannot fire, whatever they watch |
| `notifications_dropped` | `increase(prometheus_notifications_dropped_total[15m]) > 0` while Alertmanager was up all along | What fired was refused and reached nobody |
| `configuration` | `prometheus_config_last_reload_successful == 0` | The last reload was refused: the former rules still run |

`for: 5m`. Notifications dropped while Alertmanager was away are `AlertmanagerDown`'s: a
firing alert is sent again at each evaluation, so a restart costs nothing.

**Its limit**: a Prometheus whose every rule fails cannot evaluate this one either. The
heartbeat fails with it, and the outside monitor speaks
([AlertingHeartbeat](AlertingHeartbeat.md)).

**Labels**: `severity: warning`, `component: observability`, `tier: core`, `fault`

---

## Diagnosis

```bash
# The rules in error, with their error (loopback port, on the host)
curl -s http://localhost:9090/api/v1/rules | \
  python3 -c 'import json,sys
for g in json.load(sys.stdin)["data"]["groups"]:
    for r in g["rules"]:
        if r["health"] != "ok":
            print(g["name"], r["name"], r.get("lastError", ""))'
# Its own log: a refused configuration, a refused notification
docker logs --since 1h lia-prometheus-prod 2>&1 | grep -E 'level=(error|warn)|level=(ERROR|WARN)' | tail -20
```

| Error | Cause |
|---|---|
| `many-to-many matching not allowed`, `duplicate series` | A label set the rule did not expect: two instances of one job, a renamed container |
| `query timed out`, `context deadline exceeded` | The host is loaded; read `HighMemoryUsage` and the disk |
| `bad response status 4xx` when sending | Alertmanager refuses the alert: an invalid label or annotation |

---

## Resolution

- A wrong rule: fix `alerts-core.yml.template`, add the case that broke it to
  `tests/alerts_core_test.yml`, render, `task test:alerts`, deploy.
- A refused configuration: `docker exec lia-prometheus-prod promtool check config
  /etc/prometheus/prometheus.yml` names the line.
- A loaded host: find what loads it; the evaluation recovers by itself.

---

## Verification

Every rule is `ok` in the command above, and the alert resolves within 15 minutes.

---

## Related

- [AlertmanagerDown](AlertmanagerDown.md), [AlertNotificationsFailing](AlertNotificationsFailing.md)
- [ObservabilityScrapeTargetMissing](ContainerDown.md) — a target is gone
