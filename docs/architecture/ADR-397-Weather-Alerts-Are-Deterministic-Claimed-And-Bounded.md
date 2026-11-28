# ADR-397: Weather alerts are deterministic, claimed once, and bounded by what the person set

**Date:** 2026-11-21  
**Status:** Accepted. Implemented; proven by pure, executor and PostgreSQL integration tests,
by hermetic browser journeys of the settings section and the weather page, and by promtool
cases for its alert.

## Context

The owner's weather proof of concept (a private React page over the raw Google Weather API)
let a person set **alerts**: « tell me when it freezes », « when the gusts pass 90 km/h »,
« when the authorities issue a warning ». LIA had no equivalent:

- a **routine** with a `weather_change` condition ([ADR-322](ADR-322-One-Clock-Per-Routine.md))
  is a model turn at every run: paying a model to compare a number with a threshold is the
  spend [ADR-272](ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md) exists to refuse;
- the **heartbeat**'s weather nudges ([ADR-328](ADR-328-Heartbeat-Without-A-Daily-Quota.md))
  are chosen by a model among other sources, never on a threshold the person named;
- the official alerts the authorities publish (Google `publicAlerts:lookup`, measured on
  2026-11-20 to cover France through Météo-France) reached the chat cards and the dashboard,
  never a notification.

The same programme retired OpenWeatherMap (Google Weather is the instance's one weather
source), added the weather page (`GET /briefing/weather`), richer chat cards and wheel-zoom
maps; this record is about the alerts.

## Decision

### 1. A deterministic domain, no model anywhere

`domains/weather_alerts/` holds three tables — the person's **preferences** (switch,
official level, notification hours), their **rules** (measure, at least / at most, threshold,
now or the next 24 hours, place, severity, enabled) and the **firings** ledger — and a pure
evaluator. The measures, their unit and their bounds are ONE table (`vocabulary.METRIC_SPECS`),
checked at boot, read by the validator and published by the overview with the rule ceiling
and the name length, so the form never sends what the server refuses
([ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md)). The ready-made rules (frost, heatwave, rain
likely, strong wind, thunderstorm, clear sky) are the proof of concept's.

### 2. The places are the person's, read through the doors that already exist

A rule watches the person's **position** (when they share it and it is recent), their
**home**, or both. The readings go through the instance's keyless Google Weather client
([ADR-307](ADR-307-Keyless-Connectors-Belong-To-The-Instance.md)) and the official alerts
through `connectors/official_alerts.read_official_alerts`, the one door that says
`used | empty | not_covered | unavailable` ([ADR-292](ADR-292-Portrait-Reads-Four-Sources.md)
vocabulary): a place no service covers is never read as « no alert ». Only the measures a
person's rules need are requested.

### 3. A sweep outside the domain, jittered, leader-owned

`infrastructure/scheduler/weather_alerts_runs.py` runs the sweep at the interval the operator
sets (`WEATHER_ALERTS_SWEEP_INTERVAL_MINUTES`), with jitter, from the scheduler leader, over
the accounts whose switch is on, page by page. It lives outside the domain because it files
decisions and consultations in the agents' registers: inside, `weather_alerts` would import
`agents` and close a cycle the coupling ratchet refuses.

### 4. A fact is claimed once, settled from the delivery's own answer

Each fact has one key: `rule:{id}:{place}:{local day met}` for a rule, so the same frost is
said once a day per place; `official:{publisher}:{event}:{level}:{local start day}` for an
official alert, never the provider's id, which changes at each re-issue (measured). The
firing row is **claimed** (`ON CONFLICT DO NOTHING`) before the notification leaves and
**settled** from `NotificationResult.durably_delivered`, through a cancellation too
([ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md)): a fact already claimed
is never sent again, a delivery nobody can find is `failed`, never `delivered`.

### 5. Quiet hours like the heartbeat's, two exceptions the owner chose

Notifications arrive within the person's hours. A rule marked **critical** and an
**extreme** official alert pass them (owner decision, 2026-11-20): a red warning wakes
anyone. Outside the hours other facts are not claimed; they are evaluated again at the next
sweep inside the window.

### 6. The switch removes the acts, never the record

`PlatformCapability.WEATHER_ALERTS` guards turning the alerts on, keeping or changing a
rule and the preview; the overview, the history and a rule's deletion stay open
([ADR-280](ADR-280-Complete-Capability-Control.md)). The sweep reads the switch at call time.
The preview (« test now ») is a paid read the person asks for, rate-limited, and sends
nothing.

### 7. Every euro and every reading is declared

The sweep and the preview run inside `out_of_turn_spend`; their Google calls are declared on
the `ACCOUNTED` and `CALLER` roads; both surfaces file their consultation and their decision;
the three tables are in the user data map and the account purge (the deletion is logical,
nothing cascades). The current reading of the person's present place feeds the avatar's
weather ([ADR-294](ADR-294-A-Face-That-Never-Plays-The-Same-Twice.md)) at no extra call.

### 8. The assistant manages the same records

`get_lia_weather_alerts_tool` reads the overview; the switch, the official level and the
hours are reversible preferences applied directly, like the heartbeat's; creating, changing
or deleting a rule prepares an exact before/after draft and writes only after approval,
under a lock, refusing what changed meanwhile and re-checking the rule ceiling
([ADR-339](ADR-339-Application-Commands-With-Current-Authority-And-Secure-Continuations.md)).
The settings section re-reads when a conversation changed them.

### 9. Seen when it fails

Two counters (people served by outcome, notifications by kind and outcome), a dashboard row,
the core alert `WeatherAlertsNotDelivered` with its runbook and its evidence recipe
([ADR-266](ADR-266-Diagnosis-Evidence-At-Diagnosis-Time-And-Exact-Str-Embedding-Inputs.md)).

## Consequences

### Review amendment — 2026-11-21

Concurrent settings writes use the same account fence as assistant writes before
counting available rule slots. A partial rule update refreshes under the rule's
row lock before validating its merged metric and threshold. PostgreSQL tests
exercise two independent writers, including a competing write to the last slot.

After a provider read, notification admission reloads the active account, consent,
places, enabled rule and official level under short account/rule locks. A changed
place or rule waits for a new evaluation. Current notification hours apply at the
claim, and an expired official warning is refused. The committed claim is the
authorization point; no admission lock survives into notification delivery.
The account's display timezone uses the shared resolver and its declared fallback.
The paid preview and its rate limiter authenticate through the same detached
session door; a PostgreSQL activity probe checks that authentication holds no
transaction while weather is being read.

History rows and their exact total come from one SQL snapshot, including an offset
beyond the last row. Skipped rows are not loaded into the application. The preview
preserves non-coverage, truncation and an unrequested place: none establishes that
there are no alerts. An empty first official page retains its unread-page marker.
The settings show those limits in every locale, offer retry after a history read
failure, and retire records, drafts and pending previews on account changes.

- A person sets their thresholds in **Settings › Features › Weather alerts**, or asks LIA;
  no model is paid to compare a number.
- An instance without Google Weather has no alerts: the settings and the preview say why.
- The firings ledger grows by facts said, at most a few per person and day; it is exported
  with the account and purged with it.

## Alternatives rejected

- **A routine per rule**: a model turn per run, and a person's frost becomes a prompt.
- **Alerts computed in the browser** (the proof of concept): nothing would warn a person
  whose page is closed, and the quiet hours would be per device.
- **The provider's alert id as the key**: it changes at each re-issue; the person would be
  told the same warning several times.

## References

- [WEATHER_ALERTS.md](../technical/WEATHER_ALERTS.md) — the technical guide.
- [Runbook: WeatherAlertsNotDelivered](../runbooks/alerts/WeatherAlertsNotDelivered.md).
- [ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md),
  [ADR-280](ADR-280-Complete-Capability-Control.md),
  [ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md),
  [ADR-339](ADR-339-Application-Commands-With-Current-Authority-And-Secure-Continuations.md).
