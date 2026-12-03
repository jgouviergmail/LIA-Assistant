"""Native producers retain cache provenance through formatting and execution."""

from copy import deepcopy
from dataclasses import replace
from typing import Literal
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.context import runtime_context
from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.places.catalogue_manifests import get_places_catalogue_manifest
from src.domains.agents.registry import get_global_registry
from src.domains.agents.tools import location_resolution, places_tools, runtime_helpers
from src.domains.agents.tools.google_contacts_tools import GetContactDetailsTool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.places_tools import GetPlaceDetailsTool, SearchPlacesTool
from src.domains.agents.tools.tool_registry import register_external_tool
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest
from tests.unit.domains.agents.orchestration import test_plan_resume as resume_fixture
from tests.unit.domains.agents.semantic.test_read_result_proof import (
    ACT_NAME,
    READ_NAME,
    _act,
    _pipeline,
    _react,
)

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("turn")]
turn = resume_fixture._turn
Family = Literal["contacts", "place_single", "place_batch", "place_text", "place_nearby"]
USER = UUID("00000000-0000-4000-8000-000000000001")


def _person(name: str, cached: object) -> dict[str, object]:
    return {
        "resourceName": "people/" + name,
        "names": [{"displayName": name}],
        "addresses": [{"formattedValue": "Nancy"}],
        "from_cache": cached,
    }


def _place(name: str, cached: object) -> dict[str, object]:
    return {
        "id": name,
        "displayName": {"text": name},
        "formattedAddress": "Nancy",
        "location": {"latitude": 48.7, "longitude": 6.2},
        "from_cache": cached,
    }


@pytest.fixture(autouse=True)
def offline_places(monkeypatch: pytest.MonkeyPatch) -> None:
    """Control enrichments only; the actual producer and formatter remain real."""
    monkeypatch.setattr(runtime_helpers, "get_user_language_safe", AsyncMock(return_value="en"))
    monkeypatch.setattr(runtime_helpers, "get_original_user_message", lambda runtime: "")
    location = location_resolution.ResolvedLocation(lat=48.7, lon=6.2, source="browser")
    monkeypatch.setattr(
        location_resolution, "resolve_location", AsyncMock(return_value=(location, None))
    )
    monkeypatch.setattr(
        location_resolution, "resolve_implicit_location", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(places_tools, "apply_street_view_fallback", AsyncMock())
    monkeypatch.setattr(
        GetPlaceDetailsTool, "_get_deps_or_fallback", lambda self, runtime: (False, None)
    )


async def _produce(family: Family, query: str, cached: object) -> UnifiedToolOutput:
    name = "sibling" if query == "sibling" else "candidate"
    flag = cached if query == "candidate" else False
    client = MagicMock()
    if family == "contacts":
        client.get_person = AsyncMock(
            side_effect=[_person(name, flag), _person("independent", False)]
        )
        tool = GetContactDetailsTool()
        tool.tool_name = READ_NAME
        raw = await tool._execute_batch(
            client,
            USER,
            ["people/" + name, "people/independent"],
            ["names", "addresses"],
            False,
            ["names", "addresses"],
            False,
        )
        return tool.format_registry_response(raw)
    if family in {"place_single", "place_batch"}:
        client.get_place_details = AsyncMock(
            side_effect=[_place(name, flag), _place("independent", False)]
        )
        details = GetPlaceDetailsTool()
        details.tool_name = READ_NAME
        raw = await details.execute_api_call(
            client,
            USER,
            place_id=name if family == "place_single" else None,
            place_ids=[name, "independent"] if family == "place_batch" else None,
        )
        return details.format_registry_response(raw)
    response = {"places": [_place(name, False)], "from_cache": flag}
    client.search_text = AsyncMock(return_value=response)
    client.search_nearby = AsyncMock(return_value=response)
    search = SearchPlacesTool()
    search.tool_name = READ_NAME
    raw = await search.execute_api_call(
        client,
        USER,
        query="cafe" if family == "place_text" else None,
        place_type="cafe" if family == "place_nearby" else None,
    )
    return search.format_registry_response(raw)


@pytest.mark.parametrize("engine", ["pipeline", "react"])
@pytest.mark.parametrize(
    "family", ["contacts", "place_single", "place_batch", "place_text", "place_nearby"]
)
@pytest.mark.parametrize("cached", [False, True, None, 0, "false"])
async def test_real_producer_to_both_engines_preserves_cached_and_fresh_items(
    engine: str, family: Family, cached: object
) -> None:
    emitted: list[tuple[UnifiedToolOutput, dict[str, object]]] = []

    async def read(query: str) -> UnifiedToolOutput:
        result = await _produce(family, query, cached)
        emitted.append((result, deepcopy(result.model_dump(mode="json"))))
        return result

    original = (
        get_contacts_catalogue_manifest if family == "contacts" else get_places_catalogue_manifest
    )
    manifest = replace(original, name=READ_NAME)
    act_manifest = replace(
        manifest,
        name=ACT_NAME,
        parameters=[],
        mutation_policy="reversible",
        mutation_policy_reason="Controlled effect",
        tool_category="update",
    )
    register_external_tool(
        StructuredTool.from_function(
            coroutine=read, name=READ_NAME, description="Real native producer"
        )
    )
    register_external_tool(
        StructuredTool.from_function(coroutine=_act, name=ACT_NAME, description="Controlled effect")
    )
    for value in (manifest, act_manifest):
        get_global_registry().register_tool_manifest(value, override=True)
    context = runtime_context.runtime_context_if_running()
    assert context is not None
    config: RunnableConfig = {
        "metadata": {"user_id": str(context.user_id), "run_id": "producer"},
        "configurable": {"thread_id": "producer"},
    }
    token = request_tool_manifests_ctx.set(
        [manifest, act_manifest, get_current_weather_catalogue_manifest]
    )
    try:
        before, after = (
            await _pipeline(config, True)
            if engine == "pipeline"
            else await _react(config, True, context.user_id)
        )
        first = emitted[0][0]
        candidate = next(iter(first.registry_updates))
        assert before[candidate] == ("present" if cached is False else "declared")
        for item_id in tuple(first.registry_updates)[1:]:
            assert before[item_id] == "present", "A fresh sibling in a mixed batch stays usable"
        assert after[candidate] == "present"
        assert all(result.model_dump(mode="json") == saved for result, saved in emitted)
    finally:
        request_tool_manifests_ctx.reset(token)


async def test_contacts_fallback_honors_force_refresh() -> None:
    client = MagicMock()
    client.get_person = AsyncMock(side_effect=ValueError("missing"))
    client.search_contacts = AsyncMock(
        return_value={"results": [{"person": _person("candidate", False)}], "from_cache": False}
    )
    tool = GetContactDetailsTool()
    await tool._execute_batch(client, USER, ["candidate"], ["names"], True, ["names"], False)
    assert client.search_contacts.await_args.kwargs["use_cache"] is False
    assert client.get_person.await_count == client.search_contacts.await_count == 1


@pytest.mark.parametrize(
    "location",
    [
        None,
        location_resolution.ResolvedLocation(lat=0.0, lon=0.0, source="browser"),
        location_resolution.ResolvedLocation(lat=0.0, lon=0.0, source="home"),
    ],
)
@pytest.mark.parametrize("coordinates", [(0.0, 0.0), (None, 0.0), (0.0, None)])
async def test_batch_place_distance_keeps_location_and_cache_facts(
    location: location_resolution.ResolvedLocation | None,
    coordinates: tuple[float | None, float | None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        location_resolution, "resolve_implicit_location", AsyncMock(return_value=location)
    )
    place = {
        **_place("candidate", True),
        "location": {"latitude": coordinates[0], "longitude": coordinates[1]},
        "businessStatus": "CLOSED_TEMPORARILY",
    }
    original = deepcopy(place)
    client = MagicMock()
    client.get_place_details = AsyncMock(return_value=place)
    result = await GetPlaceDetailsTool()._execute_batch(client, USER, ["candidate"], False)
    details = result["data"][0]
    assert details["id"] == details["place_id"] == "candidate"
    assert details["business_status"] == "CLOSED_TEMPORARILY"
    assert result["cache_flags"] == {"candidate": True}
    assert result["from_cache"] is True
    assert place == original
    client.get_place_details.assert_awaited_once_with(place_id="candidate", use_cache=True)
    if location is not None and None not in coordinates:
        assert details["distance_km"] == 0.0
        assert details["distance"] == "0 m"
        assert details["distance_mode"] == "straight_line"
        assert ("home" in details["distance_reference"]) is (location.source == "home")
    else:
        assert {"distance_km", "distance", "distance_mode", "distance_reference"}.isdisjoint(
            details
        )
