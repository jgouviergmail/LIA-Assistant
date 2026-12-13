"""The location's meaning is published once, to the planner AND the ReAct loop (ADR-184).

ADR-335 amendment 2026-12-06. The guard judges a chained location by its meaning in
both execution modes; the planner reads the manifest, the ReAct loop binds the tool
schema. Measured on the real replay: the schemas still said « a city name or 'auto' »
while the manifest said what may be chained and that an event's free label is no
address. One constant now feeds the five location-taking tools on both sides.
"""

import pytest

from src.domains.agents.tools.environment_tools import (
    get_air_quality_tool,
    get_pollen_forecast_tool,
)
from src.domains.agents.tools.weather_tools import (
    get_current_weather_tool,
    get_hourly_forecast_tool,
    get_weather_forecast_tool,
)
from src.domains.agents.weather.catalogue_manifests import LOCATION_DESCRIPTION

pytestmark = pytest.mark.unit

LOCATION_TOOLS = (
    get_current_weather_tool,
    get_weather_forecast_tool,
    get_hourly_forecast_tool,
    get_air_quality_tool,
    get_pollen_forecast_tool,
)


@pytest.mark.parametrize("tool", LOCATION_TOOLS, ids=lambda tool: tool.name)
def test_the_tool_schema_publishes_the_manifest_location_meaning(tool: object) -> None:
    schema = tool.tool_call_schema.model_json_schema()  # type: ignore[attr-defined]
    assert schema["properties"]["location"]["description"] == LOCATION_DESCRIPTION


def test_every_location_role_reads_the_same_text() -> None:
    from src.domains.agents.registry.catalogue import ToolManifest
    from src.domains.agents.weather import catalogue_manifests

    manifests = [
        value for value in vars(catalogue_manifests).values() if isinstance(value, ToolManifest)
    ]
    located = [
        parameter
        for manifest in manifests
        for parameter in manifest.parameters
        if parameter.semantic_role is not None and parameter.semantic_role.role == "location"
    ]
    assert len(located) == len(LOCATION_TOOLS)
    assert {parameter.description for parameter in located} == {LOCATION_DESCRIPTION}
