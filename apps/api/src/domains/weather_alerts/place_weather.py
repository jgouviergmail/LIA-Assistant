"""One place's weather, read only as far as the rules ask, then evaluated.

A place's reads are three at most — the current conditions (a ``now`` rule), the
next 24 forecast hours (a ``next_24h`` rule), the authorities' alerts (a level
other than ``off``) — run together on an open client the caller owns. A read
that fails leaves its part empty and the place marked ``unavailable``: an evaluation
never mistakes « could not look » for « nothing met » (ADR-292, ADR-303).
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, tzinfo

import httpx
import structlog

from src.core.exceptions import ConnectorAPIError, ExternalServiceError
from src.domains.connectors.clients.google_weather_alerts import PublicAlert
from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
from src.domains.connectors.companion_weather import publish_companion_weather
from src.domains.connectors.official_alerts import (
    OfficialAlertsReading,
    OfficialAlertsState,
    read_official_alerts,
)
from src.domains.weather_alerts.evaluator import (
    NEXT_24H,
    OfficialTrigger,
    RuleTrigger,
    RuleView,
    evaluate_official,
    evaluate_rules,
)
from src.domains.weather_alerts.readings import (
    Reading,
    reading_from_entry,
    readings_from_forecast,
)
from src.domains.weather_alerts.schemas import PreviewPlaceState
from src.domains.weather_alerts.vocabulary import AlertPlace, AlertWindow, OfficialLevel

logger = structlog.get_logger(__name__)

#: The failures a weather read may answer with; anything else is a defect and raises.
_READ_FAILURES = (ConnectorAPIError, ExternalServiceError, httpx.HTTPError, TimeoutError)
#: The forecast hours a ``next_24h`` rule reads (the hour under way, then 24 ahead).
_HOURS_READ = int(NEXT_24H.total_seconds() // 3600) + 1


@dataclass(frozen=True, slots=True)
class PlaceWeather:
    """What was read of one place.

    Attributes:
        place: Which place.
        now: The current conditions, when asked and read.
        hours: The forecast hours, when asked and read.
        official: The authorities' alerts in force or announced, when asked and read.
        state: What the requested reads could establish, including missing coverage.
    """

    place: AlertPlace
    now: Reading | None = None
    hours: list[Reading] = field(default_factory=list)
    official: list[PublicAlert] = field(default_factory=list)
    state: PreviewPlaceState = PreviewPlaceState.READ


@dataclass(frozen=True, slots=True)
class PlaceNeeds:
    """Which reads a place's rules and the person's level ask for."""

    now: bool
    hours: bool
    official: bool

    @property
    def any(self) -> bool:
        """Whether anything is read at all."""
        return self.now or self.hours or self.official


def needs_for(rules: Sequence[RuleView], level: OfficialLevel) -> PlaceNeeds:
    """The reads a set of rules (already those watching the place) and a level ask for."""
    return PlaceNeeds(
        now=any(rule.window is AlertWindow.NOW for rule in rules),
        hours=any(rule.window is AlertWindow.NEXT_24H for rule in rules),
        official=level is not OfficialLevel.OFF,
    )


async def _now(
    client: GoogleWeatherClient,
    coordinates: tuple[float, float],
    language: str,
    *,
    asked: bool,
    present: bool,
) -> Reading | None:
    if not asked:
        return None
    lat, lon = coordinates
    answer = await client.get_current_weather(lat=lat, lon=lon, lang=language)
    if present:
        # Where the person IS: their companion shows what LIA read there (ADR-294).
        await publish_companion_weather(client.user_id, answer)
    return reading_from_entry(answer)


async def _hours(
    client: GoogleWeatherClient, coordinates: tuple[float, float], language: str, *, asked: bool
) -> list[Reading] | None:
    if not asked:
        return None
    lat, lon = coordinates
    forecast = await client.get_hourly_forecast(lat=lat, lon=lon, lang=language, hours=_HOURS_READ)
    return readings_from_forecast(forecast)


async def _official(
    client: GoogleWeatherClient, coordinates: tuple[float, float], language: str, *, asked: bool
) -> OfficialAlertsReading | None:
    if not asked:
        return None
    lat, lon = coordinates
    return await read_official_alerts(client, lat, lon, language)


def _failed_read(result: BaseException, place: AlertPlace) -> bool:
    """A provider failure marks the place failed; any other exception is a defect."""
    if not isinstance(result, _READ_FAILURES):
        raise result
    logger.info(
        "weather_alert_place_read_failed",
        place=place.value,
        error_type=type(result).__name__,
        status_code=getattr(result, "status_code", None),
    )
    return True


def _read_state(failed: bool, official: OfficialAlertsReading | None) -> PreviewPlaceState:
    """Preserve why an empty or partial official result cannot establish absence."""
    if failed or (official is not None and official["state"] is OfficialAlertsState.UNAVAILABLE):
        return PreviewPlaceState.UNAVAILABLE
    if official is not None:
        if official["state"] is OfficialAlertsState.NOT_COVERED:
            return PreviewPlaceState.NOT_COVERED
        if official["truncated"]:
            return PreviewPlaceState.INCOMPLETE
    return PreviewPlaceState.READ


async def read_place_weather(
    client: GoogleWeatherClient,
    place: AlertPlace,
    coordinates: tuple[float, float],
    needs: PlaceNeeds,
    language: str,
    *,
    present: bool = False,
) -> PlaceWeather:
    """Read what the place's rules ask for, the reads running together.

    Args:
        client: An open weather client (the caller closes it).
        place: Which place.
        coordinates: Its latitude and longitude.
        needs: What to read.
        language: The language of the authorities' words.
        present: Whether the person IS there (their position, or their home when
            they are at home): its current conditions are offered to the companion.

    Returns:
        The reading and the coverage state of the requested sources.
    """
    now_result, hours_result, official_result = await asyncio.gather(
        _now(client, coordinates, language, asked=needs.now, present=present),
        _hours(client, coordinates, language, asked=needs.hours),
        _official(client, coordinates, language, asked=needs.official),
        return_exceptions=True,
    )
    failed = False
    now: Reading | None = None
    hours: list[Reading] = []
    official: list[PublicAlert] = []
    if isinstance(now_result, BaseException):
        failed = _failed_read(now_result, place)
    else:
        now = now_result
    if isinstance(hours_result, BaseException):
        failed = _failed_read(hours_result, place) or failed
    elif hours_result is not None:
        hours = hours_result
    if isinstance(official_result, BaseException):
        raise official_result  # read_official_alerts never raises a provider failure
    if official_result is not None:
        official = list(official_result["alerts"])
    return PlaceWeather(
        place=place,
        now=now,
        hours=hours,
        official=official,
        state=_read_state(failed, official_result),
    )


def triggers_for_place(
    weather: PlaceWeather,
    rules: Sequence[RuleView],
    *,
    level: OfficialLevel,
    now: datetime,
    zone: tzinfo,
) -> list[RuleTrigger | OfficialTrigger]:
    """The rules (those watching the place) and the official alerts the reading meets."""
    triggers: list[RuleTrigger | OfficialTrigger] = []
    triggers += evaluate_rules(
        rules, weather.place, now_reading=weather.now, hours=weather.hours, now=now, zone=zone
    )
    triggers += evaluate_official(
        [dict(alert) for alert in weather.official],
        weather.place,
        level=level,
        now=now,
        zone=zone,
    )
    return triggers
