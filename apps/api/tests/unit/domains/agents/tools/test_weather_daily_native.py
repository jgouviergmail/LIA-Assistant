"""The assistant's weather speaks the dashboard's figures, units and granularity.

2026-11-20 measurements: the chat's daily forecast was rebuilt from five billed
pages of hourly data and its lows differed by up to 2.0 °C from the dashboard
(which reads the provider's own days); the chat stated wind in m/s, the
dashboard in km/h; the 3-hour forecast sampled every third hour and lost a
shower between two samples. One source, one unit, no lost hour.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.core.constants import WEATHER_HOURLY_FINE_MAX_HOURS, WEATHER_HOURLY_WINDOW_MAX_HOURS
from src.domains.agents.tools.weather_fields import in_units, wind_speed
from src.domains.agents.tools.weather_formatting import (
    _format_current_weather_response,
    _format_forecast_response,
)
from src.domains.agents.tools.weather_tools import (
    _get_current_weather_tool_impl,
    _get_hourly_forecast_tool_impl,
)
from src.domains.agents.weather.catalogue_manifests import (
    HOURLY_HOURS_DESCRIPTION,
    get_hourly_forecast_catalogue_manifest,
)
from src.domains.connectors.clients.google_weather_alerts import not_covered
from src.domains.connectors.clients.google_weather_projection import today_summary

pytestmark = pytest.mark.unit

MODULE = "src.domains.agents.tools.weather_tools"
_SUNRISE = int(datetime(2026, 11, 20, 7, 12, tzinfo=UTC).timestamp())
_SUNSET = int(datetime(2026, 11, 20, 16, 5, tzinfo=UTC).timestamp())

#: One provider day as ``GoogleWeatherClient.get_daily_summaries`` returns it.
_DAY: dict[str, Any] = {
    "date": "2026-11-20",
    "temp_min": 5.2,
    "temp_max": 11.4,
    "conditions": ["Rain", "Clouds"],
    "sunrise": _SUNRISE,
    "sunset": _SUNSET,
    "day": {
        "main": "Rain",
        "description": "Pluie faible",
        "icon": "10d",
        "pop": 0.7,
        "thunder_pop": 0.1,
        "rain_mm": 3.6,
        "snow_mm": 0.0,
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


class TestWindIsStatedInTheDashboardsUnit:
    @pytest.mark.parametrize(
        ("value", "units", "stated"),
        [
            (5.0, "metric", "18 km/h"),
            (6.94, "metric", "25 km/h"),
            (0, "metric", "0 km/h"),
            (11.2, "imperial", "11 mph"),
            (-1, "metric", ""),
            (None, "metric", ""),
            (True, "metric", ""),
        ],
    )
    def test_wind_speed(self, value: object, units: str, stated: str) -> None:
        assert wind_speed(value, units) == stated

    def test_metric_summaries_read_in_imperial(self) -> None:
        assert in_units(10.0, "temperature", "imperial") == 50.0
        assert in_units(10.0, "speed", "imperial") == pytest.approx(22.3693629)
        assert in_units(10.0, "temperature", "metric") == 10.0


class TestTheProvidersOwnDays:
    def test_a_day_states_both_halves_highest_chances_and_summed_amounts(self) -> None:
        [day] = _format_forecast_response(
            [_DAY], "Paris", "FR", 1, "metric", "2026-11-20", None, "Europe/Paris"
        )["data"]["daily"]

        assert day == {
            "date": "2026-11-20",
            "temp": {"min": "5.2°C", "max": "11.4°C"},
            "description": "Pluie faible",
            "icon": "10d",
            "weather_main": "Rain",
            "night_description": "Nuageux",
            "precipitation_probability": "70",
            "thunderstorm_probability": "10",
            "rain_amount": "4 mm",
            "snow_amount": "0 mm",
            "wind_speed": "25 km/h",
            "wind_gust": "54 km/h",
            "uv_index": 1.0,
            "sunrise": "08:12",
            "sunset": "17:05",
        }

    def test_an_imperial_request_converts_the_metric_days(self) -> None:
        [day] = _format_forecast_response([_DAY], "Paris", "FR", 1, "imperial", "2026-11-20")[
            "data"
        ]["daily"]

        assert day["temp"] == {"min": "41.4°F", "max": "52.5°F"}
        assert day["wind_speed"] == "16 mph"

    def test_a_day_before_the_asked_one_is_not_served(self) -> None:
        """Before 07:00 the provider's first day is still yesterday's date."""
        tomorrow = {**_DAY, "date": "2026-11-21"}

        daily = _format_forecast_response(
            [_DAY, tomorrow], "Paris", "FR", 1, "metric", "2026-11-21"
        )["data"]["daily"]

        assert [day["date"] for day in daily] == ["2026-11-21"]


class TestTodayInTheCurrentAnswer:
    def test_today_is_the_person_s_local_date(self) -> None:
        local_today = datetime.now(ZoneInfo("Pacific/Auckland")).date()
        days = [
            {**_DAY, "date": (local_today - timedelta(days=1)).isoformat()},
            {**_DAY, "date": local_today.isoformat()},
        ]

        assert today_summary(days, "Pacific/Auckland") == days[1]
        assert today_summary(days[:1], "Pacific/Auckland") is None

    def test_today_is_the_place_s_date_when_the_reader_lives_elsewhere(self) -> None:
        place_today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
        days = [
            {**_DAY, "date": (place_today - timedelta(days=1)).isoformat()},
            {**_DAY, "date": place_today.isoformat()},
        ]

        assert today_summary(days, "Asia/Tokyo") == days[1]

    def test_the_range_and_the_sun_are_today_s_provider_figures(self) -> None:
        current = {"main": {"temp": 8.0, "temp_min": 2.0, "temp_max": 14.0}, "weather": []}

        weather = _format_current_weather_response(
            current, "Paris", "FR", 48.85, 2.35, "metric", "Europe/Paris", today=_DAY
        )["data"]["weather"]

        assert (weather["temp_min"], weather["temp_max"]) == ("5.2°C", "11.4°C")
        assert (weather["sunrise"], weather["sunset"]) == ("08:12", "17:05")

    def test_without_today_the_observed_range_stands(self) -> None:
        current = {"main": {"temp": 8.0, "temp_min": 2.0, "temp_max": 14.0}, "weather": []}

        weather = _format_current_weather_response(
            current, "Paris", "FR", 48.85, 2.35, "metric", "Europe/Paris"
        )["data"]["weather"]

        assert (weather["temp_min"], weather["temp_max"]) == ("2.0°C", "14.0°C")
        assert weather["sunrise"] == weather["sunset"] == ""

    def test_the_24_hour_change_is_signed(self) -> None:
        current = {
            "main": {"temp": 8.0, "temp_change_24h": -3.2},
            "weather": [],
            "thunder_pop": 0.05,
        }

        weather = _format_current_weather_response(current, "Paris", "FR", 0, 0, "metric")["data"][
            "weather"
        ]

        assert weather["temp_change_24h"] == "-3.2°C"
        assert weather["thunderstorm_probability"] == "5"

    async def test_the_current_tool_reads_today_s_summary_beside_the_conditions(self) -> None:
        client = AsyncMock()
        client.get_current_weather = AsyncMock(
            return_value={"main": {"temp": 8.0}, "weather": [], "wind": {}, "name": "Paris"}
        )
        local_today = datetime.now(UTC).date().isoformat()
        client.get_daily_summaries = AsyncMock(return_value=[{**_DAY, "date": local_today}])
        client.get_public_alerts = AsyncMock(return_value=not_covered())
        with (
            patch(
                "src.domains.agents.tools.weather_location.forward_geocode",
                AsyncMock(return_value=(48.85, 2.35, "Paris", "FR")),
            ),
            patch(f"{MODULE}.person_timezone_and_language", AsyncMock(return_value=("UTC", "fr"))),
            patch(f"{MODULE}.attach_environment_extras", AsyncMock(return_value=None)),
        ):
            result = await _get_current_weather_tool_impl.execute_api_call(
                client, uuid4(), location="Paris", units="metric"
            )

        assert result["data"]["weather"]["temp_max"] == "11.4°C"
        assert result["data"]["official_alerts"] == {"status": "not_covered", "alerts": []}
        client.get_daily_summaries.assert_awaited_once_with(48.85, 2.35, lang="fr", days=2)


def _hours(count: int) -> list[dict[str, Any]]:
    now = int(datetime.now(UTC).timestamp())
    return [
        {"dt": now + 3600 * hour, "main": {"temp": 5.0}, "weather": [], "wind": {}}
        for hour in range(count)
    ]


async def _hourly(client: AsyncMock, **kwargs: Any) -> dict[str, Any]:
    client.get_public_alerts = AsyncMock(return_value=not_covered())
    with (
        patch(
            "src.domains.agents.tools.weather_location.forward_geocode",
            AsyncMock(return_value=(48.85, 2.35, "Paris", "FR")),
        ),
        patch(f"{MODULE}.person_timezone_and_language", AsyncMock(return_value=("UTC", "fr"))),
    ):
        return await _get_hourly_forecast_tool_impl.execute_api_call(
            client, uuid4(), location="Paris", **kwargs
        )


class TestHourlyGranularity:
    async def test_a_short_window_is_stated_hour_by_hour(self) -> None:
        client = AsyncMock()
        client.get_hourly_forecast = AsyncMock(
            return_value={"list": _hours(WEATHER_HOURLY_FINE_MAX_HOURS), "city": {}}
        )

        result = await _hourly(client, hours=WEATHER_HOURLY_FINE_MAX_HOURS, units="imperial")

        assert result["data"]["interval"] == "1 hour"
        assert result["data"]["forecast_entries"] == WEATHER_HOURLY_FINE_MAX_HOURS
        client.get_hourly_forecast.assert_awaited_once_with(
            lat=48.85, lon=2.35, lang="fr", hours=WEATHER_HOURLY_FINE_MAX_HOURS, units="imperial"
        )
        client.get_forecast.assert_not_awaited()

    async def test_a_longer_window_comes_in_three_hour_blocks(self) -> None:
        client = AsyncMock()
        client.get_forecast = AsyncMock(return_value={"list": _hours(3), "city": {}})

        result = await _hourly(client, hours=WEATHER_HOURLY_FINE_MAX_HOURS + 1)

        assert result["data"]["interval"] == "3 hours"
        assert client.get_forecast.await_args.kwargs["cnt"] == 3

    async def test_a_window_past_its_published_maximum_is_clamped(self) -> None:
        client = AsyncMock()
        client.get_forecast = AsyncMock(return_value={"list": _hours(3), "city": {}})

        await _hourly(client, hours=WEATHER_HOURLY_WINDOW_MAX_HOURS * 5)

        assert client.get_forecast.await_args.kwargs["cnt"] == WEATHER_HOURLY_WINDOW_MAX_HOURS // 3

    async def test_a_window_under_one_hour_is_clamped_to_one(self) -> None:
        client = AsyncMock()
        client.get_hourly_forecast = AsyncMock(return_value={"list": _hours(1), "city": {}})

        result = await _hourly(client, hours=0)

        assert client.get_hourly_forecast.await_args.kwargs["hours"] == 1
        assert result["data"]["forecast_entries"] == 1

    def test_the_published_window_is_the_enforced_one(self) -> None:
        [hours] = [
            p for p in get_hourly_forecast_catalogue_manifest.parameters if p.name == "hours"
        ]
        assert {c.kind: c.value for c in hours.constraints} == {
            "minimum": 1,
            "maximum": WEATHER_HOURLY_WINDOW_MAX_HOURS,
        }
        assert hours.description == HOURLY_HOURS_DESCRIPTION
        assert str(WEATHER_HOURLY_FINE_MAX_HOURS) in HOURLY_HOURS_DESCRIPTION
