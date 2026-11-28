"""Google Weather payloads projected into LIA's weather shape.

LIA's internal weather shape is historically OpenWeatherMap's JSON: conditions
in the OWM ``main`` vocabulary with OWM icon codes, wind in m/s. This module is
the projection of every Google block into it — the condition and wind entries,
the supplied measures, the daily summaries — and the imperial conversion. A
value the provider leaves out stays out, never a guessed zero.
"""

from collections.abc import Mapping
from datetime import date, datetime
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.core.time_utils import parse_rfc3339
from src.domains.connectors.clients.weather_normalization import canonical_weather_main

# Google weatherCondition.type -> OWM icon code (day variant; night swaps d->n).
# Unknown/future types fall back to scattered clouds — a neutral glyph.
ICON_BY_CONDITION_TYPE: dict[str, str] = {
    "CLEAR": "01",
    "MOSTLY_CLEAR": "02",
    "PARTLY_CLOUDY": "02",
    "MOSTLY_CLOUDY": "03",
    "CLOUDY": "04",
    "FOG": "50",
    "HAZE": "50",
    "WINDY": "50",
    "WIND_AND_RAIN": "09",
    "DRIZZLE": "09",
    "LIGHT_RAIN_SHOWERS": "09",
    "CHANCE_OF_SHOWERS": "09",
    "SCATTERED_SHOWERS": "09",
    "LIGHT_RAIN": "10",
    "RAIN": "10",
    "HEAVY_RAIN": "10",
    "RAIN_SHOWERS": "09",
    "HEAVY_RAIN_SHOWERS": "09",
    "LIGHT_TO_MODERATE_RAIN": "10",
    "MODERATE_TO_HEAVY_RAIN": "10",
    "RAIN_PERIODICALLY_HEAVY": "10",
    "SNOW": "13",
    "LIGHT_SNOW": "13",
    "HEAVY_SNOW": "13",
    "SNOW_SHOWERS": "13",
    "LIGHT_SNOW_SHOWERS": "13",
    "CHANCE_OF_SNOW_SHOWERS": "13",
    "SCATTERED_SNOW_SHOWERS": "13",
    "HEAVY_SNOW_SHOWERS": "13",
    "LIGHT_TO_MODERATE_SNOW": "13",
    "MODERATE_TO_HEAVY_SNOW": "13",
    "SNOWSTORM": "13",
    "SNOW_PERIODICALLY_HEAVY": "13",
    "HEAVY_SNOW_STORM": "13",
    "BLOWING_SNOW": "13",
    "RAIN_AND_SNOW": "13",
    "SLEET": "13",
    "HAIL": "13",
    "HAIL_SHOWERS": "13",
    "THUNDERSTORM": "11",
    "THUNDERSHOWER": "11",
    "LIGHT_THUNDERSTORM_RAIN": "11",
    "SCATTERED_THUNDERSTORMS": "11",
    "HEAVY_THUNDERSTORM": "11",
}
_ICON_FALLBACK = "03"

#: The provider's moon phases, a closed vocabulary (its « unspecified » is no phase).
MOON_PHASES = frozenset(
    {
        "NEW_MOON",
        "WAXING_CRESCENT",
        "FIRST_QUARTER",
        "WAXING_GIBBOUS",
        "FULL_MOON",
        "WANING_GIBBOUS",
        "LAST_QUARTER",
        "WANING_CRESCENT",
    }
)

#: Temperature readings of the OWM ``main`` block, converted with the offset.
_TEMPERATURES = (
    "temp",
    "temp_min",
    "temp_max",
    "feels_like",
    "dew_point",
    "heat_index",
    "wind_chill",
)
#: Temperature DIFFERENCES of the ``main`` block: a change of 5 °C is 9 °F, never 41.
_TEMPERATURE_CHANGES = ("temp_change_24h",)


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _number(value: object) -> float | None:
    return (
        float(value)
        if isinstance(value, int | float) and not isinstance(value, bool) and isfinite(value)
        else None
    )


def _integer(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _fraction(percent: object) -> float | None:
    """A provider percentage as a 0-1 fraction (OWM ``pop``), or None when impossible."""
    value = _number(percent)
    return round(value / 100, 2) if value is not None and 0 <= value <= 100 else None


def _millimetres(quantity: object) -> float | None:
    """A METRIC accumulation in mm; any other unit would be misread, so it is left out."""
    block = _mapping(quantity)
    amount = _number(block.get("quantity"))
    if amount is None or amount < 0 or block.get("unit") != "MILLIMETERS":
        return None
    return amount


def _instant(value: object) -> int | None:
    """An RFC 3339 instant as epoch seconds, or None when unreadable."""
    parsed = parse_rfc3339(value)
    return int(parsed.timestamp()) if parsed is not None else None


def kmh_to_ms(value: object) -> float | None:
    """Google METRIC wind speeds are km/h; the OWM metric unit is m/s."""
    speed = _number(value)
    return round(speed / 3.6, 2) if speed is not None else None


def owm_icon(condition_type: str, is_daytime: bool) -> str:
    """OWM icon code for a Google condition type (day/night aware)."""
    base = ICON_BY_CONDITION_TYPE.get(condition_type, _ICON_FALLBACK)
    return f"{base}{'d' if is_daytime else 'n'}"


def condition_entry(payload: Mapping[str, Any]) -> dict[str, Any]:
    """OWM ``weather[0]`` entry from a Google condition block."""
    condition = _mapping(payload.get("weatherCondition"))
    condition_type = str(condition.get("type") or "")
    description = _mapping(condition.get("description")).get("text") or ""
    return {
        "id": 0,
        "main": canonical_weather_main(condition_type),
        "description": description,
        "icon": owm_icon(condition_type, bool(payload.get("isDaytime", True))),
    }


def wind_entry(payload: Mapping[str, Any]) -> dict[str, Any]:
    """OWM ``wind`` entry (m/s + degrees) from a Google wind block."""
    wind = _mapping(payload.get("wind"))
    entry: dict[str, Any] = {}
    speed = kmh_to_ms(_mapping(wind.get("speed")).get("value"))
    if speed is not None:
        entry["speed"] = speed
    gust = kmh_to_ms(_mapping(wind.get("gust")).get("value"))
    if gust is not None:
        entry["gust"] = gust
    degrees = _mapping(wind.get("direction")).get("degrees")
    if degrees is not None:
        entry["deg"] = degrees
    return entry


def _day_half(part: Mapping[str, object], *, daytime: bool) -> dict[str, object] | None:
    """One half of a provider day (``daytimeForecast`` or ``nighttimeForecast``).

    Returns:
        Its condition (OWM main, the provider's words, the icon), its rain and
        thunderstorm chances as fractions, its accumulations in mm, its wind in
        m/s and its UV index — each only when the provider supplied it; None
        when the half carries no condition at all.
    """
    if not _mapping(part.get("weatherCondition")).get("type"):
        return None
    condition = condition_entry({**part, "isDaytime": daytime})
    precipitation = _mapping(part.get("precipitation"))
    wind = wind_entry(part)
    half: dict[str, object | None] = {
        "main": condition["main"],
        "description": condition["description"] or None,
        "icon": condition["icon"],
        "pop": _fraction(_mapping(precipitation.get("probability")).get("percent")),
        "thunder_pop": _fraction(part.get("thunderstormProbability")),
        "rain_mm": _millimetres(precipitation.get("qpf")),
        "snow_mm": _millimetres(precipitation.get("snowQpf")),
        "wind_speed": wind.get("speed"),
        "wind_gust": wind.get("gust"),
        "uvi": _number(part.get("uvIndex")),
    }
    return {key: value for key, value in half.items() if value is not None}


def _display_date(day: Mapping[str, object]) -> str | None:
    """The provider's local date of a day (ISO), or None when absent or impossible."""
    shown = _mapping(day.get("displayDate"))
    year, month, number = (_integer(shown.get(key)) for key in ("year", "month", "day"))
    if year is None or month is None or number is None:
        return None
    try:
        return date(year, month, number).isoformat()
    except ValueError:
        return None


def daily_summary(day: Mapping[str, object]) -> dict[str, object] | None:
    """One ``forecast/days`` entry in LIA's daily vocabulary.

    Args:
        day: One entry of the provider's ``forecastDays``.

    Returns:
        Its local date, the provider's own low and high, the OWM main conditions
        of its day and night (``conditions``, what the dashboard strip ranks),
        each half as :func:`_day_half` reads it (``day``, ``night``) and its
        sunrise and sunset in epoch seconds — a half or a sun time the provider
        leaves out is absent. None when the entry lacks a valid date or either
        temperature (never a guessed value). The provider's day runs from 07:00
        to 07:00 the next day, local time (measured 2026-10-29), so its low is
        usually the night that FOLLOWS the date, not the morning before it.
    """
    local = _display_date(day)
    low = _number(_mapping(day.get("minTemperature")).get("degrees"))
    high = _number(_mapping(day.get("maxTemperature")).get("degrees"))
    if local is None or low is None or high is None:
        return None
    summary: dict[str, object] = {"date": local, "temp_min": low, "temp_max": high}
    halves = {
        name: _day_half(_mapping(day.get(part)), daytime=name == "day")
        for name, part in (("day", "daytimeForecast"), ("night", "nighttimeForecast"))
    }
    summary["conditions"] = [half["main"] for half in halves.values() if half is not None]
    sun = _mapping(day.get("sunEvents"))
    for key, field in (("sunrise", "sunriseTime"), ("sunset", "sunsetTime")):
        if (instant := _instant(sun.get(field))) is not None:
            summary[key] = instant
    summary.update({name: half for name, half in halves.items() if half is not None})
    moon = _mapping(day.get("moonEvents")).get("moonPhase")
    if moon in MOON_PHASES:
        summary["moon_phase"] = str(moon).lower()
    return summary


def today_summary(summaries: list[dict[str, Any]], timezone: str) -> dict[str, Any] | None:
    """The provider's summary of the local today in ``timezone``, or None.

    The provider's day runs 07:00 to 07:00: before 07:00 its first day is still
    the previous date, whose sun and range are not today's. Pass the PLACE's
    zone (``get_current_weather`` carries it): a Paris reader asking for Tokyo
    reads Tokyo's day.
    """
    try:
        zone = ZoneInfo(timezone)
    except ValueError, ZoneInfoNotFoundError:
        zone = ZoneInfo("UTC")
    today = datetime.now(zone).date().isoformat()
    return next((summary for summary in summaries if summary.get("date") == today), None)


def past_day_precipitation(payload: Mapping[str, object]) -> float | None:
    """The precipitation of the last 24 hours (mm, liquid equivalent), current conditions only."""
    return _millimetres(_mapping(payload.get("currentConditionsHistory")).get("qpf"))


def google_weather_fields(payload: Mapping[str, object]) -> dict[str, object]:
    """The measures a current or hourly Google block supplies beyond the OWM core.

    Returns:
        ``uvi``, ``clouds``, ``pop`` and ``thunder_pop`` (0-1 fractions), the
        hour's ``rain``/``snow`` accumulations in mm and ``visibility`` in
        metres — each only when the provider supplied a possible value.
    """
    precip = _mapping(payload.get("precipitation"))
    cloud_cover = _number(payload.get("cloudCover"))
    fields: dict[str, object | None] = {
        "uvi": _number(payload.get("uvIndex")),
        "clouds": {"all": cloud_cover} if cloud_cover is not None else None,
        "pop": _fraction(_mapping(precip.get("probability")).get("percent")),
        "thunder_pop": _fraction(payload.get("thunderstormProbability")),
    }
    for key, target in (("qpf", "rain"), ("snowQpf", "snow")):
        amount = _millimetres(precip.get(key))
        if amount is not None:
            fields[target] = {"1h": amount}
    visibility = _number(_mapping(payload.get("visibility")).get("distance"))
    if visibility is not None and visibility >= 0:
        fields["visibility"] = int(visibility * 1000)
    return {key: value for key, value in fields.items() if value is not None}


def convert_owm_units(payload: Mapping[str, object], units: str) -> dict[str, object]:
    """Convert only temperatures and wind; OWM pressure/visibility/rain keep SI units."""
    if units != "imperial":
        return dict(payload)
    main, wind = dict(_mapping(payload.get("main"))), dict(_mapping(payload.get("wind")))
    for key in _TEMPERATURES:
        if (value := _number(main.get(key))) is not None:
            main[key] = value * 1.8 + 32
    for key in _TEMPERATURE_CHANGES:
        if (value := _number(main.get(key))) is not None:
            main[key] = value * 1.8
    for key in ("speed", "gust"):
        if (value := _number(wind.get(key))) is not None:
            wind[key] = value * 2.23693629
    return {**payload, "main": main, "wind": wind}
