"""Admit fixed-shape schemas to Claude's native JSON grammar (ADR-306).

Unlike OpenAI's strict path, the Anthropic SDK transforms optional fields and
value constraints. It also erases arbitrary dictionary keys, which would lose
business data. Such schemas keep their tool path. This conservative admission
never edits the caller's schema to make it fit.

The API refuses a grammar past « additional internal limits on the compiled
grammar size » it does not state. That size was measured on the API itself
(``scripts/llm/claude_grammar_ceiling.py``, ADR-306 amendment 2026-11-25 b):
it is linear in what a schema declares (:func:`grammar_weight`), a definition
counted once however often it is referenced, and a schema compiles up to
``ANTHROPIC_GRAMMAR_MEASURED_LIMIT``. The admission keeps a margin under it,
holds the one published ceiling a fixed shape can meet (the parameters
carrying a union), and takes no optional property: the shape the door sends
has none, and the published ceiling of twenty-four is out of reach of the
compiler (sixteen optional strings alone are refused).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from pydantic import BaseModel

from src.core.claude_surface import claude_surface
from src.core.constants import (
    ANTHROPIC_GRAMMAR_MARGIN,
    ANTHROPIC_GRAMMAR_MEASURED_LIMIT,
    ANTHROPIC_GRAMMAR_WEIGHT_ALTERNATIVE,
    ANTHROPIC_GRAMMAR_WEIGHT_ARRAY,
    ANTHROPIC_GRAMMAR_WEIGHT_DEFINITION,
    ANTHROPIC_GRAMMAR_WEIGHT_PROPERTY,
    ANTHROPIC_SCHEMA_MAX_UNIONS,
)

# These fragments are either native or transformed by the pinned Anthropic SDK.
# Unknown grammar constructs retain the existing tool path, including patterns,
# recursive definitions, discriminators and tuple schemas.
_KEYWORDS = frozenset(
    {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "$defs",
        "$ref",
        "items",
        "anyOf",
        "enum",
        "const",
        "default",
        "description",
        "title",
        "format",
        "examples",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
    }
)
_SCALAR_TYPES = frozenset({"string", "integer", "number", "boolean", "null"})
_DEFINITION = "#/$defs/"


class _UnsupportedSchema(ValueError):
    """The schema needs its permissive tool path."""


@dataclass
class _Measure:
    """What a schema asks of the grammar compiler, each definition counted once.

    Attributes:
        weight: Its measured size (:func:`grammar_weight`).
        unions: Its parameters carrying a union (the published ceiling's unit).
        optional: Its properties that are not required.
    """

    weight: int = 0
    unions: int = 0
    optional: int = 0


def uses_native_json_schema(model: str, schema: type[BaseModel]) -> bool:
    """Whether this model and schema can preserve their contract as native JSON.

    Args:
        model: Configured Claude alias or snapshot.
        schema: The original Pydantic output model, including defaults.

    Returns:
        True only for a declared generation and an admitted fixed-shape schema
        whose measured size stays a margin under the largest the compiler was
        measured to take. The API still owns its safety refusals, and the
        door's tolerant form what no measurement foresaw.
    """
    if not claude_surface(model).accepts_json_schema:
        return False
    try:
        measure = _measure(schema.model_json_schema())
    except _UnsupportedSchema:
        return False
    return (
        measure.optional == 0
        and measure.unions <= ANTHROPIC_SCHEMA_MAX_UNIONS
        and measure.weight <= ANTHROPIC_GRAMMAR_MEASURED_LIMIT - ANTHROPIC_GRAMMAR_MARGIN
    )


def grammar_weight(root: Mapping[str, object]) -> int:
    """The size Claude's compiler was measured to judge a fixed-shape schema by.

    Each property, each array, each alternative of a union and each definition
    reached weighs what ``ANTHROPIC_GRAMMAR_WEIGHT_*`` says; a definition is
    counted once however often it is referenced. A scalar's type, a format, a
    name's length, an enumeration's values and every description weigh nothing.

    Args:
        root: A JSON schema, as Pydantic or the Anthropic SDK writes it.

    Returns:
        The weight the admission compares with ``ANTHROPIC_GRAMMAR_MEASURED_LIMIT``.

    Raises:
        ValueError: A construct the admission does not send as native JSON (an
            unknown keyword, an open object, a recursive definition).
    """
    return _measure(root).weight


def _measure(root: Mapping[str, object]) -> _Measure:
    """Walk the root, then each definition it reaches, once."""
    definitions = root.get("$defs", {})
    if not isinstance(definitions, dict):
        raise _UnsupportedSchema
    measure = _Measure()
    # definition -> the definitions it refers to
    reached: dict[str, frozenset[str]] = {}
    pending = sorted(_tally(root, measure))
    while pending:
        name = pending.pop()
        if name in reached:
            continue
        definition = definitions.get(name)
        if not isinstance(definition, dict):
            raise _UnsupportedSchema
        reached[name] = frozenset(_tally(definition, measure))
        pending.extend(sorted(reached[name] - reached.keys()))
    if _refers_to_itself(reached):
        raise _UnsupportedSchema
    measure.weight += len(reached) * ANTHROPIC_GRAMMAR_WEIGHT_DEFINITION
    return measure


def _tally(scope: Mapping[str, object], measure: _Measure) -> set[str]:
    """Add one scope's own nodes to the measure; return the definitions it refers to."""
    referred: set[str] = set()
    for node in _own_nodes(scope, referred):
        measure.weight += _weight(node)
        measure.unions += int("anyOf" in node or isinstance(node.get("type"), list))
        measure.optional += _optional(node)
    return referred


def _own_nodes(node: Mapping[str, object], referred: set[str]) -> Iterator[Mapping[str, object]]:
    """A scope's own nodes: a reference is noted, never followed."""
    if node.keys() - _KEYWORDS:
        raise _UnsupportedSchema
    reference = node.get("$ref")
    if isinstance(reference, str):
        if not reference.startswith(_DEFINITION):
            raise _UnsupportedSchema
        referred.add(reference.removeprefix(_DEFINITION))
        return
    yield node
    for child in _children(node):
        yield from _own_nodes(child, referred)


def _weight(node: Mapping[str, object]) -> int:
    """What one node adds to the grammar's measured size."""
    union = node.get("anyOf")
    if isinstance(union, list):
        return len(union) * ANTHROPIC_GRAMMAR_WEIGHT_ALTERNATIVE
    kind = node.get("type")
    if isinstance(kind, list):
        return len(kind) * ANTHROPIC_GRAMMAR_WEIGHT_ALTERNATIVE
    if kind == "array":
        return ANTHROPIC_GRAMMAR_WEIGHT_ARRAY
    properties = node.get("properties")
    if kind == "object" and isinstance(properties, dict):
        return len(properties) * ANTHROPIC_GRAMMAR_WEIGHT_PROPERTY
    return 0


def _optional(node: Mapping[str, object]) -> int:
    """How many of an object's properties it does not require."""
    properties = node.get("properties")
    required = node.get("required", [])
    if isinstance(properties, dict) and isinstance(required, list):
        return len(set(properties) - set(required))
    return 0


def _refers_to_itself(reached: Mapping[str, frozenset[str]]) -> bool:
    """Whether a definition reaches itself: no grammar compiles a recursive schema."""
    remaining = dict(reached)
    while remaining:
        closed = [name for name, refers in remaining.items() if not refers & remaining.keys()]
        if not closed:
            return True
        for name in closed:
            del remaining[name]
    return False


def _children(node: Mapping[str, object]) -> Iterator[Mapping[str, object]]:
    """Admit explicit objects, arrays, scalar types and plain unions only."""
    union = node.get("anyOf")
    if isinstance(union, list):
        if "type" in node or "properties" in node:
            raise _UnsupportedSchema
        yield from union
    elif node.get("type") == "object":
        properties = node.get("properties")
        if not isinstance(properties, dict) or node.get("additionalProperties", False) is not False:
            raise _UnsupportedSchema
        yield from properties.values()
    elif node.get("type") == "array":
        items = node.get("items")
        if not isinstance(items, dict):
            raise _UnsupportedSchema
        yield items
    elif not _scalar(node):
        raise _UnsupportedSchema


def _scalar(node: Mapping[str, object]) -> bool:
    """A concrete scalar, never Any or a dictionary hidden in an enum."""
    values = node.get("enum", [node.get("const")])
    if isinstance(values, list) and any(isinstance(value, dict | list) for value in values):
        return False
    kind = node.get("type")
    if isinstance(kind, list):
        return bool(kind) and all(item in _SCALAR_TYPES for item in kind)
    return isinstance(kind, str) and kind in _SCALAR_TYPES
