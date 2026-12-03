"""Collection schemas describe the actual elements and route cardinality rule."""

from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from src.core.config import settings
from src.domains.agents.application.weather_alert_catalogue import WEATHER_ALERTS_READ_MANIFEST
from src.domains.agents.application.writing_style_catalogue import WRITING_STYLE_READ_MANIFEST
from src.domains.agents.places.catalogue_manifests import get_places_catalogue_manifest
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.semantic_callable_inventory import collect_callable_fields
from src.domains.agents.routes.catalogue_manifests import (
    get_route_catalogue_manifest,
    get_route_matrix_catalogue_manifest,
)
from src.domains.agents.tools import routes_tools
from src.domains.agents.tools.application_weather_alert_tools import get_lia_weather_alerts_tool
from src.domains.agents.tools.application_writing_style_tools import get_lia_writing_style_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.places_tools import get_places_tool
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "manifest,candidate,path",
    [
        (get_places_catalogue_manifest, get_places_tool, "detail_level"),
        (get_places_catalogue_manifest, get_places_tool, "force_refresh"),
        (WEATHER_ALERTS_READ_MANIFEST, get_lia_weather_alerts_tool, "query"),
        (WRITING_STYLE_READ_MANIFEST, get_lia_writing_style_tool, "query"),
    ],
)
def test_new_inputs_are_classified_on_every_real_public_schema_branch(
    manifest: ToolManifest, candidate: object, path: str
) -> None:
    assert isinstance(candidate, BaseTool)
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    registry.register_tool_instance(manifest.name, candidate)
    rows = [row for row in collect_callable_fields(registry, [manifest]) if row.field.path == path]
    assert rows
    assert all(row.field.classified for row in rows), [
        (row.key, row.field.contract) for row in rows if not row.field.classified
    ]


@pytest.mark.parametrize(
    "manifest,parameter,semantic",
    [
        (get_places_catalogue_manifest, "place_ids", "place_id"),
        (get_places_catalogue_manifest, "price_levels", None),
        (get_route_catalogue_manifest, "waypoints", "physical_address"),
        (get_route_matrix_catalogue_manifest, "origins", "physical_address"),
        (get_route_matrix_catalogue_manifest, "destinations", "physical_address"),
    ],
)
def test_collection_elements_have_their_own_contract(
    manifest: ToolManifest, parameter: str, semantic: str | None
) -> None:
    field = next(p for p in manifest.parameters if p.name == parameter)
    assert field.schema is not None
    items = field.schema.get("items")
    assert isinstance(items, dict) and items.get("type") == "string"
    if semantic:
        assert items.get("x-semantic-type") == semantic
    else:
        assert items.get("x-semantic-disposition")
    assert not any(c.kind == "maximum" for c in field.constraints)


async def test_matrix_bounds_the_product_and_does_not_invent_a_per_axis_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "google_api_key", "")
    arguments = {
        "origins": ["Paris"] * settings.routes_max_matrix_elements,
        "destinations": ["Lyon"],
        "runtime": make_tool_runtime(),
    }
    schema = routes_tools.get_route_matrix_tool.tool_call_schema
    assert isinstance(schema, type) and issubclass(schema, BaseModel)
    schema.model_validate(
        {"origins": arguments["origins"], "destinations": arguments["destinations"]}
    )
    with patch.object(
        routes_tools, "get_user_preferences", AsyncMock(return_value=("UTC", "en", "en-US"))
    ):
        admitted = await routes_tools.get_route_matrix_tool.ainvoke(arguments)
        excessive: dict[str, object] = {**arguments, "destinations": ["Lyon", "Nice"]}
        refused = await routes_tools.get_route_matrix_tool.ainvoke(excessive)
    assert isinstance(admitted, UnifiedToolOutput) and admitted.error_code == "api_not_configured"
    assert isinstance(refused, UnifiedToolOutput) and refused.error_code == "matrix_too_large"
