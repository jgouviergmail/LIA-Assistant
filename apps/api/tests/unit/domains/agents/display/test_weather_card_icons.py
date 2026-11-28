"""Provider conditions survive projection and drive the visible weather glyph."""

from datetime import UTC, datetime

import pytest
from bs4 import BeautifulSoup

from src.domains.agents.data_registry.card_payload import card_payload
from src.domains.agents.data_registry.models import RegistryItem
from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.weather_card import WeatherCard
from src.domains.agents.tools.weather_formatting import (
    _format_current_weather_response,
    _format_forecast_response,
    _format_hourly_response,
)
from src.domains.agents.tools.weather_schemas import WeatherForecastItem
from src.domains.agents.tools.weather_tools import (
    _get_current_weather_tool_impl,
    _get_hourly_forecast_tool_impl,
    _get_weather_forecast_tool_impl,
)
from src.domains.connectors.clients.google_weather_projection import (
    condition_entry,
    daily_summary,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("kind", ["current", "forecast", "hourly"])
@pytest.mark.parametrize(
    ("code", "glyph"),
    [
        ("01d", "light_mode"),
        ("01n", "dark_mode"),
        ("02d", "partly_cloudy_day"),
        ("02n", "partly_cloudy_night"),
        ("03d", "cloud"),
        ("03n", "cloud"),
        ("04d", "cloud"),
        ("04n", "cloud"),
        ("09d", "rainy"),
        ("09n", "rainy"),
        ("10d", "rainy"),
        ("10n", "rainy"),
        ("11d", "thunderstorm"),
        ("11n", "thunderstorm"),
        ("13d", "ac_unit"),
        ("13n", "ac_unit"),
        ("50d", "foggy"),
        ("50n", "foggy"),
    ],
)
def test_provider_code_drives_current_and_every_forecast_icon(kind: str, code: str, glyph: str):
    # Deliberately contradictory text catches a renderer that guesses from prose.
    reading = {"date": "2026-10-04", "description": "clear sky", "icon": code}
    data = {"location": "Lyon", "type": kind, **reading}
    if kind != "current":
        data["hourly" if kind == "hourly" else "forecasts"] = [reading]
    soup = BeautifulSoup(WeatherCard().render(data, RenderContext(language="de")), "html.parser")
    icons = soup.select(
        ".lia-weather__icon .material-symbols-outlined, "
        ".lia-weather-slot__icon .material-symbols-outlined"
    )
    assert icons
    assert {symbol.get_text() for symbol in icons} == {glyph}


@pytest.mark.parametrize("kind", ["current", "hourly"])
@pytest.mark.parametrize(
    ("condition", "description", "glyph"),
    [
        ("RAIN", "lluvia", "rainy"),
        ("SNOW", "Schnee", "ac_unit"),
        ("THUNDERSTORM", "雷暴", "thunderstorm"),
        ("WINDY", "ventoso", "air"),
        ("FOG", "brouillard", "foggy"),
    ],
)
def test_google_localized_condition_survives_real_registry_round_trip(
    kind: str, condition: str, description: str, glyph: str
):
    raw = {
        "dt": int(datetime(2026, 10, 4, 12, tzinfo=UTC).timestamp()),
        "main": {"temp": 10},
        "weather": [
            condition_entry(
                {"weatherCondition": {"type": condition, "description": {"text": description}}}
            )
        ],
        "source": "google_weather",
    }
    if kind == "current":
        result = _format_current_weather_response(raw, "Lyon", "FR", 45.75, 4.85, "metric")
        output = _get_current_weather_tool_impl.format_registry_response(result)
    else:
        result = _format_hourly_response({"list": [raw]}, "Lyon", "FR", 1, "metric")
        output = _get_hourly_forecast_tool_impl.format_registry_response(result)
    stored = next(iter(output.registry_updates.values()))
    restored = RegistryItem.model_validate_json(stored.model_dump_json())
    context = WeatherForecastItem.model_validate(card_payload(restored))
    soup = BeautifulSoup(
        WeatherCard().render(
            context.model_dump(), RenderContext(language="en", timezone="Pacific/Honolulu")
        ),
        "html.parser",
    )
    symbol = soup.select_one(".lia-weather__icon .material-symbols-outlined")
    assert symbol is not None and symbol.get_text() == glyph
    assert description in soup.get_text()


def _summary(day_type: str | None, day_words: str, night_type: str, night_words: str) -> dict:
    """One provider day as ``daily_summary`` projects it (the real projection)."""
    raw: dict = {
        "displayDate": {"year": 2026, "month": 10, "day": 5},
        "minTemperature": {"degrees": 10.0},
        "maxTemperature": {"degrees": 24.0},
        "nighttimeForecast": {
            "weatherCondition": {"type": night_type, "description": {"text": night_words}}
        },
    }
    if day_type is not None:
        raw["daytimeForecast"] = {
            "weatherCondition": {"type": day_type, "description": {"text": day_words}}
        }
    summary = daily_summary(raw)
    assert summary is not None
    return summary


def _forecast_context(summary: dict) -> WeatherForecastItem:
    result = _format_forecast_response([summary], "Lyon", "FR", 1, "metric", "2026-10-05")
    stored = next(
        iter(
            _get_weather_forecast_tool_impl.format_registry_response(
                result
            ).registry_updates.values()
        )
    )
    restored = RegistryItem.model_validate_json(stored.model_dump_json())
    return WeatherForecastItem.model_validate(card_payload(restored))


def test_daily_description_and_icon_stay_paired_through_the_registry():
    # A clear night must not supply the daily glyph of a snowy day.
    context = _forecast_context(_summary("SNOW", "Schnee", "CLEAR", "klar"))
    assert context.icon == "13d"
    assert context.description == "Schnee"
    assert context.night_description == "klar"
    soup = BeautifulSoup(
        WeatherCard().render(context.model_dump(), RenderContext(language="de")), "html.parser"
    )
    symbol = soup.select_one(".lia-weather__icon .material-symbols-outlined")
    assert symbol is not None and symbol.get_text() == "ac_unit"


@pytest.mark.parametrize(
    ("description", "glyph"),
    [
        ("thunderstorm with light drizzle", "thunderstorm"),
        ("light rain and snow", "ac_unit"),
        ("orage avec pluie", "thunderstorm"),
        ("freezing rain", "ac_unit"),
        ("clear night", "dark_mode"),
        ("snowstorm", "ac_unit"),
    ],
)
def test_legacy_compound_description_never_hides_the_storm_snow_or_night(
    description: str, glyph: str
):
    soup = BeautifulSoup(
        WeatherCard().render({"description": description}, RenderContext(language="en")),
        "html.parser",
    )
    symbol = soup.select_one(".lia-weather__icon .material-symbols-outlined")
    assert symbol is not None and symbol.get_text() == glyph


def test_a_day_the_provider_describes_by_night_only_keeps_the_night_reading():
    context = _forecast_context(_summary(None, "", "CLEAR", "Dégagé"))
    assert (context.icon, context.description, context.weather_main) == ("01n", "Dégagé", "Clear")
    assert context.night_description is None


@pytest.mark.parametrize(
    ("day_type", "day_description", "code", "main", "glyph", "color_class"),
    [
        ("CLEAR", "Ensoleillé", "01d", "Clear", "light_mode", "sunny"),
        (
            "PARTLY_CLOUDY",
            "Partiellement Ensoleillé",
            "02d",
            "Clouds",
            "partly_cloudy_day",
            "partly-cloudy",
        ),
        ("SNOW", "Neige", "13d", "Snow", "ac_unit", "snowy"),
    ],
)
def test_daily_card_uses_the_daytime_half_and_the_provider_range(
    day_type, day_description, code, main, glyph, color_class
):
    context = _forecast_context(_summary(day_type, day_description, "CLEAR", "Dégagé"))
    assert (context.icon, context.weather_main, context.description) == (
        code,
        main,
        day_description,
    )
    # The low and high are the provider's own, over its whole day.
    assert (context.temp_min, context.temp_max) == ("10.0°C", "24.0°C")
    soup = BeautifulSoup(
        WeatherCard().render(context.model_dump(), RenderContext(language="fr")), "html.parser"
    )
    symbol = soup.select_one(".lia-weather__icon .material-symbols-outlined")
    assert symbol is not None and symbol.get_text() == glyph
    assert soup.select_one(f".lia-weather--{color_class}") is not None
    assert day_description in soup.get_text()
