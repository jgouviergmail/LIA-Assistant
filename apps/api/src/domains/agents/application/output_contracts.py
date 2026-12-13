"""Model-facing metadata comes from public projections, never private witnesses."""

from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel

from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.registry.value_contracts import SemanticDisposition


def pending_application_output_fields(
    disposition: SemanticDisposition | None = None,
) -> list[OutputFieldSchema]:
    """The output of an act awaiting confirmation: its draft, said by ``disposition``."""
    return [
        OutputFieldSchema(
            path="draft",
            type="object",
            description="Pending exact human confirmation; no action has executed.",
            semantic_disposition=disposition,
        )
    ]


_CATEGORIES: Mapping[str, Literal["description", "control", "private", "dynamic"]] = {
    "description": "description",
    "control": "control",
    "private": "private",
    "dynamic": "dynamic",
}


def _disposition(field: Mapping[str, object]) -> SemanticDisposition | None:
    """The disposition a projection's field declares (``x-semantic-disposition``)."""
    declared = field.get("x-semantic-disposition")
    if not isinstance(declared, Mapping):
        return None
    category = _CATEGORIES.get(str(declared.get("category")))
    reason = declared.get("reason")
    if category is None or not isinstance(reason, str):
        return None
    return SemanticDisposition(category, reason)


def _types(value: object, definitions: Mapping[str, object]) -> set[str]:
    if not isinstance(value, dict):
        return set()
    reference = value.get("$ref")
    if isinstance(reference, str) and reference.startswith("#/$defs/"):
        return _types(definitions.get(reference.removeprefix("#/$defs/")), {})
    kind = value.get("type")
    if isinstance(kind, str):
        return {kind}
    alternatives = value.get("anyOf", value.get("oneOf", []))
    if not isinstance(alternatives, list):
        return set()
    return {kind for alternative in alternatives for kind in _types(alternative, definitions)}


def projection_output_fields(model: type[BaseModel]) -> list[OutputFieldSchema]:
    """Publish the exact top-level fields of the serialized public projection."""
    schema = model.model_json_schema(mode="serialization")
    definitions = schema.get("$defs", {})
    fields: list[OutputFieldSchema] = []
    for name, field in schema.get("properties", {}).items():
        kinds = _types(field, definitions)
        concrete = kinds - {"null"}
        fields.append(
            OutputFieldSchema(
                path=name,
                type=next(iter(concrete)) if len(concrete) == 1 else "any",
                nullable="null" in kinds,
                description=field.get("description") or field.get("title") or name,
                semantic_disposition=_disposition(field),
            )
        )
    if not fields:
        raise ValueError("A public read projection must declare serialized fields")
    return fields
