"""The planner and ReAct receive the calendar arguments its public callable reads."""

import pytest
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from src.domains.agents.calendar.catalogue_manifests import (
    delete_event_catalogue_manifest,
    get_events_catalogue_manifest,
    update_event_catalogue_manifest,
)
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.tools.calendar_tools import (
    delete_event_tool,
    get_events_tool,
    update_event_tool,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("manifest", "tool", "parameters"),
    [
        (get_events_catalogue_manifest, get_events_tool, {"days_ahead", "force_refresh"}),
        (update_event_catalogue_manifest, update_event_tool, {"scope"}),
        (delete_event_catalogue_manifest, delete_event_tool, {"scope"}),
    ],
)
def test_public_arguments_are_published_to_both_engines(
    manifest: ToolManifest, tool: BaseTool, parameters: set[str]
) -> None:
    published = {parameter.name: parameter for parameter in manifest.parameters}
    schema = tool.tool_call_schema
    assert isinstance(schema, type) and issubclass(schema, BaseModel)
    callable_properties = schema.model_json_schema()["properties"]
    for name in parameters:
        assert name in published
        assert published[name].description == callable_properties[name]["description"]
