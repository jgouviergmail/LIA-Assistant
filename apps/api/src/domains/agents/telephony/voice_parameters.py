"""What a voice can fill of a tool's parameters (ADR-290, lot 8).

A voice agent holds no identifier and types nothing: the person speaks in names, dates and
words. Which parameters of a catalogue tool it is offered is therefore a function of their
SHAPE, never of the tool:

- a scalar, or a list of scalars, is spoken; anything else is not;
- an identifier is never spoken — by the spelling of its name, or by its semantic type when
  the ontology files that type as a resource handle (``TypeCategory.RESOURCE_ID``): an
  article's ``reference`` spells like a word and is one all the same;
- the parameters that drive a tool's mechanics (a page token, a cache switch) are not the
  question;
- a tool whose ONE parameter is a required request object is offered as the fields of that
  object a voice can fill, and called back with them nested again
  (``LiveToolSpec.nested_under``). Left out in silence until 2026-12-15, whatever the object
  held: the article search of the person's News was the first read to meet it.

A tool whose required parameter — its own, or its request object's — cannot be spoken has
no voice shape, and the rule leaves it out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Final

from src.domains.agents.semantic.ontology_links import loaded_ontology
from src.domains.agents.semantic.semantic_type import TypeCategory
from src.domains.telephony.tool_wire import LiveToolParameter

#: JSON schema types a voice can fill.
_SPOKEN_TYPES: Final = frozenset({"string", "integer", "number", "boolean", "array"})
#: What a spoken list may hold.
_SPOKEN_ITEMS: Final = frozenset({"string", "integer", "number", "boolean"})
#: A parameter that names an identifier — a voice agent holds none, the person
#: speaks in names and dates. The manifest's ``semantic_type`` says it first
#: (``event_id``, ``contact_id``…); the name is the fallback.
_IDENTIFIER_NAME: Final = re.compile(r"(^|_)(id|ids|token)$|^resource_names?$")
#: Parameters that drive the tool's mechanics rather than the question.
_MECHANICS: Final = frozenset(
    {
        "page_token",
        "cursor",
        "use_cache",
        "force_refresh",
        "output_as_registry",
        "include_content",
    }
)
#: What a request object's instant is held to, said to the model that writes it (ADR-184).
_INSTANT_FORMAT: Final = " (ISO 8601 with its offset)"
#: The wire form of a semantic type on a nested schema (``manifest_semantics``).
_SEMANTIC_TYPE_KEY: Final = "x-semantic-type"


@dataclass(frozen=True, slots=True)
class VoiceShape:
    """How a voice calls a tool.

    Attributes:
        names: The parameters a voice fills, in the manifest's order.
        nested_under: The request object those parameters are fields of, or None when
            they are the tool's own.
    """

    names: tuple[str, ...]
    nested_under: str | None = None


def is_identifier(name: str, semantic_type: str | None = None) -> bool:
    """Whether a parameter names something nobody can say.

    Args:
        name: The parameter's name.
        semantic_type: Its semantic type, when the manifest declares one.

    Returns:
        True for an identifier by its name or by its semantic type, the ontology's
        resource handles included.
    """
    semantic = semantic_type or ""
    if semantic.endswith("_id") or _IDENTIFIER_NAME.search(name):
        return True
    declared = loaded_ontology().get(semantic) if semantic else None
    return declared is not None and declared.category is TypeCategory.RESOURCE_ID


def exposed_parameter_names(manifest: Any) -> tuple[str, ...]:
    """The manifest's own parameters a voice can fill, in the manifest's order.

    Args:
        manifest: The tool's catalogue manifest.

    Returns:
        Scalar and scalar-array parameters, minus identifiers and mechanics.
    """
    return tuple(
        p.name
        for p in getattr(manifest, "parameters", [])
        if p.type in _SPOKEN_TYPES
        and p.name not in _MECHANICS
        and not is_identifier(str(p.name), getattr(p, "semantic_type", None))
    )


def _field_type(field: dict[str, Any]) -> str | None:
    """The one type a request field states inline, read through an optional's ``anyOf``."""
    stated = field.get("type")
    if isinstance(stated, str):
        return stated
    kinds = [
        option
        for option in field.get("anyOf") or []
        if isinstance(option, dict) and option.get("type") != "null"
    ]
    if len(kinds) != 1 or not isinstance(kinds[0].get("type"), str):
        return None
    return str(kinds[0]["type"])


def _stated(field: dict[str, Any], key: str) -> Any:
    """A keyword of a request field, wherever an optional's ``anyOf`` put it."""
    if key in field:
        return field[key]
    for option in field.get("anyOf") or []:
        if isinstance(option, dict) and key in option:
            return option[key]
    return None


def _spoken_field(name: str, field: dict[str, Any]) -> bool:
    """Whether a voice can fill one field of a request object.

    Read like a parameter of the tool's own: its type, its name, and the semantic type a
    nested schema carries on the wire (``x-semantic-type``).
    """
    kind = _field_type(field)
    semantic = _stated(field, _SEMANTIC_TYPE_KEY)
    if (
        kind not in _SPOKEN_TYPES
        or name in _MECHANICS
        or is_identifier(name, semantic if isinstance(semantic, str) else None)
    ):
        return False
    if kind != "array":
        return True
    items = _stated(field, "items")
    return isinstance(items, dict) and items.get("type") in _SPOKEN_ITEMS


def _request_object(parameters: list[Any]) -> Any | None:
    """The request object a tool takes as its ONE required parameter, if that is its shape."""
    if len(parameters) != 1:
        return None
    (holder,) = parameters
    schema = getattr(holder, "schema", None) or {}
    if holder.type != "object" or not holder.required or not schema.get("properties"):
        return None
    return holder


def voice_shape(manifest: Any) -> VoiceShape | None:
    """How a voice calls a tool, or None when a required parameter cannot be spoken.

    Args:
        manifest: The tool's catalogue manifest.

    Returns:
        The parameters a voice fills — the tool's own, or the fields of its request
        object — or None for a tool no voice can call.
    """
    parameters = list(getattr(manifest, "parameters", []))
    holder = _request_object(parameters)
    if holder is None:
        names = exposed_parameter_names(manifest)
        if any(p.required and p.name not in names for p in parameters):
            return None
        return VoiceShape(names)
    schema = holder.schema
    spoken = tuple(
        name for name, field in schema["properties"].items() if _spoken_field(str(name), field)
    )
    if any(name not in spoken for name in schema.get("required") or ()):
        return None
    return VoiceShape(spoken, nested_under=str(holder.name))


def _bounded(description: str, minimum: Any, maximum: Any) -> str:
    """A description carrying the numeric bounds the tool enforces (ADR-184)."""
    if minimum is not None and maximum is not None:
        return f"{description} ({minimum} to {maximum})"
    if maximum is not None:
        return f"{description} (at most {maximum})"
    if minimum is not None:
        return f"{description} (at least {minimum})"
    return description


def projected_parameter(parameter: Any) -> LiveToolParameter:
    """One of a manifest's own parameters as the vendor schema carries it.

    A numeric bound the tool enforces reaches the model in the description, since the
    vendor schema carries none; an enum travels as one; an array carries the type of its
    items.

    Args:
        parameter: The manifest's parameter.

    Returns:
        The projected parameter.
    """
    minimum = maximum = None
    enum: tuple[str, ...] | None = None
    for constraint in parameter.constraints:
        if constraint.kind == "minimum":
            minimum = constraint.value
        elif constraint.kind == "maximum":
            maximum = constraint.value
        elif constraint.kind == "enum" and isinstance(constraint.value, list):
            enum = tuple(str(v) for v in constraint.value)
    items_type = None
    if parameter.type == "array":
        items = (getattr(parameter, "schema", None) or {}).get("items") or {}
        items_type = str(items.get("type") or "string")
    return LiveToolParameter(
        name=parameter.name,
        type=parameter.type,
        description=_bounded(str(parameter.description), minimum, maximum),
        required=parameter.required,
        enum=enum,
        items_type=items_type,
    )


def _field_description(name: str, field: dict[str, Any]) -> str:
    """A request field's own words, carrying every bound its tool enforces (ADR-184).

    The vendor schema carries no bound: a range, a length or an instant's form the tool's
    own schema would refuse is said where the voice model reads it. A field with no
    description of its own is described by its name.
    """
    description = _bounded(
        str(field.get("description") or name).strip(),
        _stated(field, "minimum"),
        _stated(field, "maximum"),
    )
    length = _stated(field, "maxLength")
    if length is not None:
        description += f" (at most {length} characters)"
    if _stated(field, "format") == "date-time":
        description += _INSTANT_FORMAT
    return description


def nested_parameters(holder: Any, names: tuple[str, ...]) -> tuple[LiveToolParameter, ...]:
    """The fields of a request object a voice fills, as the vendor schema carries them.

    Args:
        holder: The manifest's request-object parameter.
        names: The fields exposed, in order (``VoiceShape.names``).

    Returns:
        One projected parameter per field.
    """
    schema = holder.schema
    required = set(schema.get("required") or ())
    projected: list[LiveToolParameter] = []
    for name in names:
        field = schema["properties"][name]
        kind = str(_field_type(field))
        enum = _stated(field, "enum")
        items = _stated(field, "items") if kind == "array" else None
        projected.append(
            LiveToolParameter(
                name=name,
                type=kind,
                description=_field_description(name, field),
                required=name in required,
                enum=tuple(str(v) for v in enum) if isinstance(enum, list) else None,
                items_type=str(items["type"]) if isinstance(items, dict) else None,
            )
        )
    return tuple(projected)


__all__ = [
    "VoiceShape",
    "exposed_parameter_names",
    "is_identifier",
    "nested_parameters",
    "projected_parameter",
    "voice_shape",
]
