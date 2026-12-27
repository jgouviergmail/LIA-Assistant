"""The leaves of a ticket's summary, as every reader of the board publishes them (ADR-276).

``tools/workboard_tools._ticket_summary`` hands back one bounded view of a
ticket — to a listing, to the ticket read in full, to each of its steps. The
manifests that return one declare the same leaves from here, so a field the
summary gains is published once for the three places it appears.

Beside ``catalogue_manifests`` rather than inside it: that file sits at the
logical-SLOC cap, and nothing here depends on a tool's own manifest.
"""

from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.workboard.category_manifest import category_output
from src.domains.agents.workboard.lane_manifest import lane_output


def ticket_summary_outputs(prefix: str) -> list[OutputFieldSchema]:
    """The summary leaves every workboard reader actually produces.

    Args:
        prefix: Where the ticket sits in the payload (``tickets[]``, ``ticket``…).

    Returns:
        One published output per leaf of the summary.
    """
    return [
        OutputFieldSchema(
            path=f"{prefix}.id",
            type="string",
            description="Ticket UUID",
            semantic_type="ticket_id",
        ),
        OutputFieldSchema(
            path=f"{prefix}.title", type="string", description="Ticket title", semantic_type="Text"
        ),
        OutputFieldSchema(
            path=f"{prefix}.status",
            type="string",
            description="Workboard column",
            semantic_type="ticket_status",
        ),
        OutputFieldSchema(
            path=f"{prefix}.priority",
            type="string",
            description="Priority",
            semantic_type="ticket_priority",
        ),
        category_output(prefix),
        lane_output(prefix),
        OutputFieldSchema(
            path=f"{prefix}.start_at",
            type="string",
            nullable=True,
            description="Start instant (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path=f"{prefix}.due_at",
            type="string",
            nullable=True,
            description="Due instant (ISO 8601)",
            semantic_type="datetime",
        ),
    ]


__all__ = ["ticket_summary_outputs"]
