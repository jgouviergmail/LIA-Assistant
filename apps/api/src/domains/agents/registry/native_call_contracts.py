"""Audit native publication and invocation compatibility without executing tools."""

from collections.abc import Iterable
from inspect import Parameter

from pydantic import AliasChoices, AliasPath, TypeAdapter
from pydantic.errors import PydanticInvalidForJsonSchema, PydanticSchemaGenerationError
from pydantic.fields import FieldInfo

from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.callable_annotations import annotation_accepts
from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.registry.schema_admission import admission_errors
from src.domains.agents.registry.semantic_callable_inventory import (
    NativeCallableContract,
    native_manifests,
    registered_native_callable,
)
from src.domains.agents.registry.semantic_role_projection import (
    native_role_schema,
    role_publication_errors,
)
from src.domains.agents.registry.semantic_schema_inventory import fingerprint, object_mapping
from src.domains.agents.registry.value_contracts import SemanticContractError


def _declared_schema(parameter: ParameterSchema) -> dict[str, object]:
    """Intersect both published type declarations, refusing explicit contradictions."""
    schema: dict[str, object] = dict(parameter.schema or {})
    if parameter.type == "any":
        return schema
    if "type" not in schema:
        schema["type"] = parameter.type
        return schema
    outer: dict[str, object] = {"type": parameter.type}
    nested = {"type": schema["type"]}
    if not admission_errors(nested, outer):
        return schema
    if admission_errors(outer, nested):
        raise SemanticContractError(f"Contradictory manifest type: {parameter.name}")
    return {**schema, "type": parameter.type}


def _parameter_schema(parameter: ParameterSchema) -> dict[str, object]:
    schema = _declared_schema(parameter)
    for constraint in parameter.constraints:
        key: str = constraint.kind
        if key in {"min_length", "max_length"}:
            prefix = "min" if key == "min_length" else "max"
            key = prefix + ("Items" if parameter.type == "array" else "Length")
        value: object = constraint.value
        if key in schema and fingerprint(schema[key]) != fingerprint(value):
            schema = {"allOf": [schema, {key: value}]}
        else:
            schema[key] = value
    return schema


def _alias_names(field: FieldInfo) -> set[str]:
    alias = field.validation_alias
    choices = alias.choices if isinstance(alias, AliasChoices) else [alias]
    names = set()
    for item in choices:
        if isinstance(item, str):
            names.add(item)
        elif isinstance(item, AliasPath) and len(item.path) == 1 and isinstance(item.path[0], str):
            names.add(item.path[0])
    return names


def _accepted_names(contract: NativeCallableContract) -> dict[str, set[str]]:
    if contract.input_model is None:
        return {
            name: {name} for name in object_mapping(contract.input_schema.get("properties", {}))
        }
    model = contract.input_model
    names: dict[str, set[str]] = {}
    for name, field in model.model_fields.items():
        aliases = (
            _alias_names(field) if model.model_config.get("validate_by_alias", True) else set()
        )
        by_name = model.model_config.get(
            "validate_by_name", model.model_config.get("populate_by_name", False)
        )
        accepted = aliases | ({name} if by_name or field.validation_alias is None else set())
        for spelling in accepted:
            names.setdefault(spelling, set()).add(name)
    return names


def _accepted_schema(contract: NativeCallableContract) -> dict[str, object]:
    schema = dict(contract.input_schema)
    hidden = contract.injected_fields | contract.framework_fields
    schema["properties"] = {
        name: value
        for name, value in object_mapping(schema.get("properties", {})).items()
        if name not in hidden
    }
    required = schema.get("required", [])
    schema["required"] = (
        [name for name in required if name not in hidden] if isinstance(required, list) else []
    )
    return schema


def _public_projection(
    contract: NativeCallableContract,
) -> tuple[dict[str, object], list[str]]:
    public = object_mapping(contract.public_schema.get("properties", {}))
    names = _accepted_names(contract)
    parameters = contract.signature.parameters
    variadic = any(item.kind is Parameter.VAR_KEYWORD for item in parameters.values())
    errors: list[str] = []
    projected: dict[str, object] = {}
    for spelling, value in public.items():
        fields = names.get(spelling, set())
        if len(fields) != 1:
            errors.append(f"{spelling}:alias")
            continue
        field = next(iter(fields))
        projected[field] = value
        parameter = parameters.get(field)
        if parameter is None and not variadic:
            errors.append(f"{spelling}:callable_parameter")
        elif parameter is not None:
            annotation = (
                contract.input_model.model_fields[field].annotation
                if contract.input_model is not None
                else Parameter.empty
            )
            errors.extend(
                _parameter_transport(
                    spelling, object_mapping(value), parameter, contract.public_schema, annotation
                )
            )
    required = contract.public_schema.get("required", [])
    source = (
        {
            **contract.public_schema,
            "properties": projected,
            "required": [
                next(iter(names[name]))
                for name in required
                if name in names and len(names[name]) == 1
            ],
        }
        if isinstance(required, list)
        else contract.public_schema
    )
    return source, errors


def _signature_errors(contract: NativeCallableContract, source: dict[str, object]) -> list[str]:
    public = object_mapping(contract.public_schema.get("properties", {}))
    projected = object_mapping(source.get("properties", {}))
    raw_required = source.get("required", [])
    required = raw_required if isinstance(raw_required, list) else []
    hidden = contract.injected_fields | contract.framework_fields
    errors = [f"{name}:injected_public" for name in public.keys() & hidden]
    for name, parameter in contract.signature.parameters.items():
        if parameter.default is Parameter.empty and parameter.kind not in {
            Parameter.VAR_POSITIONAL,
            Parameter.VAR_KEYWORD,
        }:
            if name not in hidden and name not in required:
                errors.append(f"{name}:callable_required")
    if contract.input_model is not None:
        errors.extend(
            f"{name}:default_factory"
            for name, field in contract.input_model.model_fields.items()
            if name in projected and field.default_factory is not None
        )
    return errors


def _transport_errors(contract: NativeCallableContract) -> list[str]:
    source, errors = _public_projection(contract)
    errors.extend(admission_errors(source, _accepted_schema(contract)))
    errors.extend(_signature_errors(contract, source))
    return errors


def _parameter_transport(
    name: str,
    schema: dict[str, object],
    parameter: Parameter,
    root: dict[str, object],
    model_annotation: object,
) -> list[str]:
    if parameter.kind is Parameter.POSITIONAL_ONLY:
        return [f"{name}:positional_only"]
    errors = _annotation_errors(name, schema, parameter, root, model_annotation)
    if "default" not in schema or parameter.default is Parameter.empty:
        return errors
    try:
        same = fingerprint(schema["default"]) == fingerprint(parameter.default)
    except TypeError, ValueError:
        return [*errors, f"{name}:callable_default_unrepresentable"]
    return errors if same else [*errors, f"{name}:callable_default"]


def _annotation_errors(
    name: str,
    schema: dict[str, object],
    parameter: Parameter,
    root: dict[str, object],
    model_annotation: object,
) -> list[str]:
    """Check an explicit body annotation without guessing an untyped body's intent."""
    if parameter.annotation is Parameter.empty:
        return []
    try:
        adapter = TypeAdapter[object](parameter.annotation)
        if adapter.core_schema["type"] == "any":
            return []
        accepted: dict[str, object] = adapter.json_schema()
    except PydanticInvalidForJsonSchema, PydanticSchemaGenerationError:
        return [f"{name}:callable_annotation_unrepresentable"]
    if model_annotation is not Parameter.empty and not annotation_accepts(
        model_annotation, parameter.annotation
    ):
        return [f"{name}:callable_python_type"]
    return [
        f"{error}:callable_annotation"
        for error in admission_errors(schema, accepted, path=name, published_root=root)
    ]


def _contract_errors(manifest: ToolManifest, contract: NativeCallableContract) -> list[str]:
    declared = {parameter.name: parameter for parameter in manifest.parameters}
    public = object_mapping(contract.public_schema.get("properties", {}))
    errors = [f"{name}:public_parameter" for name in declared.keys() ^ public.keys()]
    required = contract.public_schema.get("required", [])
    for name in declared.keys() & public.keys():
        parameter = declared[name]
        if isinstance(required, list) and name in required and not parameter.required:
            errors.append(f"{name}:required")
        errors.extend(
            admission_errors(
                _parameter_schema(parameter),
                public[name],
                path=name,
                accepted_root=contract.public_schema,
            )
        )
    errors.extend(_transport_errors(contract))
    return [f"{manifest.name}:input:{error}" for error in errors]


def native_contract_errors(
    registry: AgentRegistry, manifests: Iterable[ToolManifest]
) -> tuple[str, ...]:
    """Return structural publication/invocation incompatibilities, never payload values."""
    native = native_manifests(registry, manifests)
    dynamic = {item.name for item in registry.list_tool_manifests() if item.mcp_origin is not None}
    declared = {item.name for item in native}
    errors = [
        f"{name}:undeclared_callable"
        for name in set(registry.list_tool_instances()) - declared - dynamic
    ]
    for manifest in native:
        try:
            contract = registered_native_callable(registry, manifest.name)
            errors.extend(_contract_errors(manifest, contract))
            errors.extend(
                role_publication_errors(
                    manifest, native_role_schema(contract.public_schema, manifest)
                )
            )
        except SemanticContractError as exc:
            errors.append(f"{manifest.name}:invalid_contract:{exc}")
    return tuple(sorted(set(errors)))
