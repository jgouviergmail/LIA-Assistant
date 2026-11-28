# WeatherAlertsNotDelivered

**Severity**: warning · **Component**: weather_alerts · **Rule**: `alerts-core.yml`

## What it means

Over six hours the weather alerts sweep met facts — a person's rule (a threshold on
their places' weather) or an authority's official alert at or above their level —
claimed each one in `weather_alert_firings`, and not one reached a channel the person
finds later (the conversation archive, a push, an external channel). Each claim is
settled `failed`, and the fact is never sent again: the claim is what keeps two
sweeps from notifying it twice.

## Why it matters

A person who set a frost threshold, or asked to hear the authorities' severe
warnings, is told nothing. The weather was read and paid for.

## Diagnose

1. Grafana, dashboard **13 — Proactive / heartbeat**, row **Weather alerts**:
   `weather_alert_notifications_total` by outcome. `failed` without `delivered`
   is this alert; `already_notified` and `quiet_hours` are normal.
2. The dispatcher: the same dashboard's notification panels, and the API logs for
   `proactive_notification_dispatch_failed` (the error type is logged, never the text).
3. The sweep itself: `weather_alerts_sweep_people_total{outcome="error"}` and the
   logs `weather_alerts_sweep_person_failed` (a defect, with its traceback).
4. The firings: `SELECT status, count(*) FROM weather_alert_firings WHERE claimed_at >
   now() - interval '6 hours' GROUP BY status;` (read-only).

## Resolve

Fix the delivery path the dispatcher reports (push gateway credentials, archive
writes). The failed facts are not replayed: a weather fact is perishable, and the
next sweep notifies what is still met under a new day's key.
