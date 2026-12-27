"""What a model is told about the two built-in lanes of the workboard (ADR-276).

Every board carries two lanes that are nobody's category: « ideas » and
« bugs ». A ticket filed in one is held by the administration of the instance
and read by its administrators. The assistant does three things with one — it
READS a ticket's lane, it NARROWS the board to one, and it FILES a ticket in
one — always by the board's own VALUE: the lanes are named by translation, so
there is no name to resolve, and the answer words them in the person's
language.

Kept in its own module, beside ``category_manifest``: the three ticket
manifests that take a lane share ONE parameter here, whose closed list is
derived from the enum the request enforces, so the published bound cannot
drift from the enforced one (ADR-184).
"""

from typing import Final

from src.domains.agents.registry.catalogue import (
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import EXACT_COUNT, RESULT_COLLECTION
from src.domains.workboard.constants import FeedbackLane

#: The board's own values, in board order.
LANE_VALUES: Final[tuple[str, ...]] = tuple(lane.value for lane in FeedbackLane)

#: What the two lanes ARE, said wherever a model meets one. Short on purpose:
#: several manifests carry it, and each is paid for on every turn that binds it.
BUILT_IN_LANES: Final = (
    "The board also has two built-in lanes, 'ideas' and 'bugs', which are no "
    "category: a ticket filed in one is held by the administration of the "
    "instance and read by its administrators"
)

#: WHEN a ticket is filed there, said where the decision is taken (the creation).
#: The lane « ideas » is not the column « idea »: one is a suggestion somebody
#: else reads, the other a note of the person's own — a model told nothing
#: files one as the other.
FILED_FOR_THE_ADMINISTRATORS: Final = (
    "Pass lane, never a category, only when the user wants the people who run "
    "this LIA to read it: a suggestion about LIA ('ideas'), something of LIA "
    "that went wrong ('bugs') — 'report this bug', 'suggest this to the "
    "administrators'. A personal idea or note is NOT that: it stays an ordinary "
    "ticket, in the 'idea' column when merely noted. The confirmation card says "
    "who will read the ticket"
)


def lane_parameter(description: str) -> ParameterSchema:
    """The ``lane`` parameter of a ticket tool: a built-in lane, by its value.

    Args:
        description: What naming a lane does for THIS tool.

    Returns:
        The published parameter, with the closed list the request enforces.
    """
    return ParameterSchema(
        name="lane",
        type="string",
        required=False,
        description=description,
        constraints=[ParameterConstraint(kind="enum", value=list(LANE_VALUES))],
        semantic_disposition=SemanticDisposition(
            "control", "One of the board's two built-in lanes, by the board's own value"
        ),
    )


def lane_output(prefix: str) -> OutputFieldSchema:
    """The ``lane`` leaf of a ticket a reader returns.

    Args:
        prefix: Where the ticket sits in the payload.

    Returns:
        The published output field.
    """
    return OutputFieldSchema(
        path=f"{prefix}.lane",
        type="string",
        nullable=True,
        description=(
            "The built-in lane the ticket is filed in, 'ideas' or 'bugs': the "
            "administration of the instance holds it; null for a ticket filed in none"
        ),
        semantic_disposition=SemanticDisposition(
            "description", "Which built-in lane of the board the ticket is filed in"
        ),
    )


def filed_by_output(prefix: str) -> OutputFieldSchema:
    """The ``filed_by`` leaf: whose ticket an administrator is reading.

    Args:
        prefix: Where the ticket sits in the payload.

    Returns:
        The published output field.
    """
    return OutputFieldSchema(
        path=f"{prefix}.filed_by",
        type="string",
        nullable=True,
        description=(
            "Name of the account that filed the ticket, given only to an "
            "administrator reading somebody else's ticket of a built-in lane; "
            "null for the user's own tickets"
        ),
        semantic_disposition=SemanticDisposition(
            "description", "Display name of the account a built-in lane's ticket belongs to"
        ),
    )


def built_in_lane_outputs() -> list[OutputFieldSchema]:
    """What the categories' reader says of the two built-in lanes.

    Returns:
        The published output fields.
    """
    return [
        OutputFieldSchema(
            path="built_in_lanes",
            type="array",
            description="The two built-in lanes every board has, each said even when empty",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="built_in_lanes[].lane",
            type="string",
            description="The lane's value: 'ideas' or 'bugs'",
            semantic_disposition=SemanticDisposition(
                "description", "Which built-in lane of the board the count is about"
            ),
        ),
        OutputFieldSchema(
            path="built_in_lanes[].tickets",
            type="integer",
            description="EXACT number of tickets filed in it, over the whole board the user sees",
            semantic_disposition=EXACT_COUNT,
        ),
    ]


__all__ = [
    "BUILT_IN_LANES",
    "FILED_FOR_THE_ADMINISTRATORS",
    "LANE_VALUES",
    "built_in_lane_outputs",
    "filed_by_output",
    "lane_output",
    "lane_parameter",
]
