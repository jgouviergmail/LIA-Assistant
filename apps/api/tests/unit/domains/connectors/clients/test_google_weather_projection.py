"""Google Weather payloads projected into LIA's weather shape.

The daily summary carries what the provider says of each day's two halves and
of its sun; the hourly and current fields carry the thunderstorm probability
and the 24-hour temperature change. Every value is the provider's own: a field
the provider leaves out stays out, never a guessed zero.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

import pytest

from src.domains.connectors.clients.google_weather_projection import (
    ICON_BY_CONDITION_TYPE,
    condition_entry,
    convert_owm_units,
    daily_summary,
    google_weather_fields,
    past_day_precipitation,
    wind_entry,
)

pytestmark = pytest.mark.unit


def _epoch(iso: str) -> int:
    return int(datetime.fromisoformat(iso).astimezone(UTC).timestamp())


#: One ``forecastDays`` entry, in the shape the provider answered on 2026-11-20.
_DAY: dict[str, Any] = {
    "interval": {"startTime": "2026-11-20T06:00:00Z", "endTime": "2026-11-21T06:00:00Z"},
    "displayDate": {"year": 2026, "month": 11, "day": 20},
    "daytimeForecast": {
        "weatherCondition": {
            "type": "LIGHT_RAIN",
            "description": {"text": "Pluie faible", "languageCode": "fr"},
        },
        "relativeHumidity": 84,
        "uvIndex": 1,
        "precipitation": {
            "probability": {"percent": 70, "type": "RAIN"},
            "snowQpf": {"quantity": 0, "unit": "MILLIMETERS"},
            "qpf": {"quantity": 3.6, "unit": "MILLIMETERS"},
        },
        "thunderstormProbability": 10,
        "wind": {
            "direction": {"degrees": 230, "cardinal": "SOUTHWEST"},
            "speed": {"value": 25, "unit": "KILOMETERS_PER_HOUR"},
            "gust": {"value": 54, "unit": "KILOMETERS_PER_HOUR"},
        },
        "cloudCover": 95,
    },
    "nighttimeForecast": {
        "weatherCondition": {
            "type": "CLOUDY",
            "description": {"text": "Nuageux", "languageCode": "fr"},
        },
        "uvIndex": 0,
        "precipitation": {
            "probability": {"percent": 20, "type": "RAIN"},
            "qpf": {"quantity": 0.4, "unit": "MILLIMETERS"},
        },
        "thunderstormProbability": 0,
        "wind": {"speed": {"value": 18, "unit": "KILOMETERS_PER_HOUR"}},
    },
    "maxTemperature": {"degrees": 11.4, "unit": "CELSIUS"},
    "minTemperature": {"degrees": 5.2, "unit": "CELSIUS"},
    "sunEvents": {
        "sunriseTime": "2026-11-20T07:12:41Z",
        "sunsetTime": "2026-11-20T16:05:10Z",
    },
    "moonEvents": {"moonPhase": "WAXING_CRESCENT"},
}


class TestDailySummary:
    def test_both_halves_and_the_sun_are_projected(self) -> None:
        summary = daily_summary(_DAY)

        assert summary == {
            "date": "2026-11-20",
            "temp_min": 5.2,
            "temp_max": 11.4,
            "conditions": ["Rain", "Clouds"],
            "sunrise": _epoch("2026-11-20T07:12:41+00:00"),
            "sunset": _epoch("2026-11-20T16:05:10+00:00"),
            "moon_phase": "waxing_crescent",
            "day": {
                "main": "Rain",
                "description": "Pluie faible",
                "icon": "10d",
                "pop": 0.7,
                "thunder_pop": 0.1,
                "rain_mm": 3.6,
                "snow_mm": 0.0,
                # 25 km/h and 54 km/h in LIA's internal unit (m/s).
                "wind_speed": 6.94,
                "wind_gust": 15.0,
                "uvi": 1.0,
            },
            "night": {
                "main": "Clouds",
                "description": "Nuageux",
                "icon": "04n",
                "pop": 0.2,
                "thunder_pop": 0.0,
                "rain_mm": 0.4,
                "wind_speed": 5.0,
                "uvi": 0.0,
            },
        }

    def test_a_half_the_provider_leaves_out_is_absent(self) -> None:
        day = deepcopy(_DAY)
        del day["nighttimeForecast"]

        summary = daily_summary(day)

        assert summary is not None
        assert "night" not in summary
        assert summary["conditions"] == ["Rain"]

    def test_a_day_without_sun_events_states_none(self) -> None:
        """Polar night or day: the provider gives no time, LIA invents none."""
        day = deepcopy(_DAY)
        day["sunEvents"] = {}

        summary = daily_summary(day)

        assert summary is not None
        assert "sunrise" not in summary and "sunset" not in summary

    def test_an_unreadable_sun_time_is_left_out(self) -> None:
        day = deepcopy(_DAY)
        day["sunEvents"] = {"sunriseTime": "not-a-time", "sunsetTime": "2026-11-20T16:05:10"}

        summary = daily_summary(day)

        assert summary is not None
        assert "sunrise" not in summary and "sunset" not in summary

    @pytest.mark.parametrize("percent", [-5, 101, "70", True])
    def test_an_impossible_probability_is_left_out(self, percent: object) -> None:
        day = deepcopy(_DAY)
        day["daytimeForecast"]["precipitation"]["probability"]["percent"] = percent
        day["daytimeForecast"]["thunderstormProbability"] = percent

        summary = daily_summary(day)

        assert summary is not None and isinstance(summary["day"], dict)
        assert "pop" not in summary["day"] and "thunder_pop" not in summary["day"]

    def test_an_amount_in_another_unit_is_left_out(self) -> None:
        """METRIC is requested; an amount in inches would be read as millimetres."""
        day = deepcopy(_DAY)
        day["daytimeForecast"]["precipitation"]["qpf"]["unit"] = "INCHES"

        summary = daily_summary(day)

        assert summary is not None and isinstance(summary["day"], dict)
        assert "rain_mm" not in summary["day"]

    def test_the_summary_still_requires_a_date_and_both_temperatures(self) -> None:
        day = deepcopy(_DAY)
        del day["minTemperature"]

        assert daily_summary(day) is None


class TestTheMoonAndThePastDay:
    def test_the_moon_phase_is_read_from_its_closed_vocabulary(self) -> None:
        summary = daily_summary(_DAY)

        assert summary is not None and summary["moon_phase"] == "waxing_crescent"

    @pytest.mark.parametrize("phase", ["MOON_PHASE_UNSPECIFIED", "A_NEW_PHASE", None, 3])
    def test_an_unknown_moon_phase_is_left_out(self, phase: object) -> None:
        day = deepcopy(_DAY)
        day["moonEvents"] = {"moonPhase": phase}

        summary = daily_summary(day)

        assert summary is not None and "moon_phase" not in summary

    def test_the_past_day_precipitation_is_millimetres_only(self) -> None:
        history = {"qpf": {"quantity": 3.0, "unit": "MILLIMETERS"}}

        assert past_day_precipitation({"currentConditionsHistory": history}) == 3.0
        inches = {"qpf": {"quantity": 0.1, "unit": "INCHES"}}
        assert past_day_precipitation({"currentConditionsHistory": inches}) is None
        assert past_day_precipitation({}) is None


class TestHourlyAndCurrentFields:
    def test_the_thunderstorm_probability_travels_as_a_fraction(self) -> None:
        fields = google_weather_fields({"thunderstormProbability": 35})

        assert fields["thunder_pop"] == 0.35

    @pytest.mark.parametrize("value", [-1, 101, None, "35"])
    def test_an_impossible_thunderstorm_probability_is_left_out(self, value: object) -> None:
        assert "thunder_pop" not in google_weather_fields({"thunderstormProbability": value})


class TestUnits:
    def test_a_temperature_change_converts_without_the_offset(self) -> None:
        """A change of 5 °C is a change of 9 °F, never 41 °F."""
        converted = convert_owm_units({"main": {"temp": 10.0, "temp_change_24h": 5.0}}, "imperial")

        assert converted["main"] == {"temp": 50.0, "temp_change_24h": 9.0}

    def test_metric_is_left_untouched(self) -> None:
        payload = {"main": {"temp_change_24h": -2.5}}

        assert convert_owm_units(payload, "metric") == payload


class TestConditionAndWind:
    def test_the_night_variant_of_the_icon_follows_is_daytime(self) -> None:
        entry = condition_entry({"weatherCondition": {"type": "CLEAR"}, "isDaytime": False})

        assert entry["icon"] == "01n" and entry["main"] == "Clear"

    def test_every_mapped_condition_has_a_two_digit_icon(self) -> None:
        assert all(len(code) == 2 and code.isdigit() for code in ICON_BY_CONDITION_TYPE.values())

    def test_wind_is_converted_to_metres_per_second(self) -> None:
        assert wind_entry({"wind": {"speed": {"value": 36}, "direction": {"degrees": 90}}}) == {
            "speed": 10.0,
            "deg": 90,
        }
