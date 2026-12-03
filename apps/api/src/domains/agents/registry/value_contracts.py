"""Lightweight semantic field contracts, without importing semantic services."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from pydantic import GetJsonSchemaHandler, JsonValue
    from pydantic_core import CoreSchema


class SemanticContractError(ValueError):
    """A safe audit diagnostic containing code-owned identities, never payloads."""


@dataclass(frozen=True)
class SemanticDisposition:
    """Explain why a public value is not an ontology entity or relation.

    This maintenance metadata is never an instruction to a model, and does not
    classify descendants of an object or array.
    """

    category: Literal["description", "control", "private", "dynamic"]
    reason: str

    def __post_init__(self) -> None:
        if self.category not in {"description", "control", "private", "dynamic"}:
            raise SemanticContractError("Unknown semantic disposition category")
        if not self.reason.strip():
            raise SemanticContractError("A semantic disposition needs a reason")

    def __get_pydantic_json_schema__(
        self, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> dict[str, JsonValue]:
        """Keep native Annotated metadata without replacing the generated schema.

        LangChain copies a field's Annotated metadata to its public subset model,
        but does not preserve Field.json_schema_extra at that boundary.
        """
        return {
            **handler(core_schema),
            "x-semantic-disposition": {"category": self.category, "reason": self.reason},
        }


@dataclass(frozen=True)
class SemanticFieldRole:
    """An explicit field contract, never a relation inferred from its name."""

    role: str
    entity_types: tuple[str, ...] = ()
    accepted_types: tuple[str, ...] = ()
    predicates: tuple[str, ...] = ()
    entity_predicates: tuple[tuple[str, str], ...] = ()


def semantic_role_dict(role: SemanticFieldRole) -> dict[str, object]:
    """Publish the same exact role constraints used to admit a semantic binding."""
    result: dict[str, object] = {
        "role": role.role,
        "entity_types": list(role.entity_types),
        "accepted_types": list(role.accepted_types),
        "predicates": list(role.predicates),
    }
    if role.entity_predicates:
        result["entity_predicates"] = [list(pair) for pair in role.entity_predicates]
    return result


def _role_strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, list | tuple) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise SemanticContractError("A semantic role member must be a nonempty string sequence")
    return tuple(value)


def semantic_role_from_value(value: object) -> SemanticFieldRole | None:
    """Read the role's complete wire vocabulary at both audit and runtime boundaries."""
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise SemanticContractError("A semantic role must be an object")
    name = value.get("role")
    if not isinstance(name, str) or not name.strip():
        raise SemanticContractError("A semantic role needs a nonempty role")
    pairs = value.get("entity_predicates", ())
    if not isinstance(pairs, list | tuple):
        raise SemanticContractError("A semantic role needs entity/predicate pairs")
    parsed = [_role_strings(pair) for pair in pairs]
    if any(len(pair) != 2 for pair in parsed):
        raise SemanticContractError("A semantic role needs entity/predicate pairs")
    return SemanticFieldRole(
        name,
        _role_strings(value.get("entity_types", ())),
        _role_strings(value.get("accepted_types", ())),
        _role_strings(value.get("predicates", ())),
        tuple((pair[0], pair[1]) for pair in parsed),
    )
