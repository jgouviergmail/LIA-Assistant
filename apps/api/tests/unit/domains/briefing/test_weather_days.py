"""The provider's days alone, for a screen that draws them beside its own days (the agenda).

The same days as the weather page — the page's projection, the cache every account at the
place shares — and nothing else is asked of Google: no conditions, no hours, no warnings,
no reverse geocoding (the place's name only when a reader already cached it). The reading
is accounted exactly as the page: billed to the person, a read of the briefing's weather
source, an act of its own route.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.core.session_dependencies import (
    get_current_active_session_for_stream,
    get_current_session_for_stream,
    get_session_store,
)
from src.domains.briefing import weather_fetchers
from src.domains.briefing.exceptions import ConnectorAccessError, LocationNotConfiguredError
from src.domains.briefing.router import router
from src.domains.briefing.schemas import CardStatus, OfficialAlertsData
from src.domains.briefing.weather_page import build_weather_days, build_weather_page
from src.domains.briefing.weather_page_schemas import WeatherDaysData, WeatherDaysResponse
from src.domains.briefing.weather_page_service import (
    WEATHER_DAYS_ROUTE,
    WEATHER_PAGE_ROUTE,
    read_weather_days,
    read_weather_page,
)
from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
from src.domains.connectors.official_alerts import OfficialAlertsState
from src.domains.shared.run_cost import RunCost
from src.domains.users.models import User
from src.infrastructure.cache.session_store import SessionStore
from tests._routes import served_routes
from tests.unit.domains.briefing.act_tracker import enter_act

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
_SERVICE = "src.domains.briefing.weather_page_service"


def _days() -> list[dict[str, Any]]:
    today = datetime.now(PARIS).date()
    return [
        {
            "date": (today + timedelta(days=offset)).isoformat(),
            "temp_min": -3.4 + offset,
            "temp_max": 7.6 + offset,
            "conditions": ["Clouds", "Rain"],
            "sunrise": int(datetime(2026, 11, 26, 7, 6, tzinfo=UTC).timestamp()),
            "sunset": int(datetime(2026, 11, 26, 16, 4, tzinfo=UTC).timestamp()),
            "day": {"main": "Rain", "description": "Averses", "pop": 0.6},
            "night": {"main": "Clouds", "description": "Couvert", "pop": 0.2},
        }
        for offset in range(10)
    ]


def _user() -> User:
    return User(id=uuid4(), timezone="Europe/Paris", language="fr", is_active=True)


class TestTheProjection:
    def test_the_days_are_the_weather_page_s_own(self) -> None:
        page = build_weather_page(
            current={"weather": [{"main": "Clouds"}], "timezone": "Europe/Paris"},
            hourly={"list": []},
            days=_days(),
            official_alerts=OfficialAlertsData(state=OfficialAlertsState.EMPTY),
            city="Annecy",
            source="last_known",
            user_tz=PARIS,
            now=NOW,
        )

        days = build_weather_days(days=_days(), city="Annecy", source="last_known", user_tz=PARIS)

        assert days.days == page.days and len(days.days) == 10
        assert days.place == page.place
        first = days.days[0]
        assert (first.temp_min_c, first.temp_max_c, first.precipitation_percent) == (-3.4, 7.6, 60)
        assert (first.condition_code, first.description) == ("Rain", "Averses")


def _client(**overrides: Any) -> MagicMock:
    client = MagicMock(spec=GoogleWeatherClient)
    client.get_daily_summaries = overrides.get("days", AsyncMock(return_value=_days()))
    client.close = AsyncMock()
    return client


async def _fetch(
    client: MagicMock, *, city: str | None = "Annecy"
) -> tuple[Any, AsyncMock, AsyncMock]:
    location = SimpleNamespace(lat=45.9, lon=6.12, source="home")
    cached = AsyncMock(return_value=city)
    sun = AsyncMock(return_value=True)
    with (
        patch.object(
            weather_fetchers, "_open_weather", AsyncMock(return_value=(client, location, False))
        ),
        patch.object(weather_fetchers, "cached_city_name", cached),
        patch.object(
            weather_fetchers, "resolve_city_name", AsyncMock(side_effect=AssertionError("billed"))
        ),
        patch.object(
            weather_fetchers,
            "publish_companion_weather",
            AsyncMock(side_effect=AssertionError("no present was read")),
        ),
        patch.object(weather_fetchers, "publish_companion_sun", sun),
    ):
        data = await weather_fetchers.fetch_weather_days(user=_user(), user_tz=PARIS, language="fr")
    return data, cached, sun


class TestTheFetch:
    async def test_only_the_days_are_asked_of_the_provider(self) -> None:
        client = _client()

        data, cached, _sun = await _fetch(client)

        assert isinstance(data, WeatherDaysData)
        assert len(data.days) == 10 and data.place.name == "Annecy"
        assert data.place.source == "home"
        client.get_daily_summaries.assert_awaited_once_with(45.9, 6.12, lang="fr", days=10)
        cached.assert_awaited_once_with(45.9, 6.12)
        client.get_current_weather.assert_not_called()
        client.get_hourly_forecast.assert_not_called()
        client.get_public_alerts.assert_not_called()
        client.close.assert_awaited_once()

    async def test_a_name_nobody_cached_is_no_name(self) -> None:
        data, _, _sun = await _fetch(_client(), city=None)

        assert data.place.name is None

    async def test_the_days_of_the_persons_place_feed_the_companions_sun(self) -> None:
        """ADR-294, follow-up of 2026-12-11: the face's night follows the sun read here."""
        client = _client()

        _data, _cached, sun = await _fetch(client)

        sun.assert_awaited_once()
        # The days exactly as the provider answered them, for the reading's account.
        assert sun.await_args.args[1] == _days()

    async def test_a_failed_read_offers_no_sun(self) -> None:
        client = _client(days=AsyncMock(side_effect=httpx.ConnectError("down")))
        sun = AsyncMock()
        with (
            patch.object(weather_fetchers, "publish_companion_sun", sun),
            pytest.raises(ConnectorAccessError),
        ):
            await _fetch(client)

        sun.assert_not_awaited()

    @pytest.mark.parametrize(
        "failure", [httpx.ConnectError("down"), TimeoutError()], ids=["network", "timeout"]
    )
    async def test_a_refusing_provider_is_an_access_error_and_the_client_closes(
        self, failure: BaseException
    ) -> None:
        client = _client(days=AsyncMock(side_effect=failure))

        with pytest.raises(ConnectorAccessError) as err:
            await _fetch(client)

        assert err.value.source == "google_weather"
        client.close.assert_awaited_once()


def _accounting() -> tuple[Any, Any, Any]:
    spend = patch(f"{_SERVICE}.out_of_turn_spend")
    record = patch(f"{_SERVICE}.record_surface_consultations")
    file_act = patch(f"{_SERVICE}.file_briefing_act", AsyncMock())
    return spend, record, file_act


def _days_data() -> WeatherDaysData:
    return build_weather_days(days=_days(), city=None, source="home", user_tz=PARIS)


class TestTheAct:
    async def test_a_reading_is_billed_recorded_and_filed_under_its_own_route(self) -> None:
        spend_patch, record_patch, act_patch = _accounting()
        data = _days_data()
        with (
            patch(f"{_SERVICE}.fetch_weather_days", AsyncMock(return_value=data)) as fetch,
            spend_patch as spend,
            record_patch as record,
            act_patch as file_act,
        ):
            enter_act(spend, google_requests=1, google_cost_eur=0.0042)
            answer = await read_weather_days(_user())

        assert answer.status is CardStatus.OK and answer.data == data
        # What the act billed travels with the reading: a screen showing it shows its price.
        assert answer.cost == RunCost(
            tokens_in=0, tokens_out=0, tokens_cache=0, google_requests=1, cost_eur=0.0042
        )
        assert isinstance(answer, WeatherDaysResponse)
        fetch.assert_awaited_once()
        assert spend.call_args.args[0].startswith(f"{WEATHER_DAYS_ROUTE}_")
        assert spend.call_args.args[2] == WEATHER_DAYS_ROUTE == "weather_days"
        assert record.call_args.kwargs["opened"] == ["weather"]
        assert record.call_args.kwargs["failed"] == ()
        assert file_act.await_args.kwargs["route"] == WEATHER_DAYS_ROUTE

    async def test_a_cost_that_cannot_be_read_leaves_the_reading_whole(self) -> None:
        # The price is shown beside the reading, never instead of it.
        spend_patch, record_patch, act_patch = _accounting()
        data = _days_data()
        with (
            patch(f"{_SERVICE}.fetch_weather_days", AsyncMock(return_value=data)),
            spend_patch as spend,
            record_patch,
            act_patch,
        ):
            enter_act(spend).get_summary_dto.side_effect = RuntimeError("summary")
            answer = await read_weather_days(_user())

        assert answer.status is CardStatus.OK and answer.data == data
        assert answer.cost is None

    async def test_a_provider_failure_is_an_error_recorded_as_failed(self) -> None:
        spend_patch, record_patch, act_patch = _accounting()
        failure = ConnectorAccessError("google_weather", "rate_limited", "429")
        with (
            patch(f"{_SERVICE}.fetch_weather_days", AsyncMock(side_effect=failure)),
            spend_patch as spend,
            record_patch as record,
            act_patch,
        ):
            enter_act(spend)
            answer = await read_weather_days(_user())

        assert answer.status is CardStatus.ERROR and answer.error_code == "rate_limited"
        assert answer.data is None
        assert record.call_args.kwargs["failed"] == ["weather"]
        assert answer.cost == RunCost(
            tokens_in=0, tokens_out=0, tokens_cache=0, google_requests=0, cost_eur=0.0
        )

    async def test_no_place_is_not_configured_and_files_nothing(self) -> None:
        spend_patch, record_patch, act_patch = _accounting()
        with (
            patch(
                f"{_SERVICE}.fetch_weather_days",
                AsyncMock(side_effect=LocationNotConfiguredError()),
            ),
            spend_patch as spend,
            record_patch as record,
            act_patch as file_act,
        ):
            enter_act(spend)
            answer = await read_weather_days(_user())

        assert answer.status is CardStatus.NOT_CONFIGURED
        assert answer.error_code == LocationNotConfiguredError.error_code
        record.assert_not_called()
        file_act.assert_not_awaited()

    async def test_the_page_keeps_its_own_route(self) -> None:
        spend_patch, record_patch, act_patch = _accounting()
        with (
            patch(
                f"{_SERVICE}.fetch_weather_page",
                AsyncMock(side_effect=ConnectorAccessError("google_weather", "network", "down")),
            ),
            spend_patch as spend,
            record_patch,
            act_patch as file_act,
        ):
            enter_act(spend)
            await read_weather_page(_user())

        assert spend.call_args.args[2] == WEATHER_PAGE_ROUTE
        assert file_act.await_args.kwargs["route"] == WEATHER_PAGE_ROUTE


class TestTheRoute:
    async def test_the_days_require_a_session_and_are_private_to_its_account(self) -> None:
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_session_store] = lambda: AsyncMock(spec_set=SessionStore)
        account = User(id=uuid4(), is_active=True)
        reading = WeatherDaysResponse(status=CardStatus.NOT_CONFIGURED, generated_at=NOW)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with patch("src.domains.briefing.router.read_weather_days", autospec=True) as read:
                read.return_value = reading
                path = "/briefing/weather/days"
                anonymous = await client.get(path)
                assert anonymous.status_code == 401
                read.assert_not_awaited()
                app.dependency_overrides[get_current_session_for_stream] = lambda: account
                response = await client.get(path)

        read.assert_awaited_once_with(account)
        assert response.status_code == 200
        assert response.json() == reading.model_dump(mode="json")
        assert "no-store" in response.headers["cache-control"].split(", ")

    def test_the_route_holds_no_request_session(self) -> None:
        # ADR-304: the account is read on a session of its own, closed before Google.
        route = next(
            candidate
            for candidate in served_routes(router)
            if candidate.path == "/briefing/weather/days"
        )
        calls = {dependency.call for dependency in route.dependant.dependencies}

        assert get_current_active_session_for_stream in calls
