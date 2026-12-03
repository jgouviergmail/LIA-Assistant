# Weather alerts

A person's thresholds on the weather of their places, and the authorities' warnings,
notified by a deterministic sweep — no model is called anywhere. The decision and its
reasons: [ADR-397](../architecture/ADR-397-Weather-Alerts-Are-Deterministic-Claimed-And-Bounded.md).

## What is stored

| Table | One row per | Holds |
|---|---|---|
| `weather_alert_preferences` | person (created at the first change; the defaults apply before) | the switch, the official level notified from (`off` … `extreme`), the notification hours |
| `weather_alert_rules` | rule | name, measure, `gte` / `lte`, threshold, `now` / `next_24h`, place (`all`, `position`, `home`), severity (`info`, `warning`, `critical`), enabled |
| `weather_alert_firings` | fact said | the dedup key (unique per person), what met it, the status `claimed` → `delivered` / `failed` |

[`vocabulary.py`](../../apps/api/src/domains/weather_alerts/vocabulary.py) is the one
table of measures, units and bounds (`METRIC_SPECS`, checked at boot), the presets of the
settings, and the comparison symbols. The overview publishes the bounds, the rule ceiling
(`WEATHER_ALERTS_MAX_RULES`) and the name length, so the form refuses what the server
would ([ADR-184](../architecture/ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md)).

## The sweep

```mermaid
flowchart LR
    S[Scheduler leader, jittered interval] --> P[Accounts with the switch on, page by page]
    P --> O[Open: person, places, client]
    O --> R[Read each place: now, the next hours, official alerts]
    R --> E[Evaluate rules and official level]
    E --> H{Inside the hours, or critical / extreme?}
    H -- no --> W[Wait for the next sweep]
    H -- yes --> C[Claim the fact: ON CONFLICT DO NOTHING]
    C -- already claimed --> X[Nothing sent]
    C -- claimed --> N[send_proactive_notification]
    N --> T[Settle from durably_delivered, through a cancellation too]
```

- The runner is [`weather_alerts_runs.py`](../../apps/api/src/infrastructure/scheduler/weather_alerts_runs.py),
  registered by [`scheduler_weather_alerts.py`](../../apps/api/src/infrastructure/startup/scheduler_weather_alerts.py)
  at `WEATHER_ALERTS_SWEEP_INTERVAL_MINUTES`. It sits outside the domain because it files
  decisions and consultations in the agents' registers.
- A place is read once per sweep and only for what the person's rules need
  ([`place_weather.py`](../../apps/api/src/domains/weather_alerts/place_weather.py)); the
  official alerts come through `connectors/official_alerts.read_official_alerts`, whose
  `not_covered` and `unavailable` are never read as « no alert ».
- The keys ([`evaluator.py`](../../apps/api/src/domains/weather_alerts/evaluator.py)):
  `rule:{id}:{place}:{local day met}` and
  `official:{publisher}:{event}:{level}:{local start day}`. The provider's alert id changes
  at each re-issue and is never a key.
- A rule marked `critical` and an `extreme` official alert pass the hours; anything else
  outside them is not claimed and is evaluated again later.

## The API

`/api/v1/weather-alerts` ([`router.py`](../../apps/api/src/domains/weather_alerts/router.py)),
mounted where `WEATHER_ALERTS_ENABLED` is on:

| Route | Under the operator's switch |
|---|---|
| `GET ""` — the overview: preferences, rules, bounds, presets, which places are known | open |
| `PATCH /preferences`, `POST /rules`, `PATCH /rules/{id}` | refused |
| `DELETE /rules/{id}` — the history keeps what the rule notified | open |
| `GET /history` — recorded firings and delivery outcomes, with an exact filtered total | open |
| `POST /preview` — what the places' weather meets now; rate-limited, sends nothing | refused |

## The settings section and the assistant

[`WeatherAlertsSettings.tsx`](../../apps/web/src/components/settings/WeatherAlertsSettings.tsx)
in **Settings › Features**: the switch, the places, the official level, the hours, the rules
(presets, form held to the published bounds, `RowActions`, a confirmed deletion), the preview
and the history folds. Every act adopts the server's answer in place; the section re-reads
when a conversation changed the records (resource `weather_alerts`). The weather page's
official alerts end on « Set up my alerts » where the deployment mounts the feature.

## Alerts and radio

The Alerts hub includes official weather warnings and weather notification history in
its proactive filter. Opening the official warnings reads
`GET /briefing/weather/official-alerts` for the effective weather location. It shares
the weather page's accounting and official alert cache, and requests the warnings
alone. Coverage, provider failures and unread pages are visible. The history opens
separately, with a badge from the hub's aggregate and an exact paginated result from
the firing ledger. The recorded firing can be inspected even when delivery failed.

The radio can say the most severe unexpired official warning supplied with its weather
section. Weather notifications archived in the conversation, for either a personal rule
or an official warning, also reach the existing flash and personal corner. Those readers
use the radio's notification setting and private listening rules.

The assistant ([`weather_alerts.py`](../../apps/api/src/domains/agents/application/weather_alerts.py),
[conversational commands](./APPLICATION_COMMANDS.md)): `get_lia_weather_alerts_tool` reads
the overview; the switch, the level and the hours are reversible and applied directly; a rule
is created, changed or deleted through an exact before/after draft, executed under a lock
that refuses what changed meanwhile and re-checks the rule ceiling.

## Accounting, privacy, observability

- The sweep and the preview run in `out_of_turn_spend`; their Google calls are declared on
  the spend roads; both surfaces record their consultation and their decision. The sweep's
  notifications are claimed under the same authorship as its run (`scheduled`: the person
  set the rules), never as LIA's initiative (ADR-263 amendment 2026-12-03).
- The three tables are classified in the user data map and removed by the account purge
  (the deletion is logical: nothing cascades).
- `weather_alerts_sweep_people_total{outcome}` and
  `weather_alert_notifications_total{kind,outcome}` feed the proactive dashboard and the
  core alert `WeatherAlertsNotDelivered` ([runbook](../runbooks/alerts/WeatherAlertsNotDelivered.md)),
  whose evidence recipe reads both counters and the sweep's failure lines.

## Tests

- Pure: `tests/unit/domains/weather_alerts/` (evaluator, vocabulary, readings).
- Runner: `tests/unit/infrastructure/scheduler/test_weather_alerts_runs.py` (hours, claims,
  cancellation, switch).
- PostgreSQL: `tests/integration/domains/weather_alerts/` (claim once, settle once, purge,
  the assistant's drafts and conflicts).
- Browser: `apps/web/e2e/smoke/settings-weather-alerts.spec.ts` and the weather page journey.
