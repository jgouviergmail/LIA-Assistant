"""The authorities' alerts as the weather answers state them.

An alert's title, description and instructions are the AUTHORITY's words, not
LIA's: the weather registry type is classified EXTERNAL for them
(``data_registry/trust.py``), so they reach the model marked as data to
analyse. What is stated is bounded: each text at ``WEATHER_ALERT_TEXT_MAX_CHARS``
with the cut stated, never the area polygon, never the area's long list of
districts. Instants are on the person's wall clock.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from src.core.constants import WEATHER_ALERT_TEXT_MAX_CHARS
from src.domains.agents.tools.weather_fields import weather_timezone
from src.domains.connectors.clients.google_weather_alerts import PublicAlert
from src.domains.connectors.official_alerts import OfficialAlertsReading, alerts_within


def _bounded(text: str) -> tuple[str, bool]:
    if len(text) <= WEATHER_ALERT_TEXT_MAX_CHARS:
        return text, False
    return text[:WEATHER_ALERT_TEXT_MAX_CHARS].rstrip() + "…", True


def _local(epoch: int | None, zone: ZoneInfo) -> str:
    if epoch is None:
        return ""
    return datetime.fromtimestamp(epoch, zone).isoformat(timespec="minutes")


def _alert_view(alert: PublicAlert, zone: ZoneInfo) -> dict[str, Any]:
    description, description_cut = _bounded(alert["description"])
    instructions = [_bounded(line) for line in alert["instructions"]]
    view: dict[str, Any] = {
        "title": alert["title"],
        "severity": str(alert["severity"]),
        "event": alert["event_type"],
        "starts": _local(alert["start"], zone),
        "ends": _local(alert["end"], zone),
        "source": alert["source_name"],
        "source_url": alert["source_url"],
        "description": description,
        "instructions": [line for line, _ in instructions],
    }
    if description_cut or any(cut for _, cut in instructions):
        view["cut"] = True
    return {key: value for key, value in view.items() if value not in ("", [])}


def official_alerts_view(
    reading: OfficialAlertsReading, user_timezone: str, window: tuple[int, int]
) -> dict[str, Any]:
    """The official alerts a weather answer carries: those of the period it covers.

    Args:
        reading: The reading (``connectors.official_alerts.read_official_alerts``).
        user_timezone: The person's IANA timezone.
        window: The period the answer covers, epoch seconds ``[start, end)``: an
            alert in force or announced within it is stated, another one would
            warn about a time nobody asked about.

    Returns:
        ``{"status", "alerts"}`` (+ ``truncated`` when the provider held more):
        the status says what kind of nothing an empty list is — ``empty`` when
        no alert concerns the period.
    """
    zone = ZoneInfo(weather_timezone(user_timezone))
    period = alerts_within(reading, window)
    view: dict[str, Any] = {
        "status": str(period["state"]),
        "alerts": [_alert_view(alert, zone) for alert in period["alerts"]],
    }
    if period["truncated"]:
        view["truncated"] = True
    return view
