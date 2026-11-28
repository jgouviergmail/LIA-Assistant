"""The dashboard's weather card: the weather client's answers as ``WeatherData``.

Pure: no I/O. The card states the provider's own figures — today's low and high
are its daily summary's, the same the assistant's answers read — the next hours
hour by hour, and the official alerts the authorities issued for the period.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.core.geo_utils import wind_deg_to_cardinal
from src.domains.briefing.constants import BRIEFING_FORECAST_ALERT_HORIZON_HOURS
from src.domains.briefing.daily_strip import (
    WEATHER_EMOJI_DEFAULT,
    WEATHER_EMOJI_MAP,
    daily_items_from_summaries,
)
from src.domains.briefing.forecast_alert import BRIEFING_CARD_ALERT_RULE, detect_forecast_alert
from src.domains.briefing.schemas import (
    AirQuality,
    HourlyForecastPoint,
    OfficialAlertItem,
    OfficialAlertsData,
    PollenItem,
    WeatherData,
)
from src.domains.connectors.clients.google_weather_alerts import PublicAlert
from src.domains.connectors.clients.google_weather_projection import today_summary
from src.domains.connectors.official_alerts import OfficialAlertsReading, alerts_within

#: The hours the card's chart and its forecast alert read: the alert's horizon.
_HOURLY_POINTS = BRIEFING_FORECAST_ALERT_HORIZON_HOURS
#: Hours of the « next 3 h » chance of rain.
_NEXT_HOURS_FOR_POP = 3
#: The card states the official alerts of its 24 hours.
_ALERTS_HORIZON = timedelta(hours=BRIEFING_FORECAST_ALERT_HORIZON_HOURS)


def format_weather_data(
    *,
    current: dict[str, Any],
    forecast: dict[str, Any],
    city: str | None,
    user_tz: ZoneInfo,
    daily_forecast_days: int,
    now: datetime,
    daily_summaries: list[dict[str, Any]],
    environment: dict[str, Any] | None = None,
    official_alerts: OfficialAlertsReading | None = None,
) -> WeatherData:
    """Build a WeatherData payload from the weather client's responses.

    Description is taken from the API (already localized via the ``lang`` param).
    Today's low and high, and its sun, are the provider's summary of the PLACE's
    today; the chance of rain is the next three hours' highest. Wind speed is
    converted from m/s to km/h.

    Args:
        current: Response of ``client.get_current_weather()``.
        forecast: Response of ``client.get_hourly_forecast()``: the hours of the
            alert's horizon, the hour under way first.
        city: Reverse-geocoded city name (or None if resolution failed).
        user_tz: User timezone for time labels.
        daily_forecast_days: Number of forecast days to return (caller passes
            ``settings.briefing_weather_daily_forecast_days`` — keeps this
            formatter pure / free of global state).
        now: Reference instant of the forecast alert's 24-hour horizon.
        daily_summaries: The provider's own daily summaries (W1b,
            ``GoogleWeatherClient.get_daily_summaries``), whose low and high cover
            the whole day.
        environment: Optional AQ/pollen extras (2026-08) as returned by
            ``weather_environment_enrichment.fetch_environment_extras``.
        official_alerts: The official alerts reading of the place
            (``read_official_alerts``); None leaves the card without the block.

    Returns:
        WeatherData ready for the UI.
    """
    main = current.get("main", {}) or {}
    temp = float(main.get("temp", 0.0))

    weather_arr = current.get("weather", []) or []
    first = weather_arr[0] if weather_arr else {}
    condition_code = first.get("main", "Unknown") or "Unknown"
    description = (first.get("description") or "").strip()
    if description:
        # A provider may answer a lowercase description — capitalize the first letter
        description = description[0].upper() + description[1:]

    icon_emoji = WEATHER_EMOJI_MAP.get(condition_code, WEATHER_EMOJI_DEFAULT)

    # Wind: convert m/s → km/h, format cardinal direction.
    wind = current.get("wind", {}) or {}
    wind_speed_ms = wind.get("speed")
    wind_speed_kmh: float | None = (
        round(float(wind_speed_ms) * 3.6, 1) if wind_speed_ms is not None else None
    )
    # A CODE, not a label: the frontend resolves it through
    # `dashboard.weather.wind_cardinal.*` (never a pre-translated payload).
    wind_direction_cardinal: str | None = wind_deg_to_cardinal(wind.get("deg"))

    # « Today » is the place's date: its provider day, its sun (the client
    # carries the place's zone; the person's when it gave none).
    today = today_summary(daily_summaries, str(current.get("timezone") or user_tz.key)) or {}

    return WeatherData(
        temperature_c=round(temp, 1),
        temperature_min_c=_rounded(today.get("temp_min")),
        temperature_max_c=_rounded(today.get("temp_max")),
        condition_code=condition_code,
        description=description or condition_code,
        icon_emoji=icon_emoji,
        location_city=city,
        wind_speed_kmh=wind_speed_kmh,
        wind_direction_cardinal=wind_direction_cardinal,
        precipitation_probability=_next_hours_pop(forecast),
        forecast_alert=detect_forecast_alert(
            current=current,
            forecast=forecast,
            user_tz=user_tz,
            now=now,
            rule=BRIEFING_CARD_ALERT_RULE,
        ),
        daily_forecast=daily_items_from_summaries(daily_summaries, daily_forecast_days),
        air_quality=_air_quality_from_extras(environment),
        pollen=_pollen_from_extras(environment),
        feels_like_c=_rounded(main.get("feels_like")),
        humidity_percent=_rounded(main.get("humidity")),
        pressure_hpa=_rounded(main.get("pressure")),
        uv_index=_rounded(current.get("uvi")),
        sunrise_local=_local_clock(today.get("sunrise"), user_tz),
        sunset_local=_local_clock(today.get("sunset"), user_tz),
        hourly_forecast=_hourly_points(forecast, user_tz),
        official_alerts=official_alerts_data(official_alerts, now, user_tz, _ALERTS_HORIZON),
        today_iso=now.astimezone(user_tz).date().isoformat(),
    )


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _rounded(value: object) -> float | None:
    number = _finite(value)
    return round(number, 1) if number is not None else None


def _local_clock(epoch: object, user_tz: ZoneInfo) -> str | None:
    """An epoch instant as 'HH:MM' on the person's clock, or None when unreadable."""
    number = _finite(epoch)
    if number is None:
        return None
    try:
        return datetime.fromtimestamp(number, tz=user_tz).strftime("%H:%M")
    except ValueError, OverflowError, OSError:
        return None


def _percent(pop: object) -> int | None:
    """An OWM ``pop`` (0..1) in percent, clamped; None when unreadable."""
    value = _finite(pop)
    return round(max(0.0, min(1.0, value)) * 100) if value is not None else None


def _next_hours_pop(forecast: dict[str, Any]) -> float | None:
    """The highest chance of rain (0.0 – 1.0) over the next three hours."""
    entries = (forecast.get("list") or [])[:_NEXT_HOURS_FOR_POP]
    chances = [percent for entry in entries if (percent := _percent(entry.get("pop"))) is not None]
    return max(chances) / 100 if chances else None


def _hourly_points(forecast: dict[str, Any], user_tz: ZoneInfo) -> list[HourlyForecastPoint]:
    """The chart's hours: each with a readable start and temperature, in order."""
    points: list[HourlyForecastPoint] = []
    for entry in (forecast.get("list") or [])[:_HOURLY_POINTS]:
        start, temp = _finite(entry.get("dt")), _finite((entry.get("main") or {}).get("temp"))
        if start is None or temp is None:
            continue
        try:
            instant = datetime.fromtimestamp(start, tz=UTC)
        except ValueError, OverflowError, OSError:
            continue
        weather = entry.get("weather") or [{}]
        points.append(
            HourlyForecastPoint(
                starts_at=instant,
                time_local=instant.astimezone(user_tz).strftime("%H:%M"),
                temperature_c=round(temp, 1),
                precipitation_percent=_percent(entry.get("pop")),
                condition_code=str(weather[0].get("main") or "Unknown"),
            )
        )
    return points


def official_alerts_data(
    reading: OfficialAlertsReading | None,
    now: datetime,
    user_tz: ZoneInfo,
    horizon: timedelta,
) -> OfficialAlertsData | None:
    """The official alerts in force or announced within ``horizon`` of ``now``."""
    if reading is None:
        return None
    end = now + horizon
    period = alerts_within(reading, (int(now.timestamp()), int(end.timestamp())))
    return OfficialAlertsData(
        state=period["state"],
        alerts=[_alert_item(alert, now, user_tz) for alert in period["alerts"]],
        truncated=period["truncated"],
    )


def _alert_item(alert: PublicAlert, now: datetime, user_tz: ZoneInfo) -> OfficialAlertItem:
    """One official alert with its instants on the person's clock."""
    start = datetime.fromtimestamp(alert["start"], tz=UTC)
    end = datetime.fromtimestamp(alert["end"], tz=UTC) if alert["end"] is not None else None
    local_start = start.astimezone(user_tz)
    local_end = end.astimezone(user_tz) if end is not None else None
    return OfficialAlertItem(
        title=alert["title"],
        severity=alert["severity"],
        event_type=alert["event_type"],
        starts_at=start,
        ends_at=end,
        starts_local=local_start.strftime("%H:%M"),
        starts_date_iso=local_start.date().isoformat(),
        ends_local=local_end.strftime("%H:%M") if local_end is not None else None,
        ends_date_iso=local_end.date().isoformat() if local_end is not None else None,
        in_force=start <= now,
        source_name=alert["source_name"],
        source_url=alert["source_url"],
    )


def _air_quality_from_extras(environment: dict[str, Any] | None) -> AirQuality | None:
    """AirQuality from the enrichment extras, or None when unusable.

    ``has_air_quality`` is the authority: a national index legitimately has a
    category and no number, so truthiness of the value would drop it.
    """
    if not environment or not environment.get("has_air_quality"):
        return None
    value = environment.get("aqi")
    return AirQuality(
        value=int(value) if isinstance(value, int | float) else None,
        category=str(environment.get("aqi_category", "")),
        index_label=str(environment.get("aqi_label", "")),
    )


def _pollen_from_extras(environment: dict[str, Any] | None) -> list[PollenItem]:
    """In-season pollen items from the enrichment extras ([] when absent)."""
    if not environment:
        return []
    items = environment.get("pollen") or []
    return [
        PollenItem(
            name=str(item.get("name", "")),
            category=str(item.get("category", "")),
            index=item.get("index") if isinstance(item.get("index"), int) else None,
        )
        for item in items
        if isinstance(item, dict) and item.get("name")
    ]
