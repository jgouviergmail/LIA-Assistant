"""Location-sensitive tools read the person's server-owned turn across confirmations."""

from collections.abc import Iterator
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.tools import BaseTool
from langgraph.store.memory import InMemoryStore
from pydantic import BaseModel

from src.domains.agents.tools import routes_tools, weather_tools
from src.domains.agents.tools.location_resolution import ResolvedLocation, location_request
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.weather_location import WeatherPoint, weather_point
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


@pytest.fixture
def no_services() -> Iterator[None]:
    deps = MagicMock()
    deps.get_connector_service = AsyncMock()
    deps.get_connector_service.return_value.is_connector_active = AsyncMock(return_value=True)
    deps.get_or_create_client = AsyncMock(return_value=AsyncMock())
    with (
        patch("src.domains.agents.tools.base.get_dependencies", return_value=deps),
        patch.object(
            weather_tools, "person_timezone_and_language", AsyncMock(return_value=("UTC", "en"))
        ),
        patch.object(
            routes_tools, "get_user_preferences", AsyncMock(return_value=("UTC", "en", "en-US"))
        ),
    ):
        yield


@pytest.mark.parametrize(
    "tool",
    [
        weather_tools.get_current_weather_tool,
        weather_tools.get_weather_forecast_tool,
        weather_tools.get_hourly_forecast_tool,
        routes_tools.get_route_tool,
    ],
)
@pytest.mark.parametrize(
    "current,opening,expected",
    [
        ("weather near me", "", "weather near me"),
        ("yes", "weather at home", "weather at home"),
        ("near me instead", "weather at home", "near me instead"),
        ("at home instead", "weather near me", "at home instead"),
        ("", "", ""),
    ],
)
async def test_original_request_and_latest_location_clarification_beat_model_context(
    no_services: None, tool: BaseTool, current: str, opening: str, expected: str
) -> None:
    runtime = make_tool_runtime(
        user_message=current, turn_request=opening, language="en", store=InMemoryStore(), state={}
    )
    arguments: dict[str, object] = {"runtime": runtime, "user_message": "fabricated at home"}
    owner: ModuleType
    if tool is routes_tools.get_route_tool:
        arguments["destination"] = "Paris"
        boundary = AsyncMock(return_value=(None, "No route provider invoked"))
        owner, name = routes_tools, "_resolve_origin"
        message_position = 2
    else:
        boundary = AsyncMock(
            return_value={
                "success": False,
                "error": "location_required",
                "message": "No weather provider invoked",
            }
        )
        owner, name = weather_tools, "weather_point"
        message_position = 2
    with patch.object(owner, name, boundary):
        result = await tool.ainvoke(arguments)
    assert isinstance(result, UnifiedToolOutput) and not result.success
    boundary.assert_awaited_once()
    assert boundary.call_args.args[message_position] == expected


@pytest.mark.parametrize(
    "tool",
    [
        weather_tools.get_current_weather_tool,
        weather_tools.get_weather_forecast_tool,
        weather_tools.get_hourly_forecast_tool,
        routes_tools.get_route_tool,
    ],
)
def test_location_context_is_private_but_explicit_location_is_public(tool: BaseTool) -> None:
    schema = tool.tool_call_schema
    assert isinstance(schema, type) and issubclass(schema, BaseModel)
    assert "user_message" not in schema.model_fields
    assert ("origin" if tool is routes_tools.get_route_tool else "location") in schema.model_fields


def test_current_weather_does_not_offer_an_ignored_date_but_forecasts_keep_theirs() -> None:
    for tool in [
        weather_tools.get_current_weather_tool,
        weather_tools.get_weather_forecast_tool,
        weather_tools.get_hourly_forecast_tool,
    ]:
        assert isinstance(tool, BaseTool)
        schema = tool.tool_call_schema
        assert isinstance(schema, type) and issubclass(schema, BaseModel)
        assert ("date" in schema.model_fields) is (
            tool is not weather_tools.get_current_weather_tool
        )


@pytest.mark.parametrize(
    "current,opening,expected",
    [("yes", "weather at home", (48.0, 2.0)), ("near me instead", "weather at home", (0.0, 0.0))],
)
async def test_resumed_location_intent_reaches_the_shared_real_resolvers(
    current: str, opening: str, expected: tuple[float, float]
) -> None:
    runtime = make_tool_runtime(user_message=current, turn_request=opening, language="en")
    with (
        patch(
            "src.domains.agents.tools.location_resolution.get_user_home_location",
            AsyncMock(return_value=ResolvedLocation(48.0, 2.0, "home", "Home")),
        ),
        patch(
            "src.domains.agents.tools.location_resolution.get_browser_geolocation",
            AsyncMock(return_value=ResolvedLocation(0.0, 0.0, "browser", "Current")),
        ),
        patch(
            "src.domains.agents.tools.location_resolution.get_user_last_known_location",
            AsyncMock(return_value=None),
        ),
    ):
        words = location_request(runtime, "en")
        weather = await weather_point(None, runtime, words, "en", "test_weather_point")
        route, error = await routes_tools._resolve_origin(runtime, None, words, "en")
    assert isinstance(weather, WeatherPoint) and (weather.lat, weather.lon) == expected
    assert isinstance(route, dict) and (route["lat"], route["lon"]) == expected
    assert error is None


async def test_explicit_public_location_overrides_retained_home_request() -> None:
    runtime = make_tool_runtime(user_message="yes", turn_request="weather at home", language="en")
    geocode = AsyncMock(return_value=(51.0, 3.0, "Elsewhere", "XX"))
    with patch("src.domains.agents.tools.weather_location.forward_geocode", geocode):
        words = location_request(runtime, "en")
        weather = await weather_point("Elsewhere", runtime, words, "en", "test_weather_point")
        route, error = await routes_tools._resolve_origin(runtime, "Elsewhere", words, "en")
    assert isinstance(weather, WeatherPoint) and not weather.own
    assert (weather.lat, weather.lon) == (51.0, 3.0)
    geocode.assert_awaited_once_with("Elsewhere", language="en")
    assert route == "Elsewhere" and error is None
