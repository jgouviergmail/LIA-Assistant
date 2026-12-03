"""Maintenance annotations survive native schema projection without changing validation."""

from copy import deepcopy
from typing import Annotated

import pytest
from langchain_core.tools import tool
from pydantic import BaseModel, Field, ValidationError

from src.domains.agents.registry.schema_projection import model_schema
from src.domains.agents.registry.value_contracts import SemanticDisposition

pytestmark = pytest.mark.unit

_CONTROL = SemanticDisposition("control", "Limits the number of returned results.")


@tool
async def bounded_read(
    limit: Annotated[int | None, Field(ge=1, le=3), _CONTROL] = None,
) -> str:
    """Read with a bounded optional limit."""
    return str(limit)


def _public_model() -> type[BaseModel]:
    schema = bounded_read.tool_call_schema
    assert isinstance(schema, type) and issubclass(schema, BaseModel)
    return schema


def test_real_native_schema_keeps_the_position_annotation_and_constraints() -> None:
    public = _public_model().model_json_schema()
    limit = public["properties"]["limit"]
    assert limit["x-semantic-disposition"] == {
        "category": "control",
        "reason": _CONTROL.reason,
    }
    assert limit["anyOf"] == [
        {"type": "integer", "minimum": 1, "maximum": 3},
        {"type": "null"},
    ]
    assert limit["default"] is None
    assert "required" not in public


@pytest.mark.parametrize("value", [0, 4, "invalid"])
async def test_annotation_never_bypasses_the_real_validator(value: object) -> None:
    with pytest.raises(ValidationError):
        await bounded_read.ainvoke({"limit": value})


@pytest.mark.parametrize("value", [None, 1, 3])
async def test_nullable_and_bounded_values_still_execute(value: int | None) -> None:
    assert await bounded_read.ainvoke({"limit": value}) == str(value)


def test_llm_projection_removes_only_maintenance_and_keeps_the_model() -> None:
    input_model = bounded_read.args_schema
    public_model = _public_model()
    original = public_model.model_json_schema()
    expected = deepcopy(original)
    del expected["properties"]["limit"]["x-semantic-disposition"]

    assert model_schema(original) == expected
    assert public_model.model_json_schema() == original
    assert bounded_read.args_schema is input_model
    assert public_model.model_validate({"limit": None}).model_dump() == {"limit": None}
