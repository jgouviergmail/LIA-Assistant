# TunnelOriginOutagesRepeated - Runbook

**Severity**: critical
**Component**: tunnel
**Impact**: The Cloudflare tunnel keeps failing to reach the API or the web: every request in those periods failed before any origin answered.
**SLA Impact**: Yes — global availability, in bursts.

---

## 1. Alert Definition

**Alert Name**: `TunnelOriginOutagesRepeated`

**Prometheus Expression** (`alerts-core.yml.template`, group `core_tunnel_traffic`):
```promql
(lia_tunnel_origin_outages_total - lia_tunnel_origin_outages_total offset 1h)
  > ALERT_CORE_TUNNEL_OUTAGES_PER_HOUR
```
**Firing Duration**: `for: 0m`

**What a period is.** The host's `lia-tunnel-metrics` timer reads the tunnel's journal every minute and counts the requests cloudflared failed with « Unable to reach the origin service ». Failures two minutes apart or less are ONE period — the rule the daily report applies under « Origine injoignable, par periode » (one function, `outage_continues`; the exporter measures the gap between absolute instants, the report between the local minutes it prints, so they part only in the hour a clock goes back). Checked against the real journal of 2026-11-17, -18 and -19: 2, 9 and 3 periods, as the reports printed.

**What is counted.** A period that opened more than an hour before the run that reads it is not counted (`OUTAGE_COUNT_HORIZON_MINUTES`, held equal to this rule's hour by `test_tunnel_metrics_wiring_guard.py`): after a stopped timer, periods read late would page as « in the last hour »; they stay in the daily report. The difference of the counter is taken on its samples: `increase()` extrapolates to the window's edges and reads three periods as 3.05; a counter that restarts (a lost state) only goes negative, never pages.

**What a deployment does.** Each deployment recreates the API and the web, which refuse connections while they stop and boot: one period, sometimes two (2026-11-19: three deployments, three periods of 3 to 4 minutes, 156 failed requests). More than the threshold in one hour is an origin that keeps falling. A single long outage is ONE period and never reaches the threshold: `PublicEndpointDown` and `ServiceDown` watch that one.

---

## 2. Investigation

### Which origin, and why did it refuse?
```bash
ssh <prod-host>
journalctl -u cloudflared --since "-1 hour" --no-pager | grep "Unable to reach the origin"
```
- `connect: connection refused` — nothing listens on the port: the container is stopped, restarting, or still booting.
- `read: connection reset` / `EOF` — the origin accepted, then died mid-request.
- `i/o timeout` — the origin is alive but does not answer: event loop blocked, overload.

### Was it restarted or recreated?
```promql
changes(container_start_time_seconds{name=~"lia-(api|web)-prod"}[1h])   # restarts of the same container
count by (name) (count_over_time(container_start_time_seconds{name=~"lia-(api|web)-prod"}[1h]))  # >1: recreated
```
A recreation is a deployment or a `compose up`: read the deployment log. Restarts are crashes: `ContainerRestartLoop`, `OOMKillDetected`, the container's last log lines before each start.

---

## 3. Possible Causes

1. **Repeated deployments within the hour** (Medium): each opens one or two periods. Nothing to repair; group the deployments.
2. **A crash loop shorter than `ContainerRestartLoop` catches** (High): one crash every 15 minutes is four periods an hour.
3. **The host itself** (Low): memory pressure stalling the containers, Docker restarting.

---

## 4. Resolution

- Restore the falling origin (crash cause, memory, configuration refused at boot: `docker exec lia-api-prod python -m scripts.validate_settings`).
- Verify: no new « Unable to reach the origin » line in the tunnel's journal; the alert resolves an hour after the last period.
