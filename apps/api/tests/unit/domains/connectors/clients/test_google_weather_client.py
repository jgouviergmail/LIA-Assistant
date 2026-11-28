"""GoogleWeatherClient — the normalization contract into LIA's weather shape.

LIA's internal weather shape is historically the OpenWeatherMap JSON (19 call sites).
This client normalizes the Google Weather API at its boundary so every
consumer (tools, briefing, heartbeat, proactive) reads one vocabulary. The
field mapping and unit conversions ARE the contract — pinned here.
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from pydantic import TypeAdapter, ValidationError

from src.core.config import settings
from src.core.constants import (
    GOOGLE_WEATHER_MAX_FORECAST_DAYS,
    GOOGLE_WEATHER_MAX_FORECAST_HOURS,
    GOOGLE_WEATHER_PUBLIC_ALERTS_PAGE_SIZE,
    WEATHER_ALERTS_NOT_COVERED_TTL_SECONDS,
)
from src.core.exceptions import ConnectorAPIError
from src.domains.connectors.clients import google_weather_client
from src.domains.connectors.clients.google_weather_alerts import (
    PublicAlertSeverity,
    not_covered,
)
from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
from src.domains.connectors.clients.google_weather_projection import ICON_BY_CONDITION_TYPE

pytestmark = pytest.mark.unit

_CURRENT_PAYLOAD: dict[str, Any] = {
    "currentTime": "2026-08-22T12:00:00Z",
    "temperature": {"degrees": 20.4, "unit": "CELSIUS"},
    "feelsLikeTemperature": {"degrees": 24.5, "unit": "CELSIUS"},
    "relativeHumidity": 65,
    "airPressure": {"meanSeaLevelMillibars": 1015.2},
    "weatherCondition": {
        "description": {"text": "Nuageux", "languageCode": "fr"},
        "type": "CLOUDY",
        "iconBaseUri": "https://maps.gstatic.com/weather/v1/cloudy",
    },
    "precipitation": {"probability": {"percent": 10, "type": "RAIN"}},
    "wind": {
        "direction": {"degrees": 180},
        "speed": {"value": 18.0, "unit": "KILOMETERS_PER_HOUR"},
    },
    "visibility": {"distance": 10.0, "unit": "KILOMETERS"},
    "cloudCover": 92,
    "isDaytime": True,
    "currentConditionsHistory": {
        "temperatureChange": {"degrees": -3.2, "unit": "CELSIUS"},
        "maxTemperature": {"degrees": 26.0},
        "minTemperature": {"degrees": 15.0},
    },
    "thunderstormProbability": 5,
    "timeZone": {"id": "Europe/Paris"},
}


_TRACKER = "src.domains.connectors.clients.google_weather_client.track_google_api_call"


class _MemoryCache:
    """The weather cache in memory: JSON round trip and shape check as in Redis."""

    def __init__(self) -> None:
        self.entries: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def read(self, key: str, shape: TypeAdapter[Any]) -> Any:
        cached = self.entries.get(key)
        if cached is None:
            return None
        try:
            return shape.validate_json(cached)
        except ValidationError:
            return None

    async def write(self, key: str, value: object, ttl_seconds: int) -> None:
        self.entries[key] = json.dumps(value)
        self.ttls[key] = ttl_seconds


@pytest.fixture(autouse=True)
def memory_cache(monkeypatch: pytest.MonkeyPatch) -> _MemoryCache:
    """Hermetic: a unit test never reads the developer's Redis."""
    cache = _MemoryCache()
    monkeypatch.setattr(google_weather_client, "read_point", cache.read)
    monkeypatch.setattr(google_weather_client, "write_point", cache.write)
    return cache


@pytest.fixture
def client() -> GoogleWeatherClient:
    return GoogleWeatherClient(uuid4())


@pytest.fixture
def request_spy(client: GoogleWeatherClient) -> AsyncMock:
    spy = AsyncMock(return_value=dict(_CURRENT_PAYLOAD))
    client._make_request = spy  # type: ignore[method-assign]
    return spy


class TestCurrentWeatherMapping:
    async def test_owm_shape_with_metric_conversions(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        weather = await client.get_current_weather(lat=48.85, lon=2.35, lang="fr")

        assert weather["main"]["temp"] == 20.4
        assert weather["main"]["feels_like"] == 24.5
        assert weather["main"]["humidity"] == 65
        assert weather["main"]["pressure"] == 1015.2
        assert weather["main"]["temp_min"] == 15.0
        assert weather["main"]["temp_max"] == 26.0
        assert weather["main"]["temp_change_24h"] == -3.2
        assert weather["timezone"] == "Europe/Paris"
        assert weather["thunder_pop"] == 0.05
        assert weather["weather"][0]["description"] == "Nuageux"
        assert weather["weather"][0]["main"] == "Clouds"
        # 18 km/h -> 5.0 m/s (OWM metric wind unit)
        assert weather["wind"]["speed"] == 5.0
        assert weather["wind"]["deg"] == 180
        assert weather["clouds"]["all"] == 92
        # 10 km -> 10000 m (OWM visibility unit)
        assert weather["visibility"] == 10000
        assert isinstance(weather["dt"], int)

    async def test_request_uses_metric_and_language(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        await client.get_current_weather(lat=48.85, lon=2.35, lang="fr")
        params = request_spy.call_args.kwargs["params"]
        assert params["location.latitude"] == 48.85
        assert params["location.longitude"] == 2.35
        assert params["unitsSystem"] == "METRIC"
        assert params["languageCode"] == "fr"

    async def test_city_and_country_ride_along_when_known(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        with patch(
            "src.domains.connectors.clients.google_weather_client.forward_geocode",
            new=AsyncMock(return_value=(48.85, 2.35, "Paris", "FR")),
        ):
            weather = await client.get_current_weather(city="Paris", lang="fr")
        assert weather["name"] == "Paris"
        assert weather["sys"]["country"] == "FR"

    async def test_call_is_tracked(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        with patch(
            "src.domains.connectors.clients.google_weather_client.track_google_api_call"
        ) as tracker:
            await client.get_current_weather(lat=1.0, lon=2.0)
        tracker.assert_any_call("weather", "/v1/currentConditions:lookup", cached=False)


class TestIconMapping:
    @pytest.mark.parametrize(
        ("google_type", "expected_main"),
        [
            ("TYPE_UNSPECIFIED", "Unknown"),
            ("CLEAR", "Clear"),
            ("MOSTLY_CLEAR", "Clear"),
            ("PARTLY_CLOUDY", "Clouds"),
            ("MOSTLY_CLOUDY", "Clouds"),
            ("CLOUDY", "Clouds"),
            ("WINDY", "Squall"),
            ("WIND_AND_RAIN", "Rain"),
            ("LIGHT_RAIN_SHOWERS", "Rain"),
            ("CHANCE_OF_SHOWERS", "Rain"),
            ("SCATTERED_SHOWERS", "Rain"),
            ("RAIN_SHOWERS", "Rain"),
            ("HEAVY_RAIN_SHOWERS", "Rain"),
            ("LIGHT_TO_MODERATE_RAIN", "Rain"),
            ("MODERATE_TO_HEAVY_RAIN", "Rain"),
            ("RAIN", "Rain"),
            ("LIGHT_RAIN", "Rain"),
            ("HEAVY_RAIN", "Rain"),
            ("RAIN_PERIODICALLY_HEAVY", "Rain"),
            ("LIGHT_SNOW_SHOWERS", "Snow"),
            ("CHANCE_OF_SNOW_SHOWERS", "Snow"),
            ("SCATTERED_SNOW_SHOWERS", "Snow"),
            ("SNOW_SHOWERS", "Snow"),
            ("HEAVY_SNOW_SHOWERS", "Snow"),
            ("LIGHT_TO_MODERATE_SNOW", "Snow"),
            ("MODERATE_TO_HEAVY_SNOW", "Snow"),
            ("SNOW", "Snow"),
            ("LIGHT_SNOW", "Snow"),
            ("HEAVY_SNOW", "Snow"),
            ("SNOWSTORM", "Snow"),
            ("SNOW_PERIODICALLY_HEAVY", "Snow"),
            ("HEAVY_SNOW_STORM", "Snow"),
            ("BLOWING_SNOW", "Snow"),
            ("RAIN_AND_SNOW", "Snow"),
            ("HAIL", "Snow"),
            ("HAIL_SHOWERS", "Snow"),
            ("THUNDERSTORM", "Thunderstorm"),
            ("THUNDERSHOWER", "Thunderstorm"),
            ("LIGHT_THUNDERSTORM_RAIN", "Thunderstorm"),
            ("SCATTERED_THUNDERSTORMS", "Thunderstorm"),
            ("HEAVY_THUNDERSTORM", "Thunderstorm"),
            ("DRIZZLE", "Drizzle"),
            ("FOG", "Fog"),
            ("HAZE", "Haze"),
            ("SLEET", "Snow"),
            ("SOME_FUTURE_TYPE", "Unknown"),
        ],
    )
    async def test_google_conditions_are_owm_main_codes(
        self,
        client: GoogleWeatherClient,
        request_spy: AsyncMock,
        google_type: str,
        expected_main: str,
    ) -> None:
        payload = dict(_CURRENT_PAYLOAD)
        payload["weatherCondition"] = {"description": {"text": "x"}, "type": google_type}
        request_spy.return_value = payload

        weather = await client.get_current_weather(lat=1.0, lon=2.0)

        assert weather["weather"][0]["main"] == expected_main
        if google_type not in {"TYPE_UNSPECIFIED", "SOME_FUTURE_TYPE"}:
            assert google_type in ICON_BY_CONDITION_TYPE

    @pytest.mark.parametrize(
        ("condition_type", "is_daytime", "expected"),
        [
            ("CLEAR", True, "01d"),
            ("CLEAR", False, "01n"),
            ("PARTLY_CLOUDY", True, "02d"),
            ("CLOUDY", True, "04d"),
            ("RAIN", True, "10d"),
            ("SNOW", False, "13n"),
            ("THUNDERSTORM", True, "11d"),
            ("SOME_FUTURE_TYPE", True, "03d"),  # unknown → neutral fallback
        ],
    )
    async def test_google_types_map_to_owm_icon_codes(
        self,
        client: GoogleWeatherClient,
        request_spy: AsyncMock,
        condition_type: str,
        is_daytime: bool,
        expected: str,
    ) -> None:
        payload = dict(_CURRENT_PAYLOAD)
        payload["weatherCondition"] = {"description": {"text": "x"}, "type": condition_type}
        payload["isDaytime"] = is_daytime
        request_spy.return_value = payload

        weather = await client.get_current_weather(lat=1.0, lon=2.0)

        assert weather["weather"][0]["icon"] == expected


def _hour(iso: str, temp: float) -> dict[str, Any]:
    return {
        "interval": {"startTime": iso},
        "temperature": {"degrees": temp},
        "relativeHumidity": 50,
        "weatherCondition": {"description": {"text": "clair"}, "type": "CLEAR"},
        "isDaytime": True,
        "precipitation": {"probability": {"percent": 20}},
        "wind": {
            "direction": {"degrees": 90},
            "speed": {"value": 9.0, "unit": "KILOMETERS_PER_HOUR"},
        },
    }


class TestForecastMapping:
    async def test_forecast_uses_the_same_canonical_rain_code(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        rainy_hour = _hour("2026-08-27T13:00:00Z", 18.7)
        rainy_hour["weatherCondition"] = {
            "description": {"text": "pluie"},
            "type": "RAIN",
        }
        request_spy.return_value = {
            "forecastHours": [
                _hour("2026-08-27T12:00:00Z", 19.0),
                rainy_hour,
                _hour("2026-08-27T14:00:00Z", 19.5),
            ]
        }

        forecast = await client.get_forecast(lat=1.0, lon=2.0, cnt=1)

        # The shower falls between two would-be samples: the block keeps it.
        assert forecast["list"][0]["weather"][0]["main"] == "Rain"

    async def test_hourly_grouped_into_owm_three_hour_entries(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.return_value = {
            "forecastHours": [
                _hour(f"2026-08-27T{hour:02d}:00:00Z", 20.0 + hour) for hour in range(6)
            ]
        }

        forecast = await client.get_forecast(lat=48.85, lon=2.35, cnt=2)

        entries = forecast["list"]
        assert len(entries) == 2  # 6 hourly entries in two 3-hour blocks
        assert entries[0]["main"]["temp"] == 20.0
        assert entries[1]["main"]["temp"] == 23.0
        assert entries[0]["pop"] == 0.2  # OWM pop is 0..1
        assert entries[0]["wind"]["speed"] == 2.5  # 9 km/h -> m/s
        assert isinstance(entries[0]["dt"], int)
        assert "city" in forecast

    async def test_pagination_follows_next_page_token(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.side_effect = [
            {
                "forecastHours": [
                    _hour(f"2026-08-27T{hour:02d}:00:00Z", 20.0 + hour) for hour in range(3)
                ],
                "nextPageToken": "page2",
            },
            {
                "forecastHours": [
                    _hour(f"2026-08-27T{hour:02d}:00:00Z", 20.0 + hour) for hour in range(3, 6)
                ]
            },
        ]

        forecast = await client.get_forecast(lat=1.0, lon=2.0, cnt=2)

        assert request_spy.call_count == 2
        assert request_spy.call_args_list[1].kwargs["params"]["pageToken"] == "page2"
        assert len(forecast["list"]) == 2
        assert forecast["list"][1]["main"]["temp"] == 23.0


class TestHourlyForecast:
    """Every hour, unsampled — what a weather routine reads (ADR-322 amendment)."""

    async def test_every_hour_is_an_entry_in_order(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.return_value = {
            "forecastHours": [
                _hour(f"2026-08-27T{hour:02d}:00:00Z", 20.0 + hour) for hour in range(5)
            ]
        }

        forecast = await client.get_hourly_forecast(lat=48.85, lon=2.35, hours=5)

        temps = [entry["main"]["temp"] for entry in forecast["list"]]
        assert temps == [20.0, 21.0, 22.0, 23.0, 24.0]
        assert forecast["list"][0]["pop"] == 0.2
        assert request_spy.await_args.kwargs["params"]["hours"] == 5

    async def test_a_short_horizon_is_one_billed_call(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.return_value = {
            "forecastHours": [_hour("2026-08-27T12:00:00Z", 20.0)],
            "nextPageToken": "never-followed",
        }
        with patch(
            "src.domains.connectors.clients.google_weather_client.track_google_api_call"
        ) as tracker:
            forecast = await client.get_hourly_forecast(lat=1.0, lon=2.0, hours=1)

        assert request_spy.await_count == 1
        tracker.assert_called_once_with("weather", "/v1/forecast/hours:lookup", cached=False)
        assert len(forecast["list"]) == 1

    async def test_more_hours_than_the_provider_returns_is_what_it_returned(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.return_value = {"forecastHours": [_hour("2026-08-27T12:00:00Z", 20.0)]}

        forecast = await client.get_hourly_forecast(lat=1.0, lon=2.0, hours=5)

        assert len(forecast["list"]) == 1

    async def test_the_request_is_bounded_by_the_provider_maximum(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.return_value = {"forecastHours": []}

        await client.get_hourly_forecast(lat=1.0, lon=2.0, hours=10_000)

        assert request_spy.await_args.kwargs["params"]["hours"] == GOOGLE_WEATHER_MAX_FORECAST_HOURS


def _day(
    year: int,
    month: int,
    day: int,
    low: float,
    high: float,
    by_day: str,
    by_night: str,
    *,
    ends: str = "2099-01-01T06:00:00Z",
) -> dict[str, Any]:
    return {
        "interval": {"endTime": ends},
        "displayDate": {"year": year, "month": month, "day": day},
        "minTemperature": {"degrees": low, "unit": "CELSIUS"},
        "maxTemperature": {"degrees": high, "unit": "CELSIUS"},
        "daytimeForecast": {"weatherCondition": {"type": by_day}},
        "nighttimeForecast": {"weatherCondition": {"type": by_night}},
    }


class TestDailySummaries:
    """The card's daily strip in ONE billed request (spec 2026-10-21 W1b)."""

    async def test_one_request_reads_the_providers_ten_days(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.return_value = {
            "forecastDays": [
                _day(2026, 10, 29, 4.5, 12.25, "CLOUDY", "RAIN"),
                _day(2026, 10, 30, 3.0, 9.0, "CLEAR", "CLEAR"),
            ]
        }
        with patch(_TRACKER) as tracker:
            days = await client.get_daily_summaries(48.85, 2.35, lang="fr", days=2)

        assert request_spy.await_count == 1
        request = request_spy.await_args
        assert request is not None
        endpoint, params = request.args[0], request.kwargs["params"]
        assert endpoint == "/v1/forecast/days:lookup"
        assert params["days"] == GOOGLE_WEATHER_MAX_FORECAST_DAYS
        assert params["pageSize"] == GOOGLE_WEATHER_MAX_FORECAST_DAYS
        assert params["unitsSystem"] == "METRIC" and params["languageCode"] == "fr"
        tracker.assert_called_once_with("weather", "/v1/forecast/days:lookup", cached=False)
        assert days == [
            {
                "date": "2026-10-29",
                "temp_min": 4.5,
                "temp_max": 12.25,
                "conditions": ["Clouds", "Rain"],
                "day": {"main": "Clouds", "icon": "04d"},
                "night": {"main": "Rain", "icon": "10n"},
            },
            {
                "date": "2026-10-30",
                "temp_min": 3.0,
                "temp_max": 9.0,
                "conditions": ["Clear", "Clear"],
                "day": {"main": "Clear", "icon": "01d"},
                "night": {"main": "Clear", "icon": "01n"},
            },
        ]

    async def test_a_day_without_its_temperatures_or_date_is_left_out(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        unreadable = _day(2026, 10, 31, 0.0, 0.0, "CLEAR", "CLEAR")
        del unreadable["maxTemperature"]
        undated = _day(2026, 11, 1, 1.0, 2.0, "CLEAR", "CLEAR")
        del undated["displayDate"]
        request_spy.return_value = {"forecastDays": [unreadable, undated]}

        with patch(_TRACKER):
            assert await client.get_daily_summaries(1.0, 2.0, lang="en", days=5) == []

    async def test_a_reader_of_fewer_days_takes_the_first_ones(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.return_value = {
            "forecastDays": [_day(2026, 11, n, 1.0, 2.0, "CLEAR", "CLEAR") for n in range(1, 11)]
        }
        with patch(_TRACKER):
            short = await client.get_daily_summaries(1.0, 2.0, lang="en", days=3)
            capped = await client.get_daily_summaries(1.0, 2.0, lang="en", days=40)

        assert [day["date"] for day in short] == ["2026-11-01", "2026-11-02", "2026-11-03"]
        assert len(capped) == GOOGLE_WEATHER_MAX_FORECAST_DAYS
        assert request_spy.await_count == 1

    async def test_an_impossible_date_is_left_out(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.return_value = {
            "forecastDays": [
                _day(2026, 2, 30, 1.0, 2.0, "CLEAR", "CLEAR"),
                _day(2026, 3, 1, 3.0, 4.0, "CLEAR", "RAIN"),
            ]
        }
        with patch(_TRACKER):
            days = await client.get_daily_summaries(1.0, 2.0, lang="en", days=2)

        assert [day["date"] for day in days] == ["2026-03-01"]


class TestDailySummariesCache:
    """The provider's days are public: one billed request per point, language and TTL."""

    async def test_another_account_at_the_point_reads_the_cache(
        self, request_spy: AsyncMock, memory_cache: _MemoryCache
    ) -> None:
        request_spy.return_value = {"forecastDays": [_day(2026, 11, 20, 1.0, 9.0, "RAIN", "RAIN")]}
        first = GoogleWeatherClient(uuid4())
        first._make_request = request_spy  # type: ignore[method-assign]
        second = GoogleWeatherClient(uuid4())
        second._make_request = request_spy  # type: ignore[method-assign]

        with patch(_TRACKER) as tracker:
            fresh = await first.get_daily_summaries(48.8566, 2.3522, lang="fr", days=5)
            cached = await second.get_daily_summaries(48.8566, 2.3522, lang="fr", days=5)

        assert cached == fresh
        assert request_spy.await_count == 1
        assert [call.kwargs for call in tracker.call_args_list] == [
            {"cached": False},
            {"cached": True},
        ]
        key = "weather:days:48.857:2.352:fr"
        assert memory_cache.ttls == {key: settings.weather_cache_forecast_ttl_seconds}

    async def test_each_language_is_its_own_answer(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        request_spy.return_value = {"forecastDays": [_day(2026, 11, 20, 1.0, 9.0, "RAIN", "RAIN")]}
        with patch(_TRACKER):
            await client.get_daily_summaries(1.0, 2.0, lang="fr", days=1)
            await client.get_daily_summaries(1.0, 2.0, lang="en", days=1)

        assert request_spy.await_count == 2

    async def test_a_day_whose_provider_interval_ended_is_dropped(
        self, client: GoogleWeatherClient, request_spy: AsyncMock
    ) -> None:
        """A cached answer outlives its first day: the reader no longer sees it."""
        request_spy.return_value = {
            "forecastDays": [
                _day(2001, 1, 1, 1.0, 9.0, "RAIN", "RAIN", ends="2001-01-02T06:00:00Z"),
                _day(2099, 1, 2, 2.0, 8.0, "CLEAR", "CLEAR"),
            ]
        }
        with patch(_TRACKER):
            fresh = await client.get_daily_summaries(1.0, 2.0, lang="fr", days=5)
            cached = await client.get_daily_summaries(1.0, 2.0, lang="fr", days=5)

        assert [day["date"] for day in fresh] == ["2099-01-02"]
        assert cached == fresh

    async def test_an_unreadable_cached_value_is_a_miss(
        self, client: GoogleWeatherClient, request_spy: AsyncMock, memory_cache: _MemoryCache
    ) -> None:
        memory_cache.entries["weather:days:1.000:2.000:fr"] = '{"days": "stale shape"}'
        request_spy.return_value = {"forecastDays": [_day(2026, 11, 20, 1.0, 9.0, "RAIN", "RAIN")]}

        with patch(_TRACKER):
            days = await client.get_daily_summaries(1.0, 2.0, lang="fr", days=5)

        assert [day["date"] for day in days] == ["2026-11-20"]
        assert request_spy.await_count == 1


_ALERT: dict[str, Any] = {
    "alertId": "2.49.0.0.250.0.FR.20261120060046.958021",
    "alertTitle": {"text": "Vigilance modérée vent", "languageCode": "fr"},
    "eventType": "WIND",
    "areaName": "Paris",
    "dataSource": {"publisher": "METEO_ALARM_FR", "name": "Météo-France"},
    "polygon": "{}",
    "severity": "MODERATE",
    "startTime": "2026-11-20T05:00:00Z",
    "expirationTime": "2099-11-20T23:00:00Z",
}


def _refusal(status_code: int) -> ConnectorAPIError:
    return ConnectorAPIError(
        connector_type="google_weather", status_code=status_code, detail="refused"
    )


class TestPublicAlerts:
    async def test_the_alerts_are_read_and_cached_for_every_account(
        self, client: GoogleWeatherClient, request_spy: AsyncMock, memory_cache: _MemoryCache
    ) -> None:
        request_spy.return_value = {"weatherAlerts": [_ALERT], "regionCode": "FR"}
        other = GoogleWeatherClient(uuid4())
        other._make_request = request_spy  # type: ignore[method-assign]

        with patch(_TRACKER) as tracker:
            answer = await client.get_public_alerts(48.8566, 2.3522, lang="fr")
            again = await other.get_public_alerts(48.8566, 2.3522, lang="fr")

        request = request_spy.await_args
        assert request is not None
        endpoint, params = request.args[0], request.kwargs["params"]
        assert endpoint == "/v1/publicAlerts:lookup"
        assert params == {
            "location.latitude": 48.8566,
            "location.longitude": 2.3522,
            "languageCode": "fr",
            "pageSize": GOOGLE_WEATHER_PUBLIC_ALERTS_PAGE_SIZE,
        }
        assert answer["covered"] is True and answer["region"] == "FR"
        assert [alert["title"] for alert in answer["alerts"]] == ["Vigilance modérée vent"]
        assert answer["alerts"][0]["severity"] is PublicAlertSeverity.MODERATE
        assert again == answer
        assert again["alerts"][0]["severity"] is PublicAlertSeverity.MODERATE
        assert request_spy.await_count == 1
        assert [call.kwargs for call in tracker.call_args_list] == [
            {"cached": False},
            {"cached": True},
        ]
        assert memory_cache.ttls == {
            "weather:alerts:48.857:2.352:fr": settings.weather_cache_alerts_ttl_seconds
        }

    async def test_a_point_the_provider_does_not_cover_is_stated_unbilled(
        self, client: GoogleWeatherClient, request_spy: AsyncMock, memory_cache: _MemoryCache
    ) -> None:
        request_spy.side_effect = _refusal(404)

        with patch(_TRACKER) as tracker:
            answer = await client.get_public_alerts(0.0, -140.0, lang="fr")
            again = await client.get_public_alerts(0.0, -140.0, lang="fr")

        assert answer == again == not_covered()
        assert request_spy.await_count == 1
        tracker.assert_not_called()
        assert memory_cache.ttls == {
            "weather:alerts:0.000:-140.000:fr": WEATHER_ALERTS_NOT_COVERED_TTL_SECONDS
        }

    async def test_any_other_refusal_is_raised_and_nothing_cached(
        self, client: GoogleWeatherClient, request_spy: AsyncMock, memory_cache: _MemoryCache
    ) -> None:
        request_spy.side_effect = _refusal(503)

        with patch(_TRACKER), pytest.raises(ConnectorAPIError):
            await client.get_public_alerts(1.0, 2.0, lang="fr")

        assert memory_cache.entries == {}

    async def test_a_cached_alert_that_ended_is_no_longer_listed(
        self, client: GoogleWeatherClient, request_spy: AsyncMock, memory_cache: _MemoryCache
    ) -> None:
        ended = {**_ALERT, "alertId": "ended", "expirationTime": "2001-01-01T00:00:00Z"}
        request_spy.return_value = {"weatherAlerts": [ended, _ALERT]}

        with patch(_TRACKER):
            answer = await client.get_public_alerts(1.0, 2.0, lang="fr")
            cached = await client.get_public_alerts(1.0, 2.0, lang="fr")

        assert [alert["id"] for alert in answer["alerts"]] == [_ALERT["alertId"]]
        assert cached == answer
        stored = json.loads(memory_cache.entries["weather:alerts:1.000:2.000:fr"])
        assert len(stored["alerts"]) == 2
