# LIA Alerting Chain — Operations Guide

**Scope**: the live alerting chain reactivated by ADR-119 (2026-07): Prometheus rule evaluation → Alertmanager → email. This is the canonical operational doc; it replaces the former `README_ALERT_MANAGER2.md`, `README_PROMETHEUS_ALERTMANAGER.md` and `README_ALERTING_SMTP.md` (deleted 2026-07, recoverable from git history).

Related docs:
- Thresholds mechanism & legacy-threshold corruption: [PROMETHEUS_THRESHOLDS.md](./PROMETHEUS_THRESHOLDS.md)
- Decision record: [ADR-119](../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md)
- Per-alert incident procedures: [docs/runbooks/alerts/](../runbooks/alerts/)

---

## Architecture

```
thresholds/{env}.env ──prepare_config.sh──► alerts-core.yml   (production render, committed;
                                            alerts-core.development.yml for the dev stack)
                                                 │ rule_files
Prometheus ◄── scrape: api, postgres, redis, node, cadvisor,
    │                  alertmanager, blackbox(-api/-backup/-public),
    │                  and the pipeline itself: loki, alloy, tempo, grafana
    │                  (`up` + a keep-list each — ObservabilityScrapeTargetMissing,
    │                  LogsNotDelivered, dashboard 16; the spans the API itself
    │                  could not hand to Tempo: TracesNotDelivered)
    │ alerting: alertmanager:9093
    ▼
Alertmanager ──SMTP──► ALERTMANAGER_BACKEND_TEAM_EMAIL
    │  └──ping, every 5 min──► a monitor OUTSIDE the host, which writes when the
    │       pings stop (AlertingHeartbeat, $ALERTMANAGER_HEARTBEAT_URL; empty = none)
    ▲  └──► read by Grafana (`alertmanager` datasource): alerts and silences
    │       in its Alerting pages — Grafana evaluates no rule of its own
    └─ entrypoint renders config from ALERTMANAGER_* env vars at startup

blackbox-exporter ── probes ──► api:8000/ready (ApiNotReady — file_sd written at
                                Prometheus startup from the compose file's own address)
                              ► postgres-backup:8080 (BackupFailed)
                              ► $BLACKBOX_PUBLIC_PROBE_URL (PublicEndpointDown,
                                CertificateExpirySoon — file_sd written at
                                Prometheus startup; empty var = probe disabled)

postgres-backup ── its hook 90-lia-backup-metrics, after each successful dump
    └─► volume backup_metrics: lia_backup.prom (when, and how heavy)
        ──► node-exporter (textfile collector) ──► job `node` (BackupStale)

host (systemd) lia-tunnel-metrics.timer, every minute (only where cloudflared runs)
    └─ logwatch script `cloudflared --textfile` reads the tunnel's journal after the
       cursor it keeps with its count, then its counters (the first of
       127.0.0.1:20241-20245 that answers as cloudflared)
       ──► /var/lib/node_exporter/textfile_collector/lia_tunnel.prom
       ──► node-exporter (textfile collector) ──► job `node`
           (TunnelServerErrorRate, TunnelOriginOutagesRepeated, TunnelMetricsStale —
            ADR-119 amendment 2026-11-20; installed by deploy.sh step 4/7)
```

All components run in both compose files. Config lives in:

```
infrastructure/observability/
├── alertmanager/
│   ├── docker-entrypoint.sh                 # renders the config at startup (--render-only: the gate)
│   ├── alertmanager.yml.template            # THE template; optional blocks marked @begin/@end
│   ├── lia-webhook-{route,receiver}.fragment # LIA self-diagnostics webhook, injected when set
│   ├── tests/routing_matrix.yml             # cases of `task test:alertmanager`
│   └── templates/email.tmpl                 # HTML email templates
├── backup/90-lia-backup-metrics             # the backup sidecar's hook: date and weight of each dump
├── blackbox/blackbox.yml                    # http_2xx, and http_2xx_internal for the API's readiness
└── prometheus/
    ├── prometheus.yml                       # alerting block + scrape jobs
    ├── alerts-core.yml(.template)           # THE loaded rules (ADR-119), production render
    ├── alerts-core.development.yml          # the same rules at development's thresholds
    ├── thresholds/{env}.env                 # ALERT_CORE_* live values
    └── tests/alerts_core_test.yml           # promtool unit tests

infrastructure/logwatch/
├── scripts/services/cloudflared             # the daily report's tunnel section AND, with
│                                            # --textfile, the timer's exporter (one reading)
└── systemd/lia-tunnel-metrics.{service,timer}
```

### Rendering at startup (entrypoint)

| Condition | Rendered config |
|---|---|
| SMTP vars missing | Minimal **log-only** (alerts visible in UI, no notification) |
| SMTP set | The template, minus every block whose channel or team is not configured ← production: email only |

There is ONE template (audit A07): two used to diverge, and the email-only one
had routes no alert could reach. Each optional block sits between
`# @begin <name>` and `# @end <name>` and is removed when what it needs is
missing, so a rendered config never holds an empty Slack URL or PagerDuty key
(Alertmanager refuses to start on either — measured):

| Block | Kept when |
|---|---|
| `slack-critical` / `slack-warning` | `ALERTMANAGER_SLACK_WEBHOOK_CRITICAL` / `_WARNING` is set |
| `pagerduty` | `ALERTMANAGER_PAGERDUTY_ROUTING_KEY` is set |
| `team-ml` | the ML team's address is set and is not the backend's (case ignored) |
| `email-security` / `slack-security` | the security address is not the backend's / the security webhook is not the warnings' one |
| `team-security` | `email-security` or `slack-security` is kept |
| `heartbeat` | `ALERTMANAGER_HEARTBEAT_URL` is set |

Values reach the config literally — `&`, `|`, `\` and `'` included; a value
holding a line break is refused at startup rather than rendered. The banner
states each channel (`CONFIGURED` / `NOT CONFIGURED`) and each team (`ROUTED` /
`NOT ROUTED`), never an address, a webhook or a key (ADR-317).

## Configuration

All variables live in the root `.env` (dev) / `.env.prod` (production) and are
passed to the containers by docker-compose. Templates: section `[20]` of
`.env.example` / `.env.prod.example`, section `[11]` of `.env.min.prod`.

**Required for email notifications:**

| Variable | Example |
|---|---|
| `ALERTMANAGER_SMTP_SMARTHOST` | `smtp-relay.example.com:587` |
| `ALERTMANAGER_SMTP_FROM` | `alerts@yourdomain.com` |
| `ALERTMANAGER_SMTP_AUTH_USERNAME` / `_PASSWORD` | SMTP credentials |
| `ALERTMANAGER_BACKEND_TEAM_EMAIL` | notification recipient |

**Optional:** `ALERTMANAGER_{SECURITY,ML}_TEAM_EMAIL` (a team is told in addition to the backend, and only on an address of its own), `ALERTMANAGER_SLACK_WEBHOOK_*`, `ALERTMANAGER_PAGERDUTY_ROUTING_KEY` (each adds its channel; one left empty renders nothing), `ALERTMANAGER_HEARTBEAT_URL` (the ping URL of a monitor outside the host — the only thing that can speak when the host is off; [how to create it](../runbooks/alerts/AlertingHeartbeat.md)), `ALERTMANAGER_HOST_PORT` (default 9094), `BLACKBOX_PUBLIC_PROBE_URL` (public URL probe; leave empty in dev).

### Environment and host identity

Each compose file passes its own `OBSERVABILITY_ENVIRONMENT` to Prometheus:
`development` or `production`. Set `OBSERVABILITY_HOST` in the active `.env`
to the Docker host's name, especially when deploying from another machine.
If unset, compose uses the invoking machine's `COMPUTERNAME`, then `HOSTNAME`,
then `unknown`. For example, a workstation can use `dev-workstation` and the
production server `prod-server`.

Prometheus expands these variables in `global.external_labels` as
`environment` and `host` when sending alerts to Alertmanager. They identify
the installation independently of a scraped target's `instance` label.
Email subjects and bodies, Slack titles and messages, and PagerDuty incidents
show both labels; a missing label is shown as `unknown`. Resolved notifications
carry the same identity. Grouping and inhibition include both labels, so an
alert from one installation cannot group with or silence another's alert.

Changing these inputs requires recreating Prometheus; a configuration reload
alone cannot change its container environment. Alertmanager renders its
configuration at startup, so recreate it after changing notification templates.
Verify Prometheus's `/api/v1/status/config` and Alertmanager's received labels
after applying the change. `/api/v1/alerts` on Prometheus lists rule labels
before external labels are added, so it cannot verify the delivered identity.

**SMTP provider notes:**
- **Gmail**: `smtp.gmail.com:587`, requires an App Password (2FA enabled), ~500 mails/day limit.
- **Brevo / SendGrid / SES**: use the relay host and API-key-based credentials; prefer a dedicated sender identity so DMARC passes.
- TLS is required (`smtp_require_tls: true` in the templates).

## Routing & inhibition

Severity fixes the URGENCY of the backend team's notification; the component
adds an AUDIENCE (owner decision, 2026-10-22). Both severity routes carry
`continue: true`, so a team route still sees the alert, and every loaded alert
but one is `critical` or `warning` (`test_alerts_core_guard`): a team is told in
addition to the backend, never instead of it. The exception is
`AlertingHeartbeat` (`severity: none`), which always fires: its route comes
first and stops there, so it is mailed to nobody.

| Route | Matches | Receiver | Channels | group_wait / repeat |
|---|---|---|---|---|
| heartbeat | `alertname=AlertingHeartbeat` | `heartbeat` | the outside monitor, or nothing | 0s / 5m |
| severity | `severity=critical` | `critical` | email + Slack critical + PagerDuty | 10s / 30m |
| severity | `severity=warning` | `warning` | email + Slack warning | 1m / 2h |
| team | `component` agents, hitl, hitl_streaming | `ml-team` | email | 1m / 1h |
| team | `component=auth` | `security-team` | email and/or Slack security | 5s / 2h |

An audience is kept only with an alert that reaches it. No alert, loaded or
dormant, reached the finance route (the dormant budget alerts carry
`component: cost`), so it is gone with `ALERTMANAGER_FINANCE_TEAM_EMAIL`. The
security route waited until 2026-12-26 for a critical `component: oauth`, which
no rule has ever carried; it now receives the rules on accounts and keys
(`component: auth`: resets and sign-ups in bursts, refused OAuth callbacks and
API keys, an absent bot check), and no route is declared dormant any more.

PagerDuty pages from the critical route alone. The LIA webhook route, when
configured, comes first and observes every critical and warning alert
(`continue: true`). Resolved notifications are sent (`send_resolved: true`). Inhibition rules
pair a cause with the symptoms it explains (the list is in
`alertmanager.yml.template`, each name held to the core by
`test_alerts_core_guard`), and any critical mutes the same alert's warning.

## Validation & testing

```bash
# 1. Rendering + routing matrix: each case of alertmanager/tests/routing_matrix.yml
#    rendered by the real entrypoint in the production image (no network), then
#    `amtool check-config`, every email template it names rendered, and
#    `amtool config routes test` (audit A07; also in CI)
task test:alertmanager

# 2. Rule syntax + unit tests (thresholds pinned inside descriptions), on the
#    promtool of the image production runs: never an older one, whose PromQL
#    engine can pass a rule production evaluates differently
task test:alerts
#    and the whole configuration file, on that same image
IMAGE=$(grep -m1 -o 'prom/prometheus:[^ ]*' docker-compose.prod.yml)
docker run --rm --entrypoint promtool \
  -v "$(pwd)/infrastructure/observability/prometheus:/cfg" "$IMAGE" \
  check config /cfg/prometheus.yml

# 3. Rendered Alertmanager config (inside the running container)
docker exec lia-alertmanager-dev amtool check-config /etc/alertmanager/alertmanager.yml

# 4. Synthetic alert end-to-end (email should arrive)
docker exec lia-alertmanager-dev amtool alert add TestAlert severity=warning \
  --annotation=summary="Manual chain test" --alertmanager.url=http://localhost:9093

# 5. Real end-to-end (proven 2026-07-09, ~3m30 detection→email)
docker stop lia-redis-dev    # RedisDown fires after for:2m → [CRITICAL] email
docker start lia-redis-dev   # resolved email ~2m later
```

## Troubleshooting

| Symptom | Check |
|---|---|
| Container starts in log-only mode | `docker logs lia-alertmanager-*` — banner lists missing SMTP vars |
| SMTP 535 auth failed | Credentials/app password; some relays require the FROM to match the authenticated identity |
| Alert fires but no email | Alertmanager logs for `notify` errors; check spam and **Gmail filters** (alerts may be auto-labeled out of INBOX); verify `repeat_interval` hasn't already fired |
| The outside monitor writes, or never received a ping | [AlertingHeartbeat runbook](../runbooks/alerts/AlertingHeartbeat.md) |
| `AlertingHeartbeat` listed as active for ever | Normal: it says that the chain works |
| No alerts at all | Prometheus UI `/alerts` (rules loaded?), `/targets` (alertmanager target up?), `up{job="alertmanager"}` |
| AlertmanagerDown firing | See [AlertmanagerDown runbook](../runbooks/alerts/AlertmanagerDown.md) — this one cannot email you by definition |

## The legacy alert catalog is gone (2026-12-04)

The 2025-11 catalog — `alerts.yml`, `alert_rules.yml` and `prometheus/alerts/*.yml`,
121 alerts in all — was never wired into `rule_files` once alerting came back
(ADR-119): its rendered thresholds were impossible (percentages above 100), eight of
its `runbook_url` annotations pointed at a placeholder domain, and twenty-two of its
rules read series nothing writes. It was removed with its templates and the eighty
thresholds only it read. A file nothing loads is not a spare: it is where the next
alert gets written by mistake (it happened once, v1.25.20), and
`test_alerts_core_guard::test_no_rule_file_exists_that_prometheus_does_not_load` now
refuses one.

What it watched that the core did not, and that was worth a page, entered the core at
the core's standard — template, thresholds in the three environments, `promtool`
cases, runbook, evidence recipe:

| Alert | What it says | Was |
|---|---|---|
| `LLMAPIFailureRateHigh` | most model calls are failing | a 3 % rule nobody loaded; now the measure and the critical value of the in-app self-check |
| `PostgresConnectionsNearLimit` | the cluster is near `max_connections` | two pool-utilisation rules on a series that no longer exists |
| `InstanceSpendCeilingReached` | the instance refuses model calls | a daily-cost rule on a fixed amount; now the refusal itself |
| `HighMemoryUsage` | the host's memory is nearly spent, page cache not counted | a rule nobody loaded; now the in-app self-check's measure and degraded value, held 15 minutes |
| `ChatTurnsFailing` | conversation turns keep ending on an error | a streaming-error share on a counter almost nothing increments; now the decision register's verdict |
| `CheckpointOperationsFailing` | a discussion's state cannot be saved or read | a slow-save rule on a latency no turn waits for; now the store's failures, its two fences apart |
| `OAuthCallbacksRefused` | OAuth callbacks come back with a state the API does not hold | PKCE and state rules nobody loaded, at 5 per second; now per provider and per hour |
| `OutOfTurnRunsFailing` | one feature that works outside the conversation keeps failing | nothing: the register counted those runs with no surface; now per surface, over six hours |

The last five were calibrated the same day on production — seven days of Prometheus, ninety
of the decision register and forty-five of its out-of-turn runs, quoted beside each value in
`thresholds/production.env` (ADR-119 amendment 2026-12-04 b).

The runbooks of legacy alerts that have no successor are kept as troubleshooting
guides, each saying at its head that no alert carries its name
([the runbook index](../runbooks/README.md) lists both, rendered from the rule file).

Alertmanager's inhibitions were written for that catalog: they named alerts nothing
loaded, and the one pair whose two alerts existed compared a label one of them never
carries, so none ever silenced anything. They now pair a cause with the symptoms it
explains — `ServiceDown` → `HighErrorRate`, `ApiNotReady`; `DatabaseDown` →
`PostgresConnectionsNearLimit`, `CheckpointOperationsFailing`, `ChatTurnsFailing`,
`ApiNotReady`, `LifetimeMetricsStale`; `RedisDown` → `OAuthCallbacksRefused`, `ApiNotReady`;
`LLMAPIFailureRateHigh` → `ChatTurnsFailing` — and
`test_alerts_core_guard::TestInhibitionsNameRealAlerts` refuses a name the core does not carry.

## What the core learned to see on 2026-12-26

An audit read every loaded rule against what can go wrong, on the repository first, then against
seven days of production. Each addition answers a silence (ADR-119 amendment 2026-12-26):

| Alert | What it says | Why nothing said it |
|---|---|---|
| `ApiNotReady` | the API runs and cannot serve | `up` reads the metrics port, which a thread of its own serves |
| `RedisPersistenceFailing` | Redis refuses every write | `PING` still answers, so `RedisDown` stays silent |
| `BackupStale` | no usable dump since the expected time | the sidecar's health page forgets a failure at each restart, and calls an empty dump a success |
| `BackgroundJobFailing` | one background job keeps failing | its error counter was read by no rule |
| `ToolFamilyMissing` | the API started without a family of tools | counted at boot, read by nobody |
| `LifetimeMetricsStale` | the gauges read from the database no longer move | three alerts read those gauges, and would read « nothing wrong » for ever |
| `PrometheusDegraded` | rules in error, alerts refused, configuration refused | Prometheus answered, and nobody asked it how it was |
| `AlertingHeartbeat` | the whole chain is alive | nothing on a host can say that the host is off |

`ChatFirstAnswerSlow` replaces `SSELatencyP95High`, a p95 that needed more turns in ten minutes
than production ever sees: it counts slow answers instead.

**The values of these rules come from the code and from intervals, then were read back on seven
days of production**: only `ChatFirstAnswerSlow` would have spoken, twice, on two real slow
episodes. `BackupStale` and `ApiNotReady` read series that exist only once deployed.

A figure in an annotation is rounded: `printf "%.0f"` for a count, `"%.1f"` for a percentage.
`humanize` keeps three decimals after the point, and `increase()` extrapolates: one lock wait
reached a person as « 1.034 », then, translated, as « 1 034 »
(`test_alerts_core_guard::TestFiguresAreReadForWhatTheyAre`).

A rule added to the core uses a `runbook` annotation holding an **in-repo path**, and
`test_alerts_core_guard::test_alert_links_to_a_runbook_that_exists` fails when that
file is missing: a threshold with a dead runbook is half a control.
