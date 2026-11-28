# TunnelServerErrorRate - Runbook

**Severity**: critical
**Component**: tunnel
**Impact**: Users receive server errors (5xx) from the API or the web, as the Cloudflare tunnel delivered them — the only place both origins are counted together.
**SLA Impact**: Yes — requests fail.

---

## 1. Alert Definition

**Alert Name**: `TunnelServerErrorRate`

**Prometheus Expression** (`alerts-core.yml.template`, group `core_tunnel_traffic`):
```promql
(
  sum(increase(lia_tunnel_server_errors_total[15m]))
  / sum(increase(lia_tunnel_requests_total[15m]))
) * 100 > ALERT_CORE_TUNNEL_5XX_PERCENT
and on() sum(increase(lia_tunnel_server_errors_total[15m])) >= ALERT_CORE_TUNNEL_5XX_MIN_15M
unless on() (   # an origin container younger than the grace that has not restarted
  (time() - container_start_time_seconds{name=~"lia-(api|web)-.+"}) < ALERT_CORE_TUNNEL_RECREATION_GRACE_SECONDS
  unless changes(container_start_time_seconds{name=~"lia-(api|web)-.+"}[ALERT_CORE_TUNNEL_RESTART_LOOKBACK]) > 0
)
```
**Firing Duration**: `for: 3m` — **Thresholds**: `thresholds/{environment}.env`, `ALERT_CORE_TUNNEL_*`.

**Where the series come from.** cloudflared runs on the host (systemd), outside the Prometheus network. The host's `lia-tunnel-metrics` timer runs the logwatch service script `cloudflared --textfile …` every minute: it relays the tunnel's own counters (`cloudflared_tunnel_total_requests` → `lia_tunnel_requests_total`, `cloudflared_tunnel_response_by_code` → `lia_tunnel_responses_total{status_code}`) and writes their 5xx sum, `lia_tunnel_server_errors_total`, from its first run on — a code's own series appears with its first occurrence, which `increase()` never counts. node-exporter's textfile collector serves the file (ADR-119 amendment 2026-11-20). If the timer stops, `TunnelMetricsStale` fires and this alert is blind.

**What a 5xx here is.** A response an ORIGIN answered: the API (`:8000`) or the web (`:3000`). A request the tunnel could not deliver at all is not a response: repeated short outages are `TunnelOriginOutagesRepeated`, a single long one `PublicEndpointDown` and `ServiceDown`. `HighErrorRate` reads the API's own counter and cannot see the web.

**What is left out, and why.** A deployment recreates the API and the web. While the new API boots, the web answers 500 to every request it relays to it: on 2026-11-19, 846 of the day's 849 server errors were Gmail Pub/Sub pushes relayed by the web during the three deployments' switches. While an origin container is younger than the grace AND has not restarted since it was created (a new cAdvisor series keeps one value), 5xx are left out — for both origins, since the tunnel's errors carry no origin: a deployment's first minutes are excused whatever happens in them. A container that RESTARTED (its own series, a new value) is never excused, and the decision reads the current samples, so a failed cAdvisor scrape removes the grace instead of granting one.

---

## 2. Symptoms

- Error pages or failed actions in the app; a provider push (Gmail Pub/Sub) retried by its sender.
- `lia_tunnel_server_errors_total` rising; `HighErrorRate` firing too when the API is the origin.

---

## 3. Investigation

The diagnosis evidence of this alert (`domains/diagnostics/evidence_recipes.py`) already reads the codes (`tunnel_server_errors_by_code`), the API's own rate, how long ago each origin started (`origin_container_uptime`) and the web's log lines.

### Which origin answered 5xx?
```promql
# By code, both origins
sum by (status_code) (increase(lia_tunnel_responses_total{status_code=~"5.."}[15m]))
# The API's own view, by route (empty: the web answered them)
sum by (endpoint, status) (increase(http_requests_total{status=~"5.."}[15m]))
```
```logql
# The web: a request it relays to the API and cannot deliver (ECONNREFUSED = the API is down or booting)
{container="lia-web-prod"} |= "Failed to proxy"
# The web's own server errors
{container="lia-web-prod"} |= "⨯"
```

### Was an origin restarted?
```promql
changes(container_start_time_seconds{name=~"lia-(api|web)-prod"}[30m])
```
A restart (same container) inside the window with a burst of 500s is a crash: read `ContainerRestartLoop`, `OOMKillDetected`, and the container's last logs.

### On the host
```bash
ssh <prod-host>
cat /var/lib/node_exporter/textfile_collector/lia_tunnel.prom
```

---

## 4. Possible Causes

1. **An origin returns 500** (High): an unhandled error in the API or a Next.js server error. The API's counter names the route; the web's logs name the page.
2. **The API is down or booting while the web relays to it** (High outside a deployment): restart loop, a boot that fails its readiness, a crash. The web's `Failed to proxy … ECONNREFUSED` lines say it.
3. **A provider failure retransmitted as 502** (Medium): `ConnectorAPIError` relays the provider's status; the API's counter names the route (2026-11-19: 8 × 502 on `/api/v1/workbench/mail/message/html`).

---

## 5. Resolution

- Fix the failing route or restore the origin (see `ServiceDown`, `ContainerRestartLoop`).
- A deployment whose switch outlasts `ALERT_CORE_TUNNEL_RECREATION_GRACE_SECONDS` (a slow migration) can fire this alert: read the deployment's own verdict before anything else.

### Post-Recovery Verification
- `sum(increase(lia_tunnel_server_errors_total[15m]))` back under the floor; the alert resolves.
