"""What a ticket comes after: the owner's order, written with the ticket (lot 29).

The order is part of the ticket's own write — ``after`` on a creation and on an
update (:class:`WorkboardService`) — and never a door of its own: a ticket handed
to LIA at birth must not be claimable before it is told what it waits for, and a
second request would leave the sweep that window. This module holds the rules
that write obeys, each with one place:

- **the owner orders their own board.** A peer who holds a ticket reads the order
  and cannot change it, and every ticket named is one of the SAME owner — another
  board's ticket is answered « unknown », like a deleted or an invented one, so an
  id cannot be probed;
- **the list is bounded** by ``WORKBOARD_MAX_PREDECESSORS_PER_TICKET``, which also
  bounds what a run reads of them (each hands over one bounded result);
- **an order never loops, and two writers never cross.** The check walks what
  already comes after the ticket, under the board's mutation fence
  (:func:`lock_mutation_ticket`): it locks the OWNER's account row first
  (``FOR NO KEY UPDATE``), so two writers of one board are serialised whichever
  tickets they hold, and the second one reads the first one's link. The ticket's
  own row lock could not do it — each writer holds a different ticket;
- **the history says it,** on the FOLLOWING ticket (:mod:`link_history`);
- **a reader is told the bound the write enforces** (ADR-184): the order around a
  ticket leaves in the API's shape through :func:`read_ticket_links`, for the
  screen and for the assistant alike, and a confirmation names the tickets of an
  order through :func:`order_titles` — the owner's own, or « unknown ».
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import raise_invalid_input
from src.domains.workboard.constants import TicketEventKind, WorkboardError
from src.domains.workboard.link_history import REASON_REMOVED, link_event
from src.domains.workboard.link_queries import closes_a_loop, predecessor_ids, read_links
from src.domains.workboard.models import (
    WorkboardTicket,
    WorkboardTicketEvent,
    WorkboardTicketLink,
)
from src.domains.workboard.schemas import LinkedTicket, TicketLinks

logger = structlog.get_logger(__name__)


def refuse_oversized_order(count: int) -> None:
    """Refuse an order naming more tickets than one ticket may come after.

    One bound, applied wherever a list of tickets is read: by the write, and by
    whoever resolves names before it — a list too long then costs no lookup.

    Args:
        count: How many distinct tickets the order names.

    Raises:
        ValidationError: More than ``workboard_max_predecessors_per_ticket``.
    """
    if count > settings.workboard_max_predecessors_per_ticket:
        raise_invalid_input(WorkboardError.TOO_MANY_PREDECESSORS.value)


async def asked_order(
    db: AsyncSession, owner_id: UUID, ticket_id: UUID | None, after: Sequence[UUID]
) -> list[UUID]:
    """The tickets an owner asks one to come after, once each, or a refusal.

    Args:
        db: The caller's session.
        owner_id: The board's owner.
        ticket_id: The following ticket, or None for one about to be created.
        after: What the request names.

    Returns:
        The distinct tickets, in the order asked.

    Raises:
        ValidationError: Too many tickets, the ticket itself, or one that is not
            of the owner's board.
    """
    wanted = list(dict.fromkeys(after))
    refuse_oversized_order(len(wanted))
    if ticket_id is not None and ticket_id in wanted:
        raise_invalid_input(WorkboardError.LINK_CYCLE.value)
    if wanted:
        found = await db.scalars(
            select(WorkboardTicket.id).where(
                WorkboardTicket.id.in_(wanted), WorkboardTicket.owner_user_id == owner_id
            )
        )
        if len(set(found.all())) != len(wanted):
            raise_invalid_input(WorkboardError.LINK_UNKNOWN.value)
    return wanted


async def order_titles(db: AsyncSession, owner_id: UUID, after: Sequence[UUID]) -> list[str]:
    """The titles of the tickets an order names, as a confirmation says them.

    Args:
        db: The caller's session.
        owner_id: The board's owner: a ticket of another board is not named.
        after: The tickets of the order.

    Returns:
        One title per distinct ticket, in the order asked.

    Raises:
        ValidationError: A ticket that is not of the owner's board — deleted
            since, invented, or somebody else's: the same « unknown ».
    """
    wanted = list(dict.fromkeys(after))
    if not wanted:
        return []
    rows = await db.execute(
        select(WorkboardTicket.id, WorkboardTicket.title).where(
            WorkboardTicket.id.in_(wanted), WorkboardTicket.owner_user_id == owner_id
        )
    )
    titles = dict(rows.tuples().all())
    if len(titles) != len(wanted):
        raise_invalid_input(WorkboardError.LINK_UNKNOWN.value)
    return [titles[ticket_id] for ticket_id in wanted]


async def read_ticket_links(db: AsyncSession, ticket_id: UUID, reader_id: UUID) -> TicketLinks:
    """The order around one ticket, in the API's shape, with the bound the write enforces.

    Args:
        db: The caller's session.
        ticket_id: A ticket the caller already checked the reader may see.
        reader_id: Whose sight decides what is named and what is only counted.

    Returns:
        The tickets it comes after and those that come after it, each with its
        exact hidden count, and how many a ticket may come after.
    """
    view = await read_links(db, ticket_id, reader_id)
    return TicketLinks(
        after=[LinkedTicket.model_validate(ticket) for ticket in view.after],
        after_hidden=view.after_hidden,
        then=[LinkedTicket.model_validate(ticket) for ticket in view.then],
        then_more=view.then_more,
        then_hidden=view.then_hidden,
        max_after=settings.workboard_max_predecessors_per_ticket,
    )


async def write_order(
    db: AsyncSession, ticket: WorkboardTicket, actor_id: UUID, after: Sequence[UUID]
) -> list[WorkboardTicketEvent]:
    """Replace the tickets a ticket comes after with ``after``.

    The caller holds the board's mutation fence: the ticket's row, and the
    owner's account row before it.

    Args:
        db: The writing session; the caller owns the commit.
        ticket: The following ticket.
        actor_id: The caller — the ticket's owner.
        after: Every ticket it must now come after; repeats count once, an
            empty list clears the order.

    Returns:
        The history entries written, in order — none when nothing changed.

    Raises:
        ValidationError: A peer, too many tickets, one that is not of the
            owner's board, or an order that would loop.
    """
    if ticket.owner_user_id != actor_id:
        raise_invalid_input(WorkboardError.PEER_CANNOT_EDIT_FIELD.value)
    wanted = await asked_order(db, actor_id, ticket.id, after)
    current = await predecessor_ids(db, ticket.id)
    added = [before for before in wanted if before not in current]
    removed = [before for before in current if before not in wanted]
    if added and await closes_a_loop(db, ticket.id, added):
        raise_invalid_input(WorkboardError.LINK_CYCLE.value)
    if removed:
        await db.execute(
            delete(WorkboardTicketLink).where(
                WorkboardTicketLink.successor_id == ticket.id,
                WorkboardTicketLink.predecessor_id.in_(removed),
            )
        )
    events = [
        *(_event(ticket.id, before, actor_id, TicketEventKind.LINK_ADDED) for before in added),
        *(_event(ticket.id, before, actor_id, TicketEventKind.LINK_REMOVED) for before in removed),
    ]
    db.add_all(
        WorkboardTicketLink(predecessor_id=before, successor_id=ticket.id) for before in added
    )
    db.add_all(events)
    await db.flush()
    if events:
        logger.info(
            "workboard_ticket_order_set",
            ticket_id=str(ticket.id),
            owner_id=str(actor_id),
            added=len(added),
            removed=len(removed),
        )
    return events


def _event(
    ticket_id: UUID, before: UUID, owner_id: UUID, kind: TicketEventKind
) -> WorkboardTicketEvent:
    """One history entry of a change of order, on the following ticket."""
    return link_event(
        successor_id=ticket_id,
        predecessor_id=before,
        owner_id=owner_id,
        kind=kind,
        reason=REASON_REMOVED if kind is TicketEventKind.LINK_REMOVED else None,
    )
