# ADR-119: Alerting Reactivation — Minimal Viable Core over Alertmanager Email

**Status**: ✅ IMPLEMENTED (2026-07-10)
**Author**: Claude Code (Fable 5)
**Related**: `infrastructure/observability/prometheus/alerts-core.yml.template`, `infrastructure/observability/alertmanager/`, [PROMETHEUS_THRESHOLDS.md](../technical/PROMETHEUS_THRESHOLDS.md), [ADR-109 (PostgreSQL backups)](ADR_INDEX.md), `docs/runbooks/alerts/`

## Context

On 2026-01-16, Prometheus alerting was disabled entirely — `alerts.yml` removed
from `rule_files`, the `alerting:` block commented out — **without an ADR**.
The 2026-07 audit found the consequences:

- ~71 maintained alert rules (60 in `alerts.yml`, 11 in `alert_rules.yml`) and
  22 runbooks in `docs/runbooks/alerts/` were dormant. **Nobody was notified of
  any incident**; the only signal was the daily logwatch digest. DORA MTTR was
  unmeasurable.
- Alertmanager ran in development only — and even there as a zombie: Prometheus
  neither loaded alert rules nor targeted it.
- Two divergent Alertmanager config directories existed
  (`apps/api/monitoring/alertmanager/` — the one actually mounted — and an
  orphaned `infrastructure/observability/prometheus/alertmanager/`).
- **The rendered legacy thresholds are corrupted**: the 2025-11 generator
  applied blind multipliers (prod ×1.5, staging ×3, dev ×7.5) to bounded
  percentages. Production `DiskSpaceCritical` fired at **147% disk usage**
  (impossible), CPU/memory at 142.5%, error rate at 30% instead of the
  documented 5%. Re-enabling `alerts.yml` as-is would have produced an
  alerting chain that *looks* alive but can never fire on disk/CPU/memory.
- 22 one-shot migration scripts and archive files cluttered the living config
  directory.

## Decision

1. **Prometheus-evaluated rules + a dedicated Alertmanager (email), not Grafana
   unified alerting.** Alertmanager v0.27 in both compose files
   (prod limits: 128M/0.25 cpu — RPi5-scale like the other sidecars). Grafana
   alerting stays deliberately unused: it would move rule evaluation into a
   tightly-sized Grafana, has no `promtool test rules` equivalent, and would
   make Grafana a silent single point of failure for the whole chain.
2. **Email as the notification channel** (user decision). The pre-existing
   entrypoint renders the config from `ALERTMANAGER_*` env vars and
   auto-selects the email-only template when Slack/PagerDuty are unset; with
   no SMTP configured it degrades to log-only instead of crashing.
3. **A 13-alert core (`alerts-core.yml`) instead of re-enabling the 71 legacy
   rules**: ServiceDown, DatabaseDown, RedisDown, DiskSpaceCritical,
   ContainerMemoryNearLimit, ContainerRestartLoop, HighErrorRate,
   SSELatencyP95High, BackupFailed, PublicEndpointDown, CertificateExpirySoon,
   AlertmanagerDown, ObservabilityScrapeTargetMissing. Every alert annotates
   its runbook (`docs/runbooks/alerts/<Name>.md`). Thresholds are
   `ALERT_CORE_*` variables in `thresholds/{env}.env` (parameterizable = .env,
   project rule), and **descriptions reference the same template variables as
   expressions** so they can never drift apart again.
4. **blackbox-exporter** (64M/0.1 cpu) probes what no existing exporter sees:
   the backup sidecar's healthcheck webhook (`BackupFailed`) and the public
   URL end-to-end through Cloudflare edge → cloudflared tunnel → web
   (`PublicEndpointDown`, `CertificateExpirySoon`). The public target is
   injected at container start from `BLACKBOX_PUBLIC_PROBE_URL` (.env) into a
   file_sd file — the real domain never lands in the open-source repo; empty
   variable = probe disabled (dev default).
5. **Directory consolidation**: Alertmanager config unified under
   `infrastructure/observability/alertmanager/` (infra config does not belong
   to the API app); the orphaned copy deleted; the never-loaded custom alert
   files moved to `infrastructure/observability/prometheus/alerts/`; the 22
   one-shot scripts/archives deleted (recoverable from git history).

## Consequences

- Any core alert firing sends an email within ~1–5 minutes
  (`group_wait` 10s–1m + SMTP); resolution emails confirm recovery.
- The alerting chain is fully versioned and reproducible: rules are rendered
  by `prepare_config.sh`, validated by `promtool check rules` and unit-tested
  by `promtool test rules` (`tests/alerts_core_test.yml`).
- The 71 legacy rules remain available as templates but **must have their
  thresholds recalibrated before any group is re-added to `rule_files`**
  (tracked in README_PROMETHEUS_THRESHOLDS.md).
- Assumed limitation: if Alertmanager itself is down, `AlertmanagerDown` fires
  but cannot email (Alertmanager is the mailer). It is visible in the
  Prometheus UI and the logwatch digest. An external dead-man's-switch
  (e.g. healthchecks.io watchdog) is the documented future hardening.
- The SSE latency threshold (60s p95 TTFT) is set above the measured
  production baseline to detect *degradation*; it must be tightened after the
  latency-optimization work lands.

## Amendment 2026-10-18 — the digest reads what fired; a p95 needs observations

Measured on production for the report covering 2026-10-17. The alerting chain
worked end to end (31 rules healthy, no notification failure, 18 emails and 18
webhook deliveries that day), but the two consumers around it did not say so:

1. **The daily digest read no alert.** Its Docker section described the host
   at 06:25 — container states, `RestartCount`, one `docker stats` sample — so
   a demonstrator API that restarted about 2 050 times under a critical
   `ContainerRestartLoop` for six and a half hours read « Aucun redemarrage.
   Tout est stable. » (the container had been recreated since), and the
   « maximum 61 % » memory figure was one container at 06:25:30. Its tunnel
   section counted log LINES with patterns written for QUIC (two lines per
   failed request, client cancellations as errors, « requests » matching the
   failure lines, a registration pattern with its words in the wrong order).
   The digest now opens on a « Supervision LIA » section read from the systems
   that recorded the window — the alerts Prometheus fired, the chain's own
   health, the alerts active now, the incidents still open, container restarts
   and recreations, memory peaks, probe failures —, each source named when it
   cannot be read (`infrastructure/logwatch/scripts/services/lia-supervision`).
   The tunnel section counts each failed request once, by side, and reads
   traffic and HTTP codes from cloudflared's own counters. It reads the tunnel's
   journal itself (`journalctl --output=short-iso` over the report window,
   `LogFile = none`): fed through a logfile group, it received what logwatch's
   `*ApplyStdDate` makes of an ISO line — a syslog date without a year — so one
   outage of three minutes printed 27 periods, and on a day the journal stayed
   empty the whole section, « Service : failed » included, was absent. A section
   whose source recorded none of the window says « aucune mesure », and the
   share it recorded when it recorded part of it: no sample is never « no
   restart », « every probe answered » or « no alert fired ». The unit tests
   that import these extensionless scripts write no bytecode, the bundle prunes
   any, and `deploy.sh` installs the scripts' regular files only — a
   `__pycache__` left beside them made `cp` exit 1 and stopped the deployment at
   step 4/7. The consequence above (« visible in the Prometheus UI and the
   logwatch digest ») is true only from this amendment on.
2. **`SSELatencyP95High` measured nobody's wait.** Every out-of-turn run
   streamed through the chat code and fed the TTFT histogram; three morning
   routines did so with one or two observations per ten minutes, each above
   90 s, and the alert fired every morning from 2026-09-19 on. Only a turn a
   person waits for is observed now (`streaming/latency_sli.py`, declared per
   run by the out-of-turn funnel), and the rule evaluates only over
   `ALERT_CORE_SSE_TTFT_MIN_OBSERVATIONS` turns: below `1 / (1 - 0.95)`
   observations a histogram's p95 IS its slowest observation. Production's
   chat traffic peaks far below that, so on that instance the alert stays
   silent by construction — the price of a quantile that means what it says.

## Amendment 2026-10-23 — one template; severity is the urgency, the component an audience

Audit A07, measured before any change by the gate this amendment adds (each
configuration rendered by the real entrypoint in the production image, then
checked and routed by `amtool`). Point 2 of the Decision no longer holds as
written: the entrypoint no longer selects between two templates.

1. **The component routes were unreachable.** The two severity routes came
   first with `continue: false`, so every loaded alert — all of them critical
   or warning — stopped there: the agents' three warnings never reached the ML
   team; in the email-only template the budget and security receivers could not
   be reached by construction. Severity now fixes the URGENCY of the
   backend team's notification and the component adds an AUDIENCE (owner
   decision, 2026-10-22): both severity routes carry `continue: true`, and a
   team route is rendered only for an address of its own — distinct from the
   backend's, case ignored — so nobody is told the same thing twice. The
   security Slack channel is used only when it is not the critical one,
   PagerDuty pages from the critical route alone, and the PostgreSQL and Redis
   routes are gone: they addressed the backend team, which the severity route
   already reaches.
2. **One optional channel could keep Alertmanager from starting.** The full
   template was chosen as soon as Slack OR PagerDuty was set, with the other
   left empty: Alertmanager refuses an empty PagerDuty key ("missing service
   or routing key") and an empty Slack URL ("unsupported scheme"). There is
   one template now; each optional block sits between `# @begin <name>` and
   `# @end <name>` and is removed when its channel or team is not configured.
3. **A value could break the rendering.** The values were substituted by `sed`
   with `|` as delimiter: a password holding `|` stopped the entrypoint, `&`
   was replaced by the matched pattern, a `'` ended its YAML scalar. They are
   substituted literally now — `awk` reads them from `ENVIRON`, single quotes
   doubled — and a value holding a line break is refused at startup.
4. **What validates it.** `task test:alertmanager` (in `task ci` and in CI)
   renders the 14 cases of `alertmanager/tests/routing_matrix.yml` through
   `docker-entrypoint.sh --render-only` in the image `docker-compose.prod.yml`
   pins, with its mounts and no network, runs `amtool check-config`, renders
   every email template the config names with `amtool template render`
   (`check-config` parses a template without executing it, and one failing at
   render time fails its notification), routes each case's alerts with
   `amtool config routes test` and reads the rendered values back. Measured
   before the change: 12 of the 14 cases failed; after it, 4 of 4 mutants and a
   template failing only at render time are caught. A Python re-implementation
   of the rendering would have proven
   the re-implementation, not the busybox `sed`/`awk` production runs. The
   static contract it relies on (balanced blocks, placeholders both compose
   files pass, identical mounts and image, the banner printing no address —
   ADR-317) is held without Docker by `test_alertmanager_template_guard.py`.
5. **What an email-only deployment — production — sees change.** Its receivers
   are now the template's `critical` and `warning`: the same subjects, with the
   HTML bodies of `templates/email.tmpl` the multi-channel mode always used,
   where the email-only template sent Alertmanager's default body. The two
   templates no route renders any more (`email.database.html`,
   `email.redis.html`) are gone with their routes.
6. **An audience is kept only with an alert that reaches it.** No alert,
   loaded or dormant, matched the finance route (`component: llm` and a
   Budget/Cost name — the dormant budget alerts carry `component: cost`): it is
   gone with its receiver, `email.budget.html` and
   `ALERTMANAGER_FINANCE_TEAM_EMAIL`; an audience returns with the alert that
   feeds it. The security route has the same defect — no loaded alert carries
   `component: oauth`, the dormant OAuth alerts carry `component: auth` — but
   security is outside this audit: it stays as it was, routed in the matrix by
   a synthetic alert, and reported to the owner.
   `test_alertmanager_template_guard.py` holds the rule: an audience route no
   loaded alert reaches fails the build unless it is declared dormant with its
   reason, and a declared one that becomes reached must leave the declaration.

## Amendment 2026-10-28 — the journey is measured where the person waits

The server-side SLI started after the MCP preparation, so the wait before the graph was in the logs
and in no alert (spec 2026-10-21 §0ter H8). Two measurements now run beside it, without replacing
it: the chat turn's journey on the server (`streaming/journey_timing.py`, from the request to the
first useful byte, cancellation and interruption closed explicitly), and the browser's own timings
(`product_client_timing_seconds`: chat first token, dashboard first card, all cards, text — durations
only, a bounded vocabulary, panels on dashboards 01 and 26). `SSELatencyP95High` migrates to the
journey only after two weeks of observation; until then both are read side by side.

## Amendment 2026-11-10 — an alert judges what cannot be dropped, and three silences get a rule

The daily report of 2026-11-09 was read as six problems; measured on production, four were not
there, and three real silences were.

- **`ContainerMemoryNearLimit` subtracts the ACTIVE page cache.** The working set still counts file
  pages the kernel holds as active. Alloy (a 507 MB binary under a 256 MB limit) showed 98% for an
  hour and fired for 29 minutes with 122 MB of anonymous memory; its working set then fell from 233
  to 118 MB in one minute while its usage stayed at 251 MB. cAdvisor publishes
  `container_memory_total_active_file_bytes`, which joins the keep-list. An `or … * 0` fallback
  subtracts nothing when that series is missing, so the alert judges the working set as before
  rather than go silent.
- **`OOMKillDetected` reads the kernel's count** (`node_vmstat_oom_kill`), not cAdvisor's
  `container_oom_events_total`: on a 32 MB container killed on purpose the kernel counter went from
  0 to 1 and cAdvisor no longer knew the container, its cgroup having ended with its main process.
  One kill restarts one container once, which `ContainerRestartLoop` never sees.
- **`RagSourceRecoveryLoop`**: a source sync the reaper re-drives five times in six hours is a
  lease nobody returns, not a crash (ADR-262 amendment of the same day: two months unseen).
- **`AlertNotificationsFailing`** watches the human channels only. The self-diagnostics webhook
  targets the API and fails whenever the API is what is down (22 failures during the 53 minutes of
  `ServiceDown` on 2026-11-09, the e-mail leaving normally): the daily report now says so beside
  the count instead of flagging it.

What stays true and unsolved: Prometheus, Alertmanager and the host have no witness outside the
host. E-mail is the only human channel until `ALERTMANAGER_SLACK_WEBHOOK_CRITICAL` or
`ALERTMANAGER_PAGERDUTY_ROUTING_KEY` is set in `.env.prod`.

## Amendment 2026-11-13 — the disk alert watches what can fill

`DiskSpaceCritical` fired on a development host for a filesystem nothing can fill: WSL's
read-only system image, mounted ext4 and reading 100 %, while C: and D: stood at 88 %. A
read-only filesystem is full by construction, so the rule now leaves it out
(`unless node_filesystem_readonly == 1`, node-exporter's own series, scraped with no
keep-list on the `node` job). The self-diagnostics check « Host disk usage » and the alert's
evidence pack read the same exclusion (`disk_usage_percent` in
`apps/api/src/domains/diagnostics/query_catalogue.py`; a unit test holds the query and the
rule together), and the promtool suite proves both sides: a full read-only filesystem stays
silent, a full writable one that reports `readonly=0` still fires. The legacy, unloaded rule
files (`alerts.yml`, `alert_rules.yml`) are left as they are: their committed render already
differs from their template.

## Amendment 2026-11-20 — the tunnel's traffic reaches the rules

The daily report of 2026-11-19 counted 849 server errors and 156 requests the tunnel could
not deliver, while 44 rules were loaded, none in error, and nothing fired. Prometheus had
never seen the tunnel: cloudflared runs on the host (systemd), its counters listen on the
host's loopback, its failures are in the journal, and only the daily report read them, one
day late. `HighErrorRate` reads the API's own counter and cannot see the web.

Measured on production before any change: 846 of the 849 were the web answering 500 to Gmail
Pub/Sub pushes it relays to the API, all inside the switches of that day's three
deployments (the new API booting); the API itself answered 8 × 502 (a provider's status
relayed). The 156 undelivered requests fell in the same three switches, 151 of them
`connection refused`. The two « origins » the report listed (349 and 369) were every failure
per origin, 554 of the 718 being clients that went away.

- **The path.** A systemd timer on the host, `lia-tunnel-metrics` (installed by `deploy.sh`,
  step 4/7, only where `cloudflared.service` exists), runs the logwatch service script
  `cloudflared` in a second mode every minute (`--textfile`). It relays the tunnel's request
  and response counters as `lia_tunnel_requests_total` and `lia_tunnel_responses_total
  {status_code}`, writes their 5xx sum `lia_tunnel_server_errors_total` from the first run on
  (a code's own series appears with its first occurrence, which `increase()` never counts),
  and counts `lia_tunnel_origin_outages_total` from the journal — the report's own rule
  (failures two minutes apart or less are one period, `outage_continues`, applied to absolute
  instants). The journal is read after a cursor journalctl prints (`--after-cursor`,
  `--show-cursor`), and the cursor and the count are written TOGETHER in one synced file, so
  neither can advance alone; a period that opened more than an hour before the run reading it
  is not counted (the rule's hour), so a timer started again after a stop never pages on old
  outages. node-exporter's textfile collector serves the file; `lia_tunnel_source_up` says
  which source a run could not read. Proven on the production host (runs into `/tmp`, real
  journal, real counters; on the real journal of 2026-11-17, -18 and -19 the count equals the
  periods the reports printed: 2, 9, 3) and with the pinned node-exporter 1.12.1 and Prometheus
  3.15.0 (the names are ingested as written; the collector labels a file by its full path).
  systemd 257's journalctl refuses `--since` beside a cursor, so the first run places the
  cursor at the journal's end and counts nothing.
- **`TunnelServerErrorRate`** (critical): 5xx over 15 minutes above
  `ALERT_CORE_TUNNEL_5XX_PERCENT` (2 %) and at least `ALERT_CORE_TUNNEL_5XX_MIN_15M` errors —
  both origins, the web included. Left out while an origin container is younger than
  `ALERT_CORE_TUNNEL_RECREATION_GRACE_SECONDS` (1 200) and has not restarted since it was
  created (a deployment's recreation, a `compose up`): those minutes are excused for both
  origins, the tunnel's errors carrying none. A RESTART of the same container (a new value,
  looked for over `ALERT_CORE_TUNNEL_RESTART_LOOKBACK`) is never excused, and the decision
  reads the current samples, so a failed cAdvisor scrape removes a grace, never grants one (a
  first design with `offset 20m` read every stale sample as « new » — cold review). Without
  the grace the rule would have fired at each of the three deployments of 2026-11-19 and at
  nothing else.
- **`TunnelOriginOutagesRepeated`** (critical): more than `ALERT_CORE_TUNNEL_OUTAGES_PER_HOUR`
  (3) periods in an hour, counted as a difference of samples (`increase()` extrapolates three
  periods to 3.05; a reset only goes negative). A deployment opens one or two; 2026-11-18 and
  -19 never exceeded two. A single long outage is one period: `PublicEndpointDown` and
  `ServiceDown` watch it.
- **`TunnelMetricsStale`** (warning): the file stale, a source unreadable, the collector unable
  to parse it, or the file vanished after being read in the last day while node-exporter
  answers — the two rules above are blind meanwhile. A host without the tunnel never had the
  file and stays silent; the deployment says it skipped the timer there.
- **The report says what it counts**: « Par origine » now splits each origin's failures by side
  (unreachable, client gone, other) and says they are not 5xx responses.
- **The diagnosis has its evidence** (ADR-266): two catalogue queries (`tunnel_server_errors_by_code`,
  `origin_container_uptime`) and the web's log lines feed the three recipes; the timer's own
  failures are in the host's journal, which no stream reaches (said by the recipe).

`test_tunnel_metrics_wiring_guard.py` holds the path equal across the five files that name it
(unit, deployment, compose, script, rules), the exporter's horizon equal to the rule's hour and
the script parseable by the host's Python 3.13; `.gitattributes` forces LF on the units, which carry
no shebang for the bundle's LF pass to see, and the deployment installs them without a carriage
return (Pester). What stays true: a deployment still interrupts both origins for two to four
minutes (the containers are recreated, not replaced side by side); this amendment makes the
cost visible to the rules without paging on it.

## Amendment 2026-11-26 — a series an alert reads exists before its first event

`increase()` and `rate()` read the difference between two samples, and a labelled counter has
no series until its first event, which creates it WITH its value: the first sample Prometheus
reads already holds it. Measured on production on 2026-11-25: three minutes after a
deployment, six embedding refusals (HTTP 429) left three of four workers without the semantic
tool selector for six hours; `embedding_call_outcomes_total{outcome="failed"}` was first
sampled at 6, and `sum(increase(…[30m]))` read 0 for the whole hour, so
`EmbeddingOperationsFailing` (three in 30 minutes) never fired. Proven with promtool on the
pinned 3.16.0: the same six failures fire the rule when the series existed at zero, and never
when it is born with them. The audit of the 50 rules found the class everywhere a rule reads a
rare event: `SystemKnowledgeIndexationFailing`, whose failures happen only at boot, could
practically never fire; `EffectLedgerUnavailable` added two `sum(rate(…))` and an empty side
empties the sum; the « nothing happened » checks of `RecurrenceLedgerSilent`,
`WeatherAlertsNotDelivered`, `MailAnalysisModelFailing` and `PushWakeSweepStalled` read a
series born with its first event as silence. Four modules had already exported their series
at zero by hand (`password_reset_policy`, `turnstile_gate`, `drive_push`,
`heartbeat_wake_sweep`); nothing made it the rule.

- **One door**: `infrastructure/observability/series_at_zero.export_at_zero(counter,
  **vocabularies)` creates every series of the vocabularies' product at zero, idempotently.
  A series that exists at zero is read from its first event, and keeps existing across a
  restart, so an event right after the next boot reads as a rise. The four hand-written
  loops go through it, and a bare `.labels()` statement anywhere else is refused.
- **Where**: in the module that owns the vocabulary, imported at boot — by `src.main`, or by a
  startup step inside its function (ADR-123: the lifespan runs every step before it serves). A
  module imported at its first event exports too late. The vocabularies the code spelled as
  literals or comments became constants or `Literal`s beside their counter; three modules
  moved for that: `recurrence_ledger_writes_total` and its outcomes to `metrics_habits`
  (`metrics_agents` sat at its frozen size), the extraction kinds and outcomes to
  `metrics_extractions`, and `product_rollup` imports `metrics_product` at module level (the
  scheduler step imports it at boot whenever product analytics are on).
- **What only the producer can name** (a model, a node, an API, a provider and a schema) is
  exported when the producer is built (`GeminiRetrievalEmbeddings`) or first meets the label
  (the LLM callback's first accounted call of a node, the first call of a Google API, the
  first settled response of a schema, each Claude stream start). A label set whose very first
  event is the one an alert reads stays unseen; the second is seen.
- **The guard**, `apps/api/tests/unit/test_alerted_series_exported_at_zero_guard.py`, imports
  the application in a fresh interpreter, then what the startup steps import inside their
  functions, and requires — for every rule of `alerts-core.yml` that reads an API counter
  through `increase()`, `rate()` or `irate()` — a series matching each selector, every
  alternative of a literal `=~` alternation included, and every label set a producer writes
  whole as literals at a `.labels()` call the selector reads: those functions read each
  series apart, and a vocabulary written by hand drifts (the first draft of the ledger
  operations held three of the five). Two declared escapes: a series exported
  by its producer names the test that proves it, and an exemption gives its reason
  (`http_requests_total`, a sustained ratio over unbounded labels; the SSE latency histogram, a
  p95 over at least twenty observations). A stale declaration fails.

What stays true: an event before a worker's first scrape after the very first boot with this
change reads as no change (its series has no past yet), and the recording rules are not
covered (no core alert reads one).

The same day, `SemanticToolSelectorNotReady` joins the core: a gauge, `livemin`, read with no
range function, held at 0 for 30 minutes by an API worker whose tool selector the boot left
unready and whose background recovery keeps meeting refusals (ADR-163 amendment 2026-11-26).
