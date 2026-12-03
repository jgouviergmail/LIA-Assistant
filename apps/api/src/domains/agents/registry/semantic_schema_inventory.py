"""Exhaustive, bounded JSON-schema census for native contract maintenance.

No type is inferred from a name or format. References are local, every union
branch is visited, and a container annotation never exempts its descendants.
"""

import hashlib
import json
from dataclasses import dataclass
from dataclasses import field as dataclass_field

from src.domains.agents.registry.schema_projection import (
    SCHEMA_LISTS as _SCHEMA_LISTS,
)
from src.domains.agents.registry.schema_projection import (
    SCHEMA_MAPS as _SCHEMA_MAPS,
)
from src.domains.agents.registry.schema_projection import (
    SCHEMA_VALUES as _SCHEMA_VALUES,
)
from src.domains.agents.registry.value_contracts import SemanticContractError, SemanticDisposition
from src.infrastructure.mcp.json_schema import referenced_schema

_DOCUMENTATION = frozenset({"title", "description", "examples", "example", "$comment"})
_CHILDREN = _SCHEMA_MAPS | _SCHEMA_VALUES | _SCHEMA_LISTS
_MAX_DEPTH = 64
_MAX_FIELDS = 20000


def object_mapping(value: object) -> dict[str, object]:
    """Accept a JSON object without admitting non-string keys."""
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise SemanticContractError("A schema object must have string keys")
    return dict(value)


def fingerprint(value: object) -> str:
    """Hash JSON values exactly, independent of object key order."""
    wire = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(wire.encode()).hexdigest()


def normalized_schema(value: object) -> object:
    """Discard documentation only at schema positions, never inside defaults."""
    if isinstance(value, bool):
        return value
    schema = object_mapping(value)
    result: dict[str, object] = {}
    for key, item in schema.items():
        if key in _DOCUMENTATION:
            continue
        result[key] = _normalized_keyword(key, item)
    return result


def _normalized_keyword(key: str, value: object) -> object:
    if key in _SCHEMA_MAPS:
        return {name: normalized_schema(child) for name, child in object_mapping(value).items()}
    if key in _SCHEMA_VALUES:
        return normalized_schema(value)
    if key in _SCHEMA_LISTS:
        if not isinstance(value, list):
            raise SemanticContractError("A schema composition must be a list")
        children = [normalized_schema(child) for child in value]
        return children if key == "prefixItems" else sorted(children, key=fingerprint)
    if key in {"required", "enum", "type"} and isinstance(value, list):
        return sorted(value, key=fingerprint)
    return value


def _disposition(value: object) -> SemanticDisposition | None:
    if value is None:
        return None
    declared = object_mapping(value)
    category, reason = declared.get("category"), declared.get("reason")
    if not isinstance(reason, str):
        raise SemanticContractError("A semantic disposition needs a string reason")
    # Explicit branches narrow the closed Literal without a cast.
    if category == "description":
        return SemanticDisposition("description", reason)
    if category == "control":
        return SemanticDisposition("control", reason)
    if category == "private":
        return SemanticDisposition("private", reason)
    if category == "dynamic":
        return SemanticDisposition("dynamic", reason)
    raise SemanticContractError("Unknown semantic disposition category")


@dataclass(frozen=True)
class SchemaField:
    """One public schema position, including its value-shaping ancestors."""

    path: str
    branch: tuple[str, ...]
    contract: dict[str, object]
    ancestry: tuple[dict[str, object], ...]

    @property
    def semantic_type(self) -> str | None:
        value = self.contract.get("x-semantic-type")
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise SemanticContractError("A semantic type must be a nonempty string")
        return value

    @property
    def disposition(self) -> SemanticDisposition | None:
        return _disposition(self.contract.get("x-semantic-disposition"))

    @property
    def classified(self) -> bool:
        annotation, disposition = self.semantic_type, self.disposition
        return bool(annotation or disposition or self.contract.get("type") == "null")

    @property
    def fingerprint(self) -> str:
        return fingerprint({"contract": self.contract, "ancestry": self.ancestry})


@dataclass
class _Traversal:
    """Bound expanded work independently of whether a node names a field."""

    fields: list[SchemaField] = dataclass_field(default_factory=list)
    visits: int = 0
    rules: dict[str, dict[str, object]] = dataclass_field(default_factory=dict)

    def visit(self, depth: int) -> None:
        self.visits += 1
        if depth > _MAX_DEPTH or self.visits > _MAX_FIELDS:
            raise SemanticContractError("Schema inventory exceeds its structural limit")


def _resolve(
    schema: dict[str, object], root: object, seen: frozenset[str]
) -> tuple[dict[str, object], frozenset[str]]:
    pointer = schema.get("$ref")
    if pointer is None:
        return schema, seen
    if len(seen) >= _MAX_DEPTH:
        raise SemanticContractError("Schema reference chain exceeds its structural limit")
    if not isinstance(pointer, str) or not pointer.startswith("#/") or pointer in seen:
        raise SemanticContractError("A schema reference is external, malformed or recursive")
    target = referenced_schema(pointer, object_mapping(root))
    resolved, visited = _resolve(object_mapping(target), root, seen | {pointer})
    annotations = {key: value for key, value in schema.items() if key.startswith("x-semantic-")}
    resolved = with_semantic_annotations(resolved, annotations)
    siblings = {
        key: value
        for key, value in schema.items()
        if key not in _DOCUMENTATION | {"$ref", "$defs", "definitions"} and key not in annotations
    }
    # A reference and its siblings are conjunctive; merging dicts loses fields.
    if siblings:
        return {"allOf": [resolved, siblings], **annotations}, visited
    return resolved, visited


def with_semantic_annotations(
    schema: dict[str, object], annotations: dict[str, object]
) -> dict[str, object]:
    """A second declaration may confirm a meaning, never silently overwrite it."""
    for key in schema.keys() & annotations.keys():
        if fingerprint(schema[key]) != fingerprint(annotations[key]):
            raise SemanticContractError("Conflicting semantic annotations")
    return {**schema, **annotations}


def _local_contract(schema: dict[str, object]) -> dict[str, object]:
    contract = {
        key: _normalized_keyword(key, value)
        for key, value in schema.items()
        if key not in _DOCUMENTATION | _CHILDREN | {"$ref"}
    }
    for key in ("if", "then", "else", "dependentSchemas"):
        if key in schema:
            contract[key] = _normalized_keyword(key, schema[key])
    for key in ("allOf", "anyOf", "oneOf"):
        members = schema.get(key)
        if isinstance(members, list):
            contract[key] = sorted(
                (
                    (_local_contract(object_mapping(child)) if isinstance(child, dict) else child)
                    for child in members
                ),
                key=fingerprint,
            )
    for key in ("additionalProperties", "unevaluatedProperties"):
        if isinstance(schema.get(key), bool):
            contract[key] = schema[key]
    return contract


def _required_names(schema: dict[str, object]) -> set[str]:
    required = schema.get("required", [])
    names = (
        {name for name in required if isinstance(name, str)}
        if isinstance(required, list)
        else set()
    )
    conjuncts = schema.get("allOf", [])
    if isinstance(conjuncts, list):
        for child in conjuncts:
            if isinstance(child, dict):
                names.update(_required_names(object_mapping(child)))
    return names


def _children(schema: dict[str, object]) -> list[tuple[str, str, object, bool]]:
    children: list[tuple[str, str, object, bool]] = []
    required = _required_names(schema)
    for name, child in object_mapping(schema.get("properties", {})).items():
        children.append(("property", name, child, name in required))
    if "items" in schema:
        children.append(("item", "[]", schema["items"], False))
    for key in ("additionalProperties", "unevaluatedProperties"):
        if key in schema and schema[key] is not False:
            children.append(("map", "{*}", schema[key], False))
    for name, child in object_mapping(schema.get("patternProperties", {})).items():
        children.append(("map", "{" + name + "}", child, False))
    return children


def _branches(schema: dict[str, object]) -> list[tuple[str, object]]:
    branches: list[tuple[str, object]] = []
    for key in ("allOf", "anyOf", "oneOf", "prefixItems"):
        values = schema.get(key, [])
        if not isinstance(values, list):
            raise SemanticContractError("A schema composition must be a list")
        identities = [_branch_identity(value) for value in values]
        for index, value in enumerate(values):
            identity = identities[index]
            # Untagged alternatives with identical shape have no stable identity.
            # Keep them distinct, without rejecting fully classified valid schemas.
            if identities.count(identity) > 1:
                identity = fingerprint(normalized_schema(value))
            if key == "prefixItems":
                identity = str(index)
            branches.append((key + ":" + identity, value))
    for key in ("if", "then", "else", "contains", "not", "propertyNames"):
        if key in schema:
            branches.append((key, schema[key]))
    for name, value in object_mapping(schema.get("dependentSchemas", {})).items():
        branches.append(("dependent:" + name, value))
    return branches


def _branch_identity(value: object) -> str:
    if isinstance(value, bool):
        return fingerprint(value)
    schema = object_mapping(value)
    if "$ref" in schema:
        return fingerprint({"$ref": schema["$ref"]})
    shape = {
        key: _normalized_keyword(key, schema[key])
        for key in ("type", "const", "enum")
        if key in schema
    }
    discriminants: dict[str, object] = {}
    for name, child in object_mapping(schema.get("properties", {})).items():
        if isinstance(child, dict):
            declared = {
                key: _normalized_keyword(key, child[key])
                for key in ("const", "enum")
                if key in child
            }
            if declared:
                discriminants[name] = declared
    shape["discriminants"] = discriminants
    return fingerprint(shape)


def _rule_nodes(schema: dict[str, object], full: bool) -> list[tuple[object, bool]]:
    nodes: list[tuple[object, bool]] = []
    for key in _SCHEMA_LISTS:
        members = schema.get(key, [])
        if isinstance(members, list):
            nodes.extend((member, full) for member in members)
    for key in ("if", "then", "else", "not", "contains", "propertyNames"):
        if key in schema:
            nodes.append((schema[key], True))
    maps = (
        ("dependentSchemas", "properties", "patternProperties") if full else ("dependentSchemas",)
    )
    for key in maps:
        nodes.extend((child, True) for child in object_mapping(schema.get(key, {})).values())
    if full and "items" in schema:
        nodes.append((schema["items"], True))
    return nodes


def _reference_rules(
    schema: dict[str, object], root: object, traversal: _Traversal
) -> dict[str, object]:
    """Retain referenced constraints without recursively expanding a shared DAG."""
    pending = _rule_nodes(schema, False)
    rules: dict[str, object] = {}
    while pending:
        traversal.visit(0)
        node, full = pending.pop()
        if not isinstance(node, dict):
            continue
        declared = object_mapping(node)
        pointer = declared.get("$ref")
        if pointer is not None:
            identity = fingerprint([pointer, full])
            if identity in rules:
                continue
            declared, _ = _resolve(declared, root, frozenset())
            rules[identity] = normalized_schema(declared) if full else _local_contract(declared)
        pending.extend(_rule_nodes(declared, full))
    return rules


def _context_contract(
    schema: dict[str, object], root: object, traversal: _Traversal
) -> dict[str, object]:
    local = _local_contract(schema)
    key = fingerprint(schema)
    if key not in traversal.rules:
        traversal.rules[key] = _reference_rules(schema, root, traversal)
    if traversal.rules[key]:
        local["referenced_rules"] = traversal.rules[key]
    return local


def schema_fields(schema: object, *, path: str = "") -> tuple[SchemaField, ...]:
    """Enumerate every reachable position; malformed or unbounded schemas fail.

    Args:
        schema: A public JSON schema, with its local definitions intact.
        path: Optional manifest parameter/output prefix.

    Returns:
        Stable field positions. Null-only alternatives carry no semantic debt.

    Raises:
        ValueError: Invalid, recursive or excessively large schema.
    """
    traversal = _Traversal()
    _check_size(schema)
    _walk(schema, schema, path, (), (), frozenset(), traversal, 0)
    return _join_conjuncts(traversal.fields)


def _conjunctive_scope(branch: tuple[str, ...]) -> tuple[str, ...]:
    """Remove only unconditional suffixes, retaining every alternative's owner."""
    end = len(branch)
    while end and branch[end - 1].startswith("allOf:"):
        end -= 1
    return branch[:end]


def _join_conjuncts(fields: list[SchemaField]) -> tuple[SchemaField, ...]:
    """Combine constraints and explicit meanings attached to the exact same value.

    An allOf suffix adds constraints to its enclosing value. An allOf before an
    alternative identifies that alternative's owner and must remain in scope.
    The original rows retain their identities; hashes compose every original
    constraint without overwriting distinct bounds or copying expanded schemas.
    """
    groups: dict[tuple[str, tuple[str, ...]], list[SchemaField]] = {}
    for field in fields:
        groups.setdefault((field.path, _conjunctive_scope(field.branch)), []).append(field)
    joined: dict[tuple[str, tuple[str, ...]], tuple[dict[str, object], str]] = {}
    for key, members in groups.items():
        if len(members) < 2:
            continue
        annotations: dict[str, object] = {}
        for member in members:
            declared = {
                name: value
                for name, value in member.contract.items()
                if name.startswith("x-semantic-")
            }
            annotations = with_semantic_annotations(annotations, declared)
        contract_hash = fingerprint(sorted({member.fingerprint for member in members}))
        joined[key] = annotations, contract_hash
    result: list[SchemaField] = []
    for field in fields:
        shared = joined.get((field.path, _conjunctive_scope(field.branch)))
        if shared is None:
            result.append(field)
            continue
        annotations, contract_hash = shared
        result.append(
            SchemaField(
                field.path,
                field.branch,
                {**field.contract, **annotations},
                (*field.ancestry, {"conjunctive_contract": contract_hash}),
            )
        )
    return tuple(result)


def _check_size(value: object) -> None:
    """Bound preprocessing too, including unnamed roots and unused definitions."""
    pending = [(value, 0)]
    visited = 0
    while pending:
        node, depth = pending.pop()
        visited += 1
        if visited > _MAX_FIELDS or depth > _MAX_DEPTH:
            raise SemanticContractError("Schema inventory exceeds its structural limit")
        if isinstance(node, dict):
            pending.extend((child, depth + 1) for child in node.values())
        elif isinstance(node, list):
            pending.extend((child, depth + 1) for child in node)


def _walk(
    value: object,
    root: object,
    path: str,
    branch: tuple[str, ...],
    ancestry: tuple[dict[str, object], ...],
    seen: frozenset[str],
    traversal: _Traversal,
    depth: int,
) -> None:
    traversal.visit(depth)
    if value is False:
        return
    raw: dict[str, object] = {"unconstrained": True} if value is True else object_mapping(value)
    schema, visited = _resolve(raw, root, seen)
    local = _context_contract(schema, root, traversal)
    field = SchemaField(path, branch, local, ancestry)
    # Validate annotations even on the unnamed root.
    _ = field.classified
    if path or any(key.startswith("x-semantic-") for key in local) or _root_value(schema, ancestry):
        traversal.fields.append(field)
    for kind, name, child, required in _children(schema):
        child_path = property_path(path, name) if kind == "property" else path + name
        context = {**local, "required": required}
        _walk(
            child,
            root,
            child_path,
            branch,
            (*ancestry, context),
            visited,
            traversal,
            depth + 1,
        )
    _walk_branches(schema, root, path, branch, ancestry, visited, traversal, depth)


def _root_value(schema: dict[str, object], ancestry: tuple[dict[str, object], ...]) -> bool:
    """Keep scalar/opaque root values; object wrappers name their children instead."""
    kind = schema.get("type")
    if kind == "object" or kind == ["object"]:
        return False
    if kind is not None or "const" in schema or "enum" in schema:
        return True
    # At an unnamed root, ancestors are rules on the same value, not containers.
    if any(parent.get("type") in ("object", ["object"]) for parent in ancestry):
        return False
    # A composition names its alternatives; an empty alternative is still a value.
    return not any(key in schema for key in ("allOf", "anyOf", "oneOf"))


def property_path(parent: str, name: str) -> str:
    """Spell a consumer path without confusing a property name with syntax."""
    if not name.isidentifier():
        return parent + "[" + json.dumps(name, ensure_ascii=False) + "]"
    return parent + "." + name if parent else name


def _walk_branches(
    schema: dict[str, object],
    root: object,
    path: str,
    branch: tuple[str, ...],
    ancestry: tuple[dict[str, object], ...],
    seen: frozenset[str],
    traversal: _Traversal,
    depth: int,
) -> None:
    metadata = {key: value for key, value in schema.items() if key.startswith("x-semantic-")}
    for name, value in _branches(schema):
        # A branch is the same value: its own meaning may confirm the parent's, never replace it.
        child = (
            with_semantic_annotations(object_mapping(value), metadata)
            if isinstance(value, dict)
            else value
        )
        child_path = (
            path + "[" + name.split(":", 1)[1] + "]" if name.startswith("prefixItems:") else path
        )
        context = _context_contract(schema, root, traversal)
        # Conditions constrain the same value and must affect its descendants.
        for key in ("if", "then", "else", "required", "dependentRequired"):
            if key in schema:
                context[key] = _normalized_keyword(key, schema[key])
        _walk(
            child,
            root,
            child_path,
            (*branch, name),
            (*ancestry, context),
            seen,
            traversal,
            depth + 1,
        )
