"""The built-in lanes' own rules: what a write does to a ticket's lane and holder (ADR-276).

Every board carries two built-in lanes, « Idées » and « Bugs »
(:class:`~src.domains.workboard.constants.FeedbackLane`). A lane is a mark on
the ticket; a ticket that carries it is held by the administration and filed
under no category. No constraint of the database says so — a foreign-key action
touches two of those columns — so the rule has one place, here, read by every
door that writes a ticket (creation, update, drag-and-drop).

Five decisions, each pure:

- **a write files a ticket in ONE lane** (:class:`Filing`): a category, the
  unfiled lane or a built-in lane. The schemas refuse two of them together;
  « not mentioned » leaves the ticket where it is;
- **a built-in lane fixes the holder** (:func:`lane_move`, :func:`lane_holder`):
  naming LIA or a person for a ticket that ends in a lane is refused with the
  board's stable code. Leaving the lane is filing the ticket elsewhere, and the
  same request may then name its holder;
- **entering a lane ends LIA's part in the ticket** (:func:`end_lias_part`): a
  claim of LIA's is revoked the way the domain revokes one — the run in flight
  then settles on nothing instead of handing a lane ticket back to a person —
  and a draft waiting for confirmation is dropped, since nobody could run its
  answer;
- **whoever acts on a ticket signs it** (:func:`signed_as`): its owner as
  themselves, an administrator acting on a ticket the administration holds as
  the administration, anybody else as a connection. An administrator has a
  HOLDER's rights there, through the service's own refusals of a holder — the
  column, the priority, the dates, a comment; never the owner's words, the
  lane, a hand-over or a deletion;
- **the administration follows what it is handed** (:func:`new_holder_follows`):
  the holder's follow flag is rewritten each time the holder changes — off for
  a person and for LIA, since nobody inherits a subscription, on for the
  administration, whose administrators may then switch it off.

A lane is entered by an explicit instruction only: it lets every administrator
of the instance read the ticket, so it is never inherited from a parent.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING
from uuid import UUID

from src.core.exceptions import raise_invalid_input
from src.domains.workboard.constants import ActorKind, AssigneeKind, WorkboardError

if TYPE_CHECKING:
    from src.domains.workboard.models import WorkboardTicket


@dataclass(frozen=True)
class Filing:
    """Where a write files a ticket; all unset means « not mentioned ».

    Attributes:
        category_id: One of the owner's categories.
        clear: The unfiled lane.
        lane: A built-in lane (a :class:`FeedbackLane` value).
    """

    category_id: UUID | None = None
    clear: bool = False
    lane: str | None = None

    @property
    def named(self) -> bool:
        """Whether the write says anything about the ticket's lane."""
        return self.category_id is not None or self.clear or self.lane is not None


class LaneMove(Enum):
    """What a write does to a ticket, as far as the built-in lanes go."""

    #: Where it was: outside them, in the same one, or from one to the other —
    #: the administration held it before and still does.
    STAYS = "stays"
    ENTERS = "enters"
    LEAVES = "leaves"


def lane_move(current_lane: str | None, filing: Filing, *, holder_named: bool) -> LaneMove:
    """Decide what a write does to a ticket's place among the built-in lanes.

    Args:
        current_lane: The built-in lane the ticket is in, or None.
        filing: Where the write files it.
        holder_named: Whether the same write names who holds it.

    Returns:
        Whether the ticket enters a built-in lane, leaves them, or stays.

    Raises:
        ValidationError: ``workboard_lane_holder_fixed`` — the write names a
            holder for a ticket that ends in a built-in lane.
    """
    lane_after = filing.lane if filing.named else current_lane
    if lane_after is not None and holder_named:
        raise_invalid_input(WorkboardError.LANE_HOLDER_FIXED.value)
    if lane_after is not None and current_lane is None:
        return LaneMove.ENTERS
    if lane_after is None and current_lane is not None:
        return LaneMove.LEAVES
    return LaneMove.STAYS


def lane_holder(
    assignee: str, assignee_user_id: UUID | None, owner_id: UUID
) -> tuple[str, UUID | None]:
    """The stored holder of a ticket CREATED in a built-in lane.

    A creation always carries an ``assignee`` (« me » when nothing was said), so
    naming oneself is naming nobody else.

    Args:
        assignee: ``me`` | ``lia``, as the request says it.
        assignee_user_id: A connected account the request names, or None.
        owner_id: The owner-to-be.

    Returns:
        The administration's kind, and no account.

    Raises:
        ValidationError: ``workboard_lane_holder_fixed`` — LIA or somebody else
            is named.
    """
    if assignee == "lia" or assignee_user_id not in (None, owner_id):
        raise_invalid_input(WorkboardError.LANE_HOLDER_FIXED.value)
    return AssigneeKind.ADMIN.value, None


def new_holder_follows(assignee_kind: str) -> bool:
    """Whether a ticket's holder starts out following it, each time the holder changes.

    A person never inherits somebody else's subscription and sets their own;
    LIA has none. The administration starts with one: a report is handed to it
    by its author, who alone can add to it afterwards, and no other surface
    tells an administrator of another account's ticket — switched off at the
    hand-over, the author's answer to a question asked in a comment reached
    nobody. Any administrator may switch it off, for the whole administration.

    Args:
        assignee_kind: The new holder's kind (``AssigneeKind``).

    Returns:
        True for the administration, False for a person and for LIA.
    """
    return assignee_kind == AssigneeKind.ADMIN.value


def signed_as(owner_id: UUID, assignee_kind: str, actor_id: UUID) -> str:
    """How an account signs what it does on a ticket — an event, a comment.

    ONE rule, read by the service and by whoever verifies what it wrote. An
    account that is neither the owner nor an administrator of a ticket the
    administration holds reaches it as a connected holder: the board shows a
    ticket to nobody else.

    Args:
        owner_id: The ticket's owner.
        assignee_kind: Who holds it (``AssigneeKind``).
        actor_id: The account acting.

    Returns:
        The ``ActorKind`` value to store.
    """
    if actor_id == owner_id:
        return ActorKind.USER.value
    if assignee_kind == AssigneeKind.ADMIN.value:
        return ActorKind.ADMIN.value
    return ActorKind.PEER.value


def end_lias_part(ticket: WorkboardTicket) -> None:
    """Revoke what LIA still holds on a ticket that enters a built-in lane.

    Args:
        ticket: The row, locked by the caller.
    """
    # The claim: a run not started yet is refused at its start, one in flight
    # settles on nothing (both read `run_claimed_at`).
    ticket.run_claimed_at = None
    # The draft LIA put on the ticket for the person to confirm.
    ticket.pending_action = None


__all__ = [
    "Filing",
    "LaneMove",
    "end_lias_part",
    "lane_holder",
    "lane_move",
    "new_holder_follows",
    "signed_as",
]
