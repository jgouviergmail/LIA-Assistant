"""Known weather measures, with explicit units and accumulation periods.

LIA's internal weather shape carries wind in m/s (OWM's metric unit) and
temperatures in °C; the client converts an imperial request to °F and mph. What
a tool states follows the dashboard: wind in km/h in metric, mph in imperial —
one unit for one fact, wherever the person reads it.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from math import isfinite
from typing import Final, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.domains.agents.display.values import scalar_text


def mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


#: The source every weather payload carries: the instance's Google Weather. Registry
#: items written before 2026-11-20 may still say ``openweathermap`` (a retired
#: provider): they are read as the record they are, never rewritten.
WEATHER_SOURCE: Final = "google_weather"

#: m/s to km/h, and m/s to mph.
_KMH_PER_MS: Final = 3.6
_MPH_PER_MS: Final = 2.23693629


def finite_number(value: object) -> float | None:
    if not isinstance(value, int | float) or isinstance(value, bool):
        return None
    return float(value) if isfinite(value) else None


def measurement(value: object, unit: str) -> str:
    number = finite_number(value)
    return f"{scalar_text(value)}{unit}" if number is not None else ""


def temperature_unit(units: str) -> str:
    """The symbol of the temperatures a request in ``units`` is served in."""
    return "°C" if units == "metric" else "°F"


def wind_speed(value: object, units: str) -> str:
    """A wind speed as stated to the person: km/h in metric, mph in imperial.

    Args:
        value: The speed as the weather shape carries it — m/s for a metric
            request, mph once the client converted an imperial one.
        units: ``metric`` or ``imperial``.

    Returns:
        The rounded speed with its unit, or "" when unreadable.
    """
    number = finite_number(value)
    if number is None or number < 0:
        return ""
    if units == "metric":
        return f"{round(number * _KMH_PER_MS)} km/h"
    return f"{round(number)} mph"


def in_units(value: object, kind: Literal["temperature", "speed"], units: str) -> float | None:
    """A metric reading (°C, m/s) in the units of the request.

    The daily summaries are metric whatever was asked: an imperial request reads
    them through this conversion, the one the client applies to OWM entries.
    """
    number = finite_number(value)
    if number is None or units != "imperial":
        return number
    return number * 1.8 + 32 if kind == "temperature" else number * _MPH_PER_MS


def degrees(value: float | None, units: str) -> str:
    """A temperature with its unit, to a tenth of a degree."""
    return measurement(round(value, 1), temperature_unit(units)) if value is not None else ""


def probability(value: object) -> str:
    number = finite_number(value)
    return f"{number * 100:.0f}" if number is not None and 0 <= number <= 1 else ""


def accumulation(value: object) -> str:
    source = mapping(value)
    return " · ".join(
        f"{amount:g} mm / {period[0]} h"
        for period in ("1h", "3h")
        if (amount := finite_number(source.get(period))) is not None and amount >= 0
    )


def observation(value: object) -> str:
    number = finite_number(value)
    if number is None:
        return ""
    try:
        return datetime.fromtimestamp(number, UTC).isoformat()
    except ValueError, OverflowError, OSError:
        return ""


def weather_timezone(value: str) -> str:
    try:
        return ZoneInfo(value).key
    except ValueError, ZoneInfoNotFoundError:
        return "UTC"


def extra_fields(source: Mapping[str, object], units: str) -> dict[str, object]:
    """Pass through only known readings, never the provider's raw tree."""
    main, wind, clouds = (
        mapping(source.get("main")),
        mapping(source.get("wind")),
        mapping(source.get("clouds")),
    )
    temp_unit = temperature_unit(units)
    visibility = finite_number(source.get("visibility"))
    result: dict[str, object] = {
        "pressure": measurement(main.get("pressure"), " hPa"),
        "visibility": (
            f"{visibility / 1000:.1f} km" if visibility is not None and visibility >= 0 else ""
        ),
        "clouds": (
            scalar_text(clouds.get("all")) if finite_number(clouds.get("all")) is not None else ""
        ),
        "wind_direction": measurement(wind.get("deg"), "°"),
        "wind_gust": wind_speed(wind.get("gust"), units),
        "precipitation_probability": probability(source.get("pop")),
        "thunderstorm_probability": probability(source.get("thunder_pop")),
        "rain_amount": accumulation(source.get("rain")),
        "snow_amount": accumulation(source.get("snow")),
        "uv_index": finite_number(source.get("uvi")),
        "observation_time": observation(source.get("dt")),
    }
    for key in ("dew_point", "heat_index", "wind_chill"):
        result[key] = measurement(main.get(key), temp_unit)
    # The change over the last 24 hours, signed: « +2.5°C » reads as warmer.
    change = finite_number(main.get("temp_change_24h"))
    result["temp_change_24h"] = f"{change:+.1f}{temp_unit}" if change is not None else ""
    return {key: value for key, value in result.items() if value is not None and value != ""}
