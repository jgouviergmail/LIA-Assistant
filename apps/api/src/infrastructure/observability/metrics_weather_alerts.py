"""Prometheus metrics of the weather alerts (2026-11-20).

- ``weather_alerts_sweep_people_total{outcome}``: each person a sweep served, by
  what happened (evaluated, failed — a read that was asked failed —, disabled,
  nothing_watched, no_place, weather_withheld, inactive, switched_off, error).
- ``weather_alert_notifications_total{kind, outcome}``: each fact the sweep met,
  by kind (rule | official) and outcome (delivered, failed, already_notified,
  quiet_hours, changed, inactive, switched_off). A ``failed`` rise is a delivery
  problem; ``error`` sweeps a defect. Consent refusals claim and send nothing.
"""

from __future__ import annotations

from typing import Final

from prometheus_client import Counter

from src.infrastructure.observability.series_at_zero import export_at_zero

#: What a fact is: a person's own rule, or an official warning.
ALERT_KIND_RULE: Final[str] = "rule"
ALERT_KIND_OFFICIAL: Final[str] = "official"
#: How a sent fact ended.
ALERT_DELIVERED: Final[str] = "delivered"
ALERT_FAILED: Final[str] = "failed"

weather_alerts_sweep_people_total = Counter(
    "weather_alerts_sweep_people_total",
    "People a weather alerts sweep served, by outcome.",
    ["outcome"],
)

weather_alert_notifications_total = Counter(
    "weather_alert_notifications_total",
    "Weather alert facts met by a sweep, by kind and outcome.",
    ["kind", "outcome"],
)
# WeatherAlertsNotDelivered compares failures with deliveries: each series exists
# before its first fact, or a first failure reads as none and a first delivery as
# silence (ADR-119).
export_at_zero(
    weather_alert_notifications_total,
    kind=(ALERT_KIND_RULE, ALERT_KIND_OFFICIAL),
    outcome=(ALERT_DELIVERED, ALERT_FAILED),
)
