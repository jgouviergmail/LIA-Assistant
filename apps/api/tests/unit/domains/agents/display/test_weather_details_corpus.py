"""The weather tiles and official alerts the browser measures are the renderer's own.

`e2e/smoke/chat-weather-details.spec.ts` proves, on this corpus, the « See more »
grid at a phone's width and a desktop one, the alerts at the head of the card,
the levels' inks and the keyboard. Pinning it to the real renderer, on the
display's one clock, keeps a hand-written browser fixture from proving a card
the API no longer draws.
"""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import TypedDict
from unittest.mock import patch

import pytest

from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.weather_card import WeatherCard

pytestmark = pytest.mark.unit

#: The corpus clock: Friday 2026-11-20, 18:30 in Paris.
CORPUS_NOW = datetime(2026, 11, 20, 17, 30, tzinfo=UTC)

_ALERTS = {
    "status": "used",
    "alerts": [
        {
            "title": "Vigilance orange vent violent sur le littoral et l'intérieur des terres",
            "severity": "SEVERE",
            "event": "WIND",
            "starts": "2026-11-20T06:00+01:00",
            "ends": "2026-11-21T06:00+01:00",
            "source": "Météo-France",
            "source_url": "https://vigilance.meteofrance.fr/",
        },
        {
            "title": "Vigilance jaune pluie-inondation",
            "severity": "MODERATE",
            "event": "RAIN",
            "starts": "2026-11-21T21:00+01:00",
            "ends": "2026-11-22T09:00+01:00",
            "source": "Météo-France",
            "source_url": "https://vigilance.meteofrance.fr/",
        },
    ],
}

_CURRENT: dict[str, object] = {
    "type": "current",
    "location": {"name": "Saint-Rémy-en-Bouzemont-Saint-Genest-et-Isson", "country": "FR"},
    "date": "2026-11-20",
    "temperature": "11.6°C",
    "feels_like": "9.2°C",
    "description": "Très nuageux avec des averses éparses",
    "icon": "04n",
    "weather_main": "Clouds",
    "humidity": "78%",
    "wind_speed": "23 km/h",
    "wind_direction": "225°",
    "temp_min": "6.4°C",
    "temp_max": "12.6°C",
    "pressure": "1004 hPa",
    "visibility": "16.0 km",
    "clouds": "88",
    "sunrise": "2026-11-20T07:06:00+00:00",
    "sunset": "2026-11-20T16:04:00+00:00",
    "wind_gust": "41 km/h",
    "uv_index": 0,
    "precipitation_probability": "14",
    "thunderstorm_probability": "4",
    "rain_amount": "0.4 mm / 1 h",
    "dew_point": "6.1°C",
    "wind_chill": "9.0°C",
    "temp_change_24h": "+0.8°C",
    "observation_time": "2026-11-20T17:15:00+00:00",
    "official_alerts": _ALERTS,
}

_FORECAST: dict[str, object] = {
    "type": "forecast",
    "location": {"name": "Lyon", "country": "FR"},
    "timezone": "Europe/Paris",
    "forecasts": [
        {
            "type": "forecast",
            "location": {"name": "Lyon", "country": "FR"},
            "timezone": "Europe/Paris",
            "date": f"2026-11-{day}",
            "temp_min": "4.0°C",
            "temp_max": "9.0°C",
            "description": "Averses de pluie modérées",
            "night_description": "Pluie faible",
            "icon": "10d",
            "weather_main": "Rain",
            "precipitation_probability": "60",
            "thunderstorm_probability": "10",
            "rain_amount": "6.2 mm",
            "wind_speed": "28 km/h",
            "wind_gust": "54 km/h",
            "uv_index": 1,
            "sunrise": "2026-11-20T07:01:00+00:00",
            "sunset": "2026-11-20T16:01:00+00:00",
            **({"official_alerts": _ALERTS} if day == 20 else {}),
        }
        for day in (20, 21, 22)
    ],
}

_UNAVAILABLE: dict[str, object] = {
    "type": "current",
    "location": {"name": "Lyon", "country": "FR"},
    "date": "2026-11-20",
    "temperature": "8°C",
    "description": "Ciel dégagé",
    "icon": "01n",
    "weather_main": "Clear",
    "humidity": "61%",
    "wind_speed": "6 km/h",
    "pressure": "1021 hPa",
    "official_alerts": {"status": "unavailable", "alerts": []},
}

CASES: list[tuple[str, dict[str, object]]] = [
    ("current_alerts", _CURRENT),
    ("forecast_alerts", _FORECAST),
    ("alerts_unavailable", _UNAVAILABLE),
]


class _Case(TypedDict):
    id: str
    data: dict[str, object]
    html: str


def _now(tz: tzinfo) -> datetime:
    return CORPUS_NOW.astimezone(tz)


def render_case(data: dict[str, object]) -> str:
    """The card as the chat receives it, on the corpus clock."""
    with patch("src.domains.agents.display.components.base.display_now", side_effect=_now):
        return WeatherCard().render(data, RenderContext(language="fr", timezone="Europe/Paris"))


@pytest.fixture(scope="module")
def corpus() -> Iterator[list[_Case]]:
    path = Path(__file__).with_name("weather_details_corpus.json")
    yield json.loads(path.read_text(encoding="utf-8"))


def test_the_corpus_is_what_the_renderer_draws(corpus: list[_Case]) -> None:
    assert [case["id"] for case in corpus] == [case_id for case_id, _ in CASES]
    for case, (_, data) in zip(corpus, CASES, strict=True):
        assert case["data"] == data
        assert case["html"] == render_case(data), case["id"]


def test_the_corpus_holds_what_the_browser_measures(corpus: list[_Case]) -> None:
    by_id = {case["id"]: case["html"] for case in corpus}
    assert by_id["current_alerts"].count('<li class="lia-weather-alert ') == 2
    assert "lia-weather-alert--moderate" in by_id["current_alerts"]
    assert 'class="lia-weather-details"' in by_id["current_alerts"]
    assert by_id["forecast_alerts"].count('class="lia-weather-alerts"') == 1
    assert "lia-weather-detail--wide" in by_id["forecast_alerts"]
    assert "lia-weather-alerts__note" in by_id["alerts_unavailable"]
