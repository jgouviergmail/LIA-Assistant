"""Reading the official weather alerts at a point: ONE door, four answers.

Every surface that shows the authorities' warnings (the assistant's weather
answers, the dashboard card, the weather alerts) reads them here, and gets a
state that says what kind of nothing it holds (ADR-292): ``used`` (alerts in
force or announced), ``empty`` (the provider covers the point and lists none),
``not_covered`` (the provider publishes no alerts there) and ``unavailable``
(the provider could not be read) — never « no alert » for « could not look ».
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, TypedDict

import httpx
import structlog

from src.core.exceptions import ConnectorAPIError, ExternalServiceError
from src.domains.connectors.clients.google_weather_alerts import PublicAlert

if TYPE_CHECKING:
    # The reading's vocabulary is imported by schemas that must not pull the
    # HTTP client (and its settings) along with it.
    from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient

logger = structlog.get_logger(__name__)


class OfficialAlertsState(StrEnum):
    """What an official alerts reading holds."""

    USED = "used"
    EMPTY = "empty"
    NOT_COVERED = "not_covered"
    UNAVAILABLE = "unavailable"


class OfficialAlertsReading(TypedDict):
    """The authorities' alerts at a point, most severe first."""

    state: OfficialAlertsState
    alerts: list[PublicAlert]
    truncated: bool


def _reading(
    state: OfficialAlertsState, alerts: list[PublicAlert] | None = None
) -> OfficialAlertsReading:
    return {"state": state, "alerts": alerts or [], "truncated": False}


def unavailable_or(reading: OfficialAlertsReading | None) -> OfficialAlertsReading:
    """A settled reading; one whose reader failed past its own net is « unavailable »."""
    return reading if reading is not None else _reading(OfficialAlertsState.UNAVAILABLE)


async def read_official_alerts(
    client: GoogleWeatherClient, lat: float, lon: float, language: str
) -> OfficialAlertsReading:
    """The official alerts at a point, never raising.

    Args:
        client: An open weather client (its owner closes it).
        lat: Latitude.
        lon: Longitude.
        language: Language of the alerts' words.

    Returns:
        The reading, ``unavailable`` when the provider refused or failed.
    """
    try:
        answer = await client.get_public_alerts(lat, lon, lang=language)
    except (ConnectorAPIError, ExternalServiceError, httpx.HTTPError, TimeoutError) as exc:
        logger.info(
            "official_alerts_unavailable",
            user_id=str(client.user_id),
            error_type=type(exc).__name__,
            status_code=getattr(exc, "status_code", None),
        )
        return _reading(OfficialAlertsState.UNAVAILABLE)
    if not answer["covered"]:
        return _reading(OfficialAlertsState.NOT_COVERED)
    return {
        "state": OfficialAlertsState.USED if answer["alerts"] else OfficialAlertsState.EMPTY,
        "alerts": answer["alerts"],
        "truncated": answer["truncated"],
    }


def _overlaps(alert: PublicAlert, window: tuple[int, int]) -> bool:
    start, end = window
    return alert["start"] < end and (alert["end"] is None or alert["end"] > start)


def alerts_within(reading: OfficialAlertsReading, window: tuple[int, int]) -> OfficialAlertsReading:
    """The reading restricted to the alerts in force or announced within ``window``.

    Args:
        reading: A reading (``read_official_alerts``).
        window: The period a surface covers, epoch seconds ``[start, end)``: an
            alert outside it would warn about a time nobody looks at.

    Returns:
        The reading of the period: ``empty`` when alerts exist but none concern it.
    """
    alerts = [alert for alert in reading["alerts"] if _overlaps(alert, window)]
    state = reading["state"]
    if state is OfficialAlertsState.USED and not alerts:
        state = OfficialAlertsState.EMPTY
    return {"state": state, "alerts": alerts, "truncated": reading["truncated"]}
