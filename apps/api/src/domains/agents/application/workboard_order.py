"""What an update does to the order between tickets, as its confirmation says it (lot 29).

A ticket row holds no order, and an update names tickets by id: the card says, by
TITLE, what the ticket came after and what it will come after, and the proposal
pins what it named. Three rules, each with one place here:

- **the order is the OWNER's.** A holder's request is read as leaving the order
  alone — nothing is named, nothing is pinned — and the source refuses it with the
  code it gives every field a holder may not change. Resolving the tickets first
  would answer « unknown » for one id and « not yours to change » for another: a
  way to probe the owner's board;
- **a ticket renamed, deleted or reordered since the proposal makes it stale,**
  through the proposal's state: the person never confirms a ticket under a name
  it no longer has;
- **what was confirmed is what is persisted,** proven from the links themselves
  once the source wrote them, never from the absence of an error.
"""

from dataclasses import dataclass
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.workboard.link_queries import predecessor_ids
from src.domains.workboard.link_service import order_titles, refuse_oversized_order
from src.domains.workboard.models import WorkboardTicket


@dataclass(frozen=True)
class OrderChange:
    """The order of one ticket before an update and as the update asks it.

    Attributes:
        current: The tickets it comes after now, oldest link first.
        wanted: The tickets it is asked to come after, once each.
        before: The titles of ``current``.
        after: The titles of ``wanted``.
    """

    current: list[UUID]
    wanted: list[UUID]
    before: list[str]
    after: list[str]

    def state(self) -> dict[str, JsonValue]:
        """What the proposal pins: the links in place and every title it named."""
        return {
            "current": [str(ticket_id) for ticket_id in self.current],
            "wanted": [str(ticket_id) for ticket_id in self.wanted],
            "before": list(self.before),
            "after": list(self.after),
        }


async def read_order_change(
    db: AsyncSession, ticket: WorkboardTicket, actor_id: UUID, after: list[UUID] | None
) -> OrderChange | None:
    """The change of order an update asks for, or None when it asks for none.

    Args:
        db: The caller's session.
        ticket: The ticket updated.
        actor_id: Who asks.
        after: The request's whole new list, or None when it leaves the order.

    Returns:
        The order before and after with its titles; None when the request does
        not mention the order, or when the actor is not the ticket's owner — the
        source refuses that request itself.

    Raises:
        ValidationError: More tickets than one may come after, or a named ticket
            that is not of the owner's board (stable codes).
    """
    if after is None or ticket.owner_user_id != actor_id:
        return None
    wanted = list(dict.fromkeys(after))
    # The service's own bound, before anything is read: a list too long is
    # refused with the code the write would give, never resolved first.
    refuse_oversized_order(len(wanted))
    current = await predecessor_ids(db, ticket.id)
    return OrderChange(
        current=current,
        wanted=wanted,
        before=await order_titles(db, actor_id, current),
        after=await order_titles(db, actor_id, wanted),
    )


async def verify_order(db: AsyncSession, ticket_id: UUID, after: list[UUID] | None) -> None:
    """Prove the links a confirmed update asked for are the ones in place.

    Args:
        db: The writing session, after the source wrote.
        ticket_id: The ticket updated.
        after: The confirmed list, or None when the update left the order alone.

    Raises:
        ValueError: The persisted order differs from the confirmed one.
    """
    if after is not None and set(await predecessor_ids(db, ticket_id)) != set(after):
        raise ValueError("Source persisted a different order")
