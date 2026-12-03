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

from dataclasses import asdict

from src.core.config import settings
from src.domains.agents.registry.catalogue import (
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
)
from src.domains.agents.registry.output_declarations import outcome_output
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import CONFIRMATION_ENVELOPE

#: A ticket named by its id OR its exact title: the tool resolves it on the caller's own
#: board and refuses an ambiguous title, so no type forces an id on it (review §17).
TICKET_DESIGNATION = SemanticDisposition(
    "control", "A ticket of the caller's own board by id or exact title, resolved by the tool"
)
#: The owner's policy for a kept contract.
_CLOSE_POLICY = SemanticDisposition(
    "control", "Owner's policy: a kept contract closes the ticket, or waits for validation"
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
        semantic_disposition=_CLOSE_POLICY,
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
            "items": {
                "type": "string",
                "maxLength": settings.workboard_title_max_chars,
                "x-semantic-disposition": asdict(TICKET_DESIGNATION),
            },
            "maxItems": settings.workboard_max_predecessors_per_ticket,
        },
        semantic_disposition=SemanticDisposition(
            "control",
            "The board's own order for this ticket; never a dependency between plan steps",
        ),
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
            semantic_disposition=_CLOSE_POLICY,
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
            semantic_disposition=SemanticDisposition(
                "description", "The contract's last verdict, decided by its check; not a plan step"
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
            semantic_disposition=SemanticDisposition(
                "description", "The ticket's order on the board; never a plan step dependency"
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
        semantic_disposition=SemanticDisposition(
            "description", "Exact count of open tickets it waits for on the board"
        ),
    )


def confirmation_outputs(draft: str) -> list[OutputFieldSchema]:
    """What a writing ticket tool returns: its verdict and the card the person confirms.

    Args:
        draft: What the confirmation card holds, for THIS tool.

    Returns:
        The two published outputs.
    """
    return [
        outcome_output("Whether exact confirmation was prepared"),
        OutputFieldSchema(
            path="draft",
            type="object",
            description=draft,
            semantic_disposition=CONFIRMATION_ENVELOPE,
        ),
    ]
