"""Shared weather normalization: the condition vocabulary and the 3-hour blocks.

The internal weather shape of LIA is the OpenWeatherMap JSON (its consumers read
the OWM ``main`` codes). The provider's condition types become those codes here,
one ranking of their severity serves every reader that must pick ONE condition
for a period (the dashboard strip, a 3-hour block), and the hourly forecast is
grouped into 3-hour blocks that keep what happens within them.
"""

from __future__ import annotations

from collections import Counter
from math import isfinite
from typing import Any

# Google condition enums must become OWM `weather[0].main` values at the
# provider boundary. Older cached briefing payloads may still hold the enum;
# the companion projection uses this same conversion when reading them.
# https://developers.google.com/maps/documentation/weather/reference/rest/v1/WeatherCondition
_GOOGLE_TO_OWM_MAIN: dict[str, str] = {
    "CLEAR": "Clear",
    "MOSTLY_CLEAR": "Clear",
    "PARTLY_CLOUDY": "Clouds",
    "MOSTLY_CLOUDY": "Clouds",
    "CLOUDY": "Clouds",
    "FOG": "Fog",
    "HAZE": "Haze",
    "WINDY": "Squall",
    "WIND_AND_RAIN": "Rain",
    "DRIZZLE": "Drizzle",
    "LIGHT_RAIN_SHOWERS": "Rain",
    "CHANCE_OF_SHOWERS": "Rain",
    "SCATTERED_SHOWERS": "Rain",
    "LIGHT_RAIN": "Rain",
    "RAIN": "Rain",
    "HEAVY_RAIN": "Rain",
    "RAIN_SHOWERS": "Rain",
    "HEAVY_RAIN_SHOWERS": "Rain",
    "LIGHT_TO_MODERATE_RAIN": "Rain",
    "MODERATE_TO_HEAVY_RAIN": "Rain",
    "RAIN_PERIODICALLY_HEAVY": "Rain",
    "SNOW": "Snow",
    "LIGHT_SNOW": "Snow",
    "HEAVY_SNOW": "Snow",
    "SNOW_SHOWERS": "Snow",
    "LIGHT_SNOW_SHOWERS": "Snow",
    "CHANCE_OF_SNOW_SHOWERS": "Snow",
    "SCATTERED_SNOW_SHOWERS": "Snow",
    "HEAVY_SNOW_SHOWERS": "Snow",
    "LIGHT_TO_MODERATE_SNOW": "Snow",
    "MODERATE_TO_HEAVY_SNOW": "Snow",
    "SNOWSTORM": "Snow",
    "SNOW_PERIODICALLY_HEAVY": "Snow",
    "HEAVY_SNOW_STORM": "Snow",
    "BLOWING_SNOW": "Snow",
    "RAIN_AND_SNOW": "Snow",
    "SLEET": "Snow",
    "HAIL": "Snow",
    "HAIL_SHOWERS": "Snow",
    "THUNDERSTORM": "Thunderstorm",
    "THUNDERSHOWER": "Thunderstorm",
    "LIGHT_THUNDERSTORM_RAIN": "Thunderstorm",
    "SCATTERED_THUNDERSTORMS": "Thunderstorm",
    "HEAVY_THUNDERSTORM": "Thunderstorm",
}
_OWM_MAINS = frozenset(_GOOGLE_TO_OWM_MAIN.values()) | {
    "Mist",
    "Smoke",
    "Dust",
    "Sand",
    "Ash",
    "Tornado",
    "Unknown",
}


def canonical_weather_main(value: str) -> str:
    """Return the OWM main code for Google or already normalized conditions.

    Future provider values become Unknown instead of silently pretending to be
    clear, rain or another condition that would drive the avatar incorrectly.
    """
    if value in _OWM_MAINS:
        return value
    return _GOOGLE_TO_OWM_MAIN.get(value, "Unknown")


#: Conditions ranked by severity: when a period mixes several, the most notable
#: one represents it (rain dominates clear). An unranked code weighs 20.
CONDITION_SEVERITY: dict[str, int] = {
    "Thunderstorm": 100,
    "Tornado": 100,
    "Snow": 90,
    "Rain": 80,
    "Drizzle": 70,
    "Squall": 60,
    "Fog": 50,
    "Mist": 50,
    "Haze": 50,
    "Smoke": 50,
    "Dust": 50,
    "Sand": 50,
    "Ash": 50,
    "Clouds": 30,
    "Clear": 10,
}
_UNRANKED_SEVERITY = 20

#: Hours one forecast block covers.
BLOCK_HOURS = 3


def dominant_condition(condition_codes: list[str]) -> str:
    """The most representative OWM main code of a period.

    The most severe code wins; between equally severe codes, the most frequent
    one. Nothing at all is ``Unknown``.
    """
    if not condition_codes:
        return "Unknown"
    counts = Counter(condition_codes)
    return max(
        counts, key=lambda code: (CONDITION_SEVERITY.get(code, _UNRANKED_SEVERITY), counts[code])
    )


def _number(value: object) -> float | None:
    return (
        float(value)
        if isinstance(value, int | float) and not isinstance(value, bool) and isfinite(value)
        else None
    )


def _main_code(entry: dict[str, Any]) -> str:
    block = entry.get("weather")
    first = block[0] if isinstance(block, list) and block and isinstance(block[0], dict) else {}
    code = first.get("main")
    return code if isinstance(code, str) else ""


def _values(group: list[dict[str, Any]], *path: str) -> list[float]:
    values: list[float] = []
    for entry in group:
        value: object = entry
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        if (number := _number(value)) is not None:
            values.append(number)
    return values


def _block(group: list[dict[str, Any]]) -> dict[str, Any]:
    """One 3-hour block from its three hourly entries (none of them rewritten)."""
    severities = [CONDITION_SEVERITY.get(_main_code(e), _UNRANKED_SEVERITY) for e in group]
    worst = group[severities.index(max(severities))]
    block: dict[str, Any] = {
        key: value
        for key, value in group[0].items()
        if key not in {"pop", "thunder_pop", "rain", "snow", "uvi", "visibility", "wind"}
    }
    block["weather"] = worst.get("weather", group[0].get("weather"))
    for key in ("pop", "thunder_pop", "uvi"):
        if values := _values(group, key):
            block[key] = max(values)
    for key in ("rain", "snow"):
        if amounts := _values(group, key, "1h"):
            block[key] = {f"{BLOCK_HOURS}h": round(sum(amounts), 2)}
    if visibility := _values(group, "visibility"):
        block["visibility"] = int(min(visibility))
    block["wind"] = _block_wind(group)
    return block


def _block_wind(group: list[dict[str, Any]]) -> dict[str, Any]:
    """The block's strongest wind and gust, from the direction of its strongest hour."""
    wind: dict[str, Any] = {}
    for key in ("speed", "gust"):
        if speeds := _values(group, "wind", key):
            wind[key] = max(speeds)
    strongest = max(group, key=lambda e: _number((e.get("wind") or {}).get("speed")) or 0.0)
    if (degrees := (strongest.get("wind") or {}).get("deg")) is not None:
        wind["deg"] = degrees
    return wind


def three_hour_blocks(hours: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Hourly forecast entries grouped into 3-hour blocks, in order.

    A block starts at its first hour and carries that hour's temperatures and
    humidity; its condition is the most severe of its hours (first one on a
    tie), its rain and thunderstorm chances, UV and wind the highest, its rain
    and snow the SUM over the block (``{"3h": mm}``, OWM's 3-hour key) and its
    visibility the lowest. A measure no hour supplied stays absent. A trailing
    fragment of fewer than three hours is no block: its accumulation would be
    stated over three hours it does not cover.

    Args:
        hours: OWM-shaped hourly entries, the hour under way first.

    Returns:
        One OWM-shaped entry per whole block.
    """
    whole = len(hours) - len(hours) % BLOCK_HOURS
    return [_block(hours[start : start + BLOCK_HOURS]) for start in range(0, whole, BLOCK_HOURS)]
