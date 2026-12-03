"""Editorial links serve legacy callers but cannot restore a withheld capability."""

from dataclasses import replace

import pytest

from src.core import context
from src.core.config import settings
from src.domains.agents.nodes import initiative_semantic_bridges
from src.domains.agents.semantic import expansion_service
from src.domains.agents.semantic.semantic_type import SemanticType, TypeCategory
from src.domains.agents.semantic.type_registry import TypeRegistry
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("has_source", [False, True])
@pytest.mark.parametrize("has_usage", [False, True])
def test_editorial_links_are_read_only_outside_an_offered_catalogue(
    monkeypatch: pytest.MonkeyPatch, has_source: bool, has_usage: bool
) -> None:
    ontology = TypeRegistry()
    consumer = replace(get_current_weather_catalogue_manifest, parameters=[], outputs=[])
    ontology.register(
        SemanticType(
            "physical_address",
            TypeCategory.LOCATION,
            source_domains=["contact"] if has_source else [],
            used_in_tools=[consumer.name] if has_usage else [],
        )
    )
    service = expansion_service.SemanticExpansionService(ontology)
    monkeypatch.setattr(expansion_service, "get_expansion_service", lambda: service)
    monkeypatch.setattr(context, "get_request_tool_manifests", lambda: [])
    monkeypatch.setattr(initiative_semantic_bridges, "get_request_tool_manifests", lambda: [])
    monkeypatch.setattr(settings, "semantic_linking_enabled", True)
    token = context.request_tool_manifests_ctx.set(None)
    try:
        dependencies = expansion_service.generate_semantic_dependencies_for_prompt(
            ["contact", "weather"], include_jinja2_patterns=False
        )
        candidates = initiative_semantic_bridges.build_semantic_candidate_lines(
            ontology, ["contact"], [consumer]
        )
        expected = has_source and has_usage
        assert (consumer.name in dependencies) is expected
        assert any(consumer.name in line for line in candidates) is expected

        context.request_tool_manifests_ctx.set([])
        assert consumer.name not in expansion_service.generate_semantic_dependencies_for_prompt(
            ["contact", "weather"], include_jinja2_patterns=False
        )
        assert not initiative_semantic_bridges.build_semantic_candidate_lines(
            ontology, ["contact"], [consumer]
        )
    finally:
        context.request_tool_manifests_ctx.reset(token)
