"""One-line declarations of the outputs whose meaning recurs in every family.

A tool's verdict, an exact count and a container of returned items say the same thing in
every manifest; declaring each through ONE function keeps their dispositions alike and a
manifest readable (native semantics lot 5c). The fields produced are exactly those of a
hand-written ``OutputFieldSchema``: the planner reads the same path and type.
"""

from src.core.field_names import FIELD_WHERE
from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.registry.value_dispositions import (
    EXACT_COUNT,
    OUTCOME_FLAG,
    RESULT_COLLECTION,
)


def outcome_output(description: str, path: str = "success") -> OutputFieldSchema:
    """The call's own verdict.

    Args:
        description: What the verdict says for THIS tool.
        path: Where the payload carries it.

    Returns:
        The published boolean output.
    """
    return OutputFieldSchema(
        path=path, type="boolean", description=description, semantic_disposition=OUTCOME_FLAG
    )


def count_output(path: str, description: str, *, nullable: bool = False) -> OutputFieldSchema:
    """An exact figure about the result itself (ADR-185).

    Args:
        path: Where the payload carries it.
        description: What it counts.
        nullable: Whether the payload may carry null there.

    Returns:
        The published integer output.
    """
    return OutputFieldSchema(
        path=path,
        type="integer",
        description=description,
        nullable=nullable,
        semantic_disposition=EXACT_COUNT,
    )


def collection_output(
    path: str,
    description: str,
    *,
    kind: str = "array",
    nullable: bool = False,
    of: str | None = None,
) -> OutputFieldSchema:
    """A list or record whose own fields are declared one by one beside it.

    Args:
        path: Where the payload carries it.
        description: What it holds.
        kind: ``array`` or ``object``.
        nullable: Whether the payload may carry null there.
        of: The ontology class each item (or the record) is, when its fields mean
            what that class relates (ADR-335 amendment 2026-12-06): the container is
            typed by it instead of the plain collection disposition.

    Returns:
        The published container output.
    """
    return OutputFieldSchema(
        path=path,
        type=kind,
        description=description,
        nullable=nullable,
        semantic_type=of,
        semantic_disposition=None if of else RESULT_COLLECTION,
    )


__all__ = ["collection_output", "count_output", "outcome_output"]


def place_text_output(card_key: str) -> OutputFieldSchema:
    """A card's place as ONE text, its name then its address (ADR-335 amendment).

    Every card that has a place names it in the same field, filled by
    ``core.place_text``: the one door a plan chains to reach that place, whatever the
    provider. Its type is the ontology's « postal address or location description ».

    Args:
        card_key: The cards' key (``events``, ``places``).

    Returns:
        The published ``<card>[].where`` output.
    """
    return OutputFieldSchema(
        path=f"{card_key}[].{FIELD_WHERE}",
        type="string",
        nullable=True,
        description=(
            "Where it is, as ONE text a person and a geocoder read: its name (an event's "
            "label) then its address, each said once; absent when it names no place"
        ),
        semantic_type="physical_address",
    )
