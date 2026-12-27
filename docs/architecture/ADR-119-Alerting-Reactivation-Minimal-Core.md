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
  (e.g. healthchecks.io watchdog) is the documented future hardening
  (done: amendment 2026-12-26).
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

## Amendment 2026-12-04 — the legacy rule files leave; three blind spots enter the core

**Measured.** Nine files sat beside the core and were loaded by nothing: `alerts.yml`,
`alert_rules.yml`, four files under `alerts/`, and three templates — 121 alerts in all.
Twenty-two of them read series nothing writes (twelve before this work, ten more once three
recording rules were renamed the day before); their thresholds had been rendered by a blind
multiplier (CPU above 142.5 %, a disk fuller than 147 %); eight pointed their runbook at a
placeholder domain. Each environment's threshold file carried eighty lines only they read,
`prepare_config.sh` rendered them on every run, and `render_alerts.py --dry-run` wrote
`alerts.yml`. The consequences section of this ADR had left them « as they are », and one alert
had since been written into the wrong file (v1.25.20). The runbook index listed twenty names:
nine alerts of the core, eleven names no loaded rule carried, and none of the forty-two other
alerts that could page.

**Decided.**

1. **One rule file.** The nine files, their thresholds and the two keep-list entries only they
   read (`container_last_seen`, `pg_stat_database_tup_fetched`) are removed. `prepare_config.sh`
   and `render_alerts.py` render `alerts-core.yml` and nothing else; a dry run writes nothing.
   `test_alerts_core_guard::test_no_rule_file_exists_that_prometheus_does_not_load` refuses a
   rule file Prometheus does not load, `alerts-product.yml` excepted by declaration (prepared,
   decided under ADR-178).
2. **What they watched that the core did not was judged alert by alert, and three entered the
   core at its standard** — template, thresholds in the three environments, `promtool` cases
   that fire and that stay silent, runbook, evidence recipe, series at zero:
   - `LLMAPIFailureRateHigh` — the share of model calls failing over 30 minutes, from a floor
     of calls, held 10 minutes. It takes the name the in-app self-check `llm_failure_rate`
     already mirrored, its two counters and its critical value: an alert and a self-check
     describe one incident. Its two families are exempt from the zero export with a written
     reason (a sustained share over labels nobody can enumerate).
   - `PostgresConnectionsNearLimit` — the cluster's backends against `max_connections`, held
     10 minutes. `pg_up` stays at 1 while PostgreSQL refuses connections, so `DatabaseDown`
     never saw it. The threshold sits above what the boot-time connection budget allows the
     application to hold for long.
   - `InstanceSpendCeilingReached` — the instance refusing a model call
     (`usage_limit_check_total{result="blocked_instance_budget"}`), zero as the threshold. The
     same verdict is returned when the ledger cannot be read, so the alert also catches a pause
     no money explains. Every verdict of the counter is exported at zero.
3. **The runbook index is the rule file, rendered** (`scripts/observability/runbook_index.py`,
   in `task lint:observability`; `test_runbook_index_guard.py`): every alert that can fire with
   its severity, component, summary and runbook. A runbook no rule points at is kept as a
   troubleshooting guide and says so at its head; one a rule does point at may not.

**Not added, and why.** Each of these is a real question with no threshold a repository can
answer; they need a baseline read on production first:

- host memory — the self-check `memory_usage` raises incidents under `HighMemoryUsage`, which
  no rule carries; the core watches containers, a worker's heap and the kernel's kills;
- the share of chat turns that end in a failure, and of checkpoint saves that fail;
- OAuth callbacks refused on their state or their PKCE verifier;
- Redis memory — no `maxmemory` is configured, so there is nothing to be near.

**What this does not do.** The three thresholds were not measured on production: one is a
declared budget's margin, one the in-app check's critical value, one zero. `alerts-product.yml`
stays prepared and unloaded until its own decision.

## Amendment 2026-12-04 (b) — four alerts calibrated on production, and inhibitions that silence something

**Measured.** The four questions the morning's amendment left open for want of a baseline
were read on production the same day, read-only: seven days of Prometheus (its retention),
ninety days of the decision register (`agent_decisions`), seven days of Loki for the log
lines behind each counter, each read beside a witness event known to occur.

- **Host memory** (16 GB): median 56 %, 99th percentile 70 %, never above 70 % for ten
  minutes; one peak reached 92 % for a minute, during which the 2 GB of swap filled. No OOM
  kill. Development's host, Docker Desktop's virtual machine, held 98 % for fifteen minutes.
- **Conversation turns**: 13 failed out of about 2,500, twelve in ReAct, all in five hours.
  The two incidents (2026-09-11, 2026-09-14) reached three failures within the hour with most
  turns failing; no other day held more than one failure in an hour. Out-of-turn runs failed
  at about 2 % (88 of them a news translation that failed after its model call succeeded,
  reported to the owner, not alerted).
- **Checkpoints**: 1,355 saves and 454 loads, none failed, none in the log either.
- **OAuth**: 27 callbacks validated, none refused, none in the log either.

**Decided.**

1. **Four rules enter the core at its standard** — template, thresholds in the three
   environments, `promtool` cases that fire and that stay silent, runbook, evidence recipe,
   series at zero:
   - `HighMemoryUsage` (warning) — `MemAvailable` against `MemTotal`, above 85 % for 15
     minutes. It takes the name the self-check `memory_usage` already mirrored, its measure and
     its degraded value: one incident, whichever observer sees it first. `development.env`
     sets 99, which the dev stack loads since point 6 below.
   - `ChatTurnsFailing` (critical) — at least three turns of the conversation graph ending
     `failed` within the hour AND more than half of that hour's turns. The floor is on the
     failures, not the volume: an instance serving a few turns an hour never fills a volume
     floor. It fires on both incidents and on nothing else in ninety days.
   - `CheckpointOperationsFailing` (warning) — any checkpoint save or load failing in 15
     minutes, zero in every environment. Two refusals are the fence working and are left out:
     a write to a discussion reset meanwhile, and a write of a run that lost its authority,
     which was filed `unknown` until today and is now `execution_revoked` (ADR-378). The
     latency is not alerted: with asynchronous durability a slow save delays no answer.
   - `OAuthCallbacksRefused` (warning) — per provider, three callbacks in an hour whose state
     the API does not hold, or one state stored without its PKCE verifier.
2. **Each reads series that exist from boot**: the decision outcomes of the graph's modes
   (`effects/decision_recorder.py`), every checkpoint error type and operation
   (`instrumented_checkpointer.py`, now a declared `Literal`), every provider's validations
   (`core/oauth/flow_handler.py`, from the provider classes).
3. **Alertmanager's inhibitions pair a cause with the symptoms it explains.** Until today they
   named the legacy catalog — `PostgreSQLDown`, `ContainerDown`, `RedisConnectionsHigh`… — and
   the one pair whose two alerts existed compared a `service` label `HighErrorRate` never
   carries: none ever silenced anything. They are now `ServiceDown` → `HighErrorRate`,
   `DatabaseDown` → `PostgresConnectionsNearLimit`, `CheckpointOperationsFailing`,
   `ChatTurnsFailing`, `RedisDown` → `OAuthCallbacksRefused`, `LLMAPIFailureRateHigh` →
   `ChatTurnsFailing`, and the critical-over-warning rule;
   `test_alerts_core_guard::TestInhibitionsNameRealAlerts` refuses a name the core does not
   carry (proven against the former template: thirteen names and patterns refused).
4. **The diagnostics evidence names the container**: a per-container memory query feeds the
   recipes of `HighMemoryUsage`, `ContainerMemoryNearLimit` and `OOMKillDetected`, whose
   comment already promised it.
5. **The runs outside the graph get their surface, and a rule of their own.** A share over
   every out-of-turn surface at once would hide the one that broke, and the register's counter
   carried no surface: `lia_out_of_turn_runs_total{surface, outcome}` now counts each filing
   of a `direct` run under the route its row is filed under (37 values in 45 days of
   production, all named by the code; `unrouted` when a filer names none). Its series are
   exported at zero by a surface's first filing — the surface is only known there
   (`EXPORTED_BY_PRODUCER`). `OutOfTurnRunsFailing` (warning) fires per surface on at least
   three failures in six hours AND more than a quarter of that surface's runs. Measured on 45
   days: one window met both, the language coach's six refused answers of 2026-11-24 (its
   cause proven that day: an answer bound only the JSON schema published). Two tool-assist
   windows did too, and reading them found a defect of the register rather than of the
   assists: the seven « event from this mail » runs filed `failed` had each written 122 to 146
   tokens — an empty form, `found: false` — against 486 to 592 for the six that filled one.
   « Nothing of the kind » is an answer, filed `answered` since (ADR-263 amendment
   2026-12-04). The News title translation, failing 2 to 11 % of its runs, stays under the
   share: a defect of its own, followed by its own lot. Two panels on dashboard 28 show the
   failures by surface and the volume they are read against; the World's accounted door now
   logs which check refused an answer (`world_call_failed`, a code, never the words), so the
   next refused lot can be explained within Loki's seven days.
6. **Each stack loads the render of its own environment.** Every stack loaded the committed
   production render, so the development thresholds were read by nothing, a full Docker
   Desktop machine paged for `HighMemoryUsage` at production's 85 %, and
   `EffectLedgerClaimedOrphans` fired on development's leftover claims at production's zero.
   `./prepare_config.sh development` now renders `alerts-core.development.yml`, committed
   beside the production render and mounted by `docker-compose.dev.yml` where
   `prometheus.yml` reads the core; a run with no argument no longer writes development's
   values over the production render, and a staging render (no stack here loads one) is
   written only where it is named. `test_alerts_core_guard.py` holds each committed render
   equal to its environment's render of the template and each stack mounting its own, read
   from the compose files (proven against a mutant declaration); `task test:alerts` and the
   CI check both renders with promtool. Measured on the recreated dev Prometheus: 59 rules,
   `HighMemoryUsage` at 99, `EffectLedgerClaimedOrphans` at 5.

**Still not added.** Redis memory: no `maxmemory` is configured, so there is nothing to be
near.

## Amendment 2026-12-26 — what could not speak

The owner asked whether the rules were relevant and whether any was missing. Every rule was read
against the code that produces its series. What follows is proven by promtool, by `amtool` on the
rendered configuration, by an Alertmanager run for twenty-two minutes and by the unit guards; the
thresholds were then read back on production (« Measured on production », below).

1. **The alerting chain has a witness outside the host.** `AlertingHeartbeat` (`vector(1)`,
   `severity: none`) always fires; Alertmanager forwards it every five minutes to
   `ALERTMANAGER_HEARTBEAT_URL`, a monitor that writes when the pings stop. This closes the
   « future hardening » of the Consequences and what the 2026-11-10 amendment left unsolved. The
   body is fixed: the default one names the host, the rules and the internal addresses to a third
   party. A resolution is never sent, since it means that Prometheus went silent. Measured:
   pings at 3, 303, 603 and 903 seconds, the source stopped at 783, and none in the seven
   minutes that followed the last. With no URL,
   nothing leaves, and the banner says so. The heartbeat is no alert anywhere else: not in the
   e-mails, the incidents, the daily report, nor in the dashboards' readings of `ALERTS`, each of
   which would have shown one alert firing for ever (`test_alerts_core_guard` refuses a reader
   that does not leave it out).
2. **`SSELatencyP95High` could not fire, and is replaced.** The 2026-10-18 amendment gave it the
   floor a p95 needs, twenty turns in ten minutes, and said that production peaks at eight.
   `ChatFirstAnswerSlow` counts: at least three answers in an hour whose first word took more than
   60 seconds, and more than half of that hour's answers. It reads the journey the 2026-10-28
   amendment prepared, from the request, MCP preparation included. The bound must be a bucket of
   the histogram: `le="60"` where the metric writes `le="60.0"` reads nothing, in silence (guard).
3. **The security audience is reached.** Its route waited for a critical `component: oauth`, which
   no rule has ever carried; it now receives `component: auth`. The declaration of a dormant route
   is gone from its guard, which holds an empty list.
4. **Seven silences get a rule**, each at the core's standard:
   - `ApiNotReady` (critical): blackbox-exporter asks `GET /ready`. `up` reads the metrics port,
     served by a thread of its own, and stays at 1 while the event loop is stuck. The probe is left
     out of the HTTP metrics: counted, a failing one would read as people's 5xx and a healthy one
     would lift a quiet night above the traffic floors.
   - `RedisPersistenceFailing` (critical): after a failed save Redis answers `PING` and refuses
     every write.
   - `BackupStale` (critical): when the last dump succeeded and what it weighs, recorded by a hook
     of the sidecar and served by node-exporter. The page `BackupFailed` reads forgets a failure at
     each restart, never fails when the schedule stops, and calls an empty dump a success.
   - `BackgroundJobFailing`: errors against runs per job, over 3 hours and over 25 for the daily
     ones. The names are exported at zero, errors and durations, and an AST guard holds the list to
     the jobs that file their errors. **The others file none**: that is a debt, stated in the
     runbook.
   - `ToolFamilyMissing`: a tool module that failed to import when the API started. Its series is
     born with the failure, so its presence is read (`present_over_time`), and a guard refuses its
     export at zero.
   - `LifetimeMetricsStale`: three alerts on the registers read gauges one loop sets.
   - `PrometheusDegraded`: rules in error, alerts refused, configuration refused.
5. **Each new alert has its evidence** (ADR-266): the recipes and queries of
   `diagnostics/evidence_recipes_upkeep.py` and `query_catalogue_upkeep.py`.
6. **A figure is read for what it is.** `increase()` extrapolates and `humanize` keeps three
   decimals: one lock wait left as « 1.034 » and, once translated, was read as 1 034 of them. Every
   figure the core prints is rounded, and a guard refuses the formats that are not. The one
   exception is a size, which Prometheus scales without rounding and prints beside its unit.

**Its cost.** One HTTP request every 30 seconds inside the compose network, one HTTPS request every
five minutes to the monitor when one is configured, eight rules. No model call, no provider call.

**Not added, on purpose.** Bursts of refused password sign-ins and refused OAuth refreshes: both
need counters that do not exist, and the first a decision on what the logs may say of an account.

**What stays true.** An SMTP refusal reaches nobody in real time while e-mail is the only human
channel: the heartbeat goes on, since the chain works up to the mail.

**Measured on production** (2026-12-26, read-only, over the seven days Prometheus keeps; the host
changed on the last one):

- 69 rules loaded, none in error, and every metric they name exists, but for
  `loki_discarded_samples_total`, which Loki creates with its first refusal.
- Two rules had spoken, both on a real fault: `OutOfTurnRunsFailing` (news, one night) and
  `DatabaseBoundReached` (`lock_timeout`, two evenings in a row at the same hour). Eight e-mails
  left, no delivery failed.
- `SSELatencyP95High` never could: at most 6 turns in ten minutes, for the 20 it asked.
  `ChatFirstAnswerSlow` would have spoken twice: 13 of 46 answers came after 60 seconds.
- `PrometheusDegraded`: 3 rule failures in the week, all within five minutes, under the 5 it
  tolerates. `LifetimeMetricsStale`: the gauge reads 0 at each start, which the ten minutes of
  `for` absorb. `RedisPersistenceFailing`: both series exist and never left 1.
- `BackgroundJobFailing`: the eighteen jobs that count their runs all ran, and none filed an error.
- `HighMemoryUsage`: past 85 % for three minutes at most, under its fifteen.
- No value had to move. `BackupStale` and `ApiNotReady` read series that only a deployment brings,
  and remain to be read back.
