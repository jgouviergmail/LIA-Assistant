"""The chat's own-place weather feeds the companion; a city someone names never does.

ADR-294 (follow-up of 2026-11-13): every read of the present conditions at the
person's place is offered to the companion through one door. The chat's weather
tool reads the person's place when it is asked without a place (``auto``, resolved
from their position, last known place or home) — and anyone's weather when a city
is named, which is not the person's present and must never dress their companion.
The days it reads carry the sun (follow-up of 2026-12-11): offered on the same
condition, and BEFORE the weather, whose signal makes the open page read both.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.tools.weather_tools import (
    _get_current_weather_tool_impl,
    _get_weather_forecast_tool_impl,
)

pytestmark = pytest.mark.unit

MODULE = "src.domains.agents.tools.weather_tools"
CURRENT: dict[str, Any] = {
    "dt": 1_763_035_200,
    "main": {"temp": 6.0, "humidity": 70},
    "weather": [{"main": "Clouds", "description": "nuageux"}],
    "wind": {"speed": 3.0},
    "sys": {"country": "FR"},
    "name": "Somewhere",
}
DAYS: list[dict[str, Any]] = [
    {"date": "2025-11-13", "temp_min": 4.0, "temp_max": 9.0, "sunrise": 1_763_017_200},
]


def _patches(resolved: object, order: MagicMock) -> tuple[Any, ...]:
    return (
        patch(
            "src.domains.agents.tools.location_resolution.resolve_location",
            AsyncMock(return_value=(resolved, None)),
        ),
        patch(
            "src.domains.agents.tools.weather_location.forward_geocode",
            AsyncMock(return_value=(45.7, 4.8, "Lyon", "FR")),
        ),
        patch(
            "src.domains.agents.tools.weather_location.resolve_city_name",
            AsyncMock(return_value="Paris"),
        ),
        patch(f"{MODULE}.person_timezone_and_language", AsyncMock(return_value=("UTC", "fr"))),
        patch(f"{MODULE}.attach_environment_extras", AsyncMock(return_value=None)),
        patch(f"{MODULE}.publish_companion_weather", order.weather),
        patch(f"{MODULE}.publish_companion_sun", order.sun),
    )


def _order() -> MagicMock:
    order = MagicMock()
    order.weather = AsyncMock(return_value=True)
    order.sun = AsyncMock(return_value=True)
    return order


async def _ask(location: str | None, *, resolved: object) -> tuple[MagicMock, Any]:
    client = AsyncMock()
    client.get_current_weather = AsyncMock(return_value=CURRENT)
    client.get_daily_summaries = AsyncMock(return_value=DAYS)
    user_id = uuid4()
    order = _order()
    patches = _patches(resolved, order)
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
        await _get_current_weather_tool_impl.execute_api_call(
            client,
            user_id,
            location=location,
            units="metric",
            user_message="quel temps fait-il",
        )
    return order, user_id


@pytest.mark.parametrize("location", [None, "auto", "AUTO"])
async def test_the_persons_own_place_feeds_the_companion(location: str | None) -> None:
    here = SimpleNamespace(lat=48.85, lon=2.35, source="browser", address=None)

    order, user_id = await _ask(location, resolved=here)

    order.weather.assert_awaited_once_with(user_id, CURRENT)
    order.sun.assert_awaited_once_with(user_id, DAYS)
    # The sun first: the weather's signal then brings the page both.
    assert [call[0] for call in order.mock_calls] == ["sun", "weather"]


async def test_a_city_someone_names_is_not_the_persons_present() -> None:
    order, _ = await _ask("Lyon", resolved=None)

    order.weather.assert_not_awaited()
    order.sun.assert_not_awaited()


async def test_an_auto_place_nothing_resolved_is_not_the_persons_present() -> None:
    # ``auto`` that resolves to nothing falls back to geocoding the word: whatever
    # it finds is not where the person is.
    order, _ = await _ask("auto", resolved=None)

    order.weather.assert_not_awaited()
    order.sun.assert_not_awaited()


async def _forecast(location: str | None, *, resolved: object) -> tuple[MagicMock, Any]:
    client = AsyncMock()
    client.get_daily_summaries = AsyncMock(return_value=DAYS)
    client.get_public_alerts = AsyncMock(return_value={"alerts": [], "covered": True})
    user_id = uuid4()
    order = _order()
    patches = _patches(resolved, order)
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
        await _get_weather_forecast_tool_impl.execute_api_call(
            client,
            user_id,
            location=location,
            units="metric",
            user_message="quel temps demain",
        )
    return order, user_id


async def test_the_forecast_of_the_persons_own_place_feeds_the_companions_sun() -> None:
    here = SimpleNamespace(lat=48.85, lon=2.35, source="browser", address=None)

    order, user_id = await _forecast(None, resolved=here)

    order.sun.assert_awaited_once_with(user_id, DAYS)
    # The forecast reads no present: it has no weather to offer.
    order.weather.assert_not_awaited()


async def test_the_forecast_of_a_named_city_keeps_its_sun_to_itself() -> None:
    order, _ = await _forecast("Lyon", resolved=None)

    order.sun.assert_not_awaited()
