"""What a model is told about a ticket's contract and its order (lot 29).

Two things a ticket of the workboard may carry beside its brief:

- **a contract « Terminé quand… »**: the points that must be TRUE for the ticket
  to be done. When LIA runs the ticket it checks each of them against what it
  really did before it hands the ticket back, and goes again by itself a bounded
  number of times while one is missing;
- **an order**: the tickets it comes after. LIA takes it only once every one of
  them is closed, and reads what they delivered.

Kept in its own module, beside ``category_manifest``: the two writing manifests
share ONE parameter each here and the two reading manifests ONE set of outputs,
so a bound the service enforces is published once and cannot drift between
them (ADR-184) — the contract's two bounds and the order's are read from the
settings the service reads.
"""

from src.core.config import settings
from src.domains.agents.registry.catalogue import (
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
)

#: Said by both writing tools: what a contract is FOR, so a model writes
#: checkable points and not a second description.
_CONTRACT_PURPOSE = (
    "When LIA runs the ticket it checks each point against what it really did "
    "before handing the ticket back, and goes again by itself while one is "
    "missing. Write facts that can be checked ('the report is sent to Marie'), "
    "never a restatement of the task."
)

#: Said by both writing tools: what an order DOES.
_ORDER_EFFECT = (
    "LIA takes this ticket only once every one of them is done, and reads what "
    "they delivered. Each is one of the user's OWN tickets, named by its id or "
    "its exact title; a loop is refused."
)


def done_when_parameter(description: str) -> ParameterSchema:
    """The ``done_when`` parameter of a writing ticket tool: the contract.

    Args:
        description: What giving a contract does for THIS tool.

    Returns:
        The published parameter, with the two bounds the service enforces.
    """
    return ParameterSchema(
        name="done_when",
        type="string",
        required=False,
        description=(
            f"{description} One point per line, at most "
            f"{settings.workboard_contract_max_criteria} points. {_CONTRACT_PURPOSE}"
        ),
        constraints=[
            ParameterConstraint(kind="max_length", value=settings.workboard_done_when_max_chars)
        ],
        semantic_type="Text",
    )


def close_when_met_parameter(description: str) -> ParameterSchema:
    """The ``close_when_met`` parameter of a writing ticket tool.

    Args:
        description: What the switch does for THIS tool.

    Returns:
        The published parameter.
    """
    return ParameterSchema(
        name="close_when_met",
        type="boolean",
        required=False,
        description=(
            f"{description} true closes the ticket by itself once every point "
            "of its contract is met; otherwise it waits for the user's "
            "validation. Set it only when the user asks for it, and only with a "
            "contract."
        ),
    )


def after_parameter(description: str) -> ParameterSchema:
    """The ``after`` parameter of a writing ticket tool: the order.

    Args:
        description: What giving the list does for THIS tool.

    Returns:
        The published parameter, with the bound the service enforces.
    """
    return ParameterSchema(
        name="after",
        type="array",
        required=False,
        description=(
            f"{description} At most "
            f"{settings.workboard_max_predecessors_per_ticket} tickets. {_ORDER_EFFECT}"
        ),
        schema={
            "type": "array",
            "items": {"type": "string", "maxLength": settings.workboard_title_max_chars},
            "maxItems": settings.workboard_max_predecessors_per_ticket,
        },
    )


def contract_and_order_outputs() -> list[OutputFieldSchema]:
    """What a full read of one ticket says of its contract and of its order.

    Returns:
        The published outputs of ``get_ticket_tool`` for the two.
    """
    return [
        OutputFieldSchema(
            path="ticket.done_when",
            type="string",
            nullable=True,
            description="Its contract: the points that must be true, one per line; null for none",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="ticket.close_when_met",
            type="boolean",
            description="Whether a kept contract closes the ticket by itself",
        ),
        OutputFieldSchema(
            path="contract",
            type="object",
            nullable=True,
            description=(
                "What the LAST check of the contract found — outcome (met | retry | "
                "unmet | blocked | unverified), each point with its status (met | "
                "missing | blocked) and the proof, the question on a blocker, why "
                "nothing was judged; null when it was never checked. Never state a "
                "point as met from anything else"
            ),
        ),
        OutputFieldSchema(
            path="order",
            type="object",
            description=(
                "The tickets it comes after (comes_after) and those that come after "
                "it (followed_by, the oldest first; followed_by_more counts the "
                "rest exactly), by id, title and column, each with the EXACT "
                "number the reader cannot see (*_hidden)"
            ),
        ),
    ]


def waits_on_output() -> OutputFieldSchema:
    """What a listing says of each ticket's order.

    Returns:
        The published output of ``list_tickets_tool``.
    """
    return OutputFieldSchema(
        path="tickets[].waits_on",
        type="integer",
        description=(
            "EXACT number of OPEN tickets it comes after: above 0, LIA does not " "take it yet"
        ),
    )
