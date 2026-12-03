"""Places alternatives through the registered callable and final provider boundary."""

from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.tools import BaseTool
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.registry.input_requirements import (
    assert_input_alternatives_exist,
    validate_required_params,
)
from src.domains.agents.registry.semantic_callable_inventory import registered_native_callable
from src.domains.agents.tools.location_resolution import ResolvedLocation
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.clients.google_places_client import GooglePlacesClient
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("nearby", [False, True])
@pytest.mark.parametrize("level", [None, "full", "lite"])
async def test_unified_search_honours_the_paid_detail_tier(
    places: tuple[BaseTool, AsyncMock], nearby: bool, level: str | None
) -> None:
    tool, client = places
    parameters: dict[str, object] = {
        "runtime": make_tool_runtime(state={}, store=InMemoryStore()),
        **({"place_type": "library"} if nearby else {"query": "library"}),
    }
    if level is not None:
        parameters["detail_level"] = level
    with patch(
        "src.domains.agents.tools.location_resolution.get_browser_geolocation",
        AsyncMock(return_value=ResolvedLocation(0.0, 0.0, "browser")),
    ):
        result = await tool.ainvoke(parameters)
    assert isinstance(result, UnifiedToolOutput) and result.success
    method = client.search_nearby if nearby else client.search_text
    assert method.await_count == 1
    assert method.call_args.kwargs["detail_level"] == (level or "full")


@pytest.mark.parametrize("ids", [{"place_id": "one"}, {"place_ids": ["one", "two"]}])
async def test_lite_id_lookup_is_refused_before_a_full_price_provider_request(
    places: tuple[BaseTool, AsyncMock], ids: dict[str, object]
) -> None:
    tool, client = places
    arguments: dict[str, object] = {
        "runtime": make_tool_runtime(state={}, store=InMemoryStore()),
        "detail_level": "lite",
        **ids,
    }
    result = await tool.ainvoke(arguments)
    assert isinstance(result, UnifiedToolOutput) and not result.success
    assert result.error_code == "INVALID_INPUT"
    assert not client.mock_calls


async def test_unknown_detail_tier_is_refused_by_the_actual_public_argument_model(
    places: tuple[BaseTool, AsyncMock],
) -> None:
    tool, client = places
    with pytest.raises(ValidationError):
        await tool.ainvoke(
            {
                "runtime": make_tool_runtime(store=InMemoryStore(), state={}),
                "query": "library",
                "detail_level": "premium",
            }
        )
    assert not client.mock_calls


@pytest.mark.parametrize(
    "arguments",
    [
        {"query": "library"},
        {"place_type": "library"},
        {"place_id": "one"},
        {"place_ids": ["one", "two"]},
    ],
)
@pytest.mark.parametrize("refresh", [False, True])
async def test_unified_refresh_is_published_and_controls_every_provider_mode(
    places: tuple[BaseTool, AsyncMock],
    registry: AgentRegistry,
    arguments: dict[str, object],
    refresh: bool,
) -> None:
    tool, client = places
    manifest = registry.get_tool_manifest("get_places_tool")
    assert manifest is not None
    parameter = next((p for p in manifest.parameters if p.name == "force_refresh"), None)
    assert parameter is not None and parameter.type == "boolean" and not parameter.required
    invocation: dict[str, object] = {
        "runtime": make_tool_runtime(state={}, store=InMemoryStore()),
        "force_refresh": refresh,
        **arguments,
    }
    with patch(
        "src.domains.agents.tools.location_resolution.get_browser_geolocation",
        AsyncMock(return_value=ResolvedLocation(0.0, 0.0, "browser")),
    ):
        result = await tool.ainvoke(invocation)
    assert isinstance(result, UnifiedToolOutput) and result.success
    assert client.mock_calls
    assert all(call.kwargs["use_cache"] is (not refresh) for call in client.mock_calls)


@pytest.fixture(scope="module")
def registry() -> AgentRegistry:
    result = AgentRegistry()
    initialize_catalogue(result)
    return result


@pytest.fixture
def places(registry: AgentRegistry) -> Iterator[tuple[BaseTool, AsyncMock]]:
    tool = registry.get_tool_instance("get_places_tool")
    assert tool is not None
    token = request_tool_manifests_ctx.set(registry.list_tool_manifests())
    payload = {"id": "synthetic-place", "displayName": {"text": "Library"}}
    client = AsyncMock(spec=GooglePlacesClient)
    client.search_text.return_value = {"places": [payload]}
    client.search_nearby.return_value = {"places": [payload]}
    client.get_place_details.return_value = payload
    deps = MagicMock()
    deps.get_connector_service = AsyncMock()
    deps.get_connector_service.return_value.is_connector_active = AsyncMock(return_value=True)
    deps.get_or_create_client = AsyncMock(return_value=client)
    try:
        with (
            patch("src.domains.agents.tools.base.get_dependencies", return_value=deps),
            patch(
                "src.domains.agents.tools.runtime_helpers.get_user_language_safe",
                AsyncMock(return_value="en"),
            ),
            patch(
                "src.domains.agents.tools.location_resolution.get_user_home_location",
                AsyncMock(return_value=None),
            ),
            patch(
                "src.domains.agents.tools.location_resolution.get_user_last_known_location",
                AsyncMock(return_value=None),
            ),
            patch("src.domains.agents.tools.places_tools.apply_street_view_fallback", AsyncMock()),
            patch("src.domains.agents.tools.places_tools.attach_place_air_quality", AsyncMock()),
        ):
            yield tool, client
    finally:
        request_tool_manifests_ctx.reset(token)


@pytest.mark.parametrize(
    "arguments,position,geocoded,method,error",
    [
        ({}, False, True, None, "search_criteria_required"),
        ({"open_now": True}, False, True, None, "search_criteria_required"),
        ({"place_ids": []}, False, True, None, "search_criteria_required"),
        ({"query": "  "}, False, True, None, "search_criteria_required"),
        ({"location": "  "}, False, True, None, "search_criteria_required"),
        ({"place_type": "  "}, False, True, None, "search_criteria_required"),
        ({"place_id": "  "}, False, True, None, "search_criteria_required"),
        ({"place_ids": ["  "]}, False, True, None, "search_criteria_required"),
        ({"query": "library"}, False, True, "search_text", None),
        ({"location": "Paris"}, False, True, "search_text", None),
        ({"location": "Paris", "radius_meters": 1000}, False, True, "search_text", None),
        ({"location": "Paris", "radius_meters": 1000}, False, False, "search_text", None),
        (
            {"location": "Paris", "place_type": "library", "radius_meters": 1000},
            False,
            True,
            "search_nearby",
            None,
        ),
        ({"place_type": "library"}, False, True, None, "location_required"),
        ({"place_type": "library"}, True, True, "search_nearby", None),
        ({"place_id": "one"}, False, True, "get_place_details", None),
        ({"place_ids": ["one", "two"]}, False, True, "get_place_details", None),
        ({"place_id": "single", "place_ids": ["batch"]}, False, True, "get_place_details", None),
        ({"place_id": "one", "query": "library"}, False, True, "get_place_details", None),
        ({"place_ids": [], "query": "library"}, False, True, "search_text", None),
        ({"place_id": "  ", "query": "library"}, False, True, "search_text", None),
    ],
)
async def test_registered_places_alternatives(
    places: tuple[BaseTool, AsyncMock],
    arguments: dict[str, object],
    position: bool,
    geocoded: bool,
    method: str | None,
    error: str | None,
) -> None:
    tool, client = places
    runtime = make_tool_runtime(state={}, store=InMemoryStore(), tool_call_id="places-input")
    with (
        patch(
            "src.domains.agents.tools.location_resolution.get_browser_geolocation",
            AsyncMock(return_value=ResolvedLocation(0.0, 0.0, "browser") if position else None),
        ),
        patch(
            "src.domains.agents.tools.places_tools.forward_geocode",
            AsyncMock(return_value=(0.0, 0.0, "Paris", "FR") if geocoded else None),
        ),
    ):
        invocation: dict[str, object] = {"runtime": runtime, **arguments}
        result = await tool.ainvoke(invocation)
    assert isinstance(result, UnifiedToolOutput)
    assert result.success is (error is None)
    assert result.error_code == error
    called = [call[0] for call in client.mock_calls]
    assert called == ([method] * len(called) if method else [])
    if method:
        assert called
    if method == "search_text":
        assert client.search_text.call_args.kwargs["query"].strip()
    if method == "search_nearby":
        assert client.search_nearby.call_args.kwargs["latitude"] == 0.0
        assert client.search_nearby.call_args.kwargs["longitude"] == 0.0
    if arguments.get("place_ids") == ["batch"]:
        assert client.get_place_details.call_args.kwargs["place_id"] == "batch"


@pytest.mark.parametrize("arguments", [{}, {"open_now": True}, {"query": " "}, {"place_ids": []}])
def test_final_parameter_check_refuses_missing_places_criteria(
    arguments: dict[str, object],
) -> None:
    valid, error = validate_required_params("get_places_tool", arguments)
    assert not valid
    assert error is not None


def test_places_alternatives_name_actual_public_callable_inputs(registry: AgentRegistry) -> None:
    schema = registered_native_callable(registry, "get_places_tool").public_schema
    assert isinstance(schema, dict)
    properties = schema["properties"]
    assert isinstance(properties, dict)
    assert_input_alternatives_exist("get_places_tool", set(properties))
    assert "runtime" not in properties
