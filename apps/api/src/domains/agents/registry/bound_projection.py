"""Publish a manifest's bounds in the schema a loop binds, from the manifest itself.

The ReAct loop binds the callable's schema, never the manifest (ADR-286); the planner
reads the manifest, which states every bound, and its plans are clamped to them. A bound
the callable did not repeat in its own signature reached the loop only as words in a
docstring, written once and left behind: ``get_files_tool`` said « max 50 » where the
tool caps at ``settings.drive_tool_default_max_results`` (20), and the loop asked for
exactly 50, three times on 2026-12-26 (ADR-184 amendment 2026-12-26).

This is the one door: every bound the manifest declares on a parameter (``minimum``,
``maximum``, ``min_length``, ``max_length``) is published in that parameter's schema,
beside the type it bounds — inside the non-null branch of an optional parameter — unless
the callable already states one there (what the callable enforces wins; the native
contract guard keeps the two from contradicting each other). Publishing is not
enforcing: the tool still repairs an out-of-bounds value mechanically, as the planner's
clamp does; the model is simply told the bound before it writes one.
"""

from __future__ import annotations

from typing import Final

from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.registry.semantic_schema_inventory import object_mapping

#: The schema types each bound applies to, and its JSON Schema keyword for each type.
_KEYWORDS: Final[dict[str, dict[str, str]]] = {
    "minimum": {"integer": "minimum", "number": "minimum"},
    "maximum": {"integer": "maximum", "number": "maximum"},
    "min_length": {"string": "minLength", "array": "minItems"},
    "max_length": {"string": "maxLength", "array": "maxItems"},
}


def native_bound_schema(
    schema: dict[str, object], manifest: ToolManifest | None
) -> dict[str, object]:
    """The schema with every bound of the manifest published where it applies.

    Args:
        schema: The published object schema of the tool's arguments.
        manifest: The tool's native manifest; ``None`` or an MCP tool changes nothing.

    Returns:
        A copy of the schema; the original is never mutated.
    """
    if manifest is None or manifest.mcp_origin is not None:
        return schema
    properties = object_mapping(schema.get("properties", {}))
    definitions = object_mapping(schema.get("$defs", {}))
    published = False
    for parameter in manifest.parameters:
        if parameter.name not in properties:
            continue
        bounded = _with_bounds(object_mapping(properties[parameter.name]), parameter, definitions)
        if bounded is not None:
            properties[parameter.name] = bounded
            published = True
    if not published:
        return schema
    return {**schema, "properties": properties}


def _with_bounds(
    schema: dict[str, object], parameter: ParameterSchema, definitions: dict[str, object]
) -> dict[str, object] | None:
    """The parameter's schema with its bounds, or ``None`` when nothing was added.

    Args:
        schema: The parameter's published schema.
        parameter: Its manifest declaration.
        definitions: The schema's local ``$defs``, which a ``$ref`` names.

    Returns:
        The bounded schema, or ``None``.
    """
    result: dict[str, object] | None = None
    for constraint in parameter.constraints:
        keywords = _KEYWORDS.get(constraint.kind)
        value = constraint.value
        if keywords is None or isinstance(value, bool) or not isinstance(value, int | float):
            continue
        bounded = _bounded(result or schema, keywords, value, definitions)
        if bounded is not None:
            result = bounded
    return result


def _bounded(
    schema: dict[str, object],
    keywords: dict[str, str],
    value: int | float,
    definitions: dict[str, object],
) -> dict[str, object] | None:
    """Place one bound beside the type it applies to; ``None`` when none applies.

    A local reference (``$ref`` to ``#/$defs/…``, what Pydantic writes for a type alias)
    is read for its type, and the bound is placed beside the reference: a schema's
    reader merges a reference's siblings into what it names.

    Args:
        schema: A parameter schema, possibly a union (``anyOf`` / ``oneOf``) or a reference.
        keywords: The keyword of this bound for each type it applies to.
        value: The bound.
        definitions: The schema's local ``$defs``.

    Returns:
        The schema with the bound, or ``None`` when no branch takes it or each already
        states it.
    """
    named = _referenced(schema, definitions)
    kind = schema.get("type", named.get("type"))
    if isinstance(kind, str):
        keyword = keywords.get(kind)
        if keyword is None or keyword in schema or keyword in named:
            return None
        return {**schema, keyword: value}
    for union in ("anyOf", "oneOf"):
        branches = schema.get(union)
        if not isinstance(branches, list):
            continue
        changed = False
        rebuilt: list[object] = []
        for branch in branches:
            bounded = (
                _bounded(object_mapping(branch), keywords, value, definitions)
                if isinstance(branch, dict)
                else None
            )
            rebuilt.append(bounded if bounded is not None else branch)
            changed = changed or bounded is not None
        if changed:
            return {**schema, union: rebuilt}
    return None


def _referenced(schema: dict[str, object], definitions: dict[str, object]) -> dict[str, object]:
    """The local definition a schema references, or an empty mapping.

    Args:
        schema: A parameter schema.
        definitions: The schema's local ``$defs``.

    Returns:
        The definition ``#/$defs/<name>`` names; ``{}`` for anything else.
    """
    reference = schema.get("$ref")
    prefix = "#/$defs/"
    if not isinstance(reference, str) or not reference.startswith(prefix):
        return {}
    named = definitions.get(reference.removeprefix(prefix))
    return object_mapping(named) if isinstance(named, dict) else {}


__all__ = ["native_bound_schema"]
