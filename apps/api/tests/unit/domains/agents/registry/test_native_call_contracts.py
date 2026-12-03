"""A native contract guard must reject real publication and argument-transport gaps."""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Any

import pytest
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolArg, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.domains.agents.orchestration.validator import PlanValidator, ValidationResult
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.callable_annotations import annotation_accepts
from src.domains.agents.registry.catalogue import (
    CostProfile,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.native_call_contracts import native_contract_errors
from src.domains.agents.registry.semantic_callable_inventory import inspect_native_callable
from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService

pytestmark = pytest.mark.unit


async def _body(**values: object) -> dict[str, object]:
    """This body is never needed to inspect a structural contract."""
    raise AssertionError("An audit must not execute the callable")


def _case(
    schema: type[BaseModel] | dict[str, object],
    parameters: list[ParameterSchema],
    body: Callable[..., Awaitable[object]] = _body,
) -> tuple[AgentRegistry, ToolManifest, StructuredTool]:
    manifest = ToolManifest(
        name="get_contract_probe_tool",
        agent="query_agent",
        description="Native contract probe",
        parameters=parameters,
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
        mutation_policy="read",
    )
    tool = StructuredTool.from_function(
        coroutine=body, args_schema=schema, name=manifest.name, description=manifest.description
    )
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    registry.register_tool_instance(manifest.name, tool)
    return registry, manifest, tool


def _parameter(name: str = "value", /, **schema: object) -> ParameterSchema:
    declared_type = schema.get("type", "any")
    assert isinstance(declared_type, str)
    return ParameterSchema(
        name,
        declared_type,
        False,
        "Typed input",
        schema=dict(schema),
        semantic_type="QuantitativeValue",
    )


def test_a_classified_promised_argument_cannot_disappear() -> None:
    registry, manifest, _ = _case(
        {"type": "object", "properties": {}}, [_parameter("promised", type="integer")]
    )
    assert any("promised" in error for error in native_contract_errors(registry, [manifest]))


@pytest.mark.parametrize(
    ("published", "accepted", "facet"),
    [
        ({"type": "integer", "maximum": 10}, {"type": "integer", "maximum": 3}, "maximum"),
        ({"type": "string"}, {"type": "integer"}, "type"),
        ({"type": "string"}, {"type": "string", "minLength": 2}, "minLength"),
        (
            {"type": "array", "items": {"type": "string"}},
            {"type": "array", "items": {"type": "integer"}},
            "type",
        ),
        ({"enum": [False]}, {"enum": [0]}, "enum"),
        ({"type": "integer", "default": 2}, {"type": "integer", "default": 3}, "default"),
    ],
)
def test_published_values_must_be_accepted_even_when_semantically_classified(
    published: dict[str, object], accepted: dict[str, object], facet: str
) -> None:
    registry, manifest, _ = _case(
        {"type": "object", "properties": {"value": accepted}}, [_parameter(**published)]
    )
    assert any(facet in error for error in native_contract_errors(registry, [manifest]))


def test_manifest_constraint_also_participates_in_the_public_contract() -> None:
    parameter = _parameter(type="integer")
    parameter = replace(parameter, constraints=[ParameterConstraint("maximum", 10)])
    registry, manifest, _ = _case(
        {"type": "object", "properties": {"value": {"type": "integer", "maximum": 3}}},
        [parameter],
    )
    assert any("maximum" in error for error in native_contract_errors(registry, [manifest]))


def test_broader_callable_admission_is_compatible() -> None:
    registry, manifest, _ = _case(
        {"type": "object", "properties": {"value": {"type": "integer"}}},
        [_parameter(type="integer", minimum=1, maximum=3)],
    )
    assert native_contract_errors(registry, [manifest]) == ()


async def _alias_body(limit: int = 3) -> int:
    """Return exactly the value reaching the native callable."""
    return limit


async def _required_body(value: int) -> int:
    """The direct executor cannot omit this required Python argument."""
    return value


def test_public_model_default_cannot_supply_a_missing_direct_callable_default() -> None:
    registry, manifest, _ = _case(
        {"type": "object", "properties": {"value": {"type": "integer", "default": 2}}},
        [_parameter(type="integer")],
        _required_body,
    )
    assert any(
        "callable_required" in error for error in native_contract_errors(registry, [manifest])
    )


class _FactoryDefault(BaseModel):
    value: list[str] = Field(default_factory=list, description="Factory default")


async def _different_default(value: list[str] | None = None) -> object:
    """Different defaults in direct invocation and model validation are incompatible."""
    return value


def test_factory_default_is_not_assumed_equal_to_a_python_default() -> None:
    parameter = ParameterSchema(
        "value", "array", False, "Values", schema={"type": "array", "items": {"type": "string"}}
    )
    registry, manifest, _ = _case(_FactoryDefault, [parameter], _different_default)
    assert any("default_factory" in error for error in native_contract_errors(registry, [manifest]))


class _Aliased(BaseModel):
    limit: int = Field(default=3, alias="pageSize", description="Accepted alias")


class _AcceptedNames(_Aliased):
    model_config = ConfigDict(validate_by_name=True)


async def test_published_alias_must_not_silently_drop_the_supplied_value() -> None:
    registry, manifest, tool = _case(_Aliased, [_parameter("limit", type="integer")], _alias_body)
    assert await tool.ainvoke({"limit": 7}) == 3
    assert await tool.ainvoke({"pageSize": 7}) == 7
    assert any("alias" in error for error in native_contract_errors(registry, [manifest]))


async def test_name_enabled_alias_control_reaches_the_callable() -> None:
    registry, manifest, tool = _case(
        _AcceptedNames, [_parameter("limit", type="integer")], _alias_body
    )
    assert await tool.ainvoke({"limit": 7}) == 7
    assert native_contract_errors(registry, [manifest]) == ()


def test_optional_publication_cannot_be_required_at_invocation() -> None:
    registry, manifest, _ = _case(
        {"type": "object", "properties": {"value": {"type": "integer"}}, "required": ["value"]},
        [_parameter(type="integer")],
    )
    assert any("required" in error for error in native_contract_errors(registry, [manifest]))


def test_an_undeclared_native_instance_cannot_hide_behind_a_name_prefix() -> None:
    registry, _, tool = _case({"type": "object", "properties": {}}, [])
    raw = AgentRegistry()
    raw.register_tool_instance(tool.name, tool)
    assert native_contract_errors(raw, []) == (f"{tool.name}:undeclared_callable",)


class _InjectedInput(BaseModel):
    value: int = Field(description="Public value")
    witness: Annotated[str, InjectedToolArg] = Field(description="Trusted witness")


async def _injected_body(value: int, witness: str) -> str:
    """The injected argument must not be offered to the author of a tool call."""
    return f"{value}:{witness}"


def test_actual_model_and_injection_identity_are_retained() -> None:
    registry, manifest, tool = _case(
        _InjectedInput, [replace(_parameter(type="integer"), required=True)], _injected_body
    )
    inspected = inspect_native_callable(tool)
    assert inspected.input_model is _InjectedInput
    assert inspected.public_model is tool.tool_call_schema
    assert inspected.injected_fields == frozenset({"witness"})
    assert native_contract_errors(registry, [manifest]) == ()


async def _positional_body(value: int, /) -> int:
    """Native invokers pass named arguments, never positional ones."""
    return value


def test_a_positional_only_argument_is_not_a_valid_public_keyword() -> None:
    registry, manifest, _ = _case(
        {"type": "object", "properties": {"value": {"type": "integer"}}, "required": ["value"]},
        [replace(_parameter(type="integer"), required=True)],
        _positional_body,
    )
    assert any("positional_only" in error for error in native_contract_errors(registry, [manifest]))


def test_an_unresolved_annotation_fails_with_safe_tool_identity() -> None:
    async def unresolved(value: int = 1) -> int:
        return value

    unresolved.__annotations__["value"] = "PrivateAnnotationName"
    registry, manifest, _ = _case(
        {"type": "object", "properties": {"value": {"type": "integer"}}},
        [_parameter(type="integer")],
        unresolved,
    )
    errors = native_contract_errors(registry, [manifest])
    assert errors and all(manifest.name in error for error in errors)
    assert "PrivateAnnotationName" not in " ".join(errors)


async def _config_body(value: int, config: Annotated[RunnableConfig, "Framework context"]) -> int:
    """The framework supplies this context outside the public arguments."""
    assert isinstance(config, dict)
    return value


async def test_annotated_framework_config_is_proven_by_actual_invocation() -> None:
    registry, manifest, tool = _case(
        {"type": "object", "properties": {"value": {"type": "integer"}}, "required": ["value"]},
        [replace(_parameter(type="integer"), required=True)],
        _config_body,
    )
    assert await tool.ainvoke({"value": 7}) == 7
    assert native_contract_errors(registry, [manifest]) == ()


async def test_manifest_outer_type_still_controls_the_planner_with_a_nested_schema() -> None:
    parameter = ParameterSchema(
        "value", "string", True, "Contradictory input", schema={"type": "integer"}
    )
    registry, manifest, tool = _case(
        {"type": "object", "properties": {"value": {"type": "integer"}}, "required": ["value"]},
        [parameter],
        _required_body,
    )
    assert await tool.ainvoke({"value": 4}) == 4
    publication = SmartCatalogueService(registry)._manifest_to_dict(manifest)
    assert publication["parameters"][0]["type"] == "string"
    verdict = ValidationResult(is_valid=True, errors=[], warnings=[])
    PlanValidator(registry)._validate_parameter_value(
        "value", 4, parameter, 0, manifest.name, verdict
    )
    assert verdict.errors
    assert native_contract_errors(registry, [manifest])


class _IntegerInput(BaseModel):
    value: int = Field(description="Published integer")


async def _string_body(value: str) -> str:
    """A detached input model cannot make this string body accept integers."""
    return value.upper()


async def test_custom_input_model_cannot_hide_a_contradictory_callable_annotation() -> None:
    registry, manifest, tool = _case(
        _IntegerInput, [replace(_parameter(type="integer"), required=True)], _string_body
    )
    with pytest.raises(AttributeError):
        await tool.ainvoke({"value": 4})
    assert native_contract_errors(registry, [manifest])


class _NestedValue(BaseModel):
    count: int = Field(description="Count", ge=1)


class _NestedInput(BaseModel):
    value: _NestedValue = Field(description="Nested public input")


async def _nested_body(value: _NestedValue) -> int:
    return value.count


async def test_nested_model_references_keep_their_actual_invocation_types() -> None:
    parameter = ParameterSchema(
        "value", "object", True, "Nested input", schema=_NestedValue.model_json_schema()
    )
    registry, manifest, tool = _case(_NestedInput, [parameter], _nested_body)
    assert await tool.ainvoke({"value": {"count": 4}}) == 4
    assert native_contract_errors(registry, [manifest]) == ()


class _DateInput(BaseModel):
    value: datetime = Field(description="Parsed timestamp")


async def test_json_compatible_datetime_wire_does_not_prove_string_python_transport() -> None:
    parameter = ParameterSchema(
        "value", "string", True, "Timestamp", schema={"type": "string", "format": "date-time"}
    )
    registry, manifest, tool = _case(_DateInput, [parameter], _string_body)
    with pytest.raises(AttributeError):
        await tool.ainvoke({"value": "2027-01-01T10:00:00Z"})
    assert native_contract_errors(registry, [manifest])


class _DateListInput(BaseModel):
    value: list[datetime] = Field(description="Parsed timestamps")


async def _string_list_body(value: list[str]) -> str:
    return value[0].upper()


async def _date_or_string_body(value: list[datetime | str]) -> int:
    return sum(isinstance(item, datetime) for item in value)


@pytest.mark.parametrize("compatible", [False, True])
async def test_nested_python_conversion_is_checked_and_compatible_unions_remain_usable(
    compatible: bool,
) -> None:
    parameter = ParameterSchema(
        "value",
        "array",
        True,
        "Timestamps",
        schema={"type": "array", "items": {"type": "string", "format": "date-time"}},
    )
    body = _date_or_string_body if compatible else _string_list_body
    registry, manifest, tool = _case(_DateListInput, [parameter], body)
    if compatible:
        assert await tool.ainvoke({"value": ["2027-01-01T10:00:00Z"]}) == 1
        assert native_contract_errors(registry, [manifest]) == ()
    else:
        with pytest.raises(AttributeError):
            await tool.ainvoke({"value": ["2027-01-01T10:00:00Z"]})
        assert any(
            "callable_python_type" in error
            for error in native_contract_errors(registry, [manifest])
        )


@pytest.mark.parametrize("container", [list, dict])
def test_untyped_target_annotation_accepts_values_but_cannot_certify_an_untyped_source(
    container: type,
) -> None:
    # Any is deliberately an inspected annotation value here, never a test variable's type.
    actual = list[str] if container is list else dict[str, str]
    expected = list[Any] if container is list else dict[str, Any]
    assert annotation_accepts(actual, expected)
    assert not annotation_accepts(expected, actual)
