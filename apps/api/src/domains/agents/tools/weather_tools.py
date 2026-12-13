"""
LangChain tools for the weather: current conditions, daily and hourly forecasts.

The instance's Google Weather serves every account (keyless, ADR-307): the
tools are ``ConnectorTool`` with the platform key, like the air-quality ones —
the client is cached in the run's dependencies and closed with them. Where a
call reads (the person's place or a geocoded one) lives in ``weather_location``;
how a result becomes registry items, in ``weather_registry``.

Every answer carries the official alerts of the period it covers (the
authorities' warnings, ``weather_official_alerts``), read beside the forecast:
an alert that could not be read is said (``unavailable``), never « none ».
"""

import asyncio
import math
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.constants import (
    GOOGLE_WEATHER_MAX_FORECAST_HOURS,
    WEATHER_HOURLY_DEFAULT_WINDOW_HOURS,
    WEATHER_HOURLY_FINE_MAX_HOURS,
    WEATHER_HOURLY_WINDOW_MAX_HOURS,
)
from src.core.date_contract import UnreadableDateError
from src.core.i18n_v3 import V3Messages
from src.domains.agents.constants import AGENT_WEATHER, CONTEXT_DOMAIN_WEATHER
from src.domains.agents.context.registry import ContextTypeDefinition, ContextTypeRegistry
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools.base import ConnectorTool
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.location_resolution import location_request
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.weather_dates import (
    calculate_target_date,
    forecast_window_days,
    unreadable_date_result,
)
from src.domains.agents.tools.weather_environment_enrichment import attach_environment_extras
from src.domains.agents.tools.weather_fields import WEATHER_SOURCE, weather_timezone
from src.domains.agents.tools.weather_formatting import (
    _entry_local_date,
    _format_current_weather_response,
    _format_forecast_response,
    _format_hourly_response,
    forecast_beyond_refusal,
    forecast_window_refusal,
    read_units,
    unreadable_units_result,
)
from src.domains.agents.tools.weather_location import person_timezone_and_language, weather_point
from src.domains.agents.tools.weather_official_alerts import official_alerts_view
from src.domains.agents.tools.weather_registry import (
    current_output,
    failure_output,
    forecast_output,
    hourly_output,
)
from src.domains.agents.tools.weather_schemas import WeatherForecastItem as WeatherForecastItem
from src.domains.agents.weather.catalogue_manifests import (
    FORECAST_DATE_DESCRIPTION,
    FORECAST_DAYS_DESCRIPTION,
    HOURLY_HOURS_DESCRIPTION,
    LOCATION_DESCRIPTION,
    UNITS_DESCRIPTION,
)
from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
from src.domains.connectors.clients.google_weather_projection import today_summary
from src.domains.connectors.clients.weather_normalization import BLOCK_HOURS
from src.domains.connectors.companion_sun import publish_companion_sun
from src.domains.connectors.companion_weather import publish_companion_weather
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.official_alerts import read_official_alerts, unavailable_or
from src.infrastructure.async_utils import settled_or_raise

logger = structlog.get_logger(__name__)


# ============================================================================
# WEATHER CONTEXT TYPE REGISTRATION
# ============================================================================


# Register weather context type for Data Registry support
ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_WEATHER,
        agent_name=AGENT_WEATHER,
        item_schema=WeatherForecastItem,
        primary_id_field="date",
        display_name_field="location",
        reference_fields=[
            "location",
            "description",
            "date",
        ],
        icon="🌤️",
    )
)

#: Official alerts stated beside the current conditions: in force now, or
#: announced within this many hours.
_CURRENT_ALERTS_HORIZON = timedelta(hours=24)


def _local_day_window(first_day: str, days: int, user_timezone: str) -> tuple[int, int]:
    """``[first_day 00:00, first_day + days 00:00)`` on the person's calendar, in epoch seconds."""
    zone = ZoneInfo(weather_timezone(user_timezone))
    start = datetime.fromisoformat(first_day).replace(tzinfo=zone)
    return int(start.timestamp()), int((start + timedelta(days=days)).timestamp())


def _entries_window(
    entries: list[dict[str, Any]], interval_hours: int, fallback_hours: int
) -> tuple[int, int]:
    """The period the stated entries cover, epoch seconds ``[first start, last end)``.

    Entries without a readable instant cover the window from now.
    """
    starts = [
        int(entry["datetime"])
        for entry in entries
        if isinstance(entry.get("datetime"), int | float)
        and not isinstance(entry["datetime"], bool)
    ]
    if not starts:
        now = int(datetime.now(UTC).timestamp())
        return now, now + fallback_hours * 3600
    return min(starts), max(starts) + interval_hours * 3600


# ============================================================================
# WEATHER TOOL IMPLEMENTATION CLASSES
# ============================================================================


class GetCurrentWeatherTool(ConnectorTool[GoogleWeatherClient]):
    """Current weather from the instance's Google Weather."""

    connector_type = ConnectorType.GOOGLE_WEATHER
    client_class = GoogleWeatherClient
    uses_global_api_key = True
    registry_enabled = True  # Enable Data Registry mode

    async def execute_api_call(
        self,
        client: GoogleWeatherClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """The conditions now, today's provider range and sun, the alerts of the next day."""
        units = read_units(kwargs.get("units"))
        if units is None:
            return unreadable_units_result(kwargs.get("units"))
        runtime = self.runtime

        # The person's timezone (sunrise/sunset) and language (ADR-323).
        user_timezone, language = await person_timezone_and_language(runtime)
        user_message = location_request(runtime, language)

        point = await weather_point(
            kwargs.get("location"),
            runtime,
            user_message,
            language,
            "weather_location_auto_resolved",
        )
        if isinstance(point, dict):
            return point
        lat, lon, resolved_name, country, own_place = point

        # Every read settles before any is judged: a failed one never leaves the
        # others running on a client the run is about to close.
        weather, days, alerts = settled_or_raise(
            await asyncio.gather(
                client.get_current_weather(lat=lat, lon=lon, units=units, lang=language),
                client.get_daily_summaries(lat, lon, lang=language, days=2),
                read_official_alerts(client, lat, lon, language),
                return_exceptions=True,
            ),
            quiet={1, 2},
        )
        if own_place:
            # The person's place, read now: the companion shows it too (ADR-294) — its
            # sun first, so the weather's signal brings the open page both.
            await publish_companion_sun(user_id, days)
            await publish_companion_weather(user_id, weather)

        # The language rides along in the result so the sync formatter can
        # localize its summary (tool instances are singletons — never stash
        # per-request state on self).
        formatted = _format_current_weather_response(
            weather,
            resolved_name,
            country,
            lat,
            lon,
            units,
            user_timezone,
            # « Today » is the place's date: its provider day, its sun.
            today=today_summary(days or [], str(weather.get("timezone") or user_timezone)),
        )
        now = datetime.now(UTC)
        formatted["data"]["official_alerts"] = official_alerts_view(
            unavailable_or(alerts),
            user_timezone,
            (int(now.timestamp()), int((now + _CURRENT_ALERTS_HORIZON).timestamp())),
        )
        formatted[self._LANGUAGE_RESULT_KEY] = language
        # AQ/pollen enrichment (2026-08): active Google Environment connector
        # ⇒ the answer also carries air quality + in-season pollen. Fail-quiet.
        await attach_environment_extras(formatted, runtime, user_id, lat, lon, language)
        return formatted

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Format current weather as Data Registry UnifiedToolOutput."""
        if not result.get("success"):
            return failure_output(result, "Weather request failed", "weather_api_error")
        return current_output(result, self._language_from_result(result))


class GetWeatherForecastTool(ConnectorTool[GoogleWeatherClient]):
    """Daily forecast from the instance's Google Weather: the provider's own days."""

    connector_type = ConnectorType.GOOGLE_WEATHER
    client_class = GoogleWeatherClient
    uses_global_api_key = True
    registry_enabled = True  # Enable Data Registry mode

    async def execute_api_call(
        self,
        client: GoogleWeatherClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """The asked days from the provider's daily summaries (one cached request)."""
        from src.core.config import get_settings

        max_forecast_days = get_settings().weather_forecast_max_days
        requested_days = kwargs.get("days")
        units = read_units(kwargs.get("units"))
        if units is None:
            return unreadable_units_result(kwargs.get("units"))
        date_ref = kwargs.get("date")  # Temporal reference (e.g., "tomorrow", an ISO date)
        runtime = self.runtime

        # The person's timezone and language (ADR-323).
        user_timezone, language = await person_timezone_and_language(runtime)
        user_message = location_request(runtime, language)

        # Calculate target date from temporal reference in user's timezone
        # Returns: (target_date: str "YYYY-MM-DD", offset: int, is_specific_date: bool)
        try:
            target_date, date_offset, is_specific_date = calculate_target_date(
                date_ref, user_timezone
            )
        except UnreadableDateError as exc:
            return unreadable_date_result(exc.reference, user_timezone)
        days = forecast_window_days(
            requested_days, is_specific_date=is_specific_date, max_days=max_forecast_days
        )
        logger.debug(
            "forecast_date_calculation",
            date_ref=date_ref,
            target_date=target_date,
            offset=date_offset,
            days=days,
            user_timezone=user_timezone,
        )

        # The window holds max_forecast_days days counted from today (offset 0).
        if date_offset >= max_forecast_days:
            return forecast_beyond_refusal(language, max_forecast_days, date_offset)

        point = await weather_point(
            kwargs.get("location"),
            runtime,
            user_message,
            language,
            "forecast_location_auto_resolved",
        )
        if isinstance(point, dict):
            return point
        lat, lon, resolved_name, country, own_place = point

        summaries, alerts = settled_or_raise(
            await asyncio.gather(
                client.get_daily_summaries(lat, lon, lang=language, days=max_forecast_days),
                read_official_alerts(client, lat, lon, language),
                return_exceptions=True,
            ),
            quiet={1},
        )
        if own_place:
            # The days of the person's place carry its sun: the companion's night follows
            # it (ADR-294, follow-up of 2026-12-11).
            await publish_companion_sun(user_id, summaries)
        # Format filtering by target date (not by index offset): before 07:00
        # the provider's first day is still the previous date.
        formatted = _format_forecast_response(
            summaries,
            resolved_name,
            country,
            days,
            units,
            target_date,
            requested_days,
            user_timezone,
        )
        refusal = forecast_window_refusal(
            formatted, target_date, is_specific_date=is_specific_date, language=language
        )
        if refusal is not None:
            return refusal
        data = formatted["data"]
        data["source"] = WEATHER_SOURCE
        data["timezone"] = user_timezone
        first_day = str(data["daily"][0]["date"])
        data["official_alerts"] = official_alerts_view(
            unavailable_or(alerts),
            user_timezone,
            _local_day_window(first_day, len(data["daily"]), user_timezone),
        )
        formatted[self._LANGUAGE_RESULT_KEY] = language
        # Same enrichment as current weather: "can I run tomorrow?" is decided
        # by air quality and pollen. Cached per point, so asking weather then
        # forecast costs one fetch, not two.
        await attach_environment_extras(formatted, runtime, user_id, lat, lon, language)
        return formatted

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Format weather forecast as Data Registry UnifiedToolOutput."""
        if not result.get("success"):
            return failure_output(
                result, "Weather forecast request failed", "weather_forecast_error"
            )
        return forecast_output(result, self._language_from_result(result))


class GetHourlyForecastTool(ConnectorTool[GoogleWeatherClient]):
    """Hour-by-hour or 3-hour forecast from the instance's Google Weather."""

    connector_type = ConnectorType.GOOGLE_WEATHER
    client_class = GoogleWeatherClient
    uses_global_api_key = True
    registry_enabled = True  # Enable Data Registry mode

    async def execute_api_call(
        self,
        client: GoogleWeatherClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """A short window hour by hour; a longer one, or a day, in 3-hour blocks."""
        from src.core.config import get_settings

        max_forecast_days = get_settings().weather_forecast_max_days
        # Out of its published bounds a window is clamped, never refused (ADR-184).
        raw_hours = kwargs.get("hours")
        hours = min(
            max(WEATHER_HOURLY_DEFAULT_WINDOW_HOURS if raw_hours is None else int(raw_hours), 1),
            WEATHER_HOURLY_WINDOW_MAX_HOURS,
        )
        units = read_units(kwargs.get("units"))
        if units is None:
            return unreadable_units_result(kwargs.get("units"))
        date_ref = kwargs.get("date")  # Temporal reference (e.g., "tomorrow", ISO datetime)
        runtime = self.runtime

        # The person's timezone — required to map a requested day (and each
        # entry) to their local calendar date — and language (ADR-323).
        user_timezone, language = await person_timezone_and_language(runtime)
        user_message = location_request(runtime, language)

        # Resolve the requested target day in the user's timezone. When a specific
        # day is asked (e.g. "2026-07-25", or a calendar ISO datetime), the
        # forecast is filtered to that day's blocks instead of a rolling window.
        try:
            target_date, date_offset, is_specific_date = calculate_target_date(
                date_ref, user_timezone
            )
        except UnreadableDateError as exc:
            return unreadable_date_result(exc.reference, user_timezone)

        # Refuse honestly a day past the window, rather than silently returning
        # near-term entries (which reads to the model as "no data").
        if date_offset >= max_forecast_days:
            return forecast_beyond_refusal(language, max_forecast_days, date_offset)

        point = await weather_point(
            kwargs.get("location"), runtime, user_message, language, "hourly_location_auto_resolved"
        )
        if isinstance(point, dict):
            return point
        lat, lon, resolved_name, country, _own_place = point

        interval_hours = BLOCK_HOURS
        if is_specific_date:
            # Enough blocks to cover the target day: the +2 days absorb the
            # UTC<->local boundary (a local day spans two UTC days).
            entries_needed = min(
                (date_offset + 2) * 24 // BLOCK_HOURS,
                GOOGLE_WEATHER_MAX_FORECAST_HOURS // BLOCK_HOURS,
            )
            read = client.get_forecast(
                lat=lat, lon=lon, units=units, lang=language, cnt=entries_needed
            )
        elif hours <= WEATHER_HOURLY_FINE_MAX_HOURS:
            entries_needed, interval_hours = hours, 1
            read = client.get_hourly_forecast(
                lat=lat, lon=lon, lang=language, hours=hours, units=units
            )
        else:
            entries_needed = math.ceil(hours / BLOCK_HOURS)
            read = client.get_forecast(
                lat=lat, lon=lon, units=units, lang=language, cnt=entries_needed
            )
        forecast_data, alerts = settled_or_raise(
            await asyncio.gather(
                read, read_official_alerts(client, lat, lon, language), return_exceptions=True
            ),
            quiet={1},
        )

        # For a specific-day request, filter to that day's entries (in the
        # user's timezone); otherwise keep the rolling near-term window.
        formatted = _format_hourly_response(
            forecast_data,
            resolved_name,
            country,
            entries_needed,
            units,
            target_date=target_date if is_specific_date else None,
            user_timezone=user_timezone,
            interval_hours=interval_hours,
        )

        # Contract: a specific day was asked for but no entry matched (window
        # edge, lowered WEATHER_FORECAST_MAX_DAYS, far-offset timezone). An
        # empty success is indistinguishable from "no data" for the response
        # model — fail loudly with a localized message instead.
        entries = formatted["data"]["hourly"]
        if not entries:
            logger.info(
                "hourly_forecast_no_slots_for_target_date",
                target_date=target_date,
                date_offset=date_offset,
                entries_requested=entries_needed,
                entries_returned=len(forecast_data.get("list", [])),
                user_timezone=user_timezone,
            )
            return {
                "success": False,
                "error": "no_slots_for_date",
                "message": V3Messages.get_weather_no_slots_for_date(language, target_date),
            }

        # The day actually covered by the returned entries: the requested one,
        # or (rolling window) the day the first entry falls on locally.
        covered_date = target_date
        if not is_specific_date:
            first = next(iter(forecast_data.get("list", [])), None)
            if first:
                covered_date = _entry_local_date(first, user_timezone) or target_date
        formatted["data"]["date"] = covered_date
        formatted["data"]["official_alerts"] = official_alerts_view(
            unavailable_or(alerts),
            user_timezone,
            _entries_window(entries, interval_hours, hours),
        )
        formatted[self._LANGUAGE_RESULT_KEY] = language
        return formatted

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Format hourly forecast as Data Registry UnifiedToolOutput."""
        if not result.get("success"):
            return failure_output(result, "Hourly forecast request failed", "hourly_forecast_error")
        return hourly_output(result, self._language_from_result(result))


# ============================================================================
# TOOL INSTANCES (singletons - stateless, credentials fetched per request)
# ============================================================================

_get_current_weather_tool_impl = GetCurrentWeatherTool(
    tool_name="get_current_weather",
    operation="current_weather",
)

_get_weather_forecast_tool_impl = GetWeatherForecastTool(
    tool_name="get_weather_forecast",
    operation="daily_forecast",
)

_get_hourly_forecast_tool_impl = GetHourlyForecastTool(
    tool_name="get_hourly_forecast",
    operation="hourly_forecast",
)


# ============================================================================
# TOOL 1: GET CURRENT WEATHER
# ============================================================================


@connector_tool(name="get_current_weather", agent_name=AGENT_WEATHER, category="read")
async def get_current_weather_tool(
    location: Annotated[
        str | None,
        LOCATION_DESCRIPTION,
    ] = None,
    user_message: Annotated[
        str,
        InjectedToolArg,
        "Original user message (for location phrase detection like 'at home', 'nearby')",
    ] = "",
    date: Annotated[
        str | None,
        InjectedToolArg,
        "Date reference (e.g., 'today', 'now') - ignored, always returns current weather",
    ] = None,
    units: Annotated[str, UNITS_DESCRIPTION] = "metric",
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Get current weather for a location.

    Provides:
    - Temperature (current, feels like, the change over 24 hours) and today's
      provider low and high
    - Weather conditions (clear, cloudy, rain, snow, etc.)
    - Humidity, pressure, visibility, UV, chances of rain and thunderstorm
    - Wind speed, gusts and direction (km/h in metric)
    - Sunrise/sunset times
    - The official alerts in force or announced within 24 hours

    Args:
        location: A city or a postal address; empty for the user's own position
        user_message: Original user message for location phrase detection
        units: 'metric' for Celsius, 'imperial' for Fahrenheit (default: metric)
        runtime: Tool runtime (injected)

    Returns:
        The current weather as a UnifiedToolOutput, its registry item and verdict

    Examples:
        - get_current_weather("Paris")
        - get_current_weather(location="", user_message="weather at home")
        - get_current_weather("Chicago", units="imperial")
    """
    return await _get_current_weather_tool_impl.execute(
        runtime,
        location=location,
        user_message=user_message,
        units=units,
    )


# ============================================================================
# TOOL 2: GET WEATHER FORECAST
# ============================================================================


@connector_tool(name="get_weather_forecast", agent_name=AGENT_WEATHER, category="read")
async def get_weather_forecast_tool(
    location: Annotated[
        str | None,
        LOCATION_DESCRIPTION,
    ] = None,
    user_message: Annotated[
        str,
        InjectedToolArg,
        "Original user message (for location phrase detection like 'at home', 'nearby')",
    ] = "",
    date: Annotated[str | None, FORECAST_DATE_DESCRIPTION] = None,
    days: Annotated[int | None, FORECAST_DAYS_DESCRIPTION] = None,
    units: Annotated[str, UNITS_DESCRIPTION] = "metric",
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Get weather forecast for a location.

    Provides the provider's own daily summaries, up to its ten days:
    - Temperature (low, high)
    - The day's conditions, and the night's words
    - Chances of rain and thunderstorm, rain and snow amounts
    - Wind speed and gusts (km/h in metric), UV index, sunrise and sunset
    - The official alerts in force or announced over the window

    Args:
        location: A city or a postal address; empty for the user's own position
        user_message: Original user message for location phrase detection
        date: Target day, an ISO date or datetime (FORECAST_DATE_DESCRIPTION); a
            value the tool cannot read is refused, never read as today (ADR-310).
        days: Consecutive days from ``date`` (FORECAST_DAYS_DESCRIPTION); omitted, the
            asked day alone, or the whole window without a date.
        units: 'metric' for Celsius, 'imperial' for Fahrenheit (default: metric)
        runtime: Tool runtime (injected)

    Returns:
        The forecast as a UnifiedToolOutput, its registry items and verdict

    Examples:
        - get_weather_forecast("Paris", days=3)
        - get_weather_forecast(location="", user_message="forecast at home", days=5)
    """
    return await _get_weather_forecast_tool_impl.execute(
        runtime,
        location=location,
        user_message=user_message,
        date=date,
        days=days,
        units=units,
    )


# ============================================================================
# TOOL 3: GET HOURLY FORECAST
# ============================================================================


@connector_tool(name="get_hourly_forecast", agent_name=AGENT_WEATHER, category="read")
async def get_hourly_forecast_tool(
    location: Annotated[
        str | None,
        LOCATION_DESCRIPTION,
    ] = None,
    user_message: Annotated[
        str,
        InjectedToolArg,
        "Original user message (for location phrase detection like 'at home', 'nearby')",
    ] = "",
    date: Annotated[
        str | None,
        FORECAST_DATE_DESCRIPTION
        + " Returns that day's 3-hour blocks; omit it for a rolling window from now.",
    ] = None,
    hours: Annotated[int, HOURLY_HOURS_DESCRIPTION] = WEATHER_HOURLY_DEFAULT_WINDOW_HOURS,
    units: Annotated[str, UNITS_DESCRIPTION] = "metric",
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Get the intra-day weather forecast for a location.

    A rolling window of a few hours is stated hour by hour; a longer window, or
    a given day, in 3-hour blocks, each carrying the most severe condition, the
    highest chances and the summed amounts of its three hours (``interval``
    states which). For a whole-day summary prefer get_weather_forecast.

    Provides, per entry:
    - Temperature
    - Weather conditions
    - Chances of rain and thunderstorm, rain and snow amounts
    - Wind speed and gusts (km/h in metric)
    - The official alerts of the period covered

    Args:
        location: A city or a postal address; empty for the user's own position
        user_message: Original user message for location phrase detection
        date: Target day, an ISO date or datetime (FORECAST_DATE_DESCRIPTION); when
            given, only that day's 3-hour blocks are returned. Past the forecast window an
            explicit error is returned. Omit for a rolling near-term window.
        hours: Rolling window size in hours when no date is given (HOURLY_HOURS_DESCRIPTION)
        units: 'metric' for Celsius, 'imperial' for Fahrenheit (default: metric)
        runtime: Tool runtime (injected)

    Returns:
        The forecast as a UnifiedToolOutput, its registry item and verdict

    Examples:
        - get_hourly_forecast("Paris", hours=12)
        - get_hourly_forecast("Paris", date="2026-07-25")  # that day's 3-hour blocks
        - get_hourly_forecast(location="", user_message="hourly weather at home")
    """
    return await _get_hourly_forecast_tool_impl.execute(
        runtime,
        location=location,
        user_message=user_message,
        date=date,
        hours=hours,
        units=units,
    )


# ============================================================================
# EXPORTS
# ============================================================================

__all__ = [
    "get_current_weather_tool",
    "get_weather_forecast_tool",
    "get_hourly_forecast_tool",
]
