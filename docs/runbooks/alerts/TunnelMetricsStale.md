# TunnelMetricsStale - Runbook

**Severity**: warning
**Component**: tunnel
**Impact**: None for users. `TunnelServerErrorRate` and `TunnelOriginOutagesRepeated` are blind until it resolves.
**SLA Impact**: No.

---

## 1. Alert Definition

**Alert Name**: `TunnelMetricsStale`

**Prometheus Expression** (`alerts-core.yml.template`, group `core_tunnel_traffic`):
```promql
(time() - node_textfile_mtime_seconds{file=~".*/lia_tunnel\\.prom"}) > ALERT_CORE_TUNNEL_METRICS_STALE_SECONDS
or min by (source) (lia_tunnel_source_up) == 0
or node_textfile_scrape_error == 1
or (absent(node_textfile_mtime_seconds{file=~".*/lia_tunnel\\.prom"})
    and on() count(last_over_time(lia_tunnel_source_up[1d])) > 0
    and on() count(up{job="node"} == 1) > 0)
```
**Firing Duration**: `for: 5m`

**The chain it watches.** On the host, the systemd timer `lia-tunnel-metrics.timer` starts `lia-tunnel-metrics.service` every minute. The service runs the logwatch script `/etc/logwatch/scripts/services/cloudflared --textfile /var/lib/node_exporter/textfile_collector/lia_tunnel.prom --state-dir /var/lib/lia-tunnel-metrics`. It reads the journal after the cursor it keeps in `/var/lib/lia-tunnel-metrics/tunnel-exporter.json` (the place and the outage count, written together), then cloudflared's counters (the first of `127.0.0.1:20241`-`20245` that answers as cloudflared, or `LIA_CLOUDFLARED_METRICS_URL`). node-exporter (`--collector.textfile.directory`) serves the file; Prometheus scrapes it as job `node`. All of it is installed by `deploy.sh`, step 4/7 — only where `cloudflared.service` exists: a host without the tunnel never gets the timer and never had the file, so this rule stays silent there. A node-exporter that is down is `ObservabilityScrapeTargetMissing`'s.

---

## 2. Investigation

```bash
ssh <prod-host>
systemctl status lia-tunnel-metrics.timer lia-tunnel-metrics.service
journalctl -u lia-tunnel-metrics --since "-30 min" --no-pager   # every blind source is said there
cat /var/lib/node_exporter/textfile_collector/lia_tunnel.prom
```

| The alert says | Meaning | Repair |
|---|---|---|
| `source="counters"` | no endpoint answered as cloudflared | `systemctl status cloudflared`; the endpoint moved: set `LIA_CLOUDFLARED_METRICS_URL` in a drop-in of the service |
| `source="journal"` | journalctl failed, or printed a cursor of a shape the script does not know | `journalctl -u lia-tunnel-metrics`; to start again at the journal's end, delete `/var/lib/lia-tunnel-metrics/tunnel-exporter.json` (the outage count restarts at 0, which the hourly rule reads as a reset) |
| a file older than the threshold | the timer stopped, or a run hangs (`TimeoutStartSec`) | `sudo systemctl enable --now lia-tunnel-metrics.timer` |
| the file vanished (it was read in the last day) | the timer was removed or its directory emptied | redeploy (step 4/7 installs it where cloudflared runs) |
| `node_textfile_scrape_error` | the collector cannot read a directory or a file in it. The flag is one for all its directories: `lia_backup.prom` (the backup's own record, [BackupStale](BackupStale.md)) can raise it too | `docker logs lia-node-exporter-prod` names the file |

### Post-Recovery Verification
- `lia_tunnel_source_up` is 1 for both sources and the file's mtime moves every minute; the alert resolves.
