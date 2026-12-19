"""Weather fetchers — the dashboard card, the weather page, its days, a routine's check.

Moved out of ``fetchers.py`` (file-size ratchet): both readers of the weather
share one way to open a client and the person's place (:func:`_open_weather`),
and the same contract as every briefing fetcher — a populated model on
success, ``ConnectorNotConfiguredError`` when nothing is configured,
``ConnectorAccessError`` on a recoverable provider failure.

Each reader opens its own short session through ``get_db_context()`` and
closes it before any provider is called (ADR-304): the card runs beside the
other fetchers under ``asyncio.gather``.
"""

from __future__ import annotations

import asyncio
import math
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import httpx
import structlog

from src.core.config import settings
from src.core.constants import GOOGLE_WEATHER_MAX_FORECAST_DAYS
from src.core.exceptions import ConnectorAPIError
from src.core.time_utils import now_utc
from src.domains.agents.tools.weather_environment_enrichment import (
    environment_enrichment_active,
    extras_when_active,
)
from src.domains.briefing.constants import BRIEFING_FORECAST_ALERT_HORIZON_HOURS
from src.domains.briefing.exceptions import (
    ConnectorAccessError,
    ConnectorNotConfiguredError,
    LocationNotConfiguredError,
)
from src.domains.briefing.exceptions import (
    classify_http_error as _classify_http_error,
)
from src.domains.briefing.forecast_alert import (
    ForecastAlertRule,
    detect_forecast_alert,
)
from src.domains.briefing.schemas import ForecastAlert, OfficialAlertsData, WeatherData
from src.domains.briefing.weather_page import (
    WEATHER_PAGE_HOURS,
    build_weather_days,
    build_weather_page,
)
from src.domains.briefing.weather_page_schemas import (
    LivePosition,
    OfficialAlertsPageData,
    PlaceSource,
    WeatherDaysData,
    WeatherPageData,
)
from src.domains.briefing.weather_section import format_weather_data, official_alerts_data
from src.domains.connectors.companion_sun import publish_companion_sun
from src.domains.connectors.companion_weather import publish_companion_weather
from src.domains.connectors.geocoding import cached_city_name, resolve_city_name
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.official_alerts import (
    OfficialAlertsState,
    read_official_alerts,
    unavailable_or,
)
from src.domains.connectors.service import ConnectorService
from src.domains.connectors.weather_provider import open_weather_client
from src.domains.users.user_location_service import (
    EffectiveLocation,
    NoLocationAvailableError,
    UserLocationService,
)
from src.infrastructure.async_utils import settled_or_raise
from src.infrastructure.database.session import get_db_context

if TYPE_CHECKING:
    from src.domains.users.models import User

logger = structlog.get_logger(__name__)

#: The weather page states the official alerts of the coming week.
WEATHER_PAGE_ALERTS_HORIZON = timedelta(days=7)

#: The source name a weather reader's refusals carry: the one weather source.
_WEATHER_SOURCE = ConnectorType.GOOGLE_WEATHER.value


async def fetch_weather(
    *,
    user: User,
    user_tz: ZoneInfo,
    language: str,
) -> WeatherData:
    """Fetch current weather + short-term forecast for the user's effective location.

    Google Weather is read for the alert's 24 hours and, in ONE request, its own
    daily summaries — the strip's lows and highs are the provider's, the same the
    assistant's daily forecast reads.

    Raises:
        ConnectorNotConfiguredError: if the instance withholds Google Weather OR
            no usable location.
        ConnectorAccessError: on HTTP/network failure (rate-limit, etc.).
    """
    client, location, environment_active = await _open_weather(user, with_environment=True)
    days = settings.briefing_weather_daily_forecast_days

    try:
        settled = await asyncio.gather(
            client.get_current_weather(
                lat=location.lat,
                lon=location.lon,
                units="metric",
                lang=language,
            ),
            # The alert's 24 hours, hour by hour: the chart, the « next 3 h » chance
            # and the change to come, from ONE billed page.
            client.get_hourly_forecast(
                lat=location.lat,
                lon=location.lon,
                lang=language,
                hours=BRIEFING_FORECAST_ALERT_HORIZON_HOURS,
            ),
            client.get_daily_summaries(location.lat, location.lon, lang=language, days=days),
            resolve_city_name(lat=location.lat, lon=location.lon),
            # AQ/pollen beside the weather calls, not before them (fail-quiet).
            extras_when_active(environment_active, user.id, location.lat, location.lon, language),
            # The authorities' alerts: never raises, says « unavailable » itself.
            read_official_alerts(client, location.lat, location.lon, language),
            # Every sibling settles before the card fails: one left running billed its
            # provider after the act's spend was filed, on a client closed under it
            # (fresh review B3).
            return_exceptions=True,
        )
        current, forecast, daily, city, environment, alerts = settled_or_raise(
            settled, quiet={4, 5}
        )
    except (TimeoutError, httpx.HTTPError, ConnectorAPIError) as exc:
        raise ConnectorAccessError(_WEATHER_SOURCE, _classify_http_error(exc), str(exc)) from exc
    finally:
        await client.close()
    # The person's place, read now: the companion shows it too (ADR-294, 2026-11-13) —
    # its sun first, so the weather's signal brings the open page both (2026-12-11).
    await publish_companion_sun(user.id, daily)
    await publish_companion_weather(user.id, current)

    return format_weather_data(
        current=current,
        forecast=forecast,
        city=city if isinstance(city, str) else None,
        user_tz=user_tz,
        daily_forecast_days=days,
        now=now_utc(),
        environment=environment,
        daily_summaries=daily,
        official_alerts=unavailable_or(alerts),
    )


def _place_source(location: EffectiveLocation) -> PlaceSource:
    """Where a read place comes from, as the page says it."""
    if location.source == "live":
        return "live"
    return "home" if location.source == "home" else "last_known"


async def _open_weather(
    user: User, *, with_environment: bool, live: LivePosition | None = None
) -> tuple[Any, Any, bool]:
    """The weather client, the person's place, and whether AQ/pollen runs.

    Read in ONE session, closed before any provider is called (ADR-304). The
    client is closed here when a later read refuses — it used to leak on the
    « no location » path. The place is the person-facing one (their fresh shared
    position away from home, else their home, no home required): the page
    promises that a shared position is enough, and every weather reader agrees
    with it and with the weather alerts (2026-11-26).

    Args:
        user: Whose weather.
        with_environment: Whether to read the air-quality/pollen switch at all.
        live: Where the browser says the person is, for this read alone (the weather page,
            owner 2026-12-14): it wins over the stored places and is never stored.

    Returns:
        ``(client, location, environment_active)`` — the caller closes the client.

    Raises:
        ConnectorNotConfiguredError: The instance withholds Google Weather.
        LocationNotConfiguredError: Google Weather serves, but no usable location.
    """
    async with get_db_context() as db:
        connector_service = ConnectorService(db)
        client = await open_weather_client(user.id, connector_service)
        if client is None:
            raise ConnectorNotConfiguredError(_WEATHER_SOURCE)
        try:
            try:
                location = (
                    EffectiveLocation(lat=live.lat, lon=live.lon, source="live")
                    if live is not None
                    else await UserLocationService(db).get_effective_location(user)
                )
            except NoLocationAvailableError:
                raise LocationNotConfiguredError() from None
            # AQ/pollen enrichment (2026-08): whether it runs is READ here; the
            # provider is called by the caller, once this session is closed.
            environment_active = with_environment and await environment_enrichment_active(
                user.id, connector_service
            )
        except BaseException:
            await client.close()
            raise
    return client, location, environment_active


async def fetch_forecast_alert(
    *,
    user: User,
    user_tz: ZoneInfo,
    language: str,
    now: datetime,
    rule: ForecastAlertRule,
) -> ForecastAlert | None:
    """The first change the rule accepts, from Google Weather — what a weather routine checks.

    Two billed calls: the current conditions and ONE page of the hourly
    forecast — every hour of the horizon plus the hour under way, never 3-hour
    samples, between which a change due within the hour falls. No city name,
    no air quality, no pollen.

    Args:
        user: Whose weather.
        user_tz: Their zone, for the alert's local time.
        language: Their language, for the provider's labels.
        now: The check's instant.
        rule: What counts as a change, and how far ahead.

    Returns:
        The alert, or ``None`` when no accepted change is coming.

    Raises:
        ConnectorNotConfiguredError: The instance withholds Google Weather, or
            no usable location.
        ConnectorAccessError: On HTTP/network failure.
    """
    client, location, _ = await _open_weather(user, with_environment=False)
    hours = math.ceil(rule.horizon.total_seconds() / 3600) + 1
    try:
        current, forecast = settled_or_raise(
            await asyncio.gather(
                client.get_current_weather(
                    lat=location.lat, lon=location.lon, units="metric", lang=language
                ),
                client.get_hourly_forecast(
                    lat=location.lat, lon=location.lon, lang=language, hours=hours
                ),
                return_exceptions=True,
            )
        )
    except (TimeoutError, httpx.HTTPError, ConnectorAPIError) as exc:
        raise ConnectorAccessError(_WEATHER_SOURCE, _classify_http_error(exc), str(exc)) from exc
    finally:
        await client.close()
    await publish_companion_weather(user.id, current)
    return detect_forecast_alert(
        current=current, forecast=forecast, user_tz=user_tz, now=now, rule=rule
    )


async def fetch_weather_page(
    *, user: User, user_tz: ZoneInfo, language: str, live: LivePosition | None = None
) -> WeatherPageData:
    """The whole reading of the person's place, for the weather page.

    The conditions now, the next 24 hours (one page), the provider's days (one
    request, cached for every account at the place), the official alerts (one
    cached request) and the place's name, read together; every read settles
    before any failure is judged.

    Args:
        user: Whose weather.
        user_tz: Their zone, for every clock of the page.
        language: Their language, for the provider's words.

    Returns:
        The page's data.

    Raises:
        ConnectorNotConfiguredError: The instance withholds Google Weather.
        LocationNotConfiguredError: No usable location.
        ConnectorAccessError: On HTTP/network failure of the conditions, the
            hours or the days (the alerts and the name fail quietly).
    """
    client, location, _ = await _open_weather(user, with_environment=False, live=live)
    try:
        current, hourly, days, alerts, city = settled_or_raise(
            await asyncio.gather(
                client.get_current_weather(
                    lat=location.lat, lon=location.lon, units="metric", lang=language
                ),
                client.get_hourly_forecast(
                    lat=location.lat, lon=location.lon, lang=language, hours=WEATHER_PAGE_HOURS
                ),
                client.get_daily_summaries(
                    location.lat, location.lon, lang=language, days=GOOGLE_WEATHER_MAX_FORECAST_DAYS
                ),
                read_official_alerts(client, location.lat, location.lon, language),
                resolve_city_name(lat=location.lat, lon=location.lon),
                return_exceptions=True,
            ),
            quiet={3, 4},
        )
    except (TimeoutError, httpx.HTTPError, ConnectorAPIError) as exc:
        raise ConnectorAccessError(_WEATHER_SOURCE, _classify_http_error(exc), str(exc)) from exc
    finally:
        await client.close()
    # The person's place, read now: the companion shows it too (ADR-294) — its sun first,
    # so the weather's signal brings the open page both (2026-12-11).
    await publish_companion_sun(user.id, days)
    await publish_companion_weather(user.id, current)
    now = now_utc()
    return build_weather_page(
        current=current,
        hourly=hourly,
        days=days,
        official_alerts=official_alerts_data(
            unavailable_or(alerts), now, user_tz, WEATHER_PAGE_ALERTS_HORIZON
        )
        or OfficialAlertsData(state=OfficialAlertsState.UNAVAILABLE),
        city=city if isinstance(city, str) else None,
        source=_place_source(location),
        user_tz=user_tz,
        now=now,
    )


async def fetch_weather_days(*, user: User, user_tz: ZoneInfo, language: str) -> WeatherDaysData:
    """The provider's days at the person's place, and nothing else billed beside them.

    For a screen that draws a day's glyph, range and chance of rain beside its own
    days (the agenda, 2026-11-26): ONE ``days:lookup`` at most, served from the
    cache every account at the place shares, and the place's name only when a
    reader already cached it — no conditions, no hours, no warnings, no geocoding.

    Args:
        user: Whose weather.
        user_tz: Their zone (the days' sun times).
        language: Their language, for the provider's words.

    Returns:
        The days and their place.

    Raises:
        ConnectorNotConfiguredError: The instance withholds Google Weather.
        LocationNotConfiguredError: No usable location.
        ConnectorAccessError: On HTTP/network failure of the days.
    """
    client, location, _ = await _open_weather(user, with_environment=False)
    try:
        days = await client.get_daily_summaries(
            location.lat, location.lon, lang=language, days=GOOGLE_WEATHER_MAX_FORECAST_DAYS
        )
    except (TimeoutError, httpx.HTTPError, ConnectorAPIError) as exc:
        raise ConnectorAccessError(_WEATHER_SOURCE, _classify_http_error(exc), str(exc)) from exc
    finally:
        await client.close()
    # The days of the person's place carry its sun: the companion's night follows it
    # (ADR-294, 2026-12-11); its page reads it at the next quarter of an hour.
    await publish_companion_sun(user.id, days)
    return build_weather_days(
        days=days,
        city=await cached_city_name(location.lat, location.lon),
        source=_place_source(location),
        user_tz=user_tz,
    )


async def fetch_weather_page_alerts(
    *, user: User, user_tz: ZoneInfo, language: str
) -> OfficialAlertsPageData:
    """Read only the authorities' warnings for the same place as the weather page.

    Raises:
        ConnectorNotConfiguredError: The instance withholds weather, or no place is known.
        ConnectorAccessError: The warnings could not be read.
    """
    client, location, _ = await _open_weather(user, with_environment=False)
    try:
        reading = await read_official_alerts(client, location.lat, location.lon, language)
    finally:
        await client.close()
    if reading["state"] is OfficialAlertsState.UNAVAILABLE:
        raise ConnectorAccessError(_WEATHER_SOURCE, "unavailable", "Official alerts unavailable")
    now = now_utc()
    return OfficialAlertsPageData(
        today_iso=now.astimezone(user_tz).date().isoformat(),
        source=_place_source(location),
        official_alerts=official_alerts_data(reading, now, user_tz, WEATHER_PAGE_ALERTS_HORIZON)
        or OfficialAlertsData(state=OfficialAlertsState.UNAVAILABLE),
    )
