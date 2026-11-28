"""What a ticket's history says about the order between tickets (lot 29a).

The event is written on the FOLLOWING ticket, whose wait changes: a ticket before it
added, removed by the owner, or deleted with its own ticket. One builder for every
writer, so the payload has one shape: ``predecessor_id`` and, for a removal, its
``reason``. This module imports no repository, so the repository itself can call it
when a ticket is deleted.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.workboard.constants import ActorKind, TicketEventKind
from src.domains.workboard.models import WorkboardTicket, WorkboardTicketEvent, WorkboardTicketLink

#: Why a ticket before left the order, as the history's payload says it.
REASON_REMOVED = "removed"
REASON_DELETED = "deleted"


def link_event(
    *,
    successor_id: UUID,
    predecessor_id: UUID,
    owner_id: UUID,
    kind: TicketEventKind,
    reason: str | None = None,
) -> WorkboardTicketEvent:
    """The history entry of one change in what a ticket comes after.

    Args:
        successor_id: The following ticket, whose history it is.
        predecessor_id: The ticket it comes after, or no longer does.
        owner_id: The owner, who orders their board.
        kind: ``link_added`` or ``link_removed``.
        reason: For a removal, :data:`REASON_REMOVED` or :data:`REASON_DELETED`.

    Returns:
        The unsaved row.
    """
    payload: dict[str, object] = {"predecessor_id": str(predecessor_id)}
    if reason is not None:
        payload["reason"] = reason
    return WorkboardTicketEvent(
        ticket_id=successor_id,
        actor_kind=ActorKind.USER.value,
        actor_user_id=owner_id,
        kind=kind.value,
        payload=payload,
    )


async def record_departing_tickets(db: AsyncSession, ticket_id: UUID, *, owner_id: UUID) -> None:
    """Before a ticket and its sub-tickets go, tell each ticket that came after one.

    The links themselves go with the rows (CASCADE); what would be lost is WHY a
    ticket that waited stopped waiting. Only the tickets that stay are told.

    Args:
        db: The deleting session, under the owner's fence.
        ticket_id: The ticket being deleted.
        owner_id: Its owner — only an owner deletes, and links stay on one board.
    """
    going = select(WorkboardTicket.id).where(
        or_(WorkboardTicket.id == ticket_id, WorkboardTicket.parent_id == ticket_id)
    )
    rows = await db.execute(
        select(WorkboardTicketLink.successor_id, WorkboardTicketLink.predecessor_id)
        .where(
            WorkboardTicketLink.predecessor_id.in_(going),
            WorkboardTicketLink.successor_id.not_in(going),
        )
        .order_by(WorkboardTicketLink.created_at, WorkboardTicketLink.id)
    )
    db.add_all(
        link_event(
            successor_id=successor_id,
            predecessor_id=predecessor_id,
            owner_id=owner_id,
            kind=TicketEventKind.LINK_REMOVED,
            reason=REASON_DELETED,
        )
        for successor_id, predecessor_id in rows.all()
    )
    await db.flush()
