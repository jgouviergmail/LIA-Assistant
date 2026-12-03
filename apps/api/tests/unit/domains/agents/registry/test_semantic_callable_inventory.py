"""The native census reads what gated tool callers are actually offered."""

import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Annotated

import pytest
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolArg, StructuredTool
from pydantic import BaseModel, Field

from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import (
    CostProfile,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.semantic_callable_inventory import collect_callable_fields
from src.domains.agents.registry.semantic_field_inventory import SemanticField, semantic_debt
from src.domains.agents.registry.value_contracts import SemanticContractError, SemanticDisposition
from src.domains.agents.tools.tool_registry import _install_effect_gate

pytestmark = pytest.mark.unit


async def _body(**arguments: object) -> dict[str, object]:
    """The inventory must never invoke this body."""
    raise AssertionError("An inventory cannot execute the tool")


def _manifest(name: str = "get_inventory_fixture_tool") -> ToolManifest:
    return ToolManifest(
        name=name,
        agent="query_agent",
        description="Callable inventory fixture",
        parameters=[],
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
        mutation_policy="read",
    )


def _registry(
    manifest: ToolManifest, schema: type[BaseModel] | dict[str, object], *, offered: bool = True
) -> AgentRegistry:
    registry = AgentRegistry()
    if offered:
        registry.register_tool_manifest(manifest)
    tool = StructuredTool.from_function(
        coroutine=_body, name=manifest.name, description=manifest.description, args_schema=schema
    )
    _install_effect_gate(tool)
    registry.register_tool_instance(manifest.name, tool)
    return registry


class _PublicInput(BaseModel):
    limit: int = Field(default=3, ge=1, le=10, alias="pageSize", description="Public bounded size")
    runtime: Annotated[str, InjectedToolArg] = Field(description="Server-injected runtime")


def test_gated_public_schema_keeps_actual_names_defaults_bounds_and_excludes_injection() -> None:
    manifest = _manifest()
    manifest.parameters = [
        ParameterSchema(
            "pageSize", "integer", False, "Model alias", semantic_type="QuantitativeValue"
        )
    ]
    assert "pageSize" in _PublicInput.model_json_schema()["properties"]
    rows = collect_callable_fields(_registry(manifest, _PublicInput), [manifest])
    # LangChain reconstructs this public model without the input model's alias.
    # The census follows the offered schema, never substitutes the internal one.
    assert {row.field.path for row in rows} == {"limit"}
    assert {row.phase for row in rows} == {"callable_input"}
    field = rows[0].field
    assert field.contract["default"] == 3
    assert field.contract["minimum"] == 1
    assert field.contract["maximum"] == 10
    assert not field.classified, "an internal alias must not annotate another public name"


def test_a_public_dictionary_alias_is_preserved_without_stripping_its_path() -> None:
    manifest = _manifest()
    manifest.parameters = [
        ParameterSchema(
            "limit", "integer", False, "Internal name", semantic_type="QuantitativeValue"
        )
    ]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"pageSize": {"type": "integer", "default": 3}},
    }
    rows = collect_callable_fields(_registry(manifest, schema), [manifest])
    assert {row.field.path for row in rows} == {"pageSize"}
    assert not rows[0].field.classified


async def _injected_body(
    query: str, runtime: Annotated[str, InjectedToolArg], config: RunnableConfig
) -> str:
    """Accept public query and framework-only arguments without executing."""
    raise AssertionError("An inventory cannot execute the tool")


def test_real_inferred_wrapper_drops_config_and_injected_runtime() -> None:
    manifest = _manifest()
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    tool = StructuredTool.from_function(coroutine=_injected_body, name=manifest.name)
    _install_effect_gate(tool)
    registry.register_tool_instance(manifest.name, tool)
    rows = collect_callable_fields(registry, [manifest])
    assert {row.field.path for row in rows} == {"query"}


def _json_schema(default: int = 3) -> dict[str, object]:
    return {
        "type": "object",
        "properties": {"limit": {"type": "integer", "default": default, "minimum": 1}},
        "required": [],
    }


def test_dictionary_schema_and_default_drift_enter_the_frozen_debt() -> None:
    manifest = _manifest()
    before = collect_callable_fields(_registry(manifest, _json_schema()), [manifest])
    after = collect_callable_fields(_registry(manifest, _json_schema(4)), [manifest])
    assert len(before) == len(after) == 1
    assert semantic_debt(before).keys() == semantic_debt(after).keys()
    assert semantic_debt(before) != semantic_debt(after)


def test_overlay_requires_exact_tool_path_and_branch_without_parent_inheritance() -> None:
    manifest = _manifest()
    manifest.parameters = [
        ParameterSchema("address", "string", False, "Exact leaf", semantic_type="email_address"),
        ParameterSchema("payload", "object", False, "Parent", semantic_type="Text"),
    ]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {
            "address": {"type": "string"},
            "payload": {"type": "object", "properties": {"address": {"type": "string"}}},
            "other": {"anyOf": [{"type": "string"}, {"type": "integer"}]},
        },
    }
    rows = collect_callable_fields(_registry(manifest, schema), [manifest])
    direct = next(row for row in rows if row.field.path == "address")
    nested = next(row for row in rows if row.field.path == "payload.address")
    assert direct.field.semantic_type == "email_address"
    assert not nested.field.classified
    assert all(not row.field.classified for row in rows if row.field.path == "other")


def test_an_unannotated_union_branch_cannot_borrow_its_siblings_annotation() -> None:
    manifest = _manifest()
    manifest.parameters = [
        ParameterSchema(
            "target",
            "any",
            False,
            "Alternative",
            schema={
                "anyOf": [
                    {"type": "string", "x-semantic-type": "email_address"},
                    {"type": "integer"},
                ]
            },
        )
    ]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"target": {"anyOf": [{"type": "integer"}, {"type": "string"}]}},
    }
    rows = collect_callable_fields(_registry(manifest, schema), [manifest])
    string = next(row for row in rows if row.field.contract.get("type") == "string")
    integer = next(row for row in rows if row.field.contract.get("type") == "integer")
    assert string.field.semantic_type == "email_address"
    assert not integer.field.classified


def _optional(value: dict[str, object]) -> dict[str, object]:
    """What a callable publishes for ``T | None``: the value, or nothing."""
    return {"anyOf": [value, {"type": "null"}], "default": None}


def _paths(rows: tuple[SemanticField, ...], path: str) -> list[SemanticField]:
    return [row for row in rows if row.field.path == path]


def test_an_optional_value_is_the_declared_value_or_nothing() -> None:
    manifest = _manifest()
    manifest.parameters = [
        ParameterSchema("message_id", "string", False, "One mail", semantic_type="message_id"),
        ParameterSchema(
            "limit",
            "integer",
            False,
            "Bound",
            semantic_disposition=SemanticDisposition("control", "Bounds the read"),
        ),
    ]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {
            "message_id": _optional({"type": "string"}),
            "limit": _optional({"type": "integer"}),
        },
    }
    rows = collect_callable_fields(_registry(manifest, schema), [manifest])
    message = _paths(rows, "message_id")
    assert len(message) == 3
    assert all(row.field.classified for row in rows)
    assert {row.field.semantic_type for row in message} == {"message_id", None}
    assert semantic_debt(rows) == {}


def test_an_optional_list_lends_its_items_their_declared_meaning() -> None:
    manifest = _manifest()
    items: dict[str, object] = {"type": "string", "x-semantic-type": "message_id"}
    manifest.parameters = [
        ParameterSchema(
            "message_ids",
            "array",
            False,
            "Mails",
            schema={"type": "array", "items": items},
            semantic_type="message_id",
        )
    ]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"message_ids": _optional({"type": "array", "items": {"type": "string"}})},
    }
    rows = collect_callable_fields(_registry(manifest, schema), [manifest])
    (item,) = _paths(rows, "message_ids[]")
    assert item.field.semantic_type == "message_id"
    assert semantic_debt(rows) == {}


def test_an_optional_value_of_another_shape_borrows_nothing() -> None:
    manifest = _manifest()
    manifest.parameters = [
        ParameterSchema("value", "string", False, "Declared text", semantic_type="email_address")
    ]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"value": _optional({"type": "integer"})},
    }
    rows = collect_callable_fields(_registry(manifest, schema), [manifest])
    assert [row.field.classified for row in _paths(rows, "value")].count(False) == 2


def test_an_optional_object_never_lends_its_meaning_to_its_properties() -> None:
    manifest = _manifest()
    manifest.parameters = [
        ParameterSchema("payload", "object", False, "Parent", semantic_type="Text")
    ]
    nested: dict[str, object] = {
        "type": "object",
        "properties": {"address": {"type": "string"}},
    }
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"payload": _optional(nested)},
    }
    rows = collect_callable_fields(_registry(manifest, schema), [manifest])
    assert all(row.field.classified for row in _paths(rows, "payload"))
    assert not any(row.field.classified for row in _paths(rows, "payload.address"))


def test_a_union_beside_null_keeps_each_alternative_its_own() -> None:
    manifest = _manifest()
    manifest.parameters = [
        ParameterSchema("target", "string", False, "Declared", semantic_type="email_address")
    ]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {
            "target": {"anyOf": [{"type": "string"}, {"type": "integer"}, {"type": "null"}]}
        },
    }
    rows = collect_callable_fields(_registry(manifest, schema), [manifest])
    assert not any(
        row.field.classified
        for row in _paths(rows, "target")
        if row.field.contract.get("type") != "null"
    )


def test_an_optional_value_still_refuses_a_conflicting_meaning_of_its_own() -> None:
    manifest = _manifest()
    manifest.parameters = [ParameterSchema("id", "string", False, "ID", semantic_type="contact_id")]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"id": _optional({"type": "string", "x-semantic-type": "event_id"})},
    }
    with pytest.raises(SemanticContractError, match="Conflicting"):
        collect_callable_fields(_registry(manifest, schema), [manifest])


def test_conflicting_exact_semantic_annotations_are_rejected() -> None:
    manifest = _manifest()
    manifest.parameters = [ParameterSchema("id", "string", True, "ID", semantic_type="contact_id")]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"id": {"type": "string", "x-semantic-type": "event_id"}},
    }
    with pytest.raises(SemanticContractError, match="Conflicting"):
        collect_callable_fields(_registry(manifest, schema), [manifest])


def test_same_name_with_incompatible_value_shape_does_not_borrow_semantics() -> None:
    manifest = _manifest()
    manifest.parameters = [
        ParameterSchema("value", "string", True, "Declared text", semantic_type="email_address")
    ]
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"value": {"type": "integer"}},
    }
    rows = collect_callable_fields(_registry(manifest, schema), [manifest])
    assert len(rows) == 1
    assert not rows[0].field.classified


def test_identical_paths_on_another_tool_never_transfer_semantics() -> None:
    first = _manifest("get_first_inventory_tool")
    first.parameters = [
        ParameterSchema("limit", "integer", False, "Classified", semantic_type="QuantitativeValue")
    ]
    other = _manifest("get_other_inventory_tool")
    registry = _registry(first, _json_schema())
    other_registry = _registry(other, _json_schema())
    registry.register_tool_manifest(other)
    registry.register_tool_instance(other.name, other_registry.get_tool_instance(other.name))
    rows = collect_callable_fields(registry, [first, other])
    assert next(row for row in rows if row.tool == first.name).field.classified
    assert not next(row for row in rows if row.tool == other.name).field.classified


def test_declared_internal_primitive_with_a_registered_instance_is_inventoried() -> None:
    manifest = _manifest("browser_inventory_primitive")
    rows = collect_callable_fields(_registry(manifest, _json_schema(), offered=False), [manifest])
    assert len(rows) == 1
    assert rows[0].tool == manifest.name


@pytest.mark.parametrize("invalid", [None, object()])
def test_missing_or_non_tool_native_instance_is_never_silently_omitted(invalid: object) -> None:
    manifest = _manifest()
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    if invalid is not None:
        registry.register_tool_instance(manifest.name, invalid)
    with pytest.raises(SemanticContractError, match=manifest.name):
        collect_callable_fields(registry, [manifest])


def test_a_registered_manifest_absent_from_static_inventory_is_not_silently_ignored() -> None:
    manifest = _manifest()
    with pytest.raises(SemanticContractError, match=manifest.name):
        collect_callable_fields(_registry(manifest, _json_schema()), [])


def test_an_invalid_public_schema_names_the_tool_and_phase_without_dumping_input() -> None:
    manifest = _manifest()
    schema: dict[str, object] = {
        "type": "object",
        "properties": {"id": {"$ref": "https://example.invalid/schema"}},
    }
    with pytest.raises(
        SemanticContractError, match=manifest.name + ":input:callable_input"
    ) as error:
        collect_callable_fields(_registry(manifest, schema), [manifest])
    assert "https://" not in str(error.value)


def test_request_scoped_mcp_schema_is_outside_the_native_census() -> None:
    manifest = replace(_manifest(), mcp_origin="user", mcp_server_key="unqueried-server")
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    assert collect_callable_fields(registry, [manifest]) == ()


def test_all_optional_callables_and_internal_primitives_exist_in_a_fresh_offline_process() -> None:
    """Code-default diagnostics starts off; import ordering cannot depend on earlier tests."""
    code = "\n".join(
        [
            "from scripts.audit.semantic_bootstrap import canonicalize_settings, native_registry",
            "canonicalize_settings()",
            "from src.domains.agents.registry.semantic_callable_inventory import collect_callable_fields",
            "from src.domains.agents.registry.semantic_inventory import collect_static_manifests",
            "from src.core.constants import DIAGNOSTICS_AGENT_NAME",
            "registry = native_registry()",
            "declared = collect_static_manifests()",
            "instances = set(registry.list_tool_instances())",
            "assert {m.name for m in declared} <= instances",
            "offered = {m.name for m in registry.list_tool_manifests()}",
            "internal = {m.name for m in declared} - offered",
            "assert internal and internal <= instances",
            "diagnostics = {m.name for m in declared if m.agent == DIAGNOSTICS_AGENT_NAME}",
            "assert diagnostics and diagnostics <= instances",
            "rows = collect_callable_fields(registry, declared)",
            "assert rows and any(row.tool in internal for row in rows)",
            "assert all(row.phase == 'callable_input' for row in rows)",
        ]
    )
    process = subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=Path(__file__).resolve().parents[7],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    assert not process.stderr
