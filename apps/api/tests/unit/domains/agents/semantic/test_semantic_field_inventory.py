"""Exact semantic debt cannot expand or conceal divergent public contracts."""

from dataclasses import replace

import pytest
from pydantic import BaseModel, Field

from src.domains.agents.registry.catalogue import (
    CostProfile,
    OutputFieldSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.semantic_field_inventory import (
    PublicModelContract,
    compare_debt,
    manifest_fields,
    public_model_fields,
    semantic_debt,
    unknown_annotations,
)
from src.domains.agents.registry.value_contracts import (
    SemanticDisposition,
    SemanticFieldRole,
)

pytestmark = pytest.mark.unit


def _manifest(*outputs: OutputFieldSchema) -> ToolManifest:
    return ToolManifest(
        name="get_fixture_tool",
        agent="fixture_agent",
        description="Fixture",
        parameters=[],
        outputs=list(outputs),
        cost=CostProfile(),
        permissions=PermissionProfile(),
    )


def test_debt_rejects_new_changed_and_stale_fields_and_only_update_removes_stale() -> None:
    baseline = {"old": "original", "resolved": "known"}
    current = {"old": "changed", "new": "new"}
    assert compare_debt(current, baseline) == [
        "changed: old",
        "new: new",
        "stale: resolved",
    ]
    assert compare_debt(current, baseline, update=True) == ["changed: old", "new: new"]
    assert compare_debt({"old": "original"}, baseline, update=True) == []
    assert compare_debt(baseline, baseline) == []


def test_reasoned_disposition_removes_only_its_own_debt() -> None:
    first = OutputFieldSchema("cursor", "string", "Cursor")
    second = OutputFieldSchema("page.id", "string", "Id")
    before = semantic_debt(manifest_fields([_manifest(first, second)]))
    declared = replace(
        first,
        semantic_disposition=SemanticDisposition("control", "Opaque pagination cursor"),
    )
    after = semantic_debt(manifest_fields([_manifest(declared, second)]))
    assert len(before) == 2 and len(after) == 1
    assert compare_debt(after, before, update=True) == []


def test_read_projection_discovers_new_nested_leaf_absent_from_manifest() -> None:
    class Item(BaseModel):
        id: str = Field(description="Identifier")
        related_id: str = Field(description="New related identifier")

    class Projection(BaseModel):
        items: list[Item] = Field(description="Public items")

    manifest = _manifest(OutputFieldSchema("items", "array", "Items", semantic_type="Thing"))
    rows = public_model_fields(
        [PublicModelContract(manifest.name, "output", Projection)], [manifest]
    )
    unclassified = {row.field.path for row in rows if not row.field.classified}
    assert "items[].related_id" in unclassified
    assert "items[].id" in unclassified


def test_conflicting_known_annotations_between_model_and_manifest_fail() -> None:
    class Projection(BaseModel):
        value: str = Field(
            description="Value", json_schema_extra={"x-semantic-type": "email_address"}
        )

    manifest = _manifest(
        OutputFieldSchema("value", "string", "Value", semantic_type="phone_number")
    )
    with pytest.raises(ValueError, match="Conflicting"):
        public_model_fields(
            [PublicModelContract(manifest.name, "output", Projection, bind_manifest=True)],
            [manifest],
        )


def test_unknown_type_in_one_union_branch_is_not_hidden_by_valid_sibling() -> None:
    class Projection(BaseModel):
        value: str | int = Field(
            description="Value",
            json_schema_extra={
                "anyOf": [
                    {"type": "string", "x-semantic-type": "Text"},
                    {"type": "integer", "x-semantic-type": "Unknown"},
                ]
            },
        )

    rows = public_model_fields([PublicModelContract("tool", "output", Projection)], [])
    assert unknown_annotations(rows, {"Text"})


def test_phase_change_cannot_reuse_inherited_debt() -> None:
    rows = manifest_fields([_manifest(OutputFieldSchema("value", "string", "Value"))])
    old = semantic_debt(rows)
    changed = semantic_debt([replace(rows[0], phase="committed")])
    assert any(error.startswith("new:") for error in compare_debt(changed, old))


def test_a_consumer_role_cannot_hide_an_unknown_accepted_type() -> None:
    from src.domains.agents.registry.catalogue import ParameterSchema

    manifest = replace(
        _manifest(),
        parameters=[
            ParameterSchema(
                "location",
                "string",
                False,
                "Location",
                semantic_type="locality",
                semantic_role=SemanticFieldRole("location", ("Unregistered",)),
            )
        ],
    )
    errors = unknown_annotations(manifest_fields([manifest]), {"locality"})
    assert any("Unregistered" in error for error in errors)


def test_projection_does_not_inherit_manifest_annotation_without_explicit_binding() -> None:
    class Projection(BaseModel):
        value: str = Field(description="Independent projection")

    manifest = _manifest(OutputFieldSchema("value", "string", "Value", semantic_type="Text"))
    rows = public_model_fields(
        [PublicModelContract(manifest.name, "output", Projection)], [manifest]
    )
    assert rows[0].phase == "read_projection"
    assert not rows[0].field.classified


@pytest.mark.parametrize(
    "role",
    [
        {"accepted_types": ["Thing"]},
        {"role": "", "accepted_types": ["Thing"]},
        {"role": "location", "accepted_types": "Thing"},
        {"role": "location", "accepted_types": [3]},
    ],
)
def test_malformed_roles_fail(role: object) -> None:
    from src.domains.agents.registry.semantic_field_inventory import SemanticField
    from src.domains.agents.registry.semantic_schema_inventory import schema_fields

    fields = schema_fields({"type": "string", "x-semantic-role": role}, path="id")
    with pytest.raises(ValueError):
        unknown_annotations([SemanticField("tool", "input", "request", fields[0])], {"Thing"})


def test_explicit_prefix_binding_checks_annotation_inside_union_branch() -> None:
    from src.domains.agents.registry.catalogue import ParameterSchema

    class Request(BaseModel):
        value: str | int = Field(
            description="Value",
            json_schema_extra={
                "anyOf": [
                    {"type": "string", "x-semantic-type": "email_address"},
                    {"type": "integer"},
                ]
            },
        )

    schema = Request.model_json_schema()
    schema["properties"]["value"]["anyOf"][0]["x-semantic-type"] = "phone_number"
    manifest = replace(
        _manifest(), parameters=[ParameterSchema("query", "object", True, "Query", schema=schema)]
    )
    with pytest.raises(ValueError, match="query.value"):
        public_model_fields(
            [
                PublicModelContract(
                    manifest.name, "input", Request, prefix="query", bind_manifest=True
                )
            ],
            [manifest],
        )


def test_parameter_annotation_cannot_hide_conflicting_schema_annotation() -> None:
    from src.domains.agents.registry.catalogue import ParameterSchema

    parameter = ParameterSchema(
        "id",
        "string",
        True,
        "Id",
        schema={"type": "string", "x-semantic-type": "UnknownInsideSchema"},
        semantic_type="email_id",
    )
    with pytest.raises(ValueError, match="Conflicting"):
        manifest_fields([replace(_manifest(), parameters=[parameter])])


def test_explicit_unknown_projection_root_annotation_is_audited() -> None:
    from pydantic import ConfigDict

    class Projection(BaseModel):
        model_config = ConfigDict(json_schema_extra={"x-semantic-type": "UnknownRootType"})
        id: str = Field(description="Id", json_schema_extra={"x-semantic-type": "email_id"})

    rows = public_model_fields([PublicModelContract("tool", "output", Projection)], [])
    assert unknown_annotations(rows, {"email_id"})


def test_manifest_enum_constraint_reordering_preserves_debt() -> None:
    from src.domains.agents.registry.catalogue import ParameterConstraint, ParameterSchema

    parameter = ParameterSchema(
        "choice", "string", True, "Choice", constraints=[ParameterConstraint("enum", ["a", "b"])]
    )
    first = replace(_manifest(), parameters=[parameter])
    second = replace(
        first,
        parameters=[replace(parameter, constraints=[ParameterConstraint("enum", ["b", "a"])])],
    )
    assert semantic_debt(manifest_fields([first])) == semantic_debt(manifest_fields([second]))
