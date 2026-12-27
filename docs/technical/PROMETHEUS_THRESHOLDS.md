# Prometheus Alert Thresholds — Environment Configuration

## Overview

Alert thresholds are **externalized per environment** and rendered into Prometheus rule files with Jinja2. Since ADR-119 (2026-07), only the **core alert set** (`alerts-core.yml`) is loaded by Prometheus; the legacy rule files are kept as recalibration material but are **not** wired into `rule_files`.

## Architecture

```
thresholds/
  ├── production.env               ← Live values (edited manually)
  ├── staging.env
  └── development.env
        ↓
alerts-core.yml.template           ← the ONE Jinja2 template (triple-chevron variables):
                                     the core alert set (ADR-119)
        ↓
prepare_config.sh [environment]    ← Renders it via render_alerts.py
        ↓
alerts-core.yml                    ← production render, committed, shipped by the
                                     deployment (docker-compose.prod.yml)
alerts-core.development.yml        ← development render, committed, mounted by
                                     docker-compose.dev.yml
                                   Each is mounted at /etc/prometheus/alerts-core.yml,
                                   the file rule_files in prometheus.yml reads.
```

## Workflow

After changing a threshold in `thresholds/{environment}.env`, or the template:

```bash
cd infrastructure/observability/prometheus
./prepare_config.sh production      # renders alerts-core.yml
./prepare_config.sh development     # renders alerts-core.development.yml
# promtool validation (see below), then commit the .env files and both renders together
```

A staging render has no stack in this repository: `./prepare_config.sh staging <output>`
writes it where you name it, never beside the loaded rules.

`render_alerts.py` uses `StrictUndefined` — a template variable missing from the
`.env` file fails the render loudly instead of producing a silent hole.

### Validation

```bash
task test:alerts   # rule syntax + alert unit tests, on the promtool of the image production runs
```

## Core thresholds (`ALERT_CORE_*`)

The `ALERT_CORE_*` block at the top of each `thresholds/*.env` file feeds
`alerts-core.yml.template`. Rules for these values:

- **They are live in production** — treat every change like a production change.
- Descriptions in the template reference the **same variables** as expressions,
  so displayed thresholds can never drift from firing thresholds.
- `ALERT_CORE_CHAT_FIRST_ANSWER_SECONDS` is set **above the measured production
  baseline** (first token p95 16–57s), not to an aspirational SLA, and **must be
  a bucket of `chat_journey_first_token_seconds`, written as the metric writes
  it** (`60.0`, never `60`): any other value names a series that does not exist,
  and `ChatFirstAnswerSlow` would read nothing
  (`test_alerts_core_guard::TestBucketBoundsExist`). The rule counts slow answers
  (`ALERT_CORE_CHAT_SLOW_ANSWERS_1H`) and their share
  (`ALERT_CORE_CHAT_SLOW_ANSWER_PERCENT`) over an hour. It replaced on 2026-12-26
  a p95 that asked for twenty turns in ten minutes, which production's chat never
  reaches: that alert could not fire there.
- `ALERT_CORE_BACKUP_STALE_SECONDS` follows `POSTGRES_BACKUP_SCHEDULE`: an
  instance that dumps less often than daily raises it above its own interval,
  renders and deploys. The two are not tied by the code: one is a schedule the
  sidecar reads, the other a threshold rendered in the repository.
- The thresholds added on 2026-12-26 (`ALERT_CORE_BACKUP_*`,
  `ALERT_CORE_PROMETHEUS_RULE_FAILURES_15M`, `ALERT_CORE_BACKGROUND_JOB_*`,
  `ALERT_CORE_LIFETIME_METRICS_STALE_SECONDS`, `ALERT_CORE_CHAT_*`) come from the
  code's own intervals. They were then **read back on production** the same day,
  over the seven days Prometheus keeps, and none had to move: ADR-119's amendment
  of 2026-12-26 lists what was measured. `ALERT_CORE_BACKUP_*` alone awaits its
  series, which the deployment of the sidecar's hook brings.
- The thresholds of `HighMemoryUsage`, `ChatTurnsFailing`,
  `OAuthCallbacksRefused` and `OutOfTurnRunsFailing` were set from a
  **production measurement** taken on 2026-12-04 — seven days of Prometheus (its
  retention), ninety days of the decision register and forty-five of its
  out-of-turn runs by surface — quoted in the comment above each value. A rule that fires
  on traffic is only as good as the baseline it was set against: re-measure
  before moving one. Development's host-memory value is higher because Docker
  Desktop's virtual machine hands its memory back late (measured the same day).
- **Each stack loads the render of its own environment** (since 2026-12-04, ADR-119
  amendment (b)): the deployment ships `alerts-core.yml`, the dev compose mounts
  `alerts-core.development.yml` in its place. Until then every stack evaluated
  production's values, so a Docker Desktop machine near full memory paged for
  `HighMemoryUsage`. `test_alerts_core_guard.py` holds each committed render equal
  to its environment's render of the template, each stack mounting its own (read
  from the compose files), and every environment's thresholds complete.

## The legacy thresholds were corrupted, and are gone (ADR-119)

The former `generate_threshold_envs.py` generator (deleted 2026-07) applied
blind multipliers (production ×1.5, staging ×3, development ×7.5) to every
baseline — **including bounded percentages**. Examples of what the `.env` files
carried until 2026-12-04:

| Variable | Rendered value | Reality |
|---|---|---|
| `ALERT_DISK_SPACE_CRITICAL_THRESHOLD` (prod) | `147.0` | disk % cannot exceed 100 — the alert could never fire |
| `ALERT_HIGH_CPU_USAGE_THRESHOLD` (prod) | `142.5` | same |
| `ALERT_HIGH_ERROR_RATE_THRESHOLD` (prod) | `30.0` | documented intent was 5% |

Nothing loaded the rules that read them. The legacy rule files, their templates
and these eighty thresholds were removed on 2026-12-04; every variable left in
`thresholds/*.env` is an `ALERT_CORE_*` one, read by the one template.

## History

- **2025-11**: thresholds externalized; one-shot migration scripts
  (`generate_threshold_envs.py`, `convert_*`, `extract_*`, `templatize_*`, …)
  lived in this directory.
- **2026-01-16**: alerting disabled entirely (never recorded in an ADR).
- **2026-07-10 (ADR-119)**: alerting re-enabled with the 14-alert core; the
  one-shot scripts and `.original/.rendered/.production` archives were deleted
  (recoverable from git history); corrupted legacy thresholds documented.
