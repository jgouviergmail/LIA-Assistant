"""Project native JSON schemas without publishing maintenance-only decisions.

Schema positions are shared with the maintenance census. Defaults, examples,
property names and extension payloads are values, never schemas to reinterpret.
References stay local declarations; this projection does not expand them.
"""

from copy import deepcopy

SCHEMA_MAPS = frozenset(
    {"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"}
)
SCHEMA_VALUES = frozenset(
    {
        "items",
        "additionalProperties",
        "unevaluatedProperties",
        "contains",
        "not",
        "if",
        "then",
        "else",
        "propertyNames",
    }
)
SCHEMA_LISTS = frozenset({"allOf", "anyOf", "oneOf", "prefixItems"})


def model_schema(schema: dict[str, object]) -> dict[str, object]:
    """Copy a schema, withholding only its maintenance dispositions from models.

    Args:
        schema: The original public parameter schema, kept for validation/audit.

    Returns:
        A detached projection preserving every executable constraint and value.
    """
    return {
        key: _keyword(key, value)
        for key, value in schema.items()
        if key != "x-semantic-disposition"
    }


def _schema(value: object) -> object:
    """Project an object schema; keep boolean schemas and other values intact."""
    return model_schema(value) if isinstance(value, dict) else deepcopy(value)


def _keyword(key: str, value: object) -> object:
    """Visit schema-bearing keywords alone, retaining property and branch order."""
    if key in SCHEMA_MAPS and isinstance(value, dict):
        return {name: _schema(child) for name, child in value.items()}
    if key in SCHEMA_LISTS and isinstance(value, list):
        return [_schema(child) for child in value]
    if key in SCHEMA_VALUES:
        return _schema(value)
    return deepcopy(value)
