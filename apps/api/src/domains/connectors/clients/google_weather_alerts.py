"""Official weather alerts, read from Google Weather's ``publicAlerts:lookup``.

The provider relays national authorities (Météo-France through MeteoAlarm,
the NWS, ...). An alert is projected into one flat vocabulary WITHOUT its
polygon (a GeoJSON string measured up to 21 KB): nothing downstream draws an
area, and a model must never read one. The answer says what kind of nothing it
holds: a point the provider covers with no alert is not a point it does not
cover (its 404, measured 2026-11-20), and a page cut is stated.

An ``alertId`` changes at every re-issue of the same warning (it embeds the
issue time), so it identifies a message, never an event: whoever deduplicates
reads the publisher, the event type, the severity and the local day.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import StrEnum
from typing import TypedDict

from src.core.time_utils import parse_rfc3339


class PublicAlertSeverity(StrEnum):
    """The provider's severity scale, closed: an unknown level reads UNKNOWN."""

    EXTREME = "EXTREME"
    SEVERE = "SEVERE"
    MODERATE = "MODERATE"
    MINOR = "MINOR"
    UNKNOWN = "UNKNOWN"


#: Most severe first — the order every reader shows alerts in.
SEVERITY_RANK: dict[PublicAlertSeverity, int] = {
    PublicAlertSeverity.EXTREME: 0,
    PublicAlertSeverity.SEVERE: 1,
    PublicAlertSeverity.MODERATE: 2,
    PublicAlertSeverity.MINOR: 3,
    PublicAlertSeverity.UNKNOWN: 4,
}

#: The provider's « unset » members of its event, certainty and urgency enums.
_UNSPECIFIED = frozenset(
    {"EVENT_TYPE_UNSPECIFIED", "CERTAINTY_UNKNOWN", "URGENCY_UNKNOWN", "SEVERITY_UNKNOWN"}
)
#: A protobuf Duration as JSON: whole seconds with an ``s`` suffix (``"3600s"``).
_DURATION = re.compile(r"^(-?\d+)s$")


class PublicAlert(TypedDict):
    """One official alert, as every LIA surface reads it."""

    id: str
    title: str
    event_type: str
    severity: PublicAlertSeverity
    certainty: str
    urgency: str
    area: str
    description: str
    instructions: list[str]
    start: int
    end: int | None
    utc_offset_seconds: int | None
    publisher: str
    source_name: str
    source_url: str


class PublicAlerts(TypedDict):
    """The provider's answer for one point."""

    covered: bool
    region: str | None
    alerts: list[PublicAlert]
    truncated: bool


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _member(value: object) -> str:
    """A provider enum member, empty when unset."""
    text = _text(value)
    return "" if text in _UNSPECIFIED else text


def _severity(value: object) -> PublicAlertSeverity:
    try:
        return PublicAlertSeverity(_text(value))
    except ValueError:
        return PublicAlertSeverity.UNKNOWN


def _offset_seconds(value: object) -> int | None:
    match = _DURATION.match(value) if isinstance(value, str) else None
    return int(match.group(1)) if match else None


def _instructions(raw: Mapping[str, object]) -> list[str]:
    """The authority's instructions, then its safety recommendations, each once."""
    lines = [_text(line) for line in _list(raw.get("instruction"))]
    for item in _list(raw.get("safetyRecommendations")):
        advice = _mapping(item)
        directive, subtext = _text(advice.get("directive")), _text(advice.get("subtext"))
        if directive:
            lines.append(f"{directive} — {subtext}" if subtext else directive)
    return list(dict.fromkeys(line for line in lines if line))


def public_alert(raw: Mapping[str, object]) -> PublicAlert | None:
    """One ``weatherAlerts`` entry, without its polygon.

    Args:
        raw: One entry of the provider's ``weatherAlerts``.

    Returns:
        The alert in LIA's vocabulary, its instants in epoch seconds (``end``
        None while the authority has not set one); None when it has no id or
        no readable start — an alert nobody can date is no alert to state.
    """
    alert_id = _text(raw.get("alertId"))
    start = parse_rfc3339(raw.get("startTime"))
    if not alert_id or start is None:
        return None
    end = parse_rfc3339(raw.get("expirationTime"))
    source = _mapping(raw.get("dataSource"))
    return {
        "id": alert_id,
        "title": _text(_mapping(raw.get("alertTitle")).get("text")),
        "event_type": _member(raw.get("eventType")),
        "severity": _severity(raw.get("severity")),
        "certainty": _member(raw.get("certainty")),
        "urgency": _member(raw.get("urgency")),
        "area": _text(raw.get("areaName")),
        "description": _text(raw.get("description")),
        "instructions": _instructions(raw),
        "start": int(start.timestamp()),
        "end": int(end.timestamp()) if end is not None else None,
        "utc_offset_seconds": _offset_seconds(raw.get("timezoneOffset")),
        "publisher": _text(source.get("publisher")),
        "source_name": _text(source.get("name")),
        "source_url": _text(source.get("authorityUri")),
    }


def public_alerts(payload: Mapping[str, object]) -> PublicAlerts:
    """A ``publicAlerts:lookup`` answer for a point the provider covers.

    Args:
        payload: The provider's response body (one page).

    Returns:
        Its readable alerts, most severe first then earliest, its region, and
        whether a further page was left unread (``truncated``).
    """
    alerts = [
        alert
        for raw in _list(payload.get("weatherAlerts"))
        if isinstance(raw, dict) and (alert := public_alert(raw)) is not None
    ]
    alerts.sort(key=lambda alert: (SEVERITY_RANK[alert["severity"]], alert["start"]))
    return {
        "covered": True,
        "region": _text(payload.get("regionCode")) or None,
        "alerts": alerts,
        "truncated": bool(_text(payload.get("nextPageToken"))),
    }


def not_covered() -> PublicAlerts:
    """The answer for a point the provider publishes no alerts for."""
    return {"covered": False, "region": None, "alerts": [], "truncated": False}


def active_alerts(answer: PublicAlerts, *, now: int) -> PublicAlerts:
    """The answer without the alerts that expired by ``now`` (epoch seconds).

    A cached answer outlives some of its alerts: every read drops what ended.
    An upcoming alert stays — it is announced before it starts.
    """
    alive = [alert for alert in answer["alerts"] if alert["end"] is None or alert["end"] > now]
    return {**answer, "alerts": alive}
