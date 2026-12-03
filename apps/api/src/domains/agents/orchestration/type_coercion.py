"""
Type coercion utilities for tool arguments.

Issue #55: Robust string→list coercion for LLM-generated separator patterns.

This module provides shared type coercion functions used by:
- parallel_executor.py
- step_executor_node.py
- plan_executor.py

Following the DRY principle, these functions are centralized here
to avoid code duplication across executor modules.
"""

import json

import structlog
from pydantic import BaseModel

logger = structlog.get_logger(__name__)


def coerce_string_to_list(value: str) -> list[str]:
    """
    Coerce string to list with robust separator handling.

    Issue #55 FIX: Handle LLM-generated separator patterns.

    The planner generates Jinja2 templates that produce strings like:
    - 'item1","item2' (quoted comma separator from LLM)
    - 'item1,item2' (simple comma)
    - 'item1' (single value)

    Follows Postel's Law: "Be liberal in what you accept"

    Args:
        value: String value to coerce to list

    Returns:
        List of cleaned string items

    Examples:
        >>> coerce_string_to_list('people/c123","people/c456')
        ['people/c123', 'people/c456']

        >>> coerce_string_to_list('item1,item2,item3')
        ['item1', 'item2', 'item3']

        >>> coerce_string_to_list('single_value')
        ['single_value']

        >>> coerce_string_to_list('')
        []
    """
    if not value or not value.strip():
        return []

    # Detect separator pattern and split accordingly
    if '","' in value:
        # Pattern: item1","item2 (LLM uses "," as separator thinking it's JSON-like)
        # Split by "," and strip surrounding quotes from each item
        items = value.split('","')
        pattern = "quoted_comma"
    elif "," in value:
        # Standard comma-separated: item1,item2
        items = value.split(",")
        pattern = "simple_comma"
    else:
        # Single value, wrap in list
        items = [value]
        pattern = "single_value"

    # Clean each item: strip whitespace and quotes (both " and ')
    cleaned = []
    for item in items:
        item = item.strip()
        # Strip leading/trailing quotes that may be left over
        item = item.strip('"').strip("'")
        if item:  # Only add non-empty items
            cleaned.append(item)

    logger.info(
        "coerced_string_to_list",
        original_length=len(value),
        pattern=pattern,
        items_count=len(cleaned),
    )

    return cleaned


def is_list_type(type_hint: object) -> bool:
    """
    Check if type hint is a list type (list, List, list[str], etc.).

    Handles:
    - Plain list type
    - Subscripted generics (list[str], list[dict])
    - Union types (list[str] | list[dict] | None)

    Args:
        type_hint: Type annotation to check

    Returns:
        True if the type hint represents a list type
    """
    import types
    import typing

    def unwrap_annotated(hint: object) -> object:
        """Strip an ``Annotated[X, ...]`` wrapper down to ``X``.

        Pydantic keeps the wrapper in ``field.annotation`` (e.g. the MCP
        adapter's schema-only ``WithJsonSchema`` items annotation), and it
        also survives inside union members — without unwrapping, an optional
        MCP array parameter stops being detected as a list.
        """
        args: tuple[object, ...] = typing.get_args(hint)
        return args[0] if typing.get_origin(hint) is typing.Annotated else hint

    type_hint = unwrap_annotated(type_hint)
    origin = typing.get_origin(type_hint)

    if origin is list:
        return True

    # Handle Union types:
    # - typing.Union for Optional[X] and Union[X, Y] (older syntax)
    # - types.UnionType for X | Y | Z (Python 3.10+ syntax)
    if origin is typing.Union or origin is types.UnionType:
        for arg in typing.get_args(type_hint):
            arg = unwrap_annotated(arg)
            if typing.get_origin(arg) is list or arg is list:
                return True

    return False


def _legacy_wire_value(value: object, expected_type: object, key: str) -> object:
    """Retain the established MCP JSON, numeric and list adaptations."""
    if expected_type is str and isinstance(value, int):
        return str(value)
    if expected_type is int and isinstance(value, float):
        return int(value)
    if is_list_type(expected_type) and isinstance(value, str):
        return coerce_string_to_list(value)
    if expected_type is str and isinstance(value, list | dict):
        encoded = json.dumps(value)
        logger.debug(
            "type_coercion_json_to_str",
            key=key,
            original_type=type(value).__name__,
            json_length=len(encoded),
        )
        return encoded
    return value


def coerce_args_to_schema(
    args: dict[str, object], tool_schema: type, *, native: bool = False
) -> dict[str, object]:
    """
    Coerce argument types to match tool schema.

    Issue #53 FIX: Added coercion for comma-separated strings to lists.
    Issue #55 FIX: Robust handling of LLM-generated separator patterns.

    Uses shared coercion utilities from type_coercion module (DRY principle).

    Args:
        args: Resolved arguments
        tool_schema: Tool input schema (Pydantic BaseModel).
        native: Preserve JSON value kinds for the shared native admission door.
            The default retains the historical MCP wire adaptations.

    Returns:
        Arguments with coerced types
    """
    if not issubclass(tool_schema, BaseModel):
        return args

    # Get field types from schema
    field_types = {name: field.annotation for name, field in tool_schema.model_fields.items()}

    coerced: dict[str, object] = {}
    for key, value in args.items():
        if key not in field_types:
            coerced[key] = value
            continue

        expected_type = field_types[key]
        if native:
            # Preserve native value identity. The shared admission model owns
            # lossless conversions; JSON serialization/truncation is MCP-only.
            coerced[key] = (
                coerce_string_to_list(value)
                if is_list_type(expected_type) and isinstance(value, str)
                else value
            )
            continue

        coerced[key] = _legacy_wire_value(value, expected_type, key)

    return coerced


__all__ = [
    "coerce_args_to_schema",
    "coerce_string_to_list",
    "is_list_type",
]
