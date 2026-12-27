"""The one door publishing a manifest's bounds in the schema the ReAct loop binds."""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.domains.agents.registry.bound_projection import native_bound_schema
from src.domains.agents.registry.catalogue import (
    CostProfile,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)

pytestmark = pytest.mark.unit


def _manifest(*parameters: ParameterSchema) -> ToolManifest:
    return ToolManifest(
        name="probe_tool",
        agent="probe_agent",
        description="Probe.",
        parameters=list(parameters),
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
    )


def _parameter(name: str, kind: str, *constraints: ParameterConstraint) -> ParameterSchema:
    return ParameterSchema(
        name=name, type=kind, required=False, description="Probe.", constraints=list(constraints)
    )


def _schema(**properties: dict[str, object]) -> dict[str, object]:
    return {"type": "object", "properties": properties}


def _property(schema: dict[str, object], name: str) -> dict[str, object]:
    properties = schema["properties"]
    assert isinstance(properties, dict)
    found = properties[name]
    assert isinstance(found, dict)
    return found


MAX_20 = ParameterConstraint(kind="maximum", value=20)
MIN_1 = ParameterConstraint(kind="minimum", value=1)


def test_a_bound_the_callable_did_not_repeat_is_published_beside_its_type() -> None:
    manifest = _manifest(_parameter("max_results", "integer", MAX_20, MIN_1))
    schema = _schema(max_results={"type": "integer"})

    published = native_bound_schema(schema, manifest)

    assert _property(published, "max_results") == {"type": "integer", "maximum": 20, "minimum": 1}
    assert _property(schema, "max_results") == {"type": "integer"}


def test_an_optional_parameter_takes_its_bound_in_the_branch_it_bounds() -> None:
    manifest = _manifest(_parameter("max_results", "integer", MAX_20))
    schema = _schema(max_results={"anyOf": [{"type": "integer"}, {"type": "null"}]})

    published = native_bound_schema(schema, manifest)

    assert _property(published, "max_results") == {
        "anyOf": [{"type": "integer", "maximum": 20}, {"type": "null"}]
    }


def test_lengths_take_the_keyword_of_the_type_they_bound() -> None:
    manifest = _manifest(
        _parameter(
            "query",
            "string",
            ParameterConstraint(kind="min_length", value=2),
            ParameterConstraint(kind="max_length", value=300),
        ),
        _parameter("hosts", "array", ParameterConstraint(kind="max_length", value=5)),
    )
    schema = _schema(query={"type": "string"}, hosts={"type": "array", "items": {"type": "string"}})

    published = native_bound_schema(schema, manifest)

    assert _property(published, "query") == {"type": "string", "minLength": 2, "maxLength": 300}
    assert _property(published, "hosts")["maxItems"] == 5


def test_what_the_callable_states_wins_and_is_never_overwritten() -> None:
    manifest = _manifest(_parameter("offset", "integer", ParameterConstraint("minimum", 0)))
    schema = _schema(offset={"type": "integer", "minimum": 3})

    assert native_bound_schema(schema, manifest) == schema


def test_a_type_alias_reference_takes_its_bound_beside_the_reference() -> None:
    manifest = _manifest(
        _parameter("tmdb_id", "integer", MIN_1, ParameterConstraint(kind="maximum", value=99))
    )
    schema: dict[str, object] = {
        "type": "object",
        "$defs": {"TMDBId": {"type": "integer", "exclusiveMinimum": 0, "maximum": 99}},
        "properties": {"tmdb_id": {"$ref": "#/$defs/TMDBId", "description": "An id."}},
    }

    published = native_bound_schema(schema, manifest)

    assert _property(published, "tmdb_id") == {
        "$ref": "#/$defs/TMDBId",
        "description": "An id.",
        "minimum": 1,
    }


def test_an_mcp_tool_and_a_missing_manifest_are_left_as_they_are() -> None:
    manifest = _manifest(_parameter("limit", "integer", MAX_20))
    schema = _schema(limit={"type": "integer"})

    assert native_bound_schema(schema, None) == schema
    assert native_bound_schema(schema, replace(manifest, mcp_origin="user")) == schema


def test_only_numeric_bounds_are_published() -> None:
    manifest = _manifest(
        _parameter(
            "order",
            "string",
            ParameterConstraint(kind="enum", value=["ASC", "DESC"]),
            ParameterConstraint(kind="pattern", value="^[A-Z]+$"),
        ),
        _parameter("flag", "integer", ParameterConstraint(kind="maximum", value=True)),
    )
    schema = _schema(order={"type": "string"}, flag={"type": "integer"})

    assert native_bound_schema(schema, manifest) == schema
