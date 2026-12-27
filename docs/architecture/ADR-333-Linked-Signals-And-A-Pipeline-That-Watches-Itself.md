# ADR-333 — The four signals link to each other, and the pipeline watches itself

**Status:** Accepted — 2026-10-03 (production observability audit after v2.4.0; owner
choices on the dashboards' default range and on their links).

**Amends:** ADR-148 (a metric nobody can see — extended to the observability pipeline's
own series), ADR-317 (log content redaction now runs on every container's line under
one label set).

**Reference:** [docs/technical/GRAFANA_DASHBOARDS.md](../technical/GRAFANA_DASHBOARDS.md),
[docs/technical/ALERTING.md](../technical/ALERTING.md),
[docs/guides/GUIDE_OBSERVABILITY.md](../guides/GUIDE_OBSERVABILITY.md).

## Context

Every finding was measured in production before it was touched:

1. **The links between signals pointed at nothing.** The logs→trace derived field
   matched `trace_id=` while the API writes JSON (0 of 200 real lines matched); the
   trace→metrics link lost its `$__tags` in provisioning; Prometheus received 19,045
   exemplars a day and stored none (no exemplar storage).
2. **One label lied.** Alloy set `job="api"` on every container's line, so a query for
   the API's logs also read Tempo, Redis, Grafana and PostgreSQL.
3. **The pipeline was blind to itself.** Loki, Alloy, Tempo and Grafana were not
   scraped: lines dropped or refused on the way to Loki left no signal.
4. **Noise hid signal.** Grafana traced itself (59 % of Tempo's spans), the API emitted
   one span per ASGI message (88 % of its spans), Tempo failed 30 polls a day on a
   retention/poller race, and dashboards opened on ranges chosen one by one.

## Decision

1. **Every signal opens the next.** A log line opens its trace (derived field on the
   JSON `trace_id`), a trace opens its logs (`{service="api"} |= <trace id>`) and its
   metrics (span metrics, `$__tags` restored), a latency point opens its trace
   (Prometheus exemplar storage, labelled `traceID` as the datasource names it). The
   Prometheus datasource declares the real scrape interval (30 s).
2. **A label says what it is.** `job` names the compose service; the content
   redaction runs under `{project="lia"}` on every container, debug lines excepted.
3. **The pipeline watches itself, cheaply.** Loki, Alloy, Tempo and Grafana are
   scraped for `up` plus a declared keep-list each (about twenty series, not nine
   thousand); `ObservabilityScrapeTargetMissing` covers them; `LogsNotDelivered` fires
   on lines dropped or refused, with its recipe, catalogue query, runbook and
   promtool tests; dashboard 16 draws the pipeline. `test_pipeline_keep_lists_guard`
   holds every series a panel reads to its keep-list.
4. **The dashboards follow one convention** (owner choice, held by
   `test_grafana_dashboard_conventions_guard`): every dashboard opens on 7 days and
   refreshes every 5 minutes, logs and traces (06) on 4 hours; one shared « LIA
   dashboards » menu links all of them (tag `lia`), each opening on its own range.
5. **A series that can fire exists from the start.** Counters a dashboard or an alert
   reads by label are exported at zero from import (the push wake outcomes), so a
   pending alert means something happened, not that nothing was ever counted.

## Consequences

- Resource ceilings follow measurements (Prometheus 768 MB after a 504/512 MB peak,
  Loki 384 MB with a 64 MB results cache).
- Grafana reads Alertmanager's alerts and silences; its provisioning directories hold
  real files, so a restart logs no provisioning error.
- Found on the way and fixed under the same rules: a sentence with nothing to
  pronounce is no longer sent to the TTS engine (billed, then refused) and a TTS
  failure is logged by its code (ADR-303); a Google SKU priced at zero is free, not
  missing; the migrations configure logging before importing the models.
- What it does not do: it adds no tracing of the browser and keeps logs and traces
  on their existing retention (7 days in production).

## Amendment 2026-10-12 — the exporters keep only what is read

Decision 3 applied to the stack's own targets. Measured on production on
2026-10-12 (memory analysis of the host): cAdvisor published 7,137 series, of
which the dashboards and rules read eight families (`container_cpu_usage_seconds_total`,
`container_last_seen`, `container_memory_usage_bytes`, `container_memory_working_set_bytes`,
`container_network_receive_bytes_total`, `container_network_transmit_bytes_total`,
`container_spec_memory_limit_bytes`, `container_start_time_seconds`); postgres-exporter
published 3,590, one per table for every `pg_stat_user_tables` column, of which four were
read (`pg_up`, `pg_settings_max_connections`, `pg_stat_database_numbackends`,
`pg_stat_database_tup_fetched`). Every other series cost Prometheus head memory and
cAdvisor CPU for nobody.

- **A keep-list per exporter job** in `prometheus.yml`, held by
  `test_pipeline_keep_lists_guard`, which now recognises an exporter's series by the
  metric-name prefix it declares (`EXPORTER_FAMILIES`): a panel selects
  `container_memory_working_set_bytes{name="lia-api-prod"}` with no `job` label, so the
  pipeline rule's `job="…"` selector could not see it. The guard also reads the
  recording rules and the product alerts, not only the core alerts.
- **cAdvisor computes only what is read**: `--docker_only=true` (no panel reads a
  systemd cgroup), `--store_container_labels=false` (18 compose labels per series,
  none read), `--housekeeping_interval=30s` under the 60 s scrape, and the per-file-system,
  block-io, per-cpu, load and perf families disabled at the source — the same flags in
  `docker-compose.prod.yml` and `docker-compose.dev.yml`.
- Measured on the dev stack after the change: the cAdvisor scrape keeps 168 samples of
  1,033 scraped and the postgres-exporter scrape 30 of 4,050; every family a panel or a
  rule reads is still served; cAdvisor's own working set fell from 586 MB to 21 MB at
  restart. On production the two jobs' 10,727 series become about 650.
- What it does not do: it touches no LIA metric (every one of those has a reader by
  the ADR-148 ratchet) and no alert; a future panel on a dropped exporter family fails
  the build with the family named, which is the whole point of the guard.

## Amendment 2026-12-03 — a dashboard is held to what it states

Decision 4 gave the dashboards one convention for their range, their refresh and
their menu. The owner then asked for every dashboard to be audited, corrected,
completed and normalised: « my control panel of every aspect of the application —
everything must be reliable, useful and complete ».

**Measured first** (34 dashboards, 938 panels, 1,072 queries, 714 metrics, on the
development stack — production was not read):

- Grafana ran every query of every panel over seven days **without one error**, and
  the panels were wrong all the same. No existing gate could see it: each checked
  that a query parses and that the series it names is declared.
- 24 panels read a metric **nothing writes**: 25 metrics whose only writer was a
  helper nobody called, or a method no production code reaches (the headline
  « Total Interrupts » of the HITL dashboard, most of the registry dashboard).
- 19 queries could not return what their title said: a division whose two sides
  carry different labels (always empty), legends naming a label absent from the
  result, counters read without `rate()`.
- 75 graphs **under-sampled**: at seven days Grafana draws a point every ten to
  thirty minutes, and a fixed `[5m]` window — or a recording rule computed over
  five minutes and read bare — shows five minutes out of each.
- A single figure ran a `range` query and kept its last non-null point: it showed a
  value several days old as if it were current.
- Three recording rules were wrong themselves (two grouped by a `provider` label
  their metric never carried, one divided vectors that cannot pair); 28 of 86 were
  read by nothing; the « 30-day » error budget re-read thirty days of every request
  series every thirty seconds, on an instance that keeps seven.
- 6 dashboards held duplicate or missing panel ids, 4 forms of datasource
  reference coexisted, 63 texts were French, 70 panels had no description, 39
  metrics reached no panel, and 93 runbook links named dashboards that no longer
  exist.

**Decision.**

1. **The conventions are code** — `scripts/observability/dashboard_lint.py`, run by
   `task lint:observability` (so by CI) and held by
   `test_grafana_dashboard_lint_guard.py`, which pins every rule on a dashboard
   that breaks it. It reads what an expression READS through a PromQL reader of its
   own (`promql.py`, compared node for node with Prometheus' parser on the whole
   corpus), and infers each result's label set from what the code declares
   (`measure_metric_coverage.metric_definitions`), from the rules and from what a
   scrape adds (`dashboard_series.py`). An exporter's labels are declared nowhere:
   an unknown label set is never judged.
2. **What a machine can decide is never done by hand** — `task dashboards:fix`
   writes the skeleton, the datasource references, the panel ids and positions
   (panels packed in drawing order, so two can no longer share cells), the query
   mode (`instant` for a single figure), the zero fallback
   (`A or on() vector(0)`: only when `A` returned nothing) and the file's
   canonical text. The check compares a file with its own repaired form.
3. **A window covers the step it is drawn on** — `[$__rate_interval]` on a graph,
   or an hour and more; a rule computed over less is read through
   `max_over_time` / `avg_over_time` over the step; a single figure states its
   horizon. The SLO dashboard computes availability from two recorded rates summed
   over the chosen window, weighted by traffic.
4. **A metric has a writer, and a rule is read as a panel is** — the 25 dead
   metrics and their five helpers are removed, `metrics_without_writer` refuses the
   class at its exact half (a metric bound to a name nothing reads back), and the
   loaded rule files pass the same reading as the panels.
5. **Every metric reaches a panel** — the coverage baseline is empty (39 → 0);
   dashboard 35 gathers accounts and security; the overview opens on the platform's
   state (alerts firing, targets down, restarts).
6. **A gauge that counts rows is set from the rows** (ADR-185 applied to a gauge) —
   five gauges named « how many spaces, documents and sources exist » were moved by
   `inc()` / `dec()` alone: they restarted from zero with every worker and went
   negative on the deletion of an older row (development showed 0 spaces for the 9
   the database held). The periodic sync now sets them from an aggregate
   (`rag_spaces/census.py`, proven on PostgreSQL) and is their ONE writer: the
   twenty-two `inc()` / `dec()` sites of the domain left on 2026-12-04, and the gauges
   are declared `mostrecent`, a mode in which `inc()` and `dec()` raise, so no event
   can move a count again. `gauges_counting_events` refuses a gauge only ever moved by
   events unless it is declared as work in flight (`IN_FLIGHT_GAUGES`, four of them).
7. **What the image showed, the repair now writes** — every query answered and the
   screen was still wrong, in ways only a screenshot gave away: the zero fallback of
   a labelled graph drawn as « Value » in its legend (kept drawn, taken out of the
   legend and the tooltip); « No data » in letters as large as a figure, and in red
   where higher is better (`0` for a count of events, `n/a` in the text colour for a
   ratio or a quantile); « p95 = 0 s » where nothing was observed (a quantile never
   falls back to zero); two events read 2.03 (a count read through `increase()`
   shows no decimal); restart marks covering the series they explain (drawn faint).
8. **What the image showed, the check now refuses** — an age computed from a stamp
   nothing wrote yet (`time() - 0`: « 56 years » on three panels), seconds drawn
   through a date unit that reads milliseconds, a « per second » unit on a count or
   on a rate multiplied into a minute, a row emptied of its panels, a dashboard the
   reference does not list.
9. **A rule whose label set changes takes a new name** — the SLO panel « P95, all
   endpoints » still drew sixty lines named « P95 »: the former per-endpoint series
   of the rule that had been made global under its old name. They would have stayed
   for the whole retention. `api:latency:overall_p95_5m`, `…overall_p99_5m` and
   `llm:latency:p95_5m_by_model` start their history at their creation.

**What it does not do.** It proves nothing on production: the read-only access was
not available in the session, and development runs one API process where
production runs four. On the development stack Grafana loaded a changed dashboard
only at its start or when asked (`task dashboards:reload`): the ten-second re-read
its provider declares picked nothing up in 45 seconds, twice — to be checked on
production after the deployment that carries this change. The methods that hosted
dead instrumentation (`PlanValidator.validate_plan`,
`DraftService.process_draft_action`, `OrchestrationService.execute_graph`,
`AgentRegistry.export_for_prompt_filtered`, two of `TokenCounterService`,
`RedisRateLimiter.get_current_usage`) were unreachable from production code and
tested: they left the next day, with what only they read (ADR-107, amendment
2026-12-04), and the rule files nothing loaded left with them (ADR-119, amendment
2026-12-04). It keeps
event counters drawn as per-second rates where they already were; counting them per
interval everywhere would change how four hundred graphs read.

## Amendment 2026-12-26 — a lost span is counted where its log line is withheld

**Measured** in production on 2026-12-26: while Tempo started after the move to the new host,
the API's OTLP exporter logged every batch it could not hand over, 39 ERROR and 49 WARNING lines
in four minutes. Tempo down is already `ObservabilityScrapeTargetMissing`'s, so those lines are
withheld (`UnreachableTraceStoreFilter` in `apps/api/src/infrastructure/observability/logging.py`,
read from the gRPC code the record carries, a refusal still logged). Withheld alone, they would
hide the one case Tempo's `up` cannot see: a Tempo answering its scrape and out of the API's
reach, its traces lost in silence.

**Decision.**

- **The exporter's result is counted**, not its words: every batch the OTLP exporter is handed
  counts its spans `exported`, or `dropped` once the exporter's retries ran out
  (`SpanExportResult.FAILURE`) or it raised (`CountedSpanExporter` in
  `apps/api/src/infrastructure/observability/tracing.py`, `trace_spans_export_total` exported at
  zero from boot, ADR-119).
- **`TracesNotDelivered`** (core, warning): spans dropped in every 5-minute window for 15 minutes
  while Tempo answers its scrape. A Tempo restart during a deployment drops a few minutes of
  spans and does not fire; Tempo down stays its scrape target's alert. Its evidence recipe reads
  the count by outcome and Tempo's own log (`trace_delivery_losses`), its runbook says where to
  look (`docs/runbooks/alerts/TracesNotDelivered.md`).
- **Dashboard 16** draws the API's side beside Tempo's: « Spans the API exported and dropped »
  next to « Spans received and refused ».

**Guards.** The promtool cases of `TracesNotDelivered` (it fires on lasting losses, not while
Tempo is down, not on a restart's burst; without its `unless`, the second case fails),
`TestTheSpansThatReachTheTraceStoreAreCounted` (`test_tracing.py`), and the zero-export guard,
which reads the alert's series at boot.

## Amendment 2026-12-26 (b) — Tempo computes the metrics Grafana asks it for

Grafana's Traces Drilldown answered « localblocks processor not found »: it draws
everything from TraceQL metrics (`{} | rate()`), which Tempo computes on the blocks of
the metrics generator's `local-blocks` processor. `tempo.yml` gave that processor its
directory (`traces_storage`) and never enabled it.

- **`local-blocks` is enabled, on every span and flushed to storage.** Reproduced and
  compared on Tempo 2.10.8, the pinned version, with this file: enabling the processor
  alone silences the error and lies twice. It keeps root and server spans only (100
  database spans out of 120 missing), and past `query_backend_after` (30 minutes) the
  query answers 200 with no series, since storage holds none of its blocks.
  `filter_server_spans: false` and `flush_to_storage: true` close both.
- **Cost.** A second copy of the spans under the same seven days. After a minute at 300 spans per
  second: 224 MB resident against 150 MB without it, measured on x86, not on the
  production host, whose container is capped at 768 MB.
- **What it does not do.** A query covers three hours at most (Tempo's default, kept);
  the traces recorded before the change have no metrics; dashboard 06 keeps reading the
  span metrics in Prometheus, which have no such limit. Tempo 3.0 removes this
  processor (grafana/tempo#6555): that upgrade has to move off it.
