"""What a model is asked to answer: a schema SENT in the form its provider reads, READ leniently.

A provider that compiles an output schema into a grammar (Claude's native JSON, OpenAI's strict
mode, Ollama's ``format``: every ``json_schema`` request of the door) refuses it past an internal
size its explicit limits do not state — « Schema is too complex for compilation », measured on
2026-11-24 with fourteen optional properties where thirteen passed — and each optional property
roughly doubles a part of that grammar (the vendor's own words). So the schema a grammar compiles
says that every property is required and that no other key exists, and carries no ``default``
(a default reads « optional » to whoever reads the schema).

A function DECLARED to a permissive decoder (every ``function_calling`` request, the auto tool) is
sent the schema as Pydantic publishes it instead (:func:`request_form`): its defaults say what may
be left out. Measured 2026-11-25 (LS-2 proof): Gemini's function calling answered five census
schemas sent that way and returned MALFORMED_FUNCTION_CALL, nothing produced, for the same five
sent fixed-shape — a decoder that holds a call to ``required`` but has no way to write « none ».

The fixed shape is given at SEND time, to the whole tree (LS-2, 2026-11-25): every adapter handed
the CLASS reads its schema through ``model_json_schema()`` (LangChain's converters, the OpenAI
SDK's strict schema, the JSON-mode prompt), and every object that schema holds — a nested model,
whether or not it inherits this base — is written fixed-shape there. A
nested model an API also publishes (a recurrence) keeps its own schema: OpenAPI reads the core
schema, never this method, and the core layer imports nothing of this one.

Two constructs Pydantic writes were refused when the census was SENT to each family
(2026-11-25): OpenAI's strict mode answered « 'oneOf' is not permitted » and « array schema
missing items », Gemini's function calling « items: missing field », and Claude documents
neither. A tuple's ``prefixItems`` goes as ``items`` in both forms: the union of its members,
bounded by its length; the read still holds each position to its own type. A tagged union's
``oneOf`` goes as ``anyOf`` without its ``discriminator`` (an annotation no grammar reads) to a
grammar alone — its branches exclude one another by their tag, so the two say the same —: a
declared function keeps it as published, which the permissive decoders that can read a union
of objects accept (Claude's tool, OpenAI's plain function); the one that cannot is not declared
one at all (``native_form.native_door_carries``).

What comes back is read by the class, as it always was: a key the model left out takes its Python
default, a key it added is ignored. A declared function therefore loses nothing, and a grammar is
asked for a shape it can always compile. The guard
``tests/unit/test_output_schema_census_guard.py`` holds every schema the door is given to this
base; the door holds it again at run time (:func:`require_fixed_shape`), for what no census sees.
"""

from __future__ import annotations

from typing import Any, Literal

import structlog
from pydantic import BaseModel, ConfigDict, TypeAdapter
from pydantic.json_schema import DEFAULT_REF_TEMPLATE, GenerateJsonSchema, JsonSchemaMode

from src.core.config import settings

logger = structlog.get_logger(__name__)

#: The keywords of a JSON schema whose value is a mapping of schemas, a list of schemas, or one.
_SCHEMA_MAPS = ("properties", "$defs", "definitions", "patternProperties")
_SCHEMA_LISTS = ("anyOf", "oneOf", "allOf", "prefixItems")
_SCHEMA_ONES = ("items", "additionalProperties", "not", "if", "then", "else", "contains")


def _tagged_union_as_any_of(node: dict[str, Any]) -> None:
    """A tagged union in the form a grammar compiles (see the module).

    Args:
        node: One schema node, modified in place.
    """
    if isinstance(node.get("oneOf"), list) and "anyOf" not in node:
        node["anyOf"] = node.pop("oneOf")
        node.pop("discriminator", None)


def _tuple_as_items(node: dict[str, Any]) -> None:
    """A tuple in the form every validator reads (see the module).

    Args:
        node: One schema node, modified in place.
    """
    prefix = node.get("prefixItems")
    if isinstance(prefix, list) and prefix:
        rest = node.get("items")
        members: list[Any] = []
        for member in [*prefix, *([rest] if isinstance(rest, dict) else [])]:
            if member not in members:
                members.append(member)
        node.pop("prefixItems")
        node["items"] = members[0] if len(members) == 1 else {"anyOf": members}


def fixed_shape(schema: dict[str, Any]) -> dict[str, Any]:
    """Every object of a JSON schema that names its properties, written fixed-shape, in place.

    The walk follows the keywords that hold schemas, never a mapping's keys: a property named
    ``properties`` stays a property. Each node it meets is first written in the forms a
    grammar compiles (a tagged union as ``anyOf``, a tuple as ``items``).

    Args:
        schema: A JSON schema, modified in place.

    Returns:
        The same schema.
    """
    return _walk(schema, fixed=True)


def request_form(schema: type[BaseModel], *, compiled: bool) -> type[BaseModel] | dict[str, Any]:
    """What a request carries: the form its provider reads (see the module).

    Args:
        schema: The schema the door was given.
        compiled: The provider compiles this request into a grammar (a ``json_schema``
            request); otherwise it is a function declared to a permissive decoder.

    Returns:
        The class itself where a grammar compiles it — sent fixed-shape by
        :meth:`OutputSchema.model_json_schema` —, else the schema as Pydantic publishes it,
        its defaults and its tagged unions kept, each tuple as ``items``.
    """
    if compiled:
        return schema
    return _walk(TypeAdapter(schema).json_schema(), fixed=False)


def _walk(schema: dict[str, Any], *, fixed: bool) -> dict[str, Any]:
    """Each tuple as ``items`` and, when ``fixed``, each tagged union and object too, in place."""
    stack: list[object] = [schema]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        _tuple_as_items(node)
        if fixed:
            _tagged_union_as_any_of(node)
        properties = node.get("properties")
        if fixed and isinstance(properties, dict):
            for prop in properties.values():
                if isinstance(prop, dict):
                    prop.pop("default", None)
            node["required"] = list(properties)
            node["additionalProperties"] = False
        for key in _SCHEMA_MAPS:
            children = node.get(key)
            if isinstance(children, dict):
                stack.extend(children.values())
        for key in _SCHEMA_LISTS:
            children = node.get(key)
            if isinstance(children, list):
                stack.extend(children)
        stack.extend(node.get(key) for key in _SCHEMA_ONES)
    return schema


class OutputSchema(BaseModel):
    """The base of every schema the structured-output door sends to a model."""

    model_config = ConfigDict(extra="ignore")

    @classmethod
    def model_json_schema(
        cls,
        by_alias: bool | None = None,
        ref_template: str = DEFAULT_REF_TEMPLATE,
        schema_generator: type[GenerateJsonSchema] = GenerateJsonSchema,
        mode: JsonSchemaMode = "validation",
        *,
        union_format: Literal["any_of", "primitive_type_array"] = "any_of",
    ) -> dict[str, Any]:
        """The schema a model is sent: the whole tree fixed-shape (see the module).

        Validation keeps every field's default: only what the model READS changes.
        """
        return fixed_shape(
            super().model_json_schema(
                by_alias=by_alias,
                ref_template=ref_template,
                schema_generator=schema_generator,
                mode=mode,
                union_format=union_format,
            )
        )


def require_fixed_shape(schema: type[BaseModel]) -> None:
    """The door's own hold on its schema: one that would not be sent fixed-shape is a defect.

    The census finds every schema a file names; one chosen at run time beyond its declared
    sites would reach the door unseen. Outside production that is raised at once; in production
    it is said, and the call still runs in the schema's own shape (a grammar that refuses it is
    healed by the tolerant form, ``structured_output_forms``).

    Args:
        schema: The schema the door was given.

    Raises:
        TypeError: Outside production, when ``schema`` does not inherit :class:`OutputSchema`.
    """
    if issubclass(schema, OutputSchema):
        return
    if not settings.is_production:
        raise TypeError(
            f"{schema.__name__} reaches the structured-output door without inheriting "
            "OutputSchema: it would not be sent fixed-shape (ADR-306 amendment)."
        )
    logger.warning("structured_output_schema_not_fixed_shape", schema=schema.__name__)


__all__ = ["OutputSchema", "fixed_shape", "request_form", "require_fixed_shape"]
