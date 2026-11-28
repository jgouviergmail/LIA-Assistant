"""The weather page's reading, projected from the weather client's answers.

Pure: no I/O. Reads LIA's internal weather shape (wind in m/s, the OWM ``main``
codes) and the provider's daily summaries, and states them in the page's units
(km/h, Celsius) and on the person's clock. A measure the provider did not give
stays ``None``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from src.core.geo_utils import wind_deg_to_cardinal
from src.domains.briefing.schemas import OfficialAlertsData
from src.domains.briefing.weather_page_schemas import (
    PlaceSource,
    WeatherDaysData,
    WeatherPageData,
    WeatherPageDay,
    WeatherPageHour,
    WeatherPageNow,
    WeatherPagePlace,
    WeatherPageToday,
)
from src.domains.connectors.clients.google_weather_projection import today_summary
from src.domains.connectors.clients.weather_normalization import dominant_condition

#: m/s to km/h: the page states wind in the dashboard's unit.
_KMH_PER_MS = 3.6
#: The hours the page's hourly section reads.
WEATHER_PAGE_HOURS = 24


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _rounded(value: object, digits: int = 1) -> float | None:
    number = _number(value)
    return round(number, digits) if number is not None else None


def _kmh(value: object) -> float | None:
    speed = _number(value)
    return round(speed * _KMH_PER_MS) if speed is not None and speed >= 0 else None


def _percent(fraction: object) -> int | None:
    value = _number(fraction)
    return round(max(0.0, min(1.0, value)) * 100) if value is not None else None


def _clock(epoch: object, zone: ZoneInfo) -> str | None:
    instant = _number(epoch)
    if instant is None:
        return None
    try:
        return datetime.fromtimestamp(instant, tz=zone).strftime("%H:%M")
    except ValueError, OverflowError, OSError:
        return None


def _condition(entry: Mapping[str, Any]) -> tuple[str, str, bool]:
    """(OWM main code, the provider's words, daylight) of an OWM-shaped entry."""
    weather = entry.get("weather")
    first = _mapping(weather[0]) if isinstance(weather, list) and weather else {}
    icon = str(first.get("icon") or "")
    return (
        str(first.get("main") or "Unknown"),
        str(first.get("description") or ""),
        not icon.endswith("n"),
    )


def _now(current: Mapping[str, Any]) -> WeatherPageNow:
    main, wind = _mapping(current.get("main")), _mapping(current.get("wind"))
    code, words, is_day = _condition(current)
    visibility = _number(current.get("visibility"))
    rain = _mapping(current.get("rain"))
    degrees = _number(wind.get("deg"))
    return WeatherPageNow(
        temperature_c=_rounded(main.get("temp")),
        feels_like_c=_rounded(main.get("feels_like")),
        condition_code=code,
        description=words,
        is_day=is_day,
        humidity_percent=_rounded(main.get("humidity"), 0),
        dew_point_c=_rounded(main.get("dew_point")),
        pressure_hpa=_rounded(main.get("pressure"), 0),
        visibility_km=round(visibility / 1000, 1) if visibility is not None else None,
        uv_index=_rounded(current.get("uvi")),
        cloud_cover_percent=_rounded(_mapping(current.get("clouds")).get("all"), 0),
        wind_kmh=_kmh(wind.get("speed")),
        gust_kmh=_kmh(wind.get("gust")),
        wind_degrees=degrees,
        wind_cardinal=wind_deg_to_cardinal(degrees) if degrees is not None else None,
        precipitation_percent=_percent(current.get("pop")),
        rain_last_hour_mm=_rounded(rain.get("1h"), 2),
        thunderstorm_percent=_percent(current.get("thunder_pop")),
        wind_chill_c=_rounded(main.get("wind_chill")),
        heat_index_c=_rounded(main.get("heat_index")),
        change_24h_c=_rounded(main.get("temp_change_24h")),
        precipitation_24h_mm=_rounded(current.get("precipitation_24h"), 1),
    )


def _today(summary: Mapping[str, Any], zone: ZoneInfo) -> WeatherPageToday:
    moon = summary.get("moon_phase")
    return WeatherPageToday(
        temp_min_c=_rounded(summary.get("temp_min")),
        temp_max_c=_rounded(summary.get("temp_max")),
        sunrise_local=_clock(summary.get("sunrise"), zone),
        sunset_local=_clock(summary.get("sunset"), zone),
        moon_phase=moon if isinstance(moon, str) else None,
    )


def _hour(entry: Mapping[str, Any], zone: ZoneInfo) -> WeatherPageHour | None:
    start, temp = _number(entry.get("dt")), _rounded(_mapping(entry.get("main")).get("temp"))
    if start is None or temp is None:
        return None
    try:
        instant = datetime.fromtimestamp(start, tz=UTC)
    except ValueError, OverflowError, OSError:
        return None
    code, words, is_day = _condition(entry)
    return WeatherPageHour(
        starts_at=instant,
        time_local=instant.astimezone(zone).strftime("%H:%M"),
        temperature_c=temp,
        feels_like_c=_rounded(_mapping(entry.get("main")).get("feels_like")),
        condition_code=code,
        description=words,
        is_day=is_day,
        precipitation_percent=_percent(entry.get("pop")),
        wind_kmh=_kmh(_mapping(entry.get("wind")).get("speed")),
    )


def _highest(halves: list[Mapping[str, Any]], key: str) -> int | None:
    chances = [value for half in halves if (value := _percent(half.get(key))) is not None]
    return max(chances) if chances else None


def _day(summary: Mapping[str, Any], zone: ZoneInfo) -> WeatherPageDay:
    day, night = _mapping(summary.get("day")), _mapping(summary.get("night"))
    shown = day or night
    halves = [half for half in (day, night) if half]
    conditions = summary.get("conditions")
    return WeatherPageDay(
        date_iso=str(summary["date"]),
        temp_min_c=round(float(summary["temp_min"]), 1),
        temp_max_c=round(float(summary["temp_max"]), 1),
        # The daytime half's condition and words, kept paired; the strip's
        # most severe condition when the provider gave no half's words.
        condition_code=str(
            shown.get("main")
            or dominant_condition(list(conditions) if isinstance(conditions, list) else [])
        ),
        description=str(shown.get("description") or ""),
        precipitation_percent=_highest(halves, "pop"),
        thunderstorm_percent=_highest(halves, "thunder_pop"),
        sunrise_local=_clock(summary.get("sunrise"), zone),
        sunset_local=_clock(summary.get("sunset"), zone),
    )


def build_weather_page(
    *,
    current: Mapping[str, Any],
    hourly: Mapping[str, Any],
    days: list[dict[str, Any]],
    official_alerts: OfficialAlertsData,
    city: str | None,
    source: PlaceSource,
    user_tz: ZoneInfo,
    now: datetime,
) -> WeatherPageData:
    """The page's reading from the client's answers.

    Args:
        current: ``GoogleWeatherClient.get_current_weather`` (metric).
        hourly: ``GoogleWeatherClient.get_hourly_forecast`` (metric).
        days: ``GoogleWeatherClient.get_daily_summaries``.
        official_alerts: The official alerts of the page's period.
        city: The place's reverse-geocoded name, when resolved.
        source: Where the place comes from.
        user_tz: The person's zone (every clock on the page).
        now: The reading's instant.

    Returns:
        The page's data.
    """
    place_zone = str(current.get("timezone") or user_tz.key)
    hours = [
        hour
        for entry in (hourly.get("list") or [])[:WEATHER_PAGE_HOURS]
        if isinstance(entry, dict) and (hour := _hour(entry, user_tz)) is not None
    ]
    return WeatherPageData(
        place=WeatherPagePlace(name=city, source=source),
        today_iso=now.astimezone(user_tz).date().isoformat(),
        now=_now(current),
        today=_today(today_summary(days, place_zone) or {}, user_tz),
        hours=hours,
        days=[_day(summary, user_tz) for summary in days],
        official_alerts=official_alerts,
    )


def build_weather_days(
    *,
    days: list[dict[str, Any]],
    city: str | None,
    source: PlaceSource,
    user_tz: ZoneInfo,
) -> WeatherDaysData:
    """The provider's days alone, projected exactly as the page projects them.

    Args:
        days: ``GoogleWeatherClient.get_daily_summaries``.
        city: The place's name, when a reader already resolved it.
        source: Where the place comes from.
        user_tz: The person's zone (the days' sun times).

    Returns:
        The days and their place.
    """
    return WeatherDaysData(
        place=WeatherPagePlace(name=city, source=source),
        days=[_day(summary, user_tz) for summary in days],
    )
