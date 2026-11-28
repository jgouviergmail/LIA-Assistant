"""A weather card ends on no Google mention (owner request 2026-11-25, ADR-332)."""

from typing import Any

import pytest

from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.weather_card import WeatherCard

pytestmark = pytest.mark.unit

_PLACE = {"name": "Annecy", "country": "FR"}


def _current(source: str) -> dict[str, Any]:
    return {
        "location": _PLACE,
        "date": "2026-11-25",
        "temperature": "8°C",
        "description": "Nuageux",
        "humidity": 80,
        "wind_speed": 12,
        "type": "current",
        "source": source,
    }


def _day(date: str, source: str) -> dict[str, Any]:
    return {
        "location": _PLACE,
        "date": date,
        "temp_min": 3,
        "temp_max": 9,
        "description": "Nuageux",
        "type": "forecast",
        "source": source,
    }


def _drawn(items: list[dict[str, Any]]) -> str:
    return WeatherCard().render_list(items, RenderContext(language="fr", timezone="Europe/Paris"))


@pytest.mark.parametrize(
    "items",
    [
        [_current("google_weather")],
        [_day("2026-11-26", "google_weather"), _day("2026-11-27", "google_weather")],
    ],
    ids=["current", "forecast"],
)
def test_a_google_weather_card_names_no_source(items: list[dict[str, Any]]) -> None:
    html = _drawn(items)
    assert "lia-weather" in html
    assert "Annecy" in html
    for mention in ("Google", "Includes weather data", "lia-card__source"):
        assert mention not in html


def test_a_record_of_the_retired_provider_keeps_its_own_line() -> None:
    assert "OpenWeatherMap" in _drawn([_current("openweathermap")])
