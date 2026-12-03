"""Conservative structural admission checks for published native JSON schemas.

This is a contract comparison, not a replacement JSON Schema validator. A
constraint that cannot be proven compatible remains a named diagnostic.
"""

from dataclasses import dataclass, field

from src.domains.agents.registry.schema_projection import SCHEMA_LISTS, SCHEMA_MAPS, SCHEMA_VALUES
from src.domains.agents.registry.semantic_schema_inventory import (
    fingerprint,
    object_mapping,
    schema_fields,
)
from src.domains.agents.registry.value_contracts import SemanticContractError
from src.infrastructure.mcp.json_schema import referenced_schema

_DOCUMENTATION = frozenset(
    {"title", "description", "examples", "example", "$comment", "deprecated"}
)
_STRUCTURE = (
    SCHEMA_MAPS
    | SCHEMA_VALUES
    | SCHEMA_LISTS
    | {"$ref", "type", "enum", "const", "required", "default"}
)
_LOWER = frozenset(
    {"minimum", "exclusiveMinimum", "minLength", "minItems", "minProperties", "minContains"}
)
_UPPER = frozenset(
    {"maximum", "exclusiveMaximum", "maxLength", "maxItems", "maxProperties", "maxContains"}
)
_EVALUATION_RULES = frozenset({"unevaluatedProperties", "unevaluatedItems"})
_REFERENCES = frozenset({"$ref", "$dynamicRef", "$recursiveRef"})
_INDEPENDENT_FACETS = (
    _LOWER
    | _UPPER
    | {
        "type",
        "enum",
        "const",
        "default",
        "pattern",
        "format",
        "multipleOf",
        "uniqueItems",
        "$defs",
        "definitions",
    }
) - {"minContains", "maxContains"}


def _clean(value: object) -> object:
    if isinstance(value, bool):
        return value
    result: dict[str, object] = {}
    for key, item in object_mapping(value).items():
        if key in _DOCUMENTATION or key.startswith("x-semantic-"):
            continue
        result[key] = _clean_keyword(key, item)
    return result


def _clean_keyword(key: str, value: object) -> object:
    if key in SCHEMA_MAPS:
        return {name: _clean(child) for name, child in object_mapping(value).items()}
    if key in SCHEMA_VALUES:
        return _clean(value)
    if key in SCHEMA_LISTS and isinstance(value, list):
        children = [_clean(child) for child in value]
        return children if key == "prefixItems" else sorted(children, key=fingerprint)
    if key in {"type", "enum", "required"} and isinstance(value, list):
        return sorted(value, key=fingerprint)
    return value


def _resolve(value: object, root: dict[str, object]) -> object:
    if not isinstance(value, dict) or "$ref" not in value:
        return value
    pointer = value["$ref"]
    if not isinstance(pointer, str):
        raise SemanticContractError("Invalid native schema reference")
    target = referenced_schema(pointer, root)
    siblings = {
        key: child for key, child in value.items() if key not in {"$ref", "$defs", "definitions"}
    }
    return {"allOf": [target, siblings]} if siblings else target


def _types(schema: dict[str, object]) -> set[str]:
    value = schema.get("type")
    if isinstance(value, str):
        return {value}
    if isinstance(value, list):
        return {item for item in value if isinstance(item, str)}
    return set()


def _choices(schema: dict[str, object]) -> list[object] | None:
    if "const" in schema:
        return [schema["const"]]
    value = schema.get("enum")
    return value if isinstance(value, list) else None


def _numeric(value: object) -> float | int | None:
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None


def _effective_facets(schema: dict[str, object]) -> dict[str, object]:
    result = dict(schema)
    if "contains" in schema:
        result.setdefault("minContains", 1)
    else:
        result.pop("minContains", None)
        result.pop("maxContains", None)
    return result


def _facet_errors(
    published: dict[str, object], accepted: dict[str, object], path: str
) -> list[str]:
    published, accepted = _effective_facets(published), _effective_facets(accepted)
    errors = []
    for key, value in accepted.items():
        if key in _STRUCTURE:
            continue
        candidate = published.get(key)
        if fingerprint(candidate) == fingerprint(value):
            continue
        left, right = _numeric(candidate), _numeric(value)
        if left is not None and right is not None:
            if (key in _LOWER and left >= right) or (key in _UPPER and left <= right):
                continue
        errors.append(f"{path}:{key}")
    if "default" in published and "default" in accepted:
        if fingerprint(published["default"]) != fingerprint(accepted["default"]):
            errors.append(f"{path}:default")
    return errors


@dataclass
class _Comparison:
    published: dict[str, object]
    accepted: dict[str, object]
    visits: int = 0
    same_root: bool = field(init=False)

    def __post_init__(self) -> None:
        self.same_root = fingerprint(self.published) == fingerprint(self.accepted)

    def _visit(self, depth: int) -> None:
        self.visits += 1
        if depth > 64 or self.visits > 20000:
            raise SemanticContractError("Native schema comparison exceeds its structural limit")

    def _same_schema(self, left: object, right: object) -> bool:
        return self._equivalent(left, right, 0, frozenset())

    def _equivalent(
        self, left: object, right: object, depth: int, seen: frozenset[tuple[str, str]]
    ) -> bool:
        """Prove structural equality in each reference environment, with bounded work."""
        self._visit(depth)
        pair = (fingerprint(left), fingerprint(right))
        if self.same_root and pair[0] == pair[1]:
            return True
        if pair in seen:
            return True
        left, right = _resolve(left, self.published), _resolve(right, self.accepted)
        if isinstance(left, list) and isinstance(right, list):
            return len(left) == len(right) and all(
                self._equivalent(a, b, depth + 1, seen | {pair})
                for a, b in zip(left, right, strict=True)
            )
        if not isinstance(left, dict) or not isinstance(right, dict):
            return fingerprint(left) == fingerprint(right)
        return self._equivalent_mapping(
            object_mapping(left), object_mapping(right), depth, seen | {pair}
        )

    def _equivalent_mapping(
        self,
        left: dict[str, object],
        right: dict[str, object],
        depth: int,
        seen: frozenset[tuple[str, str]],
    ) -> bool:
        source = {key: value for key, value in left.items() if key not in {"$defs", "definitions"}}
        target = {key: value for key, value in right.items() if key not in {"$defs", "definitions"}}
        if source.keys() != target.keys() or (_REFERENCES & source.keys()):
            return False
        return all(
            self._equivalent_keyword(key, value, target[key], depth + 1, seen)
            for key, value in source.items()
        )

    def _equivalent_keyword(
        self, key: str, left: object, right: object, depth: int, seen: frozenset[tuple[str, str]]
    ) -> bool:
        if key in SCHEMA_VALUES | _EVALUATION_RULES:
            return self._equivalent(left, right, depth, seen)
        if key in SCHEMA_MAPS:
            source, target = object_mapping(left), object_mapping(right)
            return source.keys() == target.keys() and all(
                self._equivalent(value, target[name], depth, seen) for name, value in source.items()
            )
        if key in SCHEMA_LISTS and isinstance(left, list) and isinstance(right, list):
            return len(left) == len(right) and all(
                self._equivalent(a, b, depth, seen) for a, b in zip(left, right, strict=True)
            )
        return fingerprint(left) == fingerprint(right)

    def compare(self, left: object, right: object, path: str, depth: int = 0) -> list[str]:
        self._visit(depth)
        left, right = _resolve(left, self.published), _resolve(right, self.accepted)
        if right is True or right == {} or left is False:
            return []
        if left is True or right is False:
            return [f"{path}:admission"]
        source, target = object_mapping(left), object_mapping(right)
        if self._same_schema(source, target):
            return []
        unproven = (_EVALUATION_RULES | {"$dynamicRef", "$recursiveRef"}) & target.keys()
        if unproven:
            return [f"{path}:{key}:evaluation_context" for key in sorted(unproven)]
        composed = self._compositions(source, target, path, depth)
        if composed is not None:
            return composed
        errors = self._values(source, target, path)
        errors.extend(_facet_errors(source, target, path))
        errors.extend(self._objects(source, target, path, depth))
        errors.extend(self._arrays(source, target, path, depth))
        return errors

    def _compositions(
        self, source: dict[str, object], target: dict[str, object], path: str, depth: int
    ) -> list[str] | None:
        alternatives_result = self._target_alternatives(source, target, path, depth)
        if alternatives_result is not None:
            return alternatives_result
        conjunction = target.get("allOf")
        if isinstance(conjunction, list):
            common = {key: value for key, value in target.items() if key != "allOf"}
            return self.compare(source, common, path, depth + 1) + [
                error
                for branch in conjunction
                for error in self.compare(source, branch, path, depth + 1)
            ]
        if isinstance(source.get("allOf"), list):
            merged = _conjoin_all(source)
            if merged is None:
                return [f"{path}:allOf"]
            return self.compare(merged, target, path, depth + 1)
        return None

    def _target_alternatives(
        self, source: dict[str, object], target: dict[str, object], path: str, depth: int
    ) -> list[str] | None:
        for key in ("anyOf", "oneOf"):
            alternatives = source.get(key)
            if isinstance(alternatives, list):
                common = {name: value for name, value in source.items() if name != key}
                return [
                    error
                    for branch in alternatives
                    for error in self.compare(_conjoin(common, branch), target, path, depth + 1)
                ]
        for key in ("anyOf", "oneOf"):
            alternatives = target.get(key)
            if isinstance(alternatives, list):
                common = {name: value for name, value in target.items() if name != key}
                common_errors = self.compare(source, common, path, depth + 1)
                candidates = [
                    self.compare(source, branch, path, depth + 1) for branch in alternatives
                ]
                if key == "oneOf":
                    return common_errors + self._exclusive(source, alternatives, candidates, path)
                return common_errors + (
                    min(candidates, key=len) if candidates else [f"{path}:{key}"]
                )
        return None

    def _exclusive(
        self,
        source: dict[str, object],
        branches: list[object],
        candidates: list[list[str]],
        path: str,
    ) -> list[str]:
        matches = [index for index, errors in enumerate(candidates) if not errors]
        if len(matches) != 1:
            return [f"{path}:oneOf"]
        for index, branch in enumerate(branches):
            if index != matches[0] and not _disjoint(source, _resolve(branch, self.accepted)):
                return [f"{path}:oneOf"]
        return []

    def _values(self, source: dict[str, object], target: dict[str, object], path: str) -> list[str]:
        errors: list[str] = []
        left, right = _types(source), _types(target)
        if "number" in right:
            right.add("integer")
        if right and (not left or not left <= right):
            errors.append(f"{path}:type")
        accepted = _choices(target)
        if accepted is not None:
            offered = _choices(source)
            permitted = {fingerprint(value) for value in accepted}
            if offered is None or any(fingerprint(value) not in permitted for value in offered):
                errors.append(f"{path}:enum")
        return errors

    def _objects(
        self, source: dict[str, object], target: dict[str, object], path: str, depth: int
    ) -> list[str]:
        if not ({"properties", "required", "additionalProperties"} & target.keys()):
            return []
        if source.get("patternProperties") and (
            target.get("properties") or target.get("additionalProperties", True) is not True
        ):
            return [f"{path}:patternProperties:evaluation_context"]
        offered = object_mapping(source.get("properties", {}))
        accepted = object_mapping(target.get("properties", {}))
        required = target.get("required", [])
        source_required = source.get("required", [])
        errors = (
            [f"{path}.{name}:required" for name in required if name not in source_required]
            if isinstance(required, list) and isinstance(source_required, list)
            else []
        )
        for name, schema in offered.items():
            value = accepted.get(name, target.get("additionalProperties", True))
            errors.extend(self.compare(schema, value, f"{path}.{name}".lstrip("."), depth + 1))
        extra = source.get("additionalProperties", True)
        for name in accepted.keys() - offered.keys():
            errors.extend(
                self.compare(extra, accepted[name], f"{path}.{name}".lstrip("."), depth + 1)
            )
        extra_errors = self.compare(
            extra, target.get("additionalProperties", True), path, depth + 1
        )
        if extra_errors:
            errors.append(f"{path}:additionalProperties")
        return errors

    def _arrays(
        self, source: dict[str, object], target: dict[str, object], path: str, depth: int
    ) -> list[str]:
        errors: list[str] = []
        source_prefix = source.get("prefixItems", [])
        if isinstance(source_prefix, list) and "prefixItems" not in target:
            for index, schema in enumerate(source_prefix):
                errors.extend(
                    self.compare(schema, target.get("items", True), f"{path}[{index}]", depth + 1)
                )
        for key in (
            "items",
            "contains",
            "prefixItems",
            "not",
            "if",
            "then",
            "else",
            "dependentSchemas",
            "patternProperties",
            "propertyNames",
            "unevaluatedProperties",
        ):
            if key not in target:
                continue
            if key == "items":
                errors.extend(
                    self.compare(source.get(key, True), target[key], f"{path}[]", depth + 1)
                )
            elif not self._same_schema(source.get(key), target[key]):
                errors.append(f"{path}:{key}")
        return errors


def _conjoin(left: dict[str, object], right: object) -> object:
    if not left or right is False:
        return right
    if right is True:
        return left
    value = object_mapping(right)
    if _disjoint(left, value):
        return False
    return {"allOf": [left, value]}


def _conjoin_all(schema: dict[str, object]) -> dict[str, object] | None:
    result = {key: value for key, value in schema.items() if key != "allOf"}
    members = schema.get("allOf")
    if not isinstance(members, list):
        return None
    contextual = int(bool(result.keys() - _INDEPENDENT_FACETS))
    for branch in members:
        contextual += bool(object_mapping(branch).keys() - _INDEPENDENT_FACETS)
        if contextual > 1:
            return None
        for key, value in object_mapping(branch).items():
            if key in result and fingerprint(result[key]) != fingerprint(value):
                left, right = _numeric(result[key]), _numeric(value)
                if left is None or right is None or key not in _LOWER | _UPPER:
                    return None
                result[key] = max(left, right) if key in _LOWER else min(left, right)
                continue
            result[key] = value
    return result


def _disjoint_types(left: dict[str, object], right: dict[str, object]) -> bool:
    source_types, target_types = _types(left), _types(right)
    if "number" in source_types:
        source_types.add("integer")
    if "number" in target_types:
        target_types.add("integer")
    return bool(source_types and target_types and source_types.isdisjoint(target_types))


def _disjoint(left: dict[str, object], right: object) -> bool:
    if isinstance(right, bool):
        return not right
    target = object_mapping(right)
    if _disjoint_types(left, target):
        return True
    source_values, target_values = _choices(left), _choices(target)
    if source_values is not None and target_values is not None:
        return {fingerprint(value) for value in source_values}.isdisjoint(
            fingerprint(value) for value in target_values
        )
    return _disjoint_objects(left, target)


def _disjoint_objects(left: dict[str, object], right: dict[str, object]) -> bool:
    if _types(left) != {"object"} or _types(right) != {"object"}:
        return False
    source_required, target_required = left.get("required", []), right.get("required", [])
    if not isinstance(source_required, list) or not isinstance(target_required, list):
        return False
    source = object_mapping(left.get("properties", {}))
    target = object_mapping(right.get("properties", {}))
    names = source.keys() & target.keys() & set(source_required) & set(target_required)
    return any(_disjoint(object_mapping(source[name]), target[name]) for name in names)


def admission_errors(
    published: object,
    accepted: object,
    *,
    path: str = "",
    published_root: object | None = None,
    accepted_root: object | None = None,
) -> tuple[str, ...]:
    """Prove published inputs fit the accepted schema or name the unproven facets."""
    schema_fields(published_root if published_root is not None else published)
    schema_fields(accepted_root if accepted_root is not None else accepted)
    left, right = _clean(published), _clean(accepted)
    source_root = _clean(published_root) if published_root is not None else left
    target_root = _clean(accepted_root) if accepted_root is not None else right
    comparison = _Comparison(
        object_mapping(source_root) if isinstance(source_root, dict) else {},
        object_mapping(target_root) if isinstance(target_root, dict) else {},
    )
    return tuple(sorted(set(comparison.compare(left, right, path))))
