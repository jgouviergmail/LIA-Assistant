"""Prometheus metrics for heartbeat proactive notifications.

Covers the Phase 3 last-known location cascade:
- Counter: which location source (home vs last-known) served a given
  heartbeat weather notification.
- Counter: PUT /me/last-location outcomes (accepted / throttled / forbidden).
- Counter: reverse-geocoding cache/API outcomes.

And what became of each decision: one counter whose outcomes are every way out
of ``HeartbeatProactiveTask.select_target``.
"""

from __future__ import annotations

from prometheus_client import Counter

heartbeat_decisions_total = Counter(
    "heartbeat_decisions_total",
    "Heartbeat decisions, by what woke them and what became of them. Every way "
    "out of a decision is one outcome, so the share that notified is a ratio of "
    "this one series — and a prompt or a slot's model that turns LIA silent shows "
    "as a ground that grows (the share went from 25 % to 6 % in two months on one "
    "instance with nothing to say why, 2026-12-08).",
    ["trigger", "outcome"],
    # trigger: tick | push | moment (heartbeat.models.HeartbeatTrigger)
    # outcome: heartbeat.schemas.HeartbeatOutcome — notify, the four grounds the
    #          model names (nothing_notable | low_value | already_covered |
    #          bad_timing), unspecified, and what the code decides
    #          (low_priority_withheld | source_withdrawn | no_context | inactive |
    #          failed)
)

heartbeat_weather_location_source_total = Counter(
    "heartbeat_weather_location_source_total",
    "Which location source was used for a proactive weather notification.",
    ["source"],
    # source: home | last_known
)

user_location_put_total = Counter(
    "user_location_put_total",
    "Outcomes of the PUT /auth/me/last-location endpoint.",
    ["result"],
    # result: accepted | throttled | forbidden
)

user_location_geocode_total = Counter(
    "user_location_geocode_total",
    "Reverse-geocoding outcomes for heartbeat notifications.",
    ["result"],
    # result: cache_hit | api_hit | api_error | redis_down
)


heartbeat_source_dropped_total = Counter(
    "heartbeat_source_dropped_total",
    "Context sources silently dropped from a heartbeat aggregation. A source "
    "that fails open leaves no trace in the notification itself, so the only "
    "way to notice a degraded heartbeat is this counter (health_signals was "
    "timing out on ~46% of ticks for a week before anyone looked).",
    ["source", "reason"],
    # source: health_signals
    # reason: timeout | error
)
