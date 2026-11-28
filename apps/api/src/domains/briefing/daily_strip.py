"""The weather card's daily strip: one emoji vocabulary, the provider's own days.

The strip is today and the next days, each with its low, its high and the most
severe condition of the day, read from Google Weather's daily summaries (W1b,
``GoogleWeatherClient.get_daily_summaries``).
"""

from __future__ import annotations

from typing import Any

from src.domains.briefing.schemas import DailyForecastItem
from src.domains.connectors.clients.weather_normalization import dominant_condition

# Map LIA's condition codes (the OpenWeatherMap "main" vocabulary the weather
# client normalizes to) to a single emoji.
WEATHER_EMOJI_MAP: dict[str, str] = {
    "Clear": "☀️",
    "Clouds": "☁️",
    "Rain": "🌧️",
    "Drizzle": "🌦️",
    "Thunderstorm": "⛈️",
    "Snow": "❄️",
    "Mist": "🌫️",
    "Smoke": "🌫️",
    "Haze": "🌫️",
    "Dust": "🌫️",
    "Fog": "🌫️",
    "Sand": "🌫️",
    "Ash": "🌫️",
    "Squall": "🌬️",
    "Tornado": "🌪️",
}
WEATHER_EMOJI_DEFAULT = "🌤️"


def _highest_percent(summary: dict[str, Any], key: str) -> int | None:
    """The highest 0-1 chance of the day's two halves, in percent; None when neither gave one."""
    chances = [
        value
        for half in (summary.get("day"), summary.get("night"))
        if isinstance(half, dict)
        and isinstance(value := half.get(key), int | float)
        and not isinstance(value, bool)
        and 0 <= value <= 1
    ]
    return round(max(chances) * 100) if chances else None


def daily_items_from_summaries(
    summaries: list[dict[str, Any]], daily_forecast_days: int
) -> list[DailyForecastItem]:
    """The provider's own daily summaries as strip items (today + next N days).

    The condition is the most severe of the day's and the night's; the chances
    of rain and thunderstorm are the higher of the two halves'.
    """
    items: list[DailyForecastItem] = []
    for summary in summaries[:daily_forecast_days]:
        condition = dominant_condition(list(summary["conditions"]))
        items.append(
            DailyForecastItem(
                date_iso=summary["date"],
                temp_min_c=round(float(summary["temp_min"]), 1),
                temp_max_c=round(float(summary["temp_max"]), 1),
                condition_code=condition,
                icon_emoji=WEATHER_EMOJI_MAP.get(condition, WEATHER_EMOJI_DEFAULT),
                precipitation_percent=_highest_percent(summary, "pop"),
                thunderstorm_percent=_highest_percent(summary, "thunder_pop"),
            )
        )
    return items
