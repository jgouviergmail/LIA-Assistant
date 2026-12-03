"""Offline census of the public input schemas of native registered callables.

The caller supplies an isolated registry and its independent declarations; this
module changes no settings and performs no registration. Declared internal
primitives are included even when the planner does not offer them. Callable-only
legacy wrappers remain the separate G3 census; they cannot silently stand in for
a missing declared native callable here.

A callable publishes an optional parameter ``T | None`` as ``anyOf: [T, null]``.
Its null alternative is the parameter left out; its other alternative IS the
value the manifest declares as ``T``. The overlay therefore reads a nullable
wrapper's selected alternative, and every value beneath it, at the manifest's
position for that value. A union of two values keeps each alternative its own.
"""

import inspect
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import get_origin, get_type_hints

from langchain.tools import ToolRuntime
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, InjectedToolArg
from pydantic import BaseModel
from pydantic.json_schema import GenerateJsonSchema
from pydantic_core import CoreSchema

from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.semantic_field_inventory import SemanticField, manifest_fields
from src.domains.agents.registry.semantic_schema_inventory import (
    SchemaField,
    fingerprint,
    object_mapping,
    schema_fields,
)
from src.domains.agents.registry.value_contracts import SemanticContractError

_SEMANTIC_ANNOTATIONS = (
    "x-semantic-type",
    "x-semantic-disposition",
    "x-semantic-role",
)


def native_manifests(
    registry: AgentRegistry, manifests: Iterable[ToolManifest]
) -> tuple[ToolManifest, ...]:
    """Check static/runtime agreement, retaining non-offered internal declarations."""
    native: dict[str, ToolManifest] = {}
    for manifest in manifests:
        if manifest.mcp_origin is not None:
            continue
        previous = native.get(manifest.name)
        if previous is not None and previous != manifest:
            raise SemanticContractError(f"Conflicting native manifest: {manifest.name}")
        native[manifest.name] = manifest
    for manifest in registry.list_tool_manifests():
        if manifest.mcp_origin is not None:
            continue
        if native.get(manifest.name) != manifest:
            raise SemanticContractError(
                f"Uninventoried or conflicting native manifest: {manifest.name}"
            )
    return tuple(native[name] for name in sorted(native))


def _declared_inputs(
    manifests: Iterable[ToolManifest],
) -> dict[tuple[str, str, tuple[str, ...]], SchemaField]:
    """Index exact identities; an ambiguous declaration never grants a classification."""
    declarations: dict[tuple[str, str, tuple[str, ...]], SchemaField] = {}
    for row in manifest_fields(manifests):
        if row.direction != "input":
            continue
        key = (row.tool, row.field.path, row.field.branch)
        previous = declarations.get(key)
        if previous is not None and previous.fingerprint != row.field.fingerprint:
            raise SemanticContractError(
                f"Conflicting native input declaration: {row.tool}:{row.field.path}"
            )
        declarations[key] = row.field
    return declarations


@dataclass(frozen=True)
class NativeCallableContract:
    """The actual model classes and executable contract of one registered native tool."""

    name: str
    public_schema: dict[str, object]
    public_model: type[BaseModel] | None
    input_schema: dict[str, object]
    input_model: type[BaseModel] | None
    signature: inspect.Signature
    injected_fields: frozenset[str]
    framework_fields: frozenset[str]


class _InputSchema(GenerateJsonSchema):
    """Keep unschematizable runtime objects visible without inspecting their values."""

    def handle_invalid_for_json_schema(
        self, schema: CoreSchema, error_info: str
    ) -> dict[str, object]:
        return {"x-native-unrepresentable": True}


def _injected_field(annotation: object, metadata: list[object]) -> bool:
    origin = get_origin(annotation) or annotation
    if isinstance(origin, type) and issubclass(origin, ToolRuntime):
        return True
    return any(
        isinstance(item, InjectedToolArg)
        or (isinstance(item, type) and issubclass(item, InjectedToolArg))
        for item in metadata
    )


def _target_signature(tool: BaseTool) -> tuple[inspect.Signature, frozenset[str]]:
    target: object = getattr(tool, "coroutine", None) or getattr(tool, "func", None)
    if not callable(target):
        target = tool._arun
    signature = inspect.signature(target)
    # LangChain identifies RunnableConfig after removing Annotated metadata.
    hints: dict[str, object] = get_type_hints(inspect.unwrap(target))
    framework = frozenset(name for name, hint in hints.items() if hint is RunnableConfig)
    signature = signature.replace(
        parameters=[
            parameter.replace(annotation=hints.get(name, parameter.annotation))
            for name, parameter in signature.parameters.items()
        ]
    )
    return signature, framework


def inspect_native_callable(tool: BaseTool) -> NativeCallableContract:
    """Inspect a native tool without registration, model replacement or invocation.

    Public JSON and accepted field names are deliberately separate. Runtime-only
    arbitrary types stay represented until their proven injection is removed by
    the audit; an unrepresentable public value never becomes an open schema.
    """
    public: object = tool.tool_call_schema
    public_model = public if isinstance(public, type) and issubclass(public, BaseModel) else None
    public_schema = object_mapping(
        public_model.model_json_schema(mode="validation") if public_model is not None else public
    )
    full: object = (
        tool.args_schema if isinstance(tool.args_schema, dict) else tool.get_input_schema()
    )
    input_model = full if isinstance(full, type) and issubclass(full, BaseModel) else None
    input_schema = object_mapping(
        input_model.model_json_schema(
            mode="validation", by_alias=False, schema_generator=_InputSchema
        )
        if input_model is not None
        else full
    )
    injected = set(tool._injected_args_keys)
    if input_model is not None:
        injected.update(
            name
            for name, field in input_model.model_fields.items()
            if _injected_field(field.annotation, field.metadata)
        )
    signature, framework = _target_signature(tool)
    return NativeCallableContract(
        tool.name,
        public_schema,
        public_model,
        input_schema,
        input_model,
        signature,
        frozenset(injected),
        framework,
    )


def registered_native_callable(registry: AgentRegistry, name: str) -> NativeCallableContract:
    """Read the registered instance, refusing a missing or mismatched identity."""
    tool: object = registry.get_tool_instance(name)
    if not isinstance(tool, BaseTool) or tool.name != name:
        raise SemanticContractError(f"Missing or invalid native callable: {name}")
    try:
        return inspect_native_callable(tool)
    except SemanticContractError:
        raise
    except (TypeError, ValueError, NameError) as error:
        raise SemanticContractError(f"Invalid native callable contract: {name}") from error


@dataclass(frozen=True)
class _Selection:
    """The alternative a nullable wrapper selects: its branch name and its value type."""

    path: str
    owner: tuple[str, ...]
    name: str
    value_type: object


def _nullable_wrapper(contract: dict[str, object]) -> bool:
    """``anyOf``/``oneOf`` of exactly one value and ``null``, and no other composition."""
    compositions = [key for key in ("allOf", "anyOf", "oneOf") if key in contract]
    if len(compositions) != 1 or compositions[0] == "allOf":
        return False
    members = contract[compositions[0]]
    if not isinstance(members, list) or len(members) != 2:
        return False
    nulls = [m for m in members if isinstance(m, dict) and m.get("type") == "null"]
    return len(nulls) == 1


def _nullable_selections(
    fields: Sequence[SchemaField],
) -> dict[tuple[str, tuple[str, ...]], _Selection]:
    """Index each nullable wrapper's non-null alternative by the wrapper's own position."""
    alternatives: dict[tuple[str, tuple[str, ...]], list[SchemaField]] = {}
    for field in fields:
        if field.branch and field.branch[-1].startswith(("anyOf:", "oneOf:")):
            alternatives.setdefault((field.path, field.branch[:-1]), []).append(field)
    selections: dict[tuple[str, tuple[str, ...]], _Selection] = {}
    for field in fields:
        if not _nullable_wrapper(field.contract):
            continue
        members = alternatives.get((field.path, field.branch), [])
        values = [member for member in members if member.contract.get("type") != "null"]
        if len(members) == 2 and len(values) == 1:
            value = values[0]
            selections[(field.path, field.branch)] = _Selection(
                field.path, field.branch, value.branch[-1], value.contract.get("type")
            )
    return selections


def _beneath(path: str, owner: str) -> bool:
    """Whether ``path`` is ``owner`` itself or a value inside it."""
    return path == owner or path.startswith((owner + ".", owner + "["))


def _declared_branch(
    field: SchemaField, selections: dict[tuple[str, tuple[str, ...]], _Selection]
) -> tuple[str, ...]:
    """The branch a manifest spells for this value: nullable selections removed."""
    kept: list[str] = []
    for index, name in enumerate(field.branch):
        owner = field.branch[:index]
        selected = any(
            selection.name == name and _beneath(field.path, selection.path)
            for (_, branch), selection in selections.items()
            if branch == owner
        )
        if not selected:
            kept.append(name)
    return tuple(kept)


def _value_type(
    field: SchemaField, selections: dict[tuple[str, tuple[str, ...]], _Selection]
) -> object:
    """A position's JSON type; a nullable wrapper's is the type of the value it selects."""
    selection = selections.get((field.path, field.branch))
    return field.contract.get("type") if selection is None else selection.value_type


def _annotated_field(
    tool_name: str,
    field: SchemaField,
    declaration: SchemaField | None,
    value_type: object,
) -> SchemaField:
    """Overlay semantics only at the declared path and branch, retaining public constraints."""
    combined = dict(field.contract)
    if (
        declaration is not None
        and value_type is not None
        and value_type == declaration.contract.get("type")
    ):
        for key in _SEMANTIC_ANNOTATIONS:
            if key not in declaration.contract:
                continue
            value = declaration.contract[key]
            if key in combined and fingerprint(combined[key]) != fingerprint(value):
                raise SemanticContractError(
                    f"Conflicting callable annotations: {tool_name}:{field.path}"
                )
            combined.setdefault(key, value)
    return SchemaField(field.path, field.branch, combined, field.ancestry)


def collect_callable_fields(
    registry: AgentRegistry,
    manifests: Iterable[ToolManifest],
) -> tuple[SemanticField, ...]:
    """Read public schemas independently of internal application operation models.

    Args:
        registry: Isolated registry initialized by the audit caller or test.
        manifests: Independent native declarations from the static census.

    Returns:
        Public callable-input positions, including actual aliases, defaults and bounds.

    Raises:
        SemanticContractError: A declaration has no matching callable or conflicts
            with the registered manifest/public semantic annotations.
    """
    native = native_manifests(registry, manifests)
    declarations = _declared_inputs(native)
    rows: list[SemanticField] = []
    for manifest in native:
        try:
            fields = schema_fields(
                registered_native_callable(registry, manifest.name).public_schema
            )
        except SemanticContractError as error:
            raise SemanticContractError(f"{manifest.name}:input:callable_input: {error}") from error
        selections = _nullable_selections(fields)
        for field in fields:
            declaration = declarations.get(
                (manifest.name, field.path, field.branch)
            ) or declarations.get((manifest.name, field.path, _declared_branch(field, selections)))
            rows.append(
                SemanticField(
                    manifest.name,
                    "input",
                    "callable_input",
                    _annotated_field(
                        manifest.name, field, declaration, _value_type(field, selections)
                    ),
                )
            )
    return tuple(rows)
