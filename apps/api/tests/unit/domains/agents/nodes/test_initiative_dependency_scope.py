"""The initiative is told of the tools it is offered, never of those it cannot call.

Plan lot 6, measured offline (native semantics implementation journal, lot 6): the
<SemanticBridges> hints were written over every tool of the executed and adjacent
domains, so an initiative offered four weather readers was told of 15
tools it could never call, mostly writers (``create_event_tool``, ``create_task_tool``...),
and an event turn's initiative of 33. Its tools are read-only and adjacent by construction
(``is_initiative_eligible``); the hints now cite only them, the executed domains still
providing the values.
"""

import re

import pytest

from src.core.config import settings
from src.domains.agents.calendar.catalogue_manifests import (
    create_event_catalogue_manifest,
    get_events_catalogue_manifest,
)
from src.domains.agents.nodes.initiative_node import _build_semantic_context
from src.domains.agents.places.catalogue_manifests import get_places_catalogue_manifest
from src.domains.agents.routes.catalogue_manifests import get_route_catalogue_manifest
from src.domains.agents.weather.catalogue_manifests import (
    get_current_weather_catalogue_manifest,
    get_weather_forecast_catalogue_manifest,
)
from tests.helpers.semantic_links import offered

pytestmark = pytest.mark.unit

USED_BY = re.compile(r"used by \[([^\]]*)\]")


def _cited(section: str) -> set[str]:
    return {
        part.split("(")[0].strip()
        for group in USED_BY.findall(section)
        for part in group.split(",")
        if part.strip()
    }


def test_the_hints_cite_only_the_tools_offered_to_the_initiative(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "semantic_linking_enabled", True)
    adjacent = [
        get_current_weather_catalogue_manifest,
        get_weather_forecast_catalogue_manifest,
        get_route_catalogue_manifest,
    ]
    with offered(
        get_events_catalogue_manifest,
        create_event_catalogue_manifest,
        get_places_catalogue_manifest,
        *adjacent,
    ):
        dependencies, _candidates = _build_semantic_context(["event"], adjacent)
    cited = _cited(dependencies)
    assert cited, dependencies
    assert cited <= {manifest.name for manifest in adjacent}
    assert create_event_catalogue_manifest.name not in dependencies
