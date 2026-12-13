"""Closed declarations guard real roles without confusing payload paths and properties."""

from dataclasses import replace

import pytest

from src.domains.agents.registry.catalogue import OutputFieldSchema, ToolManifest
from src.domains.agents.registry.semantic_field_inventory import manifest_fields
from src.domains.agents.registry.value_contracts import SemanticFieldRole
from src.domains.agents.semantic import registry_integrity
from src.domains.agents.semantic.core_types import load_core_types
from src.domains.agents.semantic.expansion_service import SemanticExpansionService
from src.domains.agents.semantic.registry_integrity import (
    assert_loaded_semantic_contracts,
    registry_reference_errors,
    role_relation_errors,
)
from src.domains.agents.semantic.semantic_type import SemanticType, TypeCategory
from src.domains.agents.semantic.type_registry import TypeRegistry
from src.domains.agents.weather.catalogue_manifests import (
    get_current_weather_catalogue_manifest,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def ontology() -> TypeRegistry:
    registry = TypeRegistry()
    load_core_types(registry)
    return registry


def test_optional_tool_declarations_are_distinct_from_the_loaded_subset() -> None:
    registry = TypeRegistry()
    registry.register(
        SemanticType(
            "optional_id",
            TypeCategory.RESOURCE_ID,
            source_domains=["place"],
            used_in_tools=["get_optional_tool"],
        )
    )
    assert not registry_reference_errors(registry, {"place"})
    assert not registry_reference_errors(registry, {"place"}, {"get_optional_tool"})
    assert "unknown tool" in registry_reference_errors(registry, {"place"}, set())[0]
    assert "unknown source domain" in registry_reference_errors(registry, set())[0]


def test_structural_type_without_a_direct_tool_use_is_valid() -> None:
    registry = TypeRegistry()
    registry.register(SemanticType("Structure", TypeCategory.IDENTITY))
    assert not registry_reference_errors(registry, set(), set())


def _weather_with_role(role: SemanticFieldRole) -> ToolManifest:
    """The real weather consumer, its location parameter given another role."""
    manifest = get_current_weather_catalogue_manifest
    return replace(
        manifest,
        parameters=[replace(manifest.parameters[0], semantic_role=role), *manifest.parameters[1:]],
    )


def test_the_shipped_consumer_role_accepts_types_card_entities_hold(
    ontology: TypeRegistry,
) -> None:
    assert not role_relation_errors(
        ontology, manifest_fields([get_current_weather_catalogue_manifest])
    )


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        # Known to the ontology, yet no card entity holds one: every chain would be refused.
        (
            SemanticFieldRole("location", ("devops_session_id",)),
            "no card entity holds a 'devops_session_id'",
        ),
        # Unknown to the ontology altogether.
        (SemanticFieldRole("location", ("not_a_type",)), "not_a_type"),
    ],
)
def test_a_role_accepting_what_no_card_holds_is_rejected(
    ontology: TypeRegistry, role: SemanticFieldRole, expected: str
) -> None:
    errors = role_relation_errors(ontology, manifest_fields([_weather_with_role(role)]))
    assert any(expected in error for error in errors), errors


def test_a_producer_field_needs_no_declaration(ontology: TypeRegistry) -> None:
    """A field's meaning is derived from the ontology; nothing is declared on it."""
    manifest = replace(
        get_current_weather_catalogue_manifest,
        parameters=[],
        outputs=[
            OutputFieldSchema(
                "events[].location_address", "string", "Qualified address", True, "physical_address"
            )
        ],
    )
    assert not role_relation_errors(ontology, manifest_fields([manifest]))


@pytest.mark.parametrize("malformed", [False, True])
def test_loaded_completeness_raises_the_boot_guard_contract(
    ontology: TypeRegistry, monkeypatch: pytest.MonkeyPatch, malformed: bool
) -> None:
    service = SemanticExpansionService(ontology)
    monkeypatch.setattr(registry_integrity, "get_expansion_service", lambda: service)
    role = SemanticFieldRole("" if malformed else "location", ("devops_session_id",))
    with pytest.raises(AssertionError):
        assert_loaded_semantic_contracts([_weather_with_role(role)])
