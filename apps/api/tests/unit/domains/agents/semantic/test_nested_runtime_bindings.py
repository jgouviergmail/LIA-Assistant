"""Selected nested facts retain their meaning, position and current account proof."""

from dataclasses import asdict, replace

import pytest

from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.semantic.param_guard import guarded_values, proven_by_binding
from src.domains.agents.semantic.reference_sites import selected_reference_sources
from src.domains.agents.semantic.registry_value_bindings import bind_observed_arguments
from src.domains.agents.semantic.value_bindings import binding_scope_from_config
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest
from tests.unit.domains.agents.semantic.test_semantic_value_bindings import (
    ACCOUNT,
    _contracts,
    _selected_config,
)

pytestmark = pytest.mark.unit


def _contract(*, referenced: bool = False, choice: bool = False) -> ToolManifest:
    original = get_current_weather_catalogue_manifest.parameters[0]
    assert original.semantic_role is not None
    leaf: dict[str, object] = {
        "type": "string",
        "x-semantic-type": "locality",
        "x-semantic-role": asdict(original.semantic_role),
    }
    schema: dict[str, object] = {
        "type": "object",
        "required": ["destination"],
        "properties": {"destination": leaf},
    }
    if referenced:
        schema["$defs"] = {"Place": leaf}
        schema["properties"] = {"destination": {"$ref": "#/$defs/Place"}}
    if choice:
        schema = {
            "oneOf": [
                {
                    **schema,
                    "properties": {"kind": {"const": "place"}, "destination": leaf},
                    "required": ["kind", "destination"],
                },
                {
                    "type": "object",
                    "properties": {
                        "kind": {"const": "note"},
                        "destination": {"type": "string"},
                    },
                    "required": ["kind", "destination"],
                },
            ]
        }
    return replace(
        get_current_weather_catalogue_manifest,
        parameters=[ParameterSchema("request", "object", True, "Selected place.", schema=schema)],
    )


@pytest.mark.parametrize("referenced", [False, True])
def test_selected_nested_leaf_binds_its_own_role_and_exempts_only_its_path(
    referenced: bool,
) -> None:
    with _contracts():
        _, account, sources = binding_scope_from_config(_selected_config())
    arguments = {"request": {"destination": "Nancy", "body_offset": 7}}
    manifest = _contract(referenced=referenced)
    bindings = bind_observed_arguments(
        manifest,
        arguments,
        sources,
        account_id=ACCOUNT,
        selected_sources={"request.destination": "$registry.location_nancy.locality"},
    )
    assert len(bindings) == 1
    assert bindings[0].path == "request.destination"
    guarded = tuple(guarded_values(manifest, arguments))
    assert len(guarded) == 1
    assert proven_by_binding(guarded[0], bindings, account, sources)
    assert arguments == {"request": {"destination": "Nancy", "body_offset": 7}}


@pytest.mark.parametrize("kind", ["place", "note", "invalid"])
def test_only_applicable_branch_can_supply_a_nested_binding(kind: str) -> None:
    with _contracts():
        _, _, sources = binding_scope_from_config(_selected_config())
    bindings = bind_observed_arguments(
        _contract(choice=True),
        {"request": {"kind": kind, "destination": "Nancy"}},
        sources,
        account_id=ACCOUNT,
        selected_sources={"request.destination": "$registry.location_nancy.locality"},
    )
    assert bool(bindings) is (kind == "place")


@pytest.mark.parametrize(
    "fault", ["account", "value", "source", "status", "type", "relation", "entity"]
)
def test_nested_location_never_binds_incomplete_or_inconsistent_evidence(fault: str) -> None:
    with _contracts():
        _, _, sources = binding_scope_from_config(_selected_config())
    source = "$registry.location_nancy.locality"
    updates: dict[str, object] = {
        "account": {"account_id": "another-account"},
        "value": {"value": "Lyon"},
        "source": {"source_ref": "$registry.another.locality"},
        "status": {"status": "unusable"},
        # A type the consumer refuses, a field the ontology relates to nothing, no entity.
        "type": {"semantic_type": "person_name"},
        "relation": {"predicate": None},
        "entity": {"entity_type": None},
    }
    selected = updates[fault]
    assert isinstance(selected, dict)
    sources[source] = sources[source].model_copy(update=selected)
    assert not bind_observed_arguments(
        _contract(),
        {"request": {"destination": "Nancy"}},
        sources,
        account_id=ACCOUNT,
        selected_sources={"request.destination": source},
    )


@pytest.mark.parametrize("name", ["message-id", "home.city"])
def test_selected_consumer_key_uses_the_same_path_as_the_semantic_leaf(name: str) -> None:
    original = _contract()
    schema = original.parameters[0].schema
    assert isinstance(schema, dict)
    properties = schema["properties"]
    assert isinstance(properties, dict)
    manifest = replace(
        original,
        parameters=[
            replace(
                original.parameters[0],
                schema={
                    "type": "object",
                    "properties": {name: properties["destination"]},
                    "required": [name],
                },
            )
        ],
    )
    selected = selected_reference_sources(
        {"request": {name: "$steps.location.location.locality"}},
        {"location": {"location": {"_registry_id": "location_nancy", "locality": "Nancy"}}},
        {},
    )
    with _contracts():
        _, account, sources = binding_scope_from_config(_selected_config())
    arguments = {"request": {name: "Nancy"}}
    bindings = bind_observed_arguments(
        manifest, arguments, sources, account_id=ACCOUNT, selected_sources=selected
    )
    assert len(bindings) == 1
    assert proven_by_binding(
        tuple(guarded_values(manifest, arguments))[0], bindings, account, sources
    )
