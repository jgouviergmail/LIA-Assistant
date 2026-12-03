"""Closed declarations guard real roles without confusing payload paths and properties."""

from dataclasses import replace

import pytest

from src.domains.agents.registry.catalogue import OutputFieldSchema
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


def test_logical_property_is_independent_from_payload_path(ontology: TypeRegistry) -> None:
    role = SemanticFieldRole("location", entity_types=("CalendarEvent",), predicates=("location",))
    manifest = replace(
        get_current_weather_catalogue_manifest,
        parameters=[],
        outputs=[
            OutputFieldSchema(
                "events[].location_address",
                "string",
                "Qualified address",
                True,
                "physical_address",
                role,
            )
        ],
    )
    assert not role_relation_errors(ontology, manifest_fields([manifest]))


@pytest.mark.parametrize(
    "role",
    [
        SemanticFieldRole("location", ("Contact",), predicates=("missing",)),
        SemanticFieldRole("location", ("Contact",), predicates=("birthday",)),
        SemanticFieldRole("location", ("Contact",), entity_predicates=(("Place", "address"),)),
        SemanticFieldRole(
            "location",
            ("Contact",),
            predicates=("address",),
            entity_predicates=(("Contact", "birthday"),),
        ),
    ],
)
def test_unknown_incompatible_or_contradictory_relations_are_rejected(
    ontology: TypeRegistry, role: SemanticFieldRole
) -> None:
    manifest = replace(
        get_current_weather_catalogue_manifest,
        parameters=[],
        outputs=[OutputFieldSchema("value", "string", "Address", False, "physical_address", role)],
    )
    assert role_relation_errors(ontology, manifest_fields([manifest]))


def test_exact_pairs_allow_the_declared_narrowing(ontology: TypeRegistry) -> None:
    assert not role_relation_errors(
        ontology, manifest_fields([get_current_weather_catalogue_manifest])
    )


@pytest.mark.parametrize("malformed", [False, True])
def test_loaded_completeness_raises_the_boot_guard_contract(
    ontology: TypeRegistry, monkeypatch: pytest.MonkeyPatch, malformed: bool
) -> None:
    service = SemanticExpansionService(ontology)
    monkeypatch.setattr(registry_integrity, "get_expansion_service", lambda: service)
    role = SemanticFieldRole("" if malformed else "location", ("Contact",), predicates=("missing",))
    manifest = replace(
        get_current_weather_catalogue_manifest,
        parameters=[],
        outputs=[OutputFieldSchema("value", "string", "Address", False, "physical_address", role)],
    )
    with pytest.raises(AssertionError):
        assert_loaded_semantic_contracts([manifest])
