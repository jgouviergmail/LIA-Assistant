"""Registry definitions cannot drift through constructor or reader aliases."""

import json
from collections.abc import MutableMapping, MutableSequence
from dataclasses import fields, replace

import pytest

from src.domains.agents.semantic.expansion_service import SemanticExpansionService
from src.domains.agents.semantic.semantic_type import SemanticType, TypeCategory
from src.domains.agents.semantic.type_registry import TypeRegistry

pytestmark = pytest.mark.unit


def _definition(values: list[str], properties: dict[str, str]) -> SemanticType:
    return SemanticType(
        name="probe",
        category=TypeCategory.IDENTITY,
        children=values,
        examples=values,
        properties=properties,
        related_types=values,
        broader_types=values,
        narrower_types=values,
        source_domains=values,
        used_in_tools=values,
        validation_rules=values,
    )


def _mutate_if_supported(value: object) -> None:
    """Exercise the caller-visible mutation protocols, without bypassing frozen fields."""
    if isinstance(value, MutableSequence):
        value.append("changed")
    elif isinstance(value, MutableMapping):
        value["changed"] = "str"


def test_constructor_aliases_cannot_change_a_registered_definition_or_its_indexes() -> None:
    values = ["contact"]
    properties = {"address": "str"}
    definition = _definition(values, properties)
    registry = TypeRegistry()
    registry.register(definition)
    expected = definition.to_dict()
    expected_stats = registry.get_stats()

    values.append("place")
    properties["address"] = "bool"

    assert registry.get("probe") is definition
    assert definition.to_dict() == expected
    assert registry.get_by_domain("contact") == {"probe"}
    assert registry.get_by_domain("place") == set()
    assert registry.get_stats() == expected_stats


@pytest.mark.parametrize("reader", ["get", "get_all"])
def test_reader_collections_cannot_change_a_registered_definition(reader: str) -> None:
    definition = _definition(["contact"], {"address": "str"})
    registry = TypeRegistry()
    registry.register(definition)
    expected = definition.to_dict()
    observed = registry.get("probe") if reader == "get" else registry.get_all()[0]
    assert observed is definition

    for descriptor in fields(observed):
        value: object = getattr(observed, descriptor.name)
        _mutate_if_supported(value)

    assert definition.to_dict() == expected
    assert registry.get_by_domain("changed") == set()


def test_provider_reader_returns_a_detached_mutable_result() -> None:
    definition = SemanticType(
        name="probe", category=TypeCategory.IDENTITY, source_domains=["contact"]
    )
    registry = TypeRegistry()
    registry.register(definition)
    service = SemanticExpansionService(registry)

    providers = service.get_providers_for_type("probe")
    providers.append("place")

    assert service.get_providers_for_type("probe") == ["contact"]
    assert registry.get_by_domain("place") == set()
    assert providers == ["contact", "place"]


def test_detached_export_and_index_results_remain_json_compatible() -> None:
    definition = _definition(["contact"], {"address": "str"})
    registry = TypeRegistry()
    registry.register(definition)
    exported = definition.to_dict()
    assert json.loads(json.dumps(exported)) == exported
    for value in exported.values():
        _mutate_if_supported(value)
    domains = registry.get_by_domain("contact")
    domains.clear()
    returned = registry.get_all()
    returned.clear()

    assert registry.get_by_domain("contact") == {"probe"}
    assert registry.get_all() == [definition]
    assert definition.to_dict() == _definition(["contact"], {"address": "str"}).to_dict()


def test_equivalent_registration_and_explicit_replacement_preserve_name_ownership() -> None:
    definition = _definition(["contact"], {"address": "str"})
    equivalent = replace(definition)
    registry = TypeRegistry()
    registry.register(definition)
    registry.register(equivalent)
    assert registry.get("probe") is definition
    assert equivalent == definition
    with pytest.raises(ValueError, match="Conflicting semantic type definition"):
        registry.register(replace(definition, source_domains=["place"]))
    assert registry.get_by_domain("contact") == {"probe"}
    assert registry.get_by_domain("place") == set()


def test_consistency_guard_detects_a_missing_index_update(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = TypeRegistry()
    monkeypatch.setattr(registry, "_update_indexes", lambda definition: None)
    registry.register(
        SemanticType(
            "probe",
            TypeCategory.IDENTITY,
            source_domains=["contact"],
            used_in_tools=["get_probe_tool"],
        )
    )
    assert registry.validate_hierarchy(), "An incomplete index must fail the shared integrity gate"
