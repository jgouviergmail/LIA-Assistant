"""Bounded, lossless local schema resolution and structural branch applicability."""

from dataclasses import dataclass
from math import isfinite

from src.domains.agents.registry.schema_projection import SCHEMA_LISTS, SCHEMA_MAPS, SCHEMA_VALUES
from src.domains.agents.registry.semantic_schema_inventory import object_mapping
from src.domains.agents.registry.value_contracts import SemanticContractError
from src.infrastructure.mcp.json_schema import referenced_schema

_MAX_DEPTH = 64
_MAX_NODES = 20_000
JSON_TYPES = frozenset({"string", "integer", "number", "boolean", "null", "object", "array"})
_UNREAD_APPLICATORS = frozenset(
    {
        "dependentSchemas",
        "dependentRequired",
        "dependencies",
        "contains",
        "minContains",
        "maxContains",
        "unevaluatedProperties",
        "unevaluatedItems",
        "propertyNames",
        "additionalItems",
        "contentSchema",
    }
)
_PREDICATE_KEYS = frozenset(
    {
        "type",
        "const",
        "enum",
        "properties",
        "required",
        "allOf",
        "anyOf",
        "not",
        "title",
        "description",
        "$comment",
    }
)


@dataclass
class SchemaBudget:
    """Bound work, including repeated expansion of a small reference DAG."""

    remaining: int = _MAX_NODES

    def visit(self, depth: int) -> None:
        self.remaining -= 1
        if self.remaining < 0 or depth > _MAX_DEPTH:
            raise SemanticContractError("Semantic schema exceeds its structural limit")


def resolve_local_schema(schema: object, *, root: object | None = None) -> dict[str, object] | bool:
    """Resolve reachable local references without flattening conjunctive scopes.

    Definitions are lookup tables, not evaluated schemas. Unused recursive
    definitions therefore remain inert. Every reached reference must resolve;
    external references and cycles fail closed without fetching anything.
    """
    return _resolve(schema, schema if root is None else root, frozenset(), SchemaBudget(), 0)


def _resolve(
    schema: object, root: object, seen: frozenset[str], budget: SchemaBudget, depth: int
) -> dict[str, object] | bool:
    budget.visit(depth)
    if isinstance(schema, bool):
        return schema
    source = object_mapping(schema)
    _check_applicators(source)
    if "patternProperties" in source:
        raise SemanticContractError(
            "Pattern-property schemas are not supported by semantic readers"
        )
    if "$dynamicRef" in source or "$recursiveRef" in source:
        raise SemanticContractError("Dynamic schema references are not supported")
    if "$ref" in source:
        pointer = source["$ref"]
        if not isinstance(pointer, str) or not pointer.startswith("#/") or pointer in seen:
            raise SemanticContractError(
                "A semantic schema reference is external, malformed or cyclic"
            )
        target = referenced_schema(pointer, root)
        if target is None:
            raise SemanticContractError("A semantic schema reference cannot be resolved")
        resolved = _resolve(target, root, seen | {pointer}, budget, depth + 1)
        siblings = {key: value for key, value in source.items() if key != "$ref"}
        if not siblings:
            return resolved
        return {"allOf": [resolved, _resolve(siblings, root, seen, budget, depth + 1)]}
    return {
        key: _resolve_keyword(key, value, root, seen, budget, depth + 1)
        for key, value in source.items()
    }


def _resolve_keyword(
    key: str, value: object, root: object, seen: frozenset[str], budget: SchemaBudget, depth: int
) -> object:
    if key in {"$defs", "definitions"}:
        return value
    if key in SCHEMA_MAPS:
        return {
            name: _resolve(child, root, seen, budget, depth)
            for name, child in object_mapping(value).items()
        }
    if key in SCHEMA_LISTS:
        if not isinstance(value, list):
            raise SemanticContractError("A schema composition must be a list")
        return [_resolve(child, root, seen, budget, depth) for child in value]
    if key in SCHEMA_VALUES:
        resolved = _resolve(value, root, seen, budget, depth)
        if key in {"if", "not"}:
            _validate_predicate(resolved, budget, depth)
        if key == "additionalProperties" and _has_semantics(resolved, budget, depth):
            raise SemanticContractError("Semantic dictionary values need an explicit reader")
        return resolved
    return value


def _check_applicators(schema: dict[str, object]) -> None:
    unread = _UNREAD_APPLICATORS.intersection(schema)
    if unread:
        raise SemanticContractError("Unsupported semantic schema applicator: " + min(unread))
    if "if" not in schema and ("then" in schema or "else" in schema):
        raise SemanticContractError("A semantic schema conditional needs its predicate")


def _has_semantics(schema: object, budget: SchemaBudget, depth: int) -> bool:
    budget.visit(depth)
    if isinstance(schema, bool):
        return False
    source = object_mapping(schema)
    if "x-semantic-type" in source or "x-semantic-role" in source:
        return True
    return any(_has_semantics(child, budget, depth + 1) for child in _schema_children(source))


def _schema_children(schema: dict[str, object]) -> list[object]:
    children: list[object] = []
    for key, value in schema.items():
        if key in SCHEMA_MAPS - {"$defs", "definitions"}:
            children.extend(object_mapping(value).values())
        elif key in SCHEMA_LISTS and isinstance(value, list):
            children.extend(value)
        elif key in SCHEMA_VALUES:
            children.append(value)
    return children


def _validate_predicate(schema: object, budget: SchemaBudget, depth: int) -> None:
    budget.visit(depth)
    if isinstance(schema, bool):
        return
    source = object_mapping(schema)
    if source.keys() - _PREDICATE_KEYS:
        raise SemanticContractError("A semantic condition uses an uninterpreted constraint")
    _validate_predicate_values(source)
    required = source.get("required", [])
    if not isinstance(required, list) or not all(isinstance(name, str) for name in required):
        raise SemanticContractError("A semantic condition needs string required fields")
    for child in _schema_children(source):
        _validate_predicate(child, budget, depth + 1)


def _validate_predicate_values(schema: dict[str, object]) -> None:
    if not isinstance(schema.get("enum", []), list):
        raise SemanticContractError("A semantic condition enum must be a list")
    declared = schema.get("type")
    if declared is not None:
        kinds = [declared] if isinstance(declared, str) else declared
        if not _valid_type_names(kinds):
            raise SemanticContractError("A semantic condition needs declared JSON types")
    for keyword in ("allOf", "anyOf"):
        if not isinstance(schema.get(keyword, []), list):
            raise SemanticContractError("A semantic condition composition must be a list")


def _valid_type_names(value: object) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(kind, str) and kind in JSON_TYPES for kind in value)
    )


def schema_condition_matches(
    schema: object, value: object, *, partial: bool = False
) -> bool | None:
    """Decide an exact supported condition, or retain both possible partial outcomes."""
    budget = SchemaBudget()
    return _condition_matches(schema, value, partial, budget, 0)


def _condition_matches(
    schema: object, value: object, partial: bool, budget: SchemaBudget, depth: int
) -> bool | None:
    _validate_predicate(schema, budget, depth)
    if partial and not _predicate_is_decidable(schema, value, budget, depth):
        return None
    return _shape_matches(schema, value, False, budget, depth + 1)


def _predicate_is_decidable(
    schema: object, value: object, budget: SchemaBudget, depth: int
) -> bool:
    budget.visit(depth)
    if isinstance(schema, bool):
        return True
    source = object_mapping(schema)
    if isinstance(value, dict | list) and ("const" in source or "enum" in source):
        return False
    if isinstance(value, dict) and not _predicate_fields_known(source, value, budget, depth):
        return False
    other = {key: child for key, child in source.items() if key != "properties"}
    return all(
        _predicate_is_decidable(child, value, budget, depth + 1)
        for child in _schema_children(other)
    )


def _predicate_fields_known(
    schema: dict[str, object], value: dict[str, object], budget: SchemaBudget, depth: int
) -> bool:
    properties = object_mapping(schema.get("properties", {}))
    required = schema.get("required", [])
    assert isinstance(required, list)
    if any(name not in value for name in required) or properties.keys() - value.keys():
        return False
    return all(
        _predicate_is_decidable(child, value[name], budget, depth + 1)
        for name, child in properties.items()
    )


def json_type_matches(type_name: object, value: object) -> bool:
    """Match JSON types without Python's bool-to-int subclass coercion."""
    if isinstance(type_name, list):
        return any(json_type_matches(member, value) for member in type_name)
    matches = {
        "null": value is None,
        "string": isinstance(value, str),
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "boolean": isinstance(value, bool),
        "integer": _integer_value(value),
        "number": isinstance(value, int | float) and not isinstance(value, bool),
    }
    return matches.get(type_name, False) if isinstance(type_name, str) else True


def _integer_value(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and isfinite(value) and value.is_integer()


def schema_json_types(schema: object) -> frozenset[str]:
    """Read explicit JSON type alternatives, without inferring types from names."""
    return _schema_types(schema, SchemaBudget(), 0)


def _schema_types(schema: object, budget: SchemaBudget, depth: int) -> frozenset[str]:
    budget.visit(depth)
    if isinstance(schema, bool):
        return JSON_TYPES if schema else frozenset()
    source = object_mapping(schema)
    _check_applicators(source)
    if source.get("not") is True or source.get("not") == {}:
        return frozenset()
    kind = source.get("type")
    choices = set(JSON_TYPES)
    if isinstance(kind, str):
        choices = {kind}
    elif isinstance(kind, list):
        choices = {item for item in kind if isinstance(item, str)}
    if "number" in choices:
        choices.add("integer")
    return frozenset(choices) & _composed_types(source, budget, depth)


def _composed_types(schema: dict[str, object], budget: SchemaBudget, depth: int) -> frozenset[str]:
    result = JSON_TYPES
    for keyword in ("allOf", "anyOf", "oneOf"):
        branches = schema.get(keyword)
        if not isinstance(branches, list):
            continue
        types = [_schema_types(branch, budget, depth + 1) for branch in branches]
        combined = JSON_TYPES if keyword == "allOf" else frozenset()
        for branch_types in types:
            combined = combined & branch_types if keyword == "allOf" else combined | branch_types
        result = result & combined
    return result


def json_literal_equal(left: object, right: object) -> bool:
    """Compare JSON discriminants, distinguishing nested booleans and numbers."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            json_literal_equal(value, right[key]) for key, value in left.items()
        )
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            json_literal_equal(a, b) for a, b in zip(left, right, strict=True)
        )
    return bool(left == right)


def schema_shape_matches(schema: object, value: object, *, partial: bool = False) -> bool:
    """Rule out incompatible branches without hiding invalid semantic values.

    Bounds and formats intentionally remain the value guard's responsibility.
    Planning may supply a partial object whose missing required leaf is exactly
    what it needs to fill; execution uses the default complete-object mode.
    """
    return _shape_matches(schema, value, partial, SchemaBudget(), 0)


def _shape_matches(
    schema: object, value: object, partial: bool, budget: SchemaBudget, depth: int
) -> bool:
    budget.visit(depth)
    if isinstance(schema, bool):
        return schema
    source = object_mapping(schema)
    _check_applicators(source)
    if not _conditional_shape(source, value, partial, budget, depth):
        return False
    if not json_type_matches(source.get("type"), value):
        return False
    if "const" in source and not json_literal_equal(value, source["const"]):
        return False
    options = source.get("enum")
    if isinstance(options, list) and not any(json_literal_equal(value, item) for item in options):
        return False
    return (
        _object_matches(source, value, partial, budget, depth)
        and _array_matches(source, value, partial, budget, depth)
        and _compositions_match(source, value, partial, budget, depth)
    )


def _conditional_shape(
    schema: dict[str, object], value: object, partial: bool, budget: SchemaBudget, depth: int
) -> bool:
    if "not" in schema:
        verdict = _condition_matches(schema["not"], value, partial, budget, depth + 1)
        if verdict is True:
            return False
    if "if" not in schema:
        return True
    verdict = _condition_matches(schema["if"], value, partial, budget, depth + 1)
    keywords = ("then", "else") if verdict is None else ("then" if verdict else "else",)
    return any(
        _shape_matches(schema.get(key, True), value, partial, budget, depth + 1) for key in keywords
    )


def _array_matches(
    schema: dict[str, object], value: object, partial: bool, budget: SchemaBudget, depth: int
) -> bool:
    if not isinstance(value, list):
        return True
    declared = schema.get("prefixItems", [])
    prefixes = declared if isinstance(declared, list) else []
    for index, item in enumerate(value):
        child = prefixes[index] if index < len(prefixes) else schema.get("items", True)
        if not _shape_matches(child, item, partial, budget, depth + 1):
            return False
    return True


def _object_matches(
    schema: dict[str, object], value: object, partial: bool, budget: SchemaBudget, depth: int
) -> bool:
    if not isinstance(value, dict):
        return True
    if not all(isinstance(name, str) for name in value):
        return False
    required = schema.get("required")
    if not partial and isinstance(required, list) and any(name not in value for name in required):
        return False
    return all(
        _shape_matches(child, item, partial, budget, depth + 1)
        for name, item in value.items()
        for child in _property_schemas(schema, name)
    )


def _property_schemas(schema: dict[str, object], name: object) -> list[object]:
    properties = object_mapping(schema.get("properties", {}))
    if "patternProperties" in schema:
        raise SemanticContractError(
            "Pattern-property schemas are not supported by semantic readers"
        )
    if isinstance(name, str) and name in properties:
        return [properties[name]]
    return [schema.get("additionalProperties", True)]


def _compositions_match(
    schema: dict[str, object], value: object, partial: bool, budget: SchemaBudget, depth: int
) -> bool:
    for keyword in ("allOf", "anyOf", "oneOf"):
        branches = schema.get(keyword)
        if not isinstance(branches, list):
            continue
        matches = [_shape_matches(branch, value, partial, budget, depth + 1) for branch in branches]
        # An ambiguous oneOf stays ambiguous: applicability never invents a winner.
        if not (all(matches) if keyword == "allOf" else any(matches)):
            return False
    return True
