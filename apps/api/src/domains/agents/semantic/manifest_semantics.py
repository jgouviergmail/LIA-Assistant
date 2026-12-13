"""Read semantic annotations without confusing object leaves with whole values."""

import json
from collections.abc import Iterator
from dataclasses import dataclass, replace

from src.core.context import (
    get_request_tool_manifests,
    request_tool_manifests_ctx,
    user_mcp_tools_ctx,
)
from src.domains.agents import registry as registry_module
from src.domains.agents.registry.catalogue import (
    OutputFieldSchema,
    ParameterSchema,
    ToolManifest,
    ToolManifestNotFound,
)
from src.domains.agents.registry.request_tool_identity import offered_manifest_named
from src.domains.agents.registry.semantic_schema_inventory import (
    SchemaField,
    object_mapping,
    property_path,
    with_semantic_annotations,
)
from src.domains.agents.registry.value_contracts import (
    SemanticContractError,
    SemanticFieldRole,
    semantic_role_dict,
    semantic_role_from_value,
)
from src.domains.agents.semantic.schema_paths import (
    JSON_TYPES,
    SchemaBudget,
    resolve_local_schema,
    schema_condition_matches,
    schema_json_types,
    schema_shape_matches,
)

_MISSING = object()


@dataclass(frozen=True)
class SemanticParameterLeaf:
    """A semantic consumer at its exact argument path and applicable branch."""

    path: str
    parameter: ParameterSchema
    branch: tuple[str, ...] = ()


def _conjuncts(schema: object) -> list[dict[str, object]]:
    if schema is False:
        return [{"not": True}]
    if schema is True:
        return [{}]
    source = object_mapping(schema)
    result = [{key: value for key, value in source.items() if key != "allOf"}]
    members = source.get("allOf", [])
    if not isinstance(members, list):
        raise SemanticContractError("A schema conjunction must be a list")
    for child in members:
        result.extend(_conjuncts(child))
    return [part for part in result if part] or [{}]


def _joined(parts: list[dict[str, object]]) -> dict[str, object]:
    return parts[0] if len(parts) == 1 else {"allOf": parts}


def _metadata(parts: list[dict[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for part in parts:
        result = with_semantic_annotations(
            result, {key: value for key, value in part.items() if key.startswith("x-semantic-")}
        )
    return result


def _type_name(parts: list[dict[str, object]]) -> str:
    possibilities = schema_json_types(_joined(parts))
    if possibilities == {"integer", "number"}:
        return "number"
    return next(iter(possibilities)) if len(possibilities) == 1 else "any"


def semantic_parameter_leaf(
    parent: ParameterSchema,
    path: str,
    schema: dict[str, object],
    *,
    required: bool = False,
    branch: tuple[str, ...] = (),
) -> SemanticParameterLeaf:
    """Interpret annotations at this value only, never inheriting its container's role."""
    parts = _conjuncts(schema)
    metadata = _metadata(parts)
    field = SchemaField(path, branch, metadata, ())
    parameter = ParameterSchema(
        path,
        _type_name(parts),
        required,
        parent.description,
        constraints=list(parent.constraints) if path == parent.name else [],
        schema=schema,
        semantic_type=field.semantic_type,
        semantic_role=semantic_role_from_value(metadata.get("x-semantic-role")),
        semantic_disposition=field.disposition,
    )
    return SemanticParameterLeaf(path, parameter, branch)


def _parameter_schema(parameter: ParameterSchema) -> dict[str, object]:
    schema: dict[str, object] = dict(parameter.schema or {"type": parameter.type})
    if parameter.type in JSON_TYPES and schema_json_types(schema) == JSON_TYPES:
        schema = {**schema, "type": parameter.type}
    annotations: dict[str, object] = {}
    if parameter.semantic_type:
        annotations["x-semantic-type"] = parameter.semantic_type
    if parameter.semantic_role is not None:
        # The published wire form (``semantic_role_dict``): the one a nested schema and
        # the callable projection carry, so a role read back and re-annotated confirms
        # itself instead of conflicting with its own other spelling.
        annotations["x-semantic-role"] = semantic_role_dict(parameter.semantic_role)
    return with_semantic_annotations(schema, annotations)


def parameter_semantic_leaves(
    parameter: ParameterSchema,
    value: object = _MISSING,
    *,
    partial: bool = False,
) -> tuple[SemanticParameterLeaf, ...]:
    """Read consumer leaves, keeping only shared meanings in unresolved unions.

    A supplied value selects branches by exact shape and discriminants. Missing
    values are distinct from JSON null. Actual arrays use concrete indices;
    absent arrays retain ordered prefix positions and a wildcard tail.
    """
    schema = resolve_local_schema(_parameter_schema(parameter))
    walker = _LeafWalker(parameter, partial, SchemaBudget())
    return tuple(walker.walk(_conjuncts(schema), parameter.name, value, parameter.required, (), 0))


@dataclass
class _LeafWalker:
    parent: ParameterSchema
    partial: bool
    budget: SchemaBudget

    def walk(
        self,
        parts: list[dict[str, object]],
        path: str,
        value: object,
        required: bool,
        branch: tuple[str, ...],
        depth: int,
    ) -> list[SemanticParameterLeaf]:
        self.budget.visit(depth)
        if any(part.get("not") is True for part in parts):
            return []
        for index, part in enumerate(parts):
            if "if" in part:
                return self.conditional(parts, index, path, value, required, branch, depth)
            for keyword in ("anyOf", "oneOf"):
                if isinstance(part.get(keyword), list):
                    return self.alternatives(
                        parts, index, keyword, path, value, required, branch, depth
                    )
        leaf = semantic_parameter_leaf(
            self.parent, path, _joined(parts), required=required, branch=branch
        )
        rows = [leaf] if leaf.parameter.semantic_type or leaf.parameter.semantic_role else []
        rows.extend(self.properties(parts, path, value, required, branch, depth))
        rows.extend(self.items(parts, path, value, required, branch, depth))
        return rows

    def conditional(
        self,
        parts: list[dict[str, object]],
        index: int,
        path: str,
        value: object,
        required: bool,
        branch: tuple[str, ...],
        depth: int,
    ) -> list[SemanticParameterLeaf]:
        part = parts[index]
        verdict = (
            None
            if value is _MISSING
            else schema_condition_matches(part["if"], value, partial=self.partial)
        )
        keywords = ("then", "else") if verdict is None else ("then" if verdict else "else",)
        common = [
            *parts[:index],
            {key: item for key, item in part.items() if key not in {"if", "then", "else"}},
            *parts[index + 1 :],
        ]
        choices = [
            self.walk(
                [*common, *_conjuncts(part.get(key, True))],
                path,
                value,
                required,
                (*branch, key),
                depth + 1,
            )
            for key in keywords
        ]
        return _common_leaves(choices, branch)

    def alternatives(
        self,
        parts: list[dict[str, object]],
        index: int,
        keyword: str,
        path: str,
        value: object,
        required: bool,
        branch: tuple[str, ...],
        depth: int,
    ) -> list[SemanticParameterLeaf]:
        alternatives = parts[index][keyword]
        assert isinstance(alternatives, list)
        common = [
            *parts[:index],
            {key: item for key, item in parts[index].items() if key != keyword},
            *parts[index + 1 :],
        ]
        candidates = [
            (i, child)
            for i, child in enumerate(alternatives)
            if (value is _MISSING or schema_shape_matches(child, value, partial=self.partial))
            and schema_json_types(_joined([*common, *_conjuncts(child)]))
        ]
        nullable = value is _MISSING and any(_null_schema(child) for _, child in candidates)
        choices = [
            self.walk(
                [*common, *_conjuncts(child)],
                path,
                value,
                required and not nullable,
                (*branch, f"{keyword}:{i}"),
                depth + 1,
            )
            for i, child in candidates
            if not (value is _MISSING and _null_schema(child))
        ]
        return _common_leaves(choices, branch)

    def properties(
        self,
        parts: list[dict[str, object]],
        path: str,
        value: object,
        required: bool,
        branch: tuple[str, ...],
        depth: int,
    ) -> list[SemanticParameterLeaf]:
        if value is not _MISSING and not isinstance(value, dict):
            return []
        children: dict[str, list[dict[str, object]]] = {}
        names: set[str] = set()
        for part in parts:
            declared = part.get("required", [])
            if isinstance(declared, list):
                names.update(name for name in declared if isinstance(name, str))
            properties = part.get("properties", {})
            for name, child in object_mapping(properties).items():
                children.setdefault(name, []).extend(_conjuncts(child))
        for name in _forbidden_properties(parts):
            children.pop(name, None)
        result: list[SemanticParameterLeaf] = []
        for name, schemas in children.items():
            child_value = value.get(name, _MISSING) if isinstance(value, dict) else _MISSING
            child_path = property_path(path, name)
            result.extend(
                self.walk(
                    schemas, child_path, child_value, required and name in names, branch, depth + 1
                )
            )
        return result

    def items(
        self,
        parts: list[dict[str, object]],
        path: str,
        value: object,
        required: bool,
        branch: tuple[str, ...],
        depth: int,
    ) -> list[SemanticParameterLeaf]:
        if value is not _MISSING and not isinstance(value, list):
            return []
        width, minimum, positions = _array_positions(parts, value)
        rows: list[SemanticParameterLeaf] = []
        for position in positions:
            schemas = _item_schemas(parts, position)
            if not schemas:
                continue
            suffix = "[]" if position is None else f"[{position}]"
            item_value = (
                value[position] if isinstance(value, list) and position is not None else _MISSING
            )
            guaranteed = minimum > (width if position is None else position)
            rows.extend(
                self.walk(
                    schemas, path + suffix, item_value, required and guaranteed, branch, depth + 1
                )
            )
        return rows


def _forbidden_properties(parts: list[dict[str, object]]) -> set[str]:
    """A negated singleton presence rule forbids exactly that property."""
    result: set[str] = set()
    for part in parts:
        negation = part.get("not")
        if not isinstance(negation, dict) or set(negation) != {"required"}:
            continue
        names = negation["required"]
        if isinstance(names, list) and len(names) == 1 and isinstance(names[0], str):
            result.add(names[0])
    return result


def _null_schema(schema: object) -> bool:
    return schema_json_types(schema) == {"null"}


def _array_positions(
    parts: list[dict[str, object]],
    value: object,
) -> tuple[int, int, list[int | None]]:
    prefixes = [part.get("prefixItems", []) for part in parts]
    width = max((len(items) for items in prefixes if isinstance(items, list)), default=0)
    minimum = max((item for part in parts if type(item := part.get("minItems")) is int), default=0)
    if isinstance(value, list):
        return width, minimum, list(range(len(value)))
    positions: list[int | None] = list(range(width))
    if any("items" in part for part in parts):
        positions.append(None)
    return width, minimum, positions


def _item_schemas(parts: list[dict[str, object]], position: int | None) -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for part in parts:
        prefixes = part.get("prefixItems", [])
        if position is not None and isinstance(prefixes, list) and position < len(prefixes):
            result.extend(_conjuncts(prefixes[position]))
        elif "items" in part:
            result.extend(_conjuncts(part["items"]))
    return result


def _leaf_identity(
    leaf: SemanticParameterLeaf,
) -> tuple[str, frozenset[str], str | None, SemanticFieldRole | None]:
    parameter = leaf.parameter
    return (
        leaf.path,
        schema_json_types(parameter.schema or {}),
        parameter.semantic_type,
        parameter.semantic_role,
    )


def _common_leaves(
    choices: list[list[SemanticParameterLeaf]],
    branch: tuple[str, ...],
) -> list[SemanticParameterLeaf]:
    if not choices:
        return []
    if len(choices) == 1:
        return choices[0]
    indexes = [{_leaf_identity(leaf): leaf for leaf in leaves} for leaves in choices]
    result: list[SemanticParameterLeaf] = []
    for identity, leaf in indexes[0].items():
        if all(identity in index for index in indexes[1:]):
            peers = [index[identity].parameter for index in indexes]
            parameter = replace(
                leaf.parameter,
                required=all(peer.required for peer in peers),
                schema={"anyOf": [peer.schema for peer in peers]},
            )
            result.append(SemanticParameterLeaf(leaf.path, parameter, branch))
    return result


def available_manifests() -> list[ToolManifest]:
    """The request owns availability; only diagnostics may use the global fallback."""
    if request_tool_manifests_ctx.get() is not None:
        manifests: list[ToolManifest] = get_request_tool_manifests()
    else:
        manifests = registry_module.get_global_registry().list_tool_manifests()
    return manifests


def available_manifest(tool_name: str) -> ToolManifest | None:
    """Find an available native or account MCP contract, never resurrect a disabled tool."""
    if request_tool_manifests_ctx.get() is not None:
        manifest: ToolManifest | None
        manifest, _ = offered_manifest_named(
            tool_name, available_manifests(), user_mcp_tools_ctx.get()
        )
        return manifest
    try:
        return registry_module.get_global_registry().get_tool_manifest(tool_name)
    except ToolManifestNotFound:
        return None


def iter_schema_semantic_types(schema: object) -> Iterator[str]:
    """Read guaranteed path-specific meanings from a schema's possible values."""
    if schema is None:
        return
    parameter = ParameterSchema(
        "value", "any", False, "Schema value", schema=object_mapping(schema)
    )
    for leaf in parameter_semantic_leaves(parameter):
        if leaf.parameter.semantic_type:
            yield leaf.parameter.semantic_type


def parameter_semantic_types(parameter: ParameterSchema) -> set[str]:
    """Types consumed by real leaves, without cross-path union intersections."""
    result: set[str] = set()
    for leaf in parameter_semantic_leaves(parameter):
        if leaf.parameter.semantic_type:
            result.add(leaf.parameter.semantic_type)
        if leaf.parameter.semantic_role:
            result.update(leaf.parameter.semantic_role.accepted_types)
    return result


def required_parameter_semantic_types(parameter: ParameterSchema) -> set[str]:
    """Guaranteed semantic prerequisites, including array minimum cardinality."""
    return {
        leaf.parameter.semantic_type
        for leaf in parameter_semantic_leaves(parameter)
        if leaf.parameter.required and leaf.parameter.semantic_type
    }


def required_parameter_type_options(parameter: ParameterSchema) -> tuple[frozenset[str], ...]:
    """Each required leaf needs one admitted type, never every alternative at once."""
    result: list[frozenset[str]] = []
    for leaf in parameter_semantic_leaves(parameter):
        param = leaf.parameter
        if param.required and param.semantic_type:
            accepted = param.semantic_role.accepted_types if param.semantic_role else ()
            option = frozenset({param.semantic_type, *accepted})
            if option not in result:
                result.append(option)
    return tuple(result)


def _compatible_reference_shape(source: str, target: str | None) -> bool:
    """Only identity and the JSON integer subset of number are proven."""
    if target is None or target == "any":
        return True
    return source == target or (source == "integer" and target == "number")


def output_reference_path(
    output: OutputFieldSchema,
    parameter: ParameterSchema | None = None,
) -> str | None:
    """Select declared fields without coercing whole containers to scalar values."""
    target_type = parameter.type if parameter is not None else None
    if not _compatible_reference_shape(output.type, target_type):
        return None
    path = output.path.replace("[]", "[0]")
    if output.type == "array" and parameter is None:
        path += "[0]"
    return path


def _singleton_compatible(output: OutputFieldSchema, parameter: ParameterSchema) -> bool:
    schema = resolve_local_schema(_parameter_schema(parameter))
    return _singleton_shape(schema, output.type, SchemaBudget(), 0)


def _singleton_shape(schema: object, source_type: str, budget: SchemaBudget, depth: int) -> bool:
    budget.visit(depth)
    if isinstance(schema, bool):
        return schema
    source = object_mapping(schema)
    if "array" not in schema_json_types(source):
        return False
    minimum, maximum = source.get("minItems"), source.get("maxItems")
    if isinstance(minimum, int) and minimum > 1:
        return False
    if isinstance(maximum, int) and maximum < 1:
        return False
    items = _item_schemas([source], 0)
    if items and source_type not in schema_json_types(_joined(items)):
        return False
    return _singleton_compositions(source, source_type, budget, depth)


def _singleton_compositions(
    schema: dict[str, object], source_type: str, budget: SchemaBudget, depth: int
) -> bool:
    for keyword in ("allOf", "anyOf", "oneOf"):
        branches = schema.get(keyword)
        if not isinstance(branches, list):
            continue
        compatible = [_singleton_shape(child, source_type, budget, depth + 1) for child in branches]
        if not (all(compatible) if keyword == "allOf" else any(compatible)):
            return False
    return True


def parameter_reference(
    step_id: str,
    output: OutputFieldSchema,
    parameter: ParameterSchema,
) -> str | None:
    """Propose conditional reads with exact shapes and explicit singleton arrays.

    A proposal is not evidence that the source is present or non-null. The
    runtime resolver and native input guard validate the actual value before
    the act; the declaration proves only its non-null JSON shape here.
    """
    wrap = parameter.type == "array" and output.type in {"string", "integer", "number", "boolean"}
    if wrap and not _singleton_compatible(output, parameter):
        return None
    if not wrap and output.type not in schema_json_types(_parameter_schema(parameter)):
        return None
    path = output_reference_path(output, None if wrap else parameter)
    if path is None:
        return None
    reference = f"$steps.{step_id}.{path}"
    return json.dumps([reference]) if wrap else reference
