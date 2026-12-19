"""Google Weather API client — LIA's one weather source (keyless, ADR-307).

LIA's internal weather shape is historically OpenWeatherMap's JSON (19 call
sites read it): this client normalizes the Google Weather API AT ITS BOUNDARY
into that shape, so every consumer (tools, briefing, heartbeat, proactive)
reads one vocabulary — the OWM ``main`` condition codes and icon codes the
cards draw.

Authentication: the platform GOOGLE_API_KEY (no per-user credentials — same
doctrine as GooglePlacesClient). Every call is billed and tracked for the
account it serves.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Any, TypedDict
from uuid import UUID

import httpx
import structlog
from pydantic import TypeAdapter

from src.core.config import settings
from src.core.constants import (
    GOOGLE_WEATHER_API_BASE_URL,
    GOOGLE_WEATHER_FORECAST_PAGE_SIZE,
    GOOGLE_WEATHER_MAX_FORECAST_DAYS,
    GOOGLE_WEATHER_MAX_FORECAST_HOURS,
    GOOGLE_WEATHER_PUBLIC_ALERTS_PAGE_SIZE,
    HTTP_MAX_CONNECTIONS,
    HTTP_MAX_KEEPALIVE_CONNECTIONS,
    WEATHER_ALERTS_CACHE_PREFIX,
    WEATHER_ALERTS_NOT_COVERED_TTL_SECONDS,
    WEATHER_DAYS_CACHE_PREFIX,
)
from src.core.exceptions import ConnectorAPIError, ExternalServiceError
from src.core.i18n import resolve_language
from src.core.read_budget import source_http_hooks
from src.core.time_utils import parse_rfc3339
from src.domains.connectors.clients.google_api_tracker import track_google_api_call
from src.domains.connectors.clients.google_geocoding_helpers import forward_geocode
from src.domains.connectors.clients.google_weather_alerts import (
    PublicAlerts,
    active_alerts,
    not_covered,
    public_alerts,
)
from src.domains.connectors.clients.google_weather_cache import (
    point_key,
    read_point,
    write_point,
)
from src.domains.connectors.clients.google_weather_projection import (
    condition_entry,
    convert_owm_units,
    daily_summary,
    google_weather_fields,
    past_day_precipitation,
    wind_entry,
)
from src.domains.connectors.clients.weather_normalization import (
    BLOCK_HOURS,
    three_hour_blocks,
)
from src.domains.connectors.models import ConnectorType
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = structlog.get_logger(__name__)


class _CachedDay(TypedDict):
    """One provider day as cached: its summary and when its provider interval ends."""

    ends: int | None
    summary: dict[str, Any]


class _DaysRecord(TypedDict):
    days: list[_CachedDay]


_DAYS_RECORD = TypeAdapter(_DaysRecord)
_ALERTS_ANSWER = TypeAdapter(PublicAlerts)


def _days_record(payload: dict[str, Any]) -> _DaysRecord:
    """A ``forecast/days`` answer as cached: the readable days with their end instant."""
    days: list[_CachedDay] = []
    for day in payload.get("forecastDays") or []:
        summary = daily_summary(day) if isinstance(day, dict) else None
        if summary is None:
            continue
        end = parse_rfc3339((day.get("interval") or {}).get("endTime"))
        days.append({"ends": int(end.timestamp()) if end else None, "summary": summary})
    return {"days": days}


#: Degree readings of a Google block -> OWM ``main`` keys. The history block
#: (current conditions only) holds the last 24 hours' range and change.
_DEGREES = (("dewPoint", "dew_point"), ("heatIndex", "heat_index"), ("windChill", "wind_chill"))
_HISTORY_DEGREES = (
    ("minTemperature", "temp_min"),
    ("maxTemperature", "temp_max"),
    ("temperatureChange", "temp_change_24h"),
)


def _main_block(payload: dict[str, Any]) -> dict[str, Any]:
    """OWM `main` block (temps, humidity, pressure) from current conditions."""
    main: dict[str, Any] = {
        "temp": (payload.get("temperature") or {}).get("degrees"),
        "feels_like": (payload.get("feelsLikeTemperature") or {}).get("degrees"),
    }
    if payload.get("relativeHumidity") is not None:
        main["humidity"] = payload["relativeHumidity"]
    pressure = (payload.get("airPressure") or {}).get("meanSeaLevelMillibars")
    if pressure is not None:
        main["pressure"] = pressure
    history = payload.get("currentConditionsHistory") or {}
    for source, table in ((payload, _DEGREES), (history, _HISTORY_DEGREES)):
        for key, target in table:
            degrees = (source.get(key) or {}).get("degrees")
            if degrees is not None:
                main[target] = degrees
    return main


def _epoch(iso_time: str | None) -> int:
    """A source instant is mandatory; never turn missing data into the current hour."""
    parsed = parse_rfc3339(iso_time)
    if parsed is None:
        raise ValueError("Weather provider timestamp is unavailable or invalid")
    return int(parsed.timestamp())


def _forecast_entry(hour_entry: dict[str, Any]) -> dict[str, Any]:
    """One OWM forecast entry (``dt``, ``main``, ``weather``, ``wind``, ``pop``) from a Google hour."""
    return {
        "dt": _epoch((hour_entry.get("interval") or {}).get("startTime")),
        "main": _main_block(hour_entry),
        "weather": [condition_entry(hour_entry)],
        "wind": wind_entry(hour_entry),
        **google_weather_fields(hour_entry),
    }


class GoogleWeatherClient:
    """Google Weather API client, answering in LIA's internal weather shape."""

    connector_type = ConnectorType.GOOGLE_WEATHER
    api_base_url = GOOGLE_WEATHER_API_BASE_URL

    def __init__(self, user_id: UUID, rate_limit_per_second: int = 10) -> None:
        """Initialize with the platform API key (no per-user credentials).

        Args:
            user_id: User UUID (logging + billing attribution).
            rate_limit_per_second: Local request pacing.
        """
        self.user_id = user_id
        self._rate_limit_interval = 1.0 / rate_limit_per_second
        self._last_request_time = 0.0
        self._http: httpx.AsyncClient | None = None
        self._closed = False

    @property
    def api_key(self) -> str:
        """Global API key from settings."""
        if not settings.google_api_key:
            raise ExternalServiceError(
                service_name="google_weather",
                detail="Google Weather service unavailable: API key not configured",
                error_type="configuration_missing",
            )
        return settings.google_api_key

    async def _rate_limit(self) -> None:
        elapsed = time.time() - self._last_request_time
        if elapsed < self._rate_limit_interval:
            await asyncio.sleep(self._rate_limit_interval - elapsed)
        self._last_request_time = time.time()

    def _transport(self) -> httpx.AsyncClient:
        """The instance's one HTTP client, opened at its first request.

        A card reads current conditions and five forecast pages: on a fresh
        client per request each paid its own TLS setup (about 672 ms measured,
        spec 2026-10-21 §0ter W1). The read-budget hooks stay bound to the
        instance's account.

        Raises:
            RuntimeError: The instance was closed — a late request (an orphaned
                forecast page) must not open a client nobody would close.
        """
        if self._closed:
            raise RuntimeError("GoogleWeatherClient used after close()")
        if self._http is None:
            self._http = httpx.AsyncClient(
                verify=shared_http1_tls_context(),
                timeout=float(settings.http_timeout_weather),
                event_hooks=source_http_hooks(self.user_id),
                limits=httpx.Limits(
                    max_keepalive_connections=HTTP_MAX_KEEPALIVE_CONNECTIONS,
                    max_connections=HTTP_MAX_CONNECTIONS,
                ),
            )
        return self._http

    async def _make_request(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        """GET one Weather API endpoint with the platform key."""
        await self._rate_limit()
        query = {**params, "key": self.api_key}
        response = await self._transport().get(f"{self.api_base_url}{endpoint}", params=query)
        if response.status_code >= 400:
            raise ConnectorAPIError(
                connector_type=self.connector_type.value,
                status_code=response.status_code,
                detail="Google Weather API error",
            )
        return dict(response.json())

    async def _resolve_point(
        self, lat: float | None, lon: float | None, city: str | None, country: str | None
    ) -> tuple[float, float, str, str]:
        """Resolve the query point, geocoding the city when needed."""
        if lat is not None and lon is not None:
            return lat, lon, "", ""
        query = f"{city},{country}" if city and country else (city or "")
        coords = await forward_geocode(query)
        if coords is None:
            raise ConnectorAPIError(
                connector_type=self.connector_type.value,
                status_code=404,
                detail="Location not found",
            )
        return coords[0], coords[1], coords[2] or (city or ""), coords[3] or (country or "")

    # =========================================================================
    # LIA'S WEATHER SHAPE
    # =========================================================================

    async def close(self) -> None:
        """Release the HTTP client; idempotent, and the instance serves nothing after it.

        Every owner closes: the briefing fetcher, the heartbeat aggregator, the
        discussion weather and ``ToolDependencies.aclose``.
        """
        self._closed = True
        http, self._http = self._http, None
        if http is not None:
            await http.aclose()

    async def get_current_weather(
        self,
        lat: float | None = None,
        lon: float | None = None,
        city: str | None = None,
        country: str | None = None,
        units: str = "metric",
        lang: str | None = None,
    ) -> dict[str, Any]:
        """Current conditions, normalized to the OWM current-weather shape."""
        lat, lon, name, resolved_country = await self._resolve_point(lat, lon, city, country)
        payload = await self._make_request(
            "/v1/currentConditions:lookup",
            params={
                "location.latitude": lat,
                "location.longitude": lon,
                "unitsSystem": "METRIC",
                "languageCode": lang or resolve_language(),
            },
        )
        track_google_api_call("weather", "/v1/currentConditions:lookup", cached=False)

        weather: dict[str, Any] = {
            "coord": {"lat": lat, "lon": lon},
            "weather": [condition_entry(payload)],
            "main": _main_block(payload),
            "wind": wind_entry(payload),
            "dt": _epoch(payload.get("currentTime") or None),
            "sys": {"country": resolved_country},
            "name": name,
            "source": "google_weather",
            **google_weather_fields(payload),
        }
        # The PLACE's zone: what « today » means there (its provider day), not
        # the reader's — a Paris reader asking for Tokyo reads Tokyo's day.
        place_zone = (payload.get("timeZone") or {}).get("id")
        if isinstance(place_zone, str) and place_zone:
            weather["timezone"] = place_zone
        past_day = past_day_precipitation(payload)
        if past_day is not None:
            weather["precipitation_24h"] = past_day

        logger.info("google_weather_current_retrieved", user_id=str(self.user_id))
        return convert_owm_units(weather, units)

    async def get_hourly_forecast(
        self,
        lat: float | None = None,
        lon: float | None = None,
        city: str | None = None,
        country: str | None = None,
        lang: str | None = None,
        *,
        hours: int,
        units: str = "metric",
    ) -> dict[str, Any]:
        """Every forecast hour, unsampled, in OWM entries (``{"list", "city"}``).

        The first entry is the hour under way. What a weather routine reads: a
        change due within a few hours falls between two 3-hour samples.

        Args:
            lat: Latitude (geocoded from ``city`` when absent).
            lon: Longitude.
            city: City name, when no coordinates.
            country: Country code, with ``city``.
            lang: Language of the condition descriptions.
            hours: How many hours to read, bounded by the provider's maximum.
            units: ``metric`` (default) or ``imperial`` (°F, mph).

        Returns:
            The OWM-shaped forecast, one entry per hour the provider returned.
        """
        lat, lon, name, resolved_country = await self._resolve_point(lat, lon, city, country)
        hours_needed = min(max(hours, 1), GOOGLE_WEATHER_MAX_FORECAST_HOURS)

        forecast_hours: list[dict[str, Any]] = []
        page_token: str | None = None
        while len(forecast_hours) < hours_needed:
            params: dict[str, Any] = {
                "location.latitude": lat,
                "location.longitude": lon,
                "unitsSystem": "METRIC",
                "languageCode": lang or resolve_language(),
                "hours": hours_needed,
                "pageSize": GOOGLE_WEATHER_FORECAST_PAGE_SIZE,
            }
            if page_token:
                params["pageToken"] = page_token
            payload = await self._make_request("/v1/forecast/hours:lookup", params=params)
            track_google_api_call("weather", "/v1/forecast/hours:lookup", cached=False)
            forecast_hours.extend(payload.get("forecastHours", []))
            page_token = payload.get("nextPageToken")
            if not page_token:
                break

        entries = [
            convert_owm_units(_forecast_entry(hour_entry), units)
            for hour_entry in forecast_hours[:hours_needed]
        ]
        logger.info(
            "google_weather_forecast_retrieved",
            user_id=str(self.user_id),
            entries=len(entries),
        )
        return {
            "list": entries,
            "source": "google_weather",
            "city": {
                "name": name,
                "country": resolved_country,
                "coord": {"lat": lat, "lon": lon},
            },
        }

    async def get_forecast(
        self,
        lat: float | None = None,
        lon: float | None = None,
        city: str | None = None,
        country: str | None = None,
        units: str = "metric",
        lang: str | None = None,
        cnt: int = 40,
    ) -> dict[str, Any]:
        """The hourly forecast in 3-hour blocks (``{"list", "city"}``), ``cnt`` at most.

        Each block aggregates its three hours (``three_hour_blocks``): a shower
        between two sampled hours is no longer read as a dry block.
        """
        blocks = max(cnt, 1)
        hourly = await self.get_hourly_forecast(
            lat=lat, lon=lon, city=city, country=country, lang=lang, hours=blocks * BLOCK_HOURS
        )
        return {
            "list": [
                convert_owm_units(block, units)
                for block in three_hour_blocks(hourly["list"])[:blocks]
            ],
            "city": hourly["city"],
            "source": "google_weather",
        }

    async def get_daily_summaries(
        self, lat: float, lon: float, *, lang: str | None, days: int
    ) -> list[dict[str, Any]]:
        """The provider's own daily summaries: one billed request per point and TTL.

        The provider's ten days are read in ONE request and cached for every
        account at the point (``weather:days``, ``weather_cache_forecast_ttl_seconds``);
        a reader of fewer days takes the first ones. A cached day whose provider
        interval has ended is dropped at read time, as a fresh answer would no
        longer list it.

        Args:
            lat: Latitude.
            lon: Longitude.
            lang: Language of the request (the halves' descriptions are its words).
            days: How many days from today, bounded by the provider's ten.

        Returns:
            One summary per readable day (``daily_summary``), in the provider's order.
        """
        language = lang or resolve_language()
        key = point_key(WEATHER_DAYS_CACHE_PREFIX, lat, lon, language)
        record = await read_point(key, _DAYS_RECORD)
        if record is not None:
            track_google_api_call("weather", "/v1/forecast/days:lookup", cached=True)
        else:
            payload = await self._make_request(
                "/v1/forecast/days:lookup",
                params={
                    "location.latitude": lat,
                    "location.longitude": lon,
                    "unitsSystem": "METRIC",
                    "languageCode": language,
                    "days": GOOGLE_WEATHER_MAX_FORECAST_DAYS,
                    "pageSize": GOOGLE_WEATHER_MAX_FORECAST_DAYS,
                },
            )
            track_google_api_call("weather", "/v1/forecast/days:lookup", cached=False)
            record = _days_record(payload)
            await write_point(key, record, settings.weather_cache_forecast_ttl_seconds)
        now = int(datetime.now(UTC).timestamp())
        current = [
            day["summary"] for day in record["days"] if day["ends"] is None or day["ends"] > now
        ]
        return current[: min(max(days, 1), GOOGLE_WEATHER_MAX_FORECAST_DAYS)]

    async def get_public_alerts(self, lat: float, lon: float, *, lang: str | None) -> PublicAlerts:
        """The official alerts at a point, in force or announced.

        One request per point, language and TTL for every account
        (``weather:alerts``, ``weather_cache_alerts_ttl_seconds``). A point the
        provider does not cover answers 404 « not supported for this location »
        (measured 2026-11-20): that verdict is unbilled, cached for a day and
        stated (``covered`` false), never read as « no alert ».

        Args:
            lat: Latitude.
            lon: Longitude.
            lang: Language of the alerts' words (the provider falls back to the
                closest one it holds).

        Returns:
            The answer (``google_weather_alerts.PublicAlerts``), without the
            alerts that ended by now.

        Raises:
            ConnectorAPIError: Any other provider refusal — « could not look ».
        """
        language = lang or resolve_language()
        key = point_key(WEATHER_ALERTS_CACHE_PREFIX, lat, lon, language)
        now = int(datetime.now(UTC).timestamp())
        answer = await read_point(key, _ALERTS_ANSWER)
        if answer is not None:
            if answer["covered"]:
                track_google_api_call("weather", "/v1/publicAlerts:lookup", cached=True)
            return active_alerts(answer, now=now)
        try:
            payload = await self._make_request(
                "/v1/publicAlerts:lookup",
                params={
                    "location.latitude": lat,
                    "location.longitude": lon,
                    "languageCode": language,
                    "pageSize": GOOGLE_WEATHER_PUBLIC_ALERTS_PAGE_SIZE,
                },
            )
        except ConnectorAPIError as exc:
            if exc.status_code != 404:
                raise
            answer = not_covered()
            await write_point(key, answer, WEATHER_ALERTS_NOT_COVERED_TTL_SECONDS)
            return answer
        track_google_api_call("weather", "/v1/publicAlerts:lookup", cached=False)
        answer = public_alerts(payload)
        await write_point(key, answer, settings.weather_cache_alerts_ttl_seconds)
        logger.info(
            "google_weather_alerts_retrieved",
            user_id=str(self.user_id),
            alerts=len(answer["alerts"]),
            truncated=answer["truncated"],
        )
        return active_alerts(answer, now=now)
