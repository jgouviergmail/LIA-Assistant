"""The « See more » readings of a weather card: a grid of named tiles, never a flat list.

Each supplied reading is a tile (its name in a ``dt``, its value in a ``dd``),
in the order a person reads a sky; a reading nobody supplied has no tile, and a
value is the provider's, escaped, never a zero invented for a gap.
"""

from urllib.parse import parse_qs, urlparse

import pytest
from bs4 import BeautifulSoup

from src.core.i18n_cards import card_label
from src.core.i18n_v3 import V3Messages
from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.weather_card import WeatherCard
from src.domains.agents.display.components.weather_details import weather_detail_grid

pytestmark = pytest.mark.unit

LANGUAGES = ["en", "fr", "de", "es", "it", "zh-CN"]

FULL_READING: dict[str, object] = {
    "precipitation_probability": "14",
    "thunderstorm_probability": "4",
    "rain_amount": "0.4 mm / 1 h",
    "snow_amount": "1.5 mm / 3 h",
    "wind_gust": "41 km/h",
    "dew_point": "6.1°C",
    "heat_index": "12.0°C",
    "wind_chill": "9.0°C",
    "temp_change_24h": "+0.8°C",
    "uv_index": 3,
    "pressure": "1004 hPa",
    "visibility": "16.0 km",
    "clouds": "88",
    "sunrise": "2026-11-20T07:06:00+00:00",
    "sunset": "2026-11-20T16:04:00+00:00",
    "night_description": "Averses éparses",
    "observation_time": "2026-11-20T17:30:00+00:00",
}


def _tiles(markup: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(markup, "html.parser")
    return [
        (
            tile.select_one(".lia-weather-detail__name").get_text(strip=True),
            tile.select_one("dd").get_text(" ", strip=True),
        )
        for tile in soup.select("dl.lia-weather-details > .lia-weather-detail")
    ]


def _names(language: str) -> list[str]:
    return [
        V3Messages.get_precipitation(language),
        card_label("weather_thunder", language),
        card_label("weather_rain", language),
        card_label("weather_snow", language),
        card_label("weather_gust", language),
        card_label("dew_point", language),
        card_label("heat_index", language),
        card_label("wind_chill", language),
        card_label("weather_change_24h", language),
        V3Messages.get_uv_index(language),
        V3Messages.get_pressure(language),
        V3Messages.get_visibility(language),
        V3Messages.get_cloud_cover(language),
        card_label("weather_sunrise", language),
        card_label("weather_sunset", language),
        card_label("weather_night", language),
    ]


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_supplied_reading_is_a_named_tile_in_the_reading_order(language: str) -> None:
    ctx = RenderContext(language=language, timezone="Europe/Paris")
    tiles = _tiles(weather_detail_grid(FULL_READING, ctx))
    assert [name for name, _ in tiles] == _names(language)


def test_values_keep_their_units_and_probabilities_read_as_percentages() -> None:
    ctx = RenderContext(language="fr", timezone="Europe/Paris")
    values = dict(_tiles(weather_detail_grid(FULL_READING, ctx)))
    assert values["Précipitations"] == "14%"
    assert values[card_label("weather_thunder", "fr")] == "4%"
    assert values[V3Messages.get_cloud_cover("fr")] == "88%"
    assert values[card_label("weather_gust", "fr")] == "41 km/h"
    assert values[card_label("weather_change_24h", "fr")] == "+0.8°C"
    # The UV index states its band beside its number, a real space between them.
    assert values[V3Messages.get_uv_index("fr")] == "3 Modéré"
    soup = BeautifulSoup(weather_detail_grid(FULL_READING, ctx), "html.parser")
    assert "3 Modéré" in [dd.get_text() for dd in soup.select("dd")]
    # The sun's instants on the reader's clock (UTC+1 in November).
    assert values[card_label("weather_sunrise", "fr")] == "08:06"
    assert values[card_label("weather_sunset", "fr")] == "17:04"


def test_the_night_spans_the_grid_and_the_observation_closes_it() -> None:
    ctx = RenderContext(language="fr", timezone="Europe/Paris")
    soup = BeautifulSoup(weather_detail_grid(FULL_READING, ctx), "html.parser")
    last = soup.select("dl.lia-weather-details > .lia-weather-detail")[-1]
    assert "lia-weather-detail--wide" in last["class"]
    observed = soup.select_one(".lia-weather-details__observed")
    assert observed is not None
    assert "18:30" in observed.get_text()


def test_a_reading_nobody_supplied_has_no_tile_and_nothing_supplied_draws_nothing() -> None:
    ctx = RenderContext(language="en")
    values = dict(_tiles(weather_detail_grid({"pressure": "1008 hPa"}, ctx)))
    assert values == {V3Messages.get_pressure("en"): "1008 hPa"}
    assert weather_detail_grid({}, ctx) == ""
    assert weather_detail_grid({"uv_index": "N/A", "clouds": "", "sunrise": None}, ctx) == ""


@pytest.mark.parametrize("bad", ["NaN", -1, True, {"PRIVATE_RAW_TREE": 1}])
def test_an_unreadable_uv_index_claims_no_band(bad: object) -> None:
    ctx = RenderContext(language="en")
    assert weather_detail_grid({"uv_index": bad}, ctx) == ""


def test_a_provider_value_is_escaped() -> None:
    ctx = RenderContext(language="en")
    markup = weather_detail_grid({"night_description": "<script>alert(1)</script>"}, ctx)
    assert "<script>" not in markup
    assert "&lt;script&gt;" in markup


def test_a_current_card_states_its_range_first_and_a_day_does_not_repeat_it() -> None:
    ctx = RenderContext(language="en")
    card = WeatherCard()
    current = card.render(
        {"location": "Lyon", "temp_min": 4, "temp_max": 12, "pressure": "1008 hPa"}, ctx
    )
    first_name, first_value = _tiles(current)[0]
    assert (first_name, first_value) == (V3Messages.get_temp_range("en"), "4°C / 12°C")
    day = card.render(
        {
            "type": "forecast",
            "date": "2026-11-21",
            "location": "Lyon",
            "temp_min": 4,
            "temp_max": 12,
            "pressure": "1008 hPa",
        },
        ctx,
    )
    assert V3Messages.get_temp_range("en") not in [name for name, _ in _tiles(day)]


def test_the_tiles_sit_behind_see_more() -> None:
    ctx = RenderContext(language="fr")
    soup = BeautifulSoup(
        WeatherCard().render({"location": "Lyon", **FULL_READING}, ctx), "html.parser"
    )
    folded = soup.select_one("details.lia-collapsible")
    assert folded is not None and not folded.has_attr("open")
    assert (
        folded.select_one("summary").get_text(strip=True).startswith(V3Messages.get_see_more("fr"))
    )
    assert folded.select_one("dl.lia-weather-details") is not None


@pytest.mark.parametrize(
    ("language", "location", "query"),
    [
        ("fr", "Saint-Étienne & Co", "météo Saint-Étienne & Co"),
        ("de", "Köln", "Wetter Köln"),
        ("en", "", "weather"),
    ],
)
def test_the_forecast_search_is_encoded_once_in_the_readers_words(
    language: str, location: str, query: str
) -> None:
    [action] = WeatherCard()._build_default_actions(
        {"location": location}, RenderContext(language=language)
    )
    url = urlparse(action["url"])
    assert (url.scheme, url.netloc, url.path) == ("https", "www.google.com", "/search")
    assert parse_qs(url.query)["q"] == [query]
    assert "&amp;" not in action["url"]
