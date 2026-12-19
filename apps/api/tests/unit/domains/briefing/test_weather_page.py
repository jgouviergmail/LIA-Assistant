"""The weather page: the person's place read in full, accounted, filed, and honest about gaps.

Every value is the provider's own, in the dashboard's units (km/h, Celsius) and
on the person's clock; a measure the provider did not give is ``None``, never
zero. The act is billed to the person, recorded as a read of the briefing's
weather source, and filed once; a refusal is said by its status.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.core.session_dependencies import (
    get_current_active_session,
    get_current_session_for_stream,
    get_session_store,
)
from src.domains.briefing.exceptions import (
    ConnectorAccessError,
    LocationNotConfiguredError,
)
from src.domains.briefing.router import router
from src.domains.briefing.schemas import CardStatus, OfficialAlertsData
from src.domains.briefing.weather_page import build_weather_page
from src.domains.briefing.weather_page_schemas import (
    LivePosition,
    OfficialAlertsPageResponse,
    WeatherPageData,
    WeatherPageResponse,
)
from src.domains.briefing.weather_page_service import WEATHER_PAGE_ROUTE, read_weather_page
from src.domains.connectors.official_alerts import OfficialAlertsState
from src.domains.shared.run_cost import RunCost
from src.domains.users.models import User
from src.infrastructure.cache.session_store import SessionStore
from tests.unit.domains.briefing.act_tracker import enter_act

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
_SERVICE = "src.domains.briefing.weather_page_service"

CURRENT: dict[str, Any] = {
    "dt": int(NOW.timestamp()),
    "main": {
        "temp": 9.94,
        "feels_like": 7.2,
        "humidity": 78,
        "pressure": 1004.3,
        "dew_point": 6.1,
        "wind_chill": 7.0,
        "temp_change_24h": 0.8,
    },
    "weather": [{"main": "Clouds", "description": "Très nuageux", "icon": "04d"}],
    "wind": {"speed": 6.39, "gust": 11.39, "deg": 225},
    "visibility": 16000,
    "clouds": {"all": 88},
    "uvi": 0,
    "pop": 0.14,
    "thunder_pop": 0.04,
    "rain": {"1h": 0.0},
    "precipitation_24h": 3.0,
    "timezone": "Europe/Paris",
}


def _hours(count: int) -> dict[str, Any]:
    return {
        "list": [
            {
                "dt": int((NOW + timedelta(hours=hour)).timestamp()),
                "main": {"temp": 11.0 - hour * 0.2, "feels_like": 9.0},
                "weather": [{"main": "Clouds", "description": "Couvert", "icon": "04n"}],
                "wind": {"speed": 5.0},
                "pop": 0.1,
            }
            for hour in range(count)
        ]
    }


def _days() -> list[dict[str, Any]]:
    today = datetime.now(PARIS).date()
    return [
        {
            "date": (today + timedelta(days=offset)).isoformat(),
            "temp_min": 6.4,
            "temp_max": 12.6,
            "conditions": ["Clouds", "Rain"],
            "sunrise": int(datetime(2026, 11, 20, 7, 6, tzinfo=UTC).timestamp()),
            "sunset": int(datetime(2026, 11, 20, 16, 4, tzinfo=UTC).timestamp()),
            "moon_phase": "waxing_gibbous",
            "day": {"main": "Clouds", "description": "Très nuageux", "pop": 0.25},
            "night": {"main": "Rain", "description": "Averses", "pop": 0.6, "thunder_pop": 0.1},
        }
        for offset in range(10)
    ]


def _page(**overrides: Any) -> WeatherPageData:
    arguments: dict[str, Any] = {
        "current": CURRENT,
        "hourly": _hours(24),
        "days": _days(),
        "official_alerts": OfficialAlertsData(state=OfficialAlertsState.EMPTY),
        "city": "Annecy",
        "source": "last_known",
        "user_tz": PARIS,
        "now": NOW,
    }
    return build_weather_page(**{**arguments, **overrides})


class TestTheReading:
    def test_now_carries_every_measure_in_the_page_units(self) -> None:
        now = _page().now

        assert (now.temperature_c, now.feels_like_c) == (9.9, 7.2)
        assert (now.wind_kmh, now.gust_kmh, now.wind_cardinal) == (23, 41, "SW")
        assert (now.humidity_percent, now.dew_point_c, now.pressure_hpa) == (78.0, 6.1, 1004.0)
        assert (now.visibility_km, now.uv_index, now.cloud_cover_percent) == (16.0, 0.0, 88.0)
        assert (now.precipitation_percent, now.thunderstorm_percent) == (14, 4)
        assert (now.change_24h_c, now.precipitation_24h_mm, now.wind_chill_c) == (0.8, 3.0, 7.0)
        assert now.is_day is True and now.description == "Très nuageux"

    def test_a_measure_the_provider_did_not_give_is_none(self) -> None:
        bare = {"main": {}, "weather": [], "wind": {}}

        now = _page(current=bare).now

        assert now.temperature_c is None and now.wind_kmh is None
        assert now.visibility_km is None and now.precipitation_24h_mm is None
        assert now.condition_code == "Unknown"

    def test_today_is_the_place_s_provider_day(self) -> None:
        today = _page().today

        assert (today.temp_min_c, today.temp_max_c) == (6.4, 12.6)
        assert (today.sunrise_local, today.sunset_local) == ("08:06", "17:04")
        assert today.moon_phase == "waxing_gibbous"

    def test_the_hours_are_on_the_person_s_clock(self) -> None:
        hours = _page().hours

        assert len(hours) == 24
        assert hours[0].time_local == NOW.astimezone(PARIS).strftime("%H:%M")
        assert (hours[0].wind_kmh, hours[0].precipitation_percent, hours[0].is_day) == (
            18,
            10,
            False,
        )

    def test_each_day_keeps_its_daytime_words_and_its_highest_chances(self) -> None:
        day = _page().days[0]

        assert (day.condition_code, day.description) == ("Clouds", "Très nuageux")
        assert (day.precipitation_percent, day.thunderstorm_percent) == (60, 10)
        assert (day.sunrise_local, day.sunset_local) == ("08:06", "17:04")

    def test_the_place_says_where_it_comes_from(self) -> None:
        page = _page(source="home", city=None)

        assert page.place.source == "home" and page.place.name is None


def _user() -> Any:
    return SimpleNamespace(
        id=uuid4(), timezone="Europe/Paris", language="fr", briefing_preferences=None
    )


async def test_official_warnings_require_a_session_and_are_private_to_its_account() -> None:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_session_store] = lambda: AsyncMock(spec_set=SessionStore)
    account = User(id=uuid4(), is_active=True)
    reading = OfficialAlertsPageResponse(status=CardStatus.NOT_CONFIGURED, generated_at=NOW)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        with patch("src.domains.briefing.router.read_weather_page_alerts", autospec=True) as read:
            read.return_value = reading
            path = "/briefing/weather/official-alerts"
            anonymous = await client.get(path)
            assert anonymous.status_code == 401
            assert "no-store" in anonymous.headers["cache-control"].split(", ")
            read.assert_not_awaited()
            app.dependency_overrides[get_current_session_for_stream] = lambda: account
            response = await client.get(path)

    read.assert_awaited_once_with(account)
    assert response.status_code == 200
    assert response.json() == reading.model_dump(mode="json")
    assert "no-store" in response.headers["cache-control"].split(", ")


class TestTheAct:
    async def test_a_reading_is_billed_recorded_and_filed(self) -> None:
        page = _page()
        with (
            patch(f"{_SERVICE}.fetch_weather_page", AsyncMock(return_value=page)) as fetch,
            patch(f"{_SERVICE}.out_of_turn_spend") as spend,
            patch(f"{_SERVICE}.record_surface_consultations") as record,
            patch(f"{_SERVICE}.file_briefing_act", AsyncMock()) as file_act,
        ):
            enter_act(spend)
            answer = await read_weather_page(_user())

        assert answer.status is CardStatus.OK and answer.data == page
        fetch.assert_awaited_once()
        run_id = spend.call_args.args[0]
        assert run_id.startswith(f"{WEATHER_PAGE_ROUTE}_")
        assert spend.call_args.args[2] == WEATHER_PAGE_ROUTE
        assert record.call_args.kwargs["opened"] == ["weather"]
        assert record.call_args.kwargs["failed"] == ()
        file_act.assert_awaited_once()
        assert file_act.await_args.kwargs["route"] == WEATHER_PAGE_ROUTE

    async def test_a_provider_failure_is_an_error_recorded_as_failed(self) -> None:
        failure = ConnectorAccessError("google_weather", "rate_limited", "429")
        with (
            patch(f"{_SERVICE}.fetch_weather_page", AsyncMock(side_effect=failure)),
            patch(f"{_SERVICE}.out_of_turn_spend") as spend,
            patch(f"{_SERVICE}.record_surface_consultations") as record,
            patch(f"{_SERVICE}.file_briefing_act", AsyncMock()),
        ):
            enter_act(spend)
            answer = await read_weather_page(_user())

        assert answer.status is CardStatus.ERROR and answer.error_code == "rate_limited"
        assert answer.data is None
        assert record.call_args.kwargs["failed"] == ["weather"]
        assert answer.cost == RunCost(
            tokens_in=0, tokens_out=0, tokens_cache=0, google_requests=0, cost_eur=0.0
        )

    async def test_no_place_is_not_configured_and_files_nothing(self) -> None:
        with (
            patch(
                f"{_SERVICE}.fetch_weather_page",
                AsyncMock(side_effect=LocationNotConfiguredError()),
            ),
            patch(f"{_SERVICE}.out_of_turn_spend") as spend,
            patch(f"{_SERVICE}.record_surface_consultations") as record,
            patch(f"{_SERVICE}.file_briefing_act", AsyncMock()) as file_act,
        ):
            enter_act(spend)
            answer = await read_weather_page(_user())

        assert answer.status is CardStatus.NOT_CONFIGURED
        assert answer.error_code == LocationNotConfiguredError.error_code
        assert answer.cost is None  # nothing was read: no act, no price
        record.assert_not_called()
        file_act.assert_not_awaited()


class TestTheFetch:
    @pytest.mark.parametrize("covered", [True, False])
    async def test_official_alerts_page_does_not_fetch_a_forecast(self, covered: bool) -> None:
        from src.domains.briefing import weather_fetchers
        from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient

        client = MagicMock(spec=GoogleWeatherClient)
        client.get_public_alerts.return_value = {
            "covered": covered,
            "region": "FR" if covered else None,
            "alerts": [],
            "truncated": covered,
        }
        location = SimpleNamespace(lat=48.81, lon=2.47, source="home")
        with patch.object(
            weather_fetchers,
            "_open_weather",
            AsyncMock(return_value=(client, location, False)),
        ):
            page = await weather_fetchers.fetch_weather_page_alerts(
                user=_user(), user_tz=PARIS, language="fr"
            )

        assert page.source == "home"
        assert page.official_alerts.state is (
            OfficialAlertsState.EMPTY if covered else OfficialAlertsState.NOT_COVERED
        )
        assert page.official_alerts.truncated is covered
        client.get_public_alerts.assert_awaited_once_with(48.81, 2.47, lang="fr")
        client.get_current_weather.assert_not_called()
        client.get_hourly_forecast.assert_not_called()
        client.get_daily_summaries.assert_not_called()
        client.close.assert_awaited_once()

    async def test_every_read_settles_and_the_alerts_failure_is_unavailable(self) -> None:
        from src.domains.briefing import weather_fetchers

        client = MagicMock()
        client.get_current_weather = AsyncMock(return_value=CURRENT)
        client.get_hourly_forecast = AsyncMock(return_value=_hours(24))
        client.get_daily_summaries = AsyncMock(return_value=_days())
        client.get_public_alerts = AsyncMock(side_effect=TimeoutError())
        client.close = AsyncMock()
        client.user_id = uuid4()
        location = SimpleNamespace(lat=48.81, lon=2.47, source="last_known")
        user = SimpleNamespace(id=uuid4())
        order = MagicMock()
        order.weather = AsyncMock()
        order.sun = AsyncMock()
        with (
            patch.object(
                weather_fetchers,
                "_open_weather",
                AsyncMock(return_value=(client, location, False)),
            ),
            patch.object(weather_fetchers, "resolve_city_name", AsyncMock(return_value="Paris")),
            patch.object(weather_fetchers, "publish_companion_weather", order.weather),
            patch.object(weather_fetchers, "publish_companion_sun", order.sun),
        ):
            page = await weather_fetchers.fetch_weather_page(
                user=user, user_tz=PARIS, language="fr"
            )

        assert page.official_alerts.state is OfficialAlertsState.UNAVAILABLE
        assert page.place.name == "Paris" and len(page.hours) == 24 and len(page.days) == 10
        assert client.get_hourly_forecast.await_args.kwargs["hours"] == 24
        assert client.get_daily_summaries.await_args.kwargs["days"] == 10
        client.close.assert_awaited_once()
        # The person's place feeds the companion: its sun first (ADR-294, 2026-12-11), so the
        # weather's signal brings the open page both.
        order.sun.assert_awaited_once_with(user.id, client.get_daily_summaries.return_value)
        order.weather.assert_awaited_once_with(user.id, CURRENT)
        assert [call[0] for call in order.mock_calls] == ["sun", "weather"]


class TestWhereTheBrowserIs:
    """The page reads where the browser says the person is, for that read alone (2026-12-14)."""

    @staticmethod
    async def _get(path: str) -> tuple[Any, AsyncMock]:
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_session_store] = lambda: AsyncMock(spec_set=SessionStore)
        account = User(id=uuid4(), is_active=True)
        app.dependency_overrides[get_current_active_session] = lambda: account
        reading = WeatherPageResponse(status=CardStatus.NOT_CONFIGURED, generated_at=NOW)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with patch("src.domains.briefing.router.read_weather_page", autospec=True) as read:
                read.return_value = reading
                response = await client.get(path)
        return response, read

    async def test_a_browser_position_is_read_for_this_read(self) -> None:
        response, read = await self._get("/briefing/weather?lat=48.85&lon=2.35")

        assert response.status_code == 200
        assert read.await_args.args[1] == LivePosition(lat=48.85, lon=2.35)

    async def test_no_position_reads_the_stored_places(self) -> None:
        response, read = await self._get("/briefing/weather")

        assert response.status_code == 200
        assert read.await_args.args[1] is None

    @pytest.mark.parametrize("query", ["lat=48.85", "lon=2.35", "lat=91&lon=0", "lat=0&lon=181"])
    async def test_half_a_position_or_one_off_the_globe_is_refused_unread(self, query: str) -> None:
        response, read = await self._get(f"/briefing/weather?{query}")

        assert response.status_code in (400, 422)
        # A refusal reflects nothing of what was sent: no coordinate comes back.
        assert "48.85" not in response.text and "2.35" not in response.text
        read.assert_not_awaited()

    async def test_the_reading_is_made_at_the_browsers_position(self) -> None:
        live = LivePosition(lat=45.9, lon=6.13)
        with (
            patch(f"{_SERVICE}.fetch_weather_page", AsyncMock(return_value=_page())) as fetch,
            patch(f"{_SERVICE}.out_of_turn_spend") as spend,
            patch(f"{_SERVICE}.record_surface_consultations"),
            patch(f"{_SERVICE}.file_briefing_act", AsyncMock()),
        ):
            enter_act(spend)
            await read_weather_page(_user(), live)

        assert fetch.await_args.kwargs["live"] == live
