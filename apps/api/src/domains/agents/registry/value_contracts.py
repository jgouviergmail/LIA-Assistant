"""Lightweight semantic field contracts, without importing semantic services."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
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


class ImplicitSubject(StrEnum):
    """A subject a consumer resolves by itself from an EMPTY value, and a card can always be.

    A consumer declares what its empty value stands for (``SemanticFieldRole.empty_means``);
    a card kind declares the one subject every card of it describes
    (``semantic/card_entities.CardEntity.subject``). A chained field left empty on
    such a card loses nothing: the consumer resolves the same subject itself.
    """

    #: The person's own position: live, else freshly stored, else home (one cascade).
    OWN_POSITION = "own_position"


@dataclass(frozen=True)
class SemanticFieldRole:
    """What a CONSUMING parameter accepts from a chained source (ADR-335, 2026-12-06).

    Declared on the consumer only. A producer's field carries no role: its meaning
    is the relation the ontology establishes from the entity of the card holding it
    to the field's declared type (``semantic/source_grounding.py``), never a
    declaration written again on the field.

    Attributes:
        role: What the value is for the consumer (``location``), published to the planner.
        accepted_types: Types admitted besides the parameter's own semantic type.
        empty_means: The subject the consumer resolves by itself from an empty value,
            if any; a chained field left empty is refused otherwise.
    """

    role: str
    accepted_types: tuple[str, ...] = ()
    empty_means: ImplicitSubject | None = None


def accepted_value_types(role: SemanticFieldRole, semantic_type: str | None) -> frozenset[str]:
    """Every type a role-bearing parameter accepts: its own type and the role's admitted ones."""
    return frozenset({*role.accepted_types, *((semantic_type,) if semantic_type else ())})


def semantic_role_dict(role: SemanticFieldRole) -> dict[str, object]:
    """Publish the same exact role constraints used to admit a semantic binding."""
    published: dict[str, object] = {"role": role.role, "accepted_types": list(role.accepted_types)}
    if role.empty_means is not None:
        published["empty_means"] = role.empty_means.value
    return published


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
    return SemanticFieldRole(
        name, _role_strings(value.get("accepted_types", ())), _empty_means(value.get("empty_means"))
    )


def _empty_means(value: object) -> ImplicitSubject | None:
    if value is None:
        return None
    known = {subject.value: subject for subject in ImplicitSubject}
    if not isinstance(value, str) or value not in known:
        raise SemanticContractError("A semantic role's empty meaning must be a known subject")
    return known[value]
