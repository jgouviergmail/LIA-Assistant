"""The ontology's relations, composed through nested classes (ADR-335 amendment 2026-12-06).

A contact has no « city » property: it has a postal address, which holds a city. The
relation is read from the ontology itself, never written again on a field.
"""

import pytest

from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.domains.agents.semantic.card_entities import (
    CARD_ENTITIES,
    assert_card_entities_complete,
    card_entity,
    evidence_entity_by_domain,
)
from src.domains.agents.semantic.core_types import load_core_types
from src.domains.agents.semantic.ontology_links import (
    reachable_value_types,
    relation_paths,
)
from src.domains.agents.semantic.semantic_type import SemanticType, TypeCategory
from src.domains.agents.semantic.type_registry import TypeRegistry


@pytest.fixture
def ontology() -> TypeRegistry:
    registry = TypeRegistry()
    load_core_types(registry)
    assert registry.validate_hierarchy() == []
    return registry


def _predicates(registry: TypeRegistry, entity: str, value_type: str) -> list[str]:
    return [path.predicate for path in relation_paths(registry, entity, value_type)]


def test_a_contact_reaches_its_city_through_its_postal_address(ontology: TypeRegistry) -> None:
    assert _predicates(ontology, "Contact", "locality") == ["address.addressLocality"]
    assert _predicates(ontology, "Contact", "physical_address") == ["address.formatted"]


def test_a_place_keeps_its_direct_locality_first(ontology: TypeRegistry) -> None:
    assert _predicates(ontology, "Place", "locality") == ["locality", "address.addressLocality"]
    assert _predicates(ontology, "Place", "physical_address") == ["address.formatted"]


def test_an_event_is_placed_by_its_location_never_by_its_free_label(
    ontology: TypeRegistry,
) -> None:
    """Its location as one text (``where`` on the card); the free label is shown only."""
    assert _predicates(ontology, "CalendarEvent", "physical_address") == ["location.formatted"]
    assert relation_paths(ontology, "CalendarEvent", "Text") == ()


def test_a_physical_address_is_also_a_location_description(ontology: TypeRegistry) -> None:
    """The type an event's place carries already says so: a venue is one (ADR-335, 14)."""
    definition = ontology.get("physical_address")
    assert definition is not None
    assert "location description" in definition.description


def test_an_ambiguous_type_keeps_every_relation(ontology: TypeRegistry) -> None:
    assert _predicates(ontology, "EmailMessage", "email_address") == ["recipients", "sender"]


def test_reachable_types_exclude_primitives_and_include_nested_ranges(
    ontology: TypeRegistry,
) -> None:
    reached = reachable_value_types(ontology, "Contact")
    assert {"PostalAddress", "physical_address", "locality", "postal_code"} <= reached
    assert "str" not in reached
    assert reachable_value_types(ontology, "UnknownEntity") == frozenset()


def test_cyclic_properties_terminate() -> None:
    registry = TypeRegistry()
    registry.register(SemanticType(name="Thing", category=TypeCategory.IDENTITY))
    registry.register(
        SemanticType(
            name="A", parent="Thing", category=TypeCategory.IDENTITY, properties={"b": "B"}
        )
    )
    registry.register(
        SemanticType(
            name="B",
            parent="Thing",
            category=TypeCategory.IDENTITY,
            properties={"a": "A", "label": "leaf"},
        )
    )
    registry.register(SemanticType(name="leaf", parent="Thing", category=TypeCategory.CONTENT))
    assert [path.predicate for path in relation_paths(registry, "A", "leaf")] == ["b.label"]
    assert reachable_value_types(registry, "A") == {"A", "B", "leaf"}


def test_card_entity_table_covers_every_registry_kind(ontology: TypeRegistry) -> None:
    assert set(CARD_ENTITIES) == set(RegistryItemType)
    assert_card_entities_complete(ontology)
    assert card_entity("LOCATION") == "Place"
    assert card_entity(RegistryItemType.CONTACT) == "Contact"
    # Every native kind is an entity; only a dynamically discovered one is not.
    assert card_entity("WEATHER") == "WeatherReport"
    assert card_entity("MCP_RESULT") is None
    assert card_entity("not-a-kind") is None


def test_evidence_entities_are_derived_from_the_single_table() -> None:
    derived = evidence_entity_by_domain()
    assert derived == {
        "contact": "Contact",
        "event": "CalendarEvent",
        "place": "Place",
        "email": "EmailMessage",
    }
    assert set(derived) <= set(DOMAIN_REGISTRY)


def test_completeness_assert_refuses_an_unknown_entity(ontology: TypeRegistry) -> None:
    empty = TypeRegistry()
    with pytest.raises(RuntimeError, match="Contact"):
        assert_card_entities_complete(empty)
