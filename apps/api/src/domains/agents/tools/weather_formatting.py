"""Pure formatters for the weather client's payloads.

Extracted from ``weather_tools`` (file-size ratchet): these functions shape the
weather client's responses — LIA's internal weather shape, historically
OpenWeatherMap's JSON — into the tool-facing dict contract. They are pure — no
I/O, no runtime/session state — and therefore unit-testable in isolation.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.i18n_v3 import V3Messages
from src.core.time_utils import format_time_only, parse_rfc3339
from src.domains.agents.display.values import list_values, scalar_text
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.weather_fields import (
    WEATHER_SOURCE,
    degrees,
    extra_fields,
    finite_number,
    in_units,
    mapping,
    measurement,
    observation,
    probability,
    temperature_unit,
    weather_timezone,
    wind_speed,
)
from src.domains.agents.weather.catalogue_manifests import WEATHER_UNITS


def _local_time(epoch: object, user_timezone: str) -> str:
    """An epoch instant as HH:MM on the person's wall clock, or "" when unknown."""
    instant = observation(finite_number(epoch))
    return format_time_only(instant, weather_timezone(user_timezone)) if instant else ""


def _format_current_weather_response(
    weather: dict[str, Any],
    resolved_name: str,
    country: str,
    lat: float,
    lon: float,
    units: str,
    user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
    today: Mapping[str, object] | None = None,
) -> dict[str, Any]:
    """Format current weather API response.

    Args:
        weather: The weather client's current conditions
        resolved_name: Resolved location name
        country: Country code
        lat: Latitude
        lon: Longitude
        units: Temperature units (metric/imperial)
        user_timezone: User's IANA timezone for sunrise/sunset formatting
        today: The provider's summary of the local today (``today_summary``):
            its sunrise and sunset, and its low and high, the range the
            dashboard shows. Without it, the last 24 hours' observed range.
    """
    temp_unit = temperature_unit(units)
    day = mapping(today)

    main = mapping(weather.get("main"))
    wind = mapping(weather.get("wind"))
    weather_info = next(
        (
            mapping(value)
            for value in list_values(weather.get("weather"))
            if isinstance(value, dict)
        ),
        {},
    )
    visibility = finite_number(weather.get("visibility"))
    sys_info = mapping(weather.get("sys"))

    # Use city name from API if resolved_name is empty (auto-resolved without address)
    location_name = resolved_name
    if not resolved_name:
        # The client names the place in "name"
        api_city = weather.get("name", "")
        if api_city:
            location_name = api_city

    low = in_units(day.get("temp_min"), "temperature", units)
    high = in_units(day.get("temp_max"), "temperature", units)
    return {
        "success": True,
        "data": {
            "source": WEATHER_SOURCE,
            "location": {
                "name": location_name,
                "country": country or sys_info.get("country", ""),
                "lat": lat,
                "lon": lon,
            },
            "weather": {
                "temperature": measurement(main.get("temp"), temp_unit),
                "feels_like": measurement(main.get("feels_like"), temp_unit),
                "temp_min": (
                    degrees(low, units)
                    if low is not None
                    else measurement(main.get("temp_min"), temp_unit)
                ),
                "temp_max": (
                    degrees(high, units)
                    if high is not None
                    else measurement(main.get("temp_max"), temp_unit)
                ),
                "description": scalar_text(weather_info.get("description")),
                "icon": scalar_text(weather_info.get("icon")),
                "weather_main": scalar_text(weather_info.get("main")),
                "humidity": measurement(main.get("humidity"), "%"),
                "pressure": measurement(main.get("pressure"), " hPa"),
                "visibility": (
                    f"{visibility / 1000:.1f} km"
                    if visibility is not None and visibility >= 0
                    else ""
                ),
                "wind": {
                    "speed": wind_speed(wind.get("speed"), units),
                    "direction": measurement(wind.get("deg"), "°"),
                    "gust": wind_speed(wind.get("gust"), units),
                },
                "sunrise": _local_time(day.get("sunrise", sys_info.get("sunrise")), user_timezone),
                "sunset": _local_time(day.get("sunset", sys_info.get("sunset")), user_timezone),
                **extra_fields(weather, units),
            },
        },
    }


def _highest(halves: list[Mapping[str, object]], key: str) -> float | None:
    values = [value for half in halves if (value := finite_number(half.get(key))) is not None]
    return max(values) if values else None


def _total(halves: list[Mapping[str, object]], key: str) -> str:
    values = [value for half in halves if (value := finite_number(half.get(key))) is not None]
    return f"{round(sum(values), 1):g} mm" if values else ""


def _daily_reading(summary: Mapping[str, object], units: str, user_timezone: str) -> dict[str, Any]:
    """One provider day as the tool states it.

    The condition, its words and its glyph are the DAYTIME half's, kept paired
    (the night's when the provider gives no day); the night's words ride
    beside them. Chances and wind are the day's highest, amounts the day's sum.
    """
    day, night = mapping(summary.get("day")), mapping(summary.get("night"))
    shown = day or night
    halves = [half for half in (day, night) if half]
    reading: dict[str, Any] = {
        "date": summary.get("date"),
        "temp": {
            "min": degrees(in_units(summary.get("temp_min"), "temperature", units), units),
            "max": degrees(in_units(summary.get("temp_max"), "temperature", units), units),
        },
        "description": scalar_text(shown.get("description")),
        "icon": scalar_text(shown.get("icon")),
        "weather_main": scalar_text(shown.get("main")),
    }
    extras: dict[str, object] = {
        "night_description": scalar_text(night.get("description")) if day else "",
        "precipitation_probability": probability(_highest(halves, "pop")),
        "thunderstorm_probability": probability(_highest(halves, "thunder_pop")),
        "rain_amount": _total(halves, "rain_mm"),
        "snow_amount": _total(halves, "snow_mm"),
        "wind_speed": wind_speed(in_units(_highest(halves, "wind_speed"), "speed", units), units),
        "wind_gust": wind_speed(in_units(_highest(halves, "wind_gust"), "speed", units), units),
        "uv_index": finite_number(day.get("uvi")),
        "sunrise": _local_time(summary.get("sunrise"), user_timezone),
        "sunset": _local_time(summary.get("sunset"), user_timezone),
    }
    reading.update({key: value for key, value in extras.items() if value not in (None, "")})
    return reading


def _format_forecast_response(
    summaries: list[dict[str, Any]],
    resolved_name: str,
    country: str,
    days: int,
    units: str,
    target_date: str,
    requested_days: int | None = None,
    user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
) -> dict[str, Any]:
    """Format the provider's daily summaries (``GoogleWeatherClient.get_daily_summaries``).

    Args:
        summaries: The provider's days, dated in the place's local calendar.
        resolved_name: Location name
        country: Country code
        days: Number of days to return (the bounded window)
        units: Temperature units (metric/imperial)
        target_date: Start date in YYYY-MM-DD format (user's timezone). Filter keeps days >= this date.
        requested_days: The count the caller asked for, stated in the result so a window
            cut by the horizon or the bound is visible; None when omitted.
        user_timezone: The person's IANA timezone (sunrise and sunset times).
    """
    # Filter by actual date instead of a blind index offset: before 07:00 the
    # provider's first day is still the previous date.
    selected = [day for day in summaries if str(day.get("date", "")) >= target_date][:days]
    daily_forecasts = [_daily_reading(day, units, user_timezone) for day in selected]
    return {
        "success": True,
        "data": {
            "location": {
                "name": resolved_name,
                "country": country,
            },
            "forecast_days": len(daily_forecasts),
            "requested_days": days if requested_days is None else requested_days,
            "daily": daily_forecasts,
        },
    }


#: Temperature scales read as the unit system that serves them.
_UNIT_SCALES = {"celsius": "metric", "fahrenheit": "imperial"}


def read_units(raw: object) -> str | None:
    """The units a weather call is served in, or None when they cannot be read.

    Absent means metric; a case or spacing variant of a published value is that
    value, and the scale's own name is read (never published, like the dates of
    ADR-310); anything else is unreadable and refused, never sent on: a provider
    answers an unknown system in Kelvin.

    Args:
        raw: The ``units`` argument as the call carried it.

    Returns:
        One of ``WEATHER_UNITS``, or None.
    """
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return WEATHER_UNITS[0]
    value = raw.strip().lower() if isinstance(raw, str) else None
    value = _UNIT_SCALES.get(value or "", value)
    return value if value in WEATHER_UNITS else None


def unreadable_units_result(raw: object) -> dict[str, Any]:
    """The INVALID_INPUT failure for units the tool cannot read, naming the accepted ones."""
    return {
        "success": False,
        "error": "invalid_units",
        "error_code": ToolErrorCode.INVALID_INPUT.value,
        "message": (
            f"Unreadable units {str(raw)[:40]!r}: pass one of "
            f"{', '.join(WEATHER_UNITS)}, or omit them for {WEATHER_UNITS[0]}."
        ),
    }


def forecast_beyond_refusal(language: str, max_days: int, date_offset: int) -> dict[str, Any]:
    """The refusal owed when the asked day lies past the forecast horizon.

    Args:
        language: The person's language.
        max_days: The published window (``WEATHER_FORECAST_MAX_DAYS``).
        date_offset: Days between today and the asked day.

    Returns:
        The ``date_beyond_forecast`` refusal payload.
    """
    return {
        "success": False,
        "error": "date_beyond_forecast",
        "message": V3Messages.get_forecast_beyond_limit(language, max_days, date_offset),
    }


def forecast_window_refusal(
    formatted: dict[str, Any], target_date: str, *, is_specific_date: bool, language: str
) -> dict[str, Any] | None:
    """The refusal owed when the forecast does not hold the day asked for, else None.

    An empty window, or a specific date whose first returned day is another one
    (late evening, the provider no longer covers today), is refused: serving
    another day as the one asked answers another question (ADR-310).

    Args:
        formatted: The result of ``_format_forecast_response``.
        target_date: The asked day, YYYY-MM-DD in the person's timezone.
        is_specific_date: Whether a specific date was asked.
        language: The person's language.

    Returns:
        The refusal payload, or None when the window holds the asked day.
    """
    daily = formatted["data"]["daily"]
    if daily and (not is_specific_date or daily[0]["date"] == target_date):
        return None
    return {
        "success": False,
        "error": "no_forecast_for_date",
        "message": V3Messages.get_weather_no_daily_forecast_for_date(language, target_date),
    }


def _entry_local_datetime(entry: dict[str, Any], user_timezone: str) -> datetime | None:
    """Project a 3-hour forecast entry onto the user's local wall clock.

    The ``dt`` field is a UTC unix timestamp and ``dt_txt`` its UTC rendering;
    presenting either verbatim misstates the time by the user's
    offset (a slot at 12:00 in Paris reads "10:00"). Everything user-facing must
    go through this projection.

    Args:
        entry: A raw forecast entry (expects ``dt``).
        user_timezone: The user's IANA timezone (e.g. "Europe/Paris").

    Returns:
        The timezone-aware local datetime, or None when ``dt`` is absent.
    """
    ts = finite_number(entry.get("dt"))
    tz = ZoneInfo(weather_timezone(user_timezone))
    if ts is None:
        raw = scalar_text(entry.get("dt_txt"))
        parsed = parse_rfc3339(raw.replace(" ", "T") + "Z")
        return parsed.astimezone(tz) if parsed else None
    try:
        return datetime.fromtimestamp(ts, tz=tz)
    except ValueError, OverflowError, OSError:
        return None


def _entry_local_date(entry: dict[str, Any], user_timezone: str) -> str:
    """Return the user-local calendar date (YYYY-MM-DD) of a 3-hour forecast entry.

    A single local day spans two UTC days, so the slot must be projected into the
    user's timezone to be grouped under the correct calendar date.

    Args:
        entry: A raw forecast entry (expects ``dt``; falls back to ``dt_txt``).
        user_timezone: The user's IANA timezone (e.g. "Europe/Paris").

    Returns:
        The local date in ISO ``YYYY-MM-DD`` format, or "" if undeterminable.
    """
    local = _entry_local_datetime(entry, user_timezone)
    if local is None:
        return ""
    return local.date().isoformat()


def _hourly_reading(entry: dict[str, object], units: str, user_timezone: str) -> dict[str, object]:
    temp_unit = temperature_unit(units)
    main = mapping(entry.get("main"))
    wind = mapping(entry.get("wind"))
    weather_info = next(
        (mapping(value) for value in list_values(entry.get("weather")) if isinstance(value, dict)),
        {},
    )
    local_dt = _entry_local_datetime(entry, user_timezone)
    return {
        "datetime": entry.get("dt"),
        "datetime_text": local_dt.strftime("%Y-%m-%d %H:%M:%S") if local_dt is not None else "",
        "temp": measurement(main.get("temp"), temp_unit),
        "feels_like": measurement(main.get("feels_like"), temp_unit),
        "description": scalar_text(weather_info.get("description")),
        "icon": scalar_text(weather_info.get("icon")),
        "weather_main": scalar_text(weather_info.get("main")),
        "humidity": measurement(main.get("humidity"), "%"),
        "precipitation_probability": probability(entry.get("pop")),
        "wind_speed": wind_speed(wind.get("speed"), units),
        **extra_fields(entry, units),
    }


def _format_hourly_response(
    forecast_data: dict[str, Any],
    resolved_name: str,
    country: str,
    entries_needed: int,
    units: str,
    target_date: str | None = None,
    user_timezone: str = "UTC",
    interval_hours: int = 3,
) -> dict[str, Any]:
    """Format hourly forecast API response.

    Args:
        forecast_data: The client's forecast payload: hours, or 3-hour blocks.
        resolved_name: Location name (empty triggers API city-name substitution).
        country: Country code.
        entries_needed: Sliding-window size used when no specific day is requested.
        units: Temperature units (metric/imperial).
        target_date: When set (YYYY-MM-DD, user timezone), keep only that day's
            entries instead of the rolling ``entries_needed`` window.
        user_timezone: User's IANA timezone. Used both to map each entry to a local
            calendar date AND to render ``datetime_text`` on the user's wall clock:
            the raw ``dt_txt`` is UTC and would misstate every hour by the offset.
        interval_hours: Hours each entry covers (1, or 3 for a block), stated as is.
    """
    # Use city name from API if resolved_name is empty (auto-resolved without address)
    location_name = resolved_name
    if not resolved_name:
        # The client names the place in "city.name"
        city_data = forecast_data.get("city", {})
        api_city = city_data.get("name", "")
        if api_city:
            location_name = api_city
        if not country:
            country = city_data.get("country", "")

    forecast_list = [
        entry for entry in list_values(forecast_data.get("list")) if isinstance(entry, dict)
    ]

    # Specific-day request: keep that day's entries (projected to the user's local
    # date). Otherwise: rolling near-term window of the first ``entries_needed``.
    if target_date is not None:
        selected_entries = [
            e for e in forecast_list if _entry_local_date(e, user_timezone) == target_date
        ]
    else:
        selected_entries = forecast_list[:entries_needed]

    hourly_forecasts = [_hourly_reading(entry, units, user_timezone) for entry in selected_entries]

    return {
        "success": True,
        "data": {
            "location": {
                "name": location_name,
                "country": country,
            },
            "interval": "1 hour" if interval_hours == 1 else f"{interval_hours} hours",
            "interval_hours": interval_hours,
            "forecast_entries": len(hourly_forecasts),
            "timezone": weather_timezone(user_timezone),
            "hourly": hourly_forecasts,
            "source": WEATHER_SOURCE,
        },
    }
