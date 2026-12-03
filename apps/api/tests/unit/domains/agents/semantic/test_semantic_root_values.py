"""Public root values are obligations; structural object wrappers are not."""

from typing import Literal

import pytest
from pydantic import BaseModel, RootModel

from src.domains.agents.registry.semantic_field_inventory import (
    PublicModelContract,
    public_model_fields,
    semantic_debt,
)
from src.domains.agents.registry.semantic_schema_inventory import schema_fields

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("model", [RootModel[str], RootModel[bool], RootModel[object]])
def test_unclassified_scalar_and_opaque_projections_create_debt(model: type[BaseModel]) -> None:
    fields = public_model_fields([PublicModelContract("get_probe_tool", "output", model)], [])
    assert len(fields) == 1
    assert fields[0].field.path == ""
    assert len(semantic_debt(fields)) == 1


@pytest.mark.parametrize("model", [RootModel[str | None], RootModel[str | int]])
def test_root_union_members_are_separate_obligations(model: type[BaseModel]) -> None:
    fields = public_model_fields([PublicModelContract("get_probe_tool", "output", model)], [])
    assert len(fields) == 2
    assert len({field.field.branch for field in fields}) == 2
    expected_debt = sum(field.field.contract.get("type") != "null" for field in fields)
    assert len(semantic_debt(fields)) == expected_debt


@pytest.mark.parametrize("schema", [True, {"enum": ["a", "b"]}, {"const": "a"}])
def test_untyped_schema_value_is_never_an_empty_inventory(schema: object) -> None:
    fields = schema_fields(schema)
    assert len(fields) == 1
    assert not fields[0].classified


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "object", "properties": {}},
        {"type": "object", "properties": {}, "additionalProperties": False},
        {"type": "object", "allOf": [{}]},
    ],
)
def test_empty_object_wrapper_has_no_invented_value_obligation(schema: object) -> None:
    assert schema_fields(schema) == ()


def test_root_array_and_its_elements_are_separate_positions() -> None:
    fields = public_model_fields(
        [PublicModelContract("get_probe_tool", "output", RootModel[list[str]])], []
    )
    assert {field.field.path for field in fields} == {"", "[]"}
    assert len(semantic_debt(fields)) == 2


def test_classified_union_member_never_covers_opaque_alternative() -> None:
    fields = schema_fields({"anyOf": [{"type": "string", "x-semantic-type": "email_id"}, {}]})
    assert len(fields) == 2
    assert sum(field.classified for field in fields) == 1


def test_literal_root_remains_a_value_and_structured_object_only_names_children() -> None:
    class EmptyProjection(BaseModel):
        """A declared empty object carries no value field."""

    literal = public_model_fields(
        [PublicModelContract("get_probe_tool", "output", RootModel[Literal["a"]])], []
    )
    assert len(semantic_debt(literal)) == 1
    object_fields = schema_fields({"type": "object", "properties": {"id": {"type": "string"}}})
    assert [field.path for field in object_fields] == ["id"]
    assert (
        public_model_fields([PublicModelContract("get_probe_tool", "output", EmptyProjection)], [])
        == ()
    )
