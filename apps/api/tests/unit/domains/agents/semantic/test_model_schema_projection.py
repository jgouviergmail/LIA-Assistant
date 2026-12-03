"""Maintenance classifications never change what a model can call or its budget."""

import copy
import json

import pytest
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, Field

from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import (
    CostProfile,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.schema_projection import model_schema
from src.domains.agents.services.react_tool_selector import bound_tool_tokens
from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper
from src.domains.agents.utils.token_utils import count_tokens

pytestmark = pytest.mark.unit

_KEY = "x-semantic-disposition"


class _Page(BaseModel):
    """A real validation boundary with semantics and an ordinary bound."""

    limit: int = Field(
        default=3,
        ge=1,
        le=9,
        description="Maximum returned items",
        json_schema_extra={
            "x-semantic-disposition": {"category": "control", "reason": "Page size"},
            "x-semantic-type": "Integer",
        },
    )


class _ReadInput(BaseModel):
    """Nested public input, retained by LangChain's subset model."""

    request: _Page = Field(description="Requested page")


async def _read(request: _Page) -> str:
    """Return the argument that actually reached the callable."""
    return str(request.limit)


def _tool() -> StructuredTool:
    return StructuredTool.from_function(
        coroutine=_read, name="get_fixture_tool", args_schema=_ReadInput
    )


def _manifest(schema: dict[str, object]) -> ToolManifest:
    return ToolManifest(
        name="get_fixture_tool",
        agent="contact_agent",
        description="Read a synthetic fixture",
        parameters=[ParameterSchema("request", "object", True, "Request", schema=schema)],
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
    )


def test_planner_omits_nested_maintenance_but_keeps_constraints_refs_and_data() -> None:
    clean: dict[str, object] = {
        "$defs": {"entry": {"type": "integer", "minimum": 1}},
        "type": "object",
        "properties": {
            _KEY: {"type": "string", "default": "ordinary property"},
            "choice": {"anyOf": [{"$ref": "#/$defs/entry"}, {"type": "null"}]},
        },
        "required": ["choice"],
        "additionalProperties": False,
        "default": {_KEY: {"category": "data", "reason": "Literal data"}},
        "examples": [{_KEY: "data"}],
    }
    annotated = copy.deepcopy(clean)
    annotated[_KEY] = {"category": "control", "reason": "Structured input"}
    definitions = annotated["$defs"]
    assert isinstance(definitions, dict)
    definitions["entry"][_KEY] = {"category": "control", "reason": "Bounded input"}
    original = copy.deepcopy(annotated)
    manifest = _manifest(annotated)
    published = SmartCatalogueService(AgentRegistry())._manifest_to_dict(manifest)
    assert published["parameters"][0]["schema"] == clean
    assert manifest.parameters[0].schema == original
    published["parameters"][0]["schema"]["default"][_KEY] = "mutated projection"
    assert manifest.parameters[0].schema == original


@pytest.mark.asyncio
async def test_actual_react_conversion_keeps_validation_and_counts_only_bound_schema() -> None:
    tool = _tool()
    original_model = tool.tool_call_schema
    assert isinstance(original_model, type) and issubclass(original_model, BaseModel)
    original_schema = copy.deepcopy(original_model.model_json_schema())
    expected = convert_to_openai_tool(tool)
    expected["function"]["parameters"]["properties"]["request"]["properties"]["limit"].pop(_KEY)

    wrapper = ReactToolWrapper(tool)
    bound = convert_to_openai_tool(wrapper)
    assert bound == expected
    assert bound_tool_tokens([wrapper]) == count_tokens(json.dumps(expected, ensure_ascii=False))
    assert await wrapper.ainvoke({"request": {"limit": 7}}) == "7"
    refused = await wrapper.ainvoke(
        {
            "type": "tool_call",
            "name": wrapper.name,
            "id": "bounded-page",
            "args": {"request": {"limit": 10}},
        }
    )
    assert isinstance(refused, ToolMessage)
    assert refused.status == "error"
    assert "INVALID_INPUT" in refused.text
    assert original_model.model_json_schema() == original_schema
    assert isinstance(tool.tool_call_schema, type)  # Voice still validates a real model.


@pytest.mark.parametrize(
    "keyword,clean,annotated",
    [
        (key, {"entry": {"type": "string"}}, {"entry": {"type": "string", _KEY: {}}})
        for key in ("properties", "patternProperties", "$defs", "definitions", "dependentSchemas")
    ]
    + [
        (key, {"type": "string"}, {"type": "string", _KEY: {}})
        for key in (
            "items",
            "additionalProperties",
            "unevaluatedProperties",
            "contains",
            "not",
            "if",
            "then",
            "else",
            "propertyNames",
        )
    ]
    + [
        (key, [False, {"type": "string"}, True], [False, {"type": "string", _KEY: {}}, True])
        for key in ("allOf", "anyOf", "oneOf", "prefixItems")
    ],
)
def test_each_schema_position_keeps_branch_order_and_boolean_schemas(
    keyword: str, clean: object, annotated: object
) -> None:
    assert model_schema({keyword: annotated}) == {keyword: clean}


def test_self_reference_and_semantic_roles_are_preserved_without_expansion() -> None:
    expected: dict[str, object] = {
        "$ref": "#",
        "x-semantic-type": "Thing",
        "x-semantic-role": {"role": "identity"},
        "default": {_KEY: "literal"},
        "enum": [{_KEY: "literal"}],
    }
    assert model_schema({**expected, _KEY: {"reason": "Maintenance"}}) == expected
