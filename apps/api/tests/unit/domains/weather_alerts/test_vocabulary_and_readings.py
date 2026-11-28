"""The rules' bounds are one complete table, and a reading speaks the rules' units."""

from datetime import UTC, datetime

import pytest

from src.domains.weather_alerts import vocabulary
from src.domains.weather_alerts.readings import reading_from_entry, readings_from_forecast
from src.domains.weather_alerts.vocabulary import (
    ALERT_PRESETS,
    METRIC_SPECS,
    AlertMetric,
    OfficialLevel,
    assert_metric_specs_complete,
    official_level_reached,
    threshold_within_bounds,
)
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


def test_every_metric_has_bounds_and_every_preset_sits_within_them() -> None:
    assert_metric_specs_complete()
    assert set(METRIC_SPECS) == set(AlertMetric)
    assert {preset.key for preset in ALERT_PRESETS} == {
        "frost",
        "heat",
        "rain",
        "wind",
        "thunderstorm",
        "clear_sky",
    }


def test_a_missing_spec_stops_the_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    partial = dict(METRIC_SPECS)
    partial.pop(AlertMetric.UV_INDEX)
    monkeypatch.setattr(vocabulary, "METRIC_SPECS", partial)
    with pytest.raises(StartupCompletenessError, match="uv_index"):
        vocabulary.assert_metric_specs_complete()


@pytest.mark.parametrize(
    ("metric", "threshold", "within"),
    [
        (AlertMetric.TEMPERATURE, -40, True),
        (AlertMetric.TEMPERATURE, -41, False),
        (AlertMetric.CLOUD_COVER, 0, True),
        (AlertMetric.UV_INDEX, 13, False),
    ],
)
def test_bounds_include_both_ends(metric: AlertMetric, threshold: float, within: bool) -> None:
    assert threshold_within_bounds(metric, threshold) is within


def test_a_level_is_reached_from_the_threshold_up() -> None:
    assert official_level_reached("SEVERE", OfficialLevel.MODERATE)
    assert not official_level_reached("MINOR", OfficialLevel.MODERATE)
    assert not official_level_reached("off", OfficialLevel.MINOR)
    assert not official_level_reached("SEVERE", OfficialLevel.OFF)


def test_an_entry_is_read_in_the_rules_units_and_a_missing_measure_is_absent() -> None:
    entry = {
        "dt": 1_763_660_000,
        "main": {"temp": 1.46, "humidity": 88},
        # OWM metric wind is m/s: 12.5 m/s is 45 km/h.
        "wind": {"speed": 12.5, "gust": 20.0},
        "uvi": 0,
        "clouds": {"all": 75},
        "pop": 0.6,
        "thunder_pop": 0.05,
    }
    reading = reading_from_entry(entry)
    assert reading is not None
    assert reading.at == datetime.fromtimestamp(1_763_660_000, UTC)
    assert reading.values == {
        AlertMetric.TEMPERATURE: 1.5,
        AlertMetric.HUMIDITY: 88.0,
        AlertMetric.WIND_SPEED: 45.0,
        AlertMetric.WIND_GUST: 72.0,
        AlertMetric.UV_INDEX: 0.0,
        AlertMetric.CLOUD_COVER: 75.0,
        AlertMetric.PRECIPITATION_PROBABILITY: 60.0,
        AlertMetric.THUNDERSTORM_PROBABILITY: 5.0,
    }
    sparse = reading_from_entry({"dt": 1_763_660_000, "main": {"temp": "N/A"}, "uvi": True})
    assert sparse is not None and sparse.values == {}


@pytest.mark.parametrize("entry", [{}, {"dt": "soon"}, {"dt": True}, {"dt": float("nan")}])
def test_an_entry_without_an_instant_is_no_reading(entry: dict[str, object]) -> None:
    assert reading_from_entry(entry) is None


def test_a_forecast_is_read_in_time_order_and_a_malformed_one_is_empty() -> None:
    forecast = {"list": [{"dt": 2_000, "main": {"temp": 2}}, {"dt": 1_000, "main": {"temp": 1}}]}
    assert [reading.at.timestamp() for reading in readings_from_forecast(forecast)] == [
        1_000,
        2_000,
    ]
    assert readings_from_forecast({"list": "PRIVATE"}) == []
    assert readings_from_forecast({}) == []
