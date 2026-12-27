"""The order between tickets: what one comes after, read once for every reader (lot 29a).

A link orders two tickets of ONE board (:class:`WorkboardTicketLink`). Four readers
ask about it, and each question has one answer here:

- **may the sweep take it?** :func:`no_open_predecessor`, a SQL rule both the scan
  that offers a ticket and the statement that claims it carry, so a ticket reopened
  between the two still holds the next one back;
- **how many open tickets does it wait on?** :func:`open_predecessor_counts`, an
  exact aggregate the board publishes beside its page;
- **which tickets, for this reader?** :func:`read_links`, through the board's ONE
  visibility predicate: a peer reads the tickets on their own board and how many
  others there are, never their titles. Nothing bounds how many tickets follow
  one, so that side is a bounded list, the oldest first, and the rest is counted;
- **what did the tickets before it deliver?** :func:`read_handoff`, as the RUN's
  holder sees them, so a peer's run never reads the owner's other tickets.

A ticket before is « done » when it is closed (:data:`CLOSED_STATUSES`): a result
waiting for the person's validation has not been accepted yet, and the next ticket
would build on it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.constants import WORKBOARD_SUCCESSORS_SHOWN_MAX
from src.domains.workboard.board_queries import personal_predicate, visible_predicate
from src.domains.workboard.comment_queries import latest_lia_comments
from src.domains.workboard.constants import CLOSED_STATUSES
from src.domains.workboard.models import WorkboardTicket, WorkboardTicketLink


@dataclass(frozen=True)
class LinkView:
    """The tickets around one ticket, as one reader sees them.

    Attributes:
        after: The tickets it comes after that the reader can see.
        after_hidden: How many more it comes after, on a board the reader cannot
            see — an exact count, so the cut is stated rather than silent.
        then: The tickets that come after it that the reader can see, the oldest
            first, at most ``WORKBOARD_SUCCESSORS_SHOWN_MAX`` of them.
        then_more: How many more the reader can see beyond that list — an exact
            count, so the cut is stated.
        then_hidden: How many more come after it, out of the reader's sight.
    """

    after: list[WorkboardTicket]
    after_hidden: int
    then: list[WorkboardTicket]
    then_more: int
    then_hidden: int


def no_open_predecessor() -> ColumnElement[bool]:
    """True when every ticket this one comes after is closed — the sweep's readiness.

    Correlated to the enclosing statement's ``workboard_tickets`` row, so it reads
    the same in the scan's ``SELECT`` and in the claim's ``UPDATE``.

    Returns:
        The condition.
    """
    before = aliased(WorkboardTicket)
    return ~exists().where(
        WorkboardTicketLink.successor_id == WorkboardTicket.id,
        WorkboardTicketLink.predecessor_id == before.id,
        before.status.not_in(CLOSED_STATUSES),
    )


async def open_predecessor_counts(db: AsyncSession, ticket_ids: list[UUID]) -> dict[UUID, int]:
    """How many OPEN tickets each of these tickets waits on.

    Args:
        db: The caller's session.
        ticket_ids: A page of tickets (the board's page size bounds the list).

    Returns:
        Ticket id -> its exact number of open tickets before it; a ticket absent
        from the mapping waits on nothing.
    """
    if not ticket_ids:
        return {}
    before = aliased(WorkboardTicket)
    rows = await db.execute(
        select(WorkboardTicketLink.successor_id, func.count())
        .join(before, before.id == WorkboardTicketLink.predecessor_id)
        .where(
            WorkboardTicketLink.successor_id.in_(ticket_ids),
            before.status.not_in(CLOSED_STATUSES),
        )
        .group_by(WorkboardTicketLink.successor_id)
    )
    return {successor_id: int(count) for successor_id, count in rows.all()}


async def predecessor_ids(db: AsyncSession, ticket_id: UUID) -> list[UUID]:
    """Every ticket this one comes after, whatever their board.

    Args:
        db: The caller's session.
        ticket_id: The following ticket.

    Returns:
        Their ids, oldest link first.
    """
    return list(
        (
            await db.scalars(
                select(WorkboardTicketLink.predecessor_id)
                .where(WorkboardTicketLink.successor_id == ticket_id)
                .order_by(WorkboardTicketLink.created_at, WorkboardTicketLink.id)
            )
        ).all()
    )


async def closes_a_loop(db: AsyncSession, ticket_id: UUID, before: Sequence[UUID]) -> bool:
    """Whether making ``ticket_id`` come after ``before`` would close a loop.

    It would when one of them already comes after the ticket, directly or through
    other tickets: everything downstream of the ticket is walked once (``UNION``,
    so an existing loop could not make the walk endless).

    Args:
        db: The caller's session, under the owner's fence.
        ticket_id: The ticket that would follow.
        before: The tickets it would come after.

    Returns:
        True when the order would bring the ticket back to itself.
    """
    if ticket_id in before:
        return True
    downstream = (
        select(WorkboardTicketLink.successor_id.label("id"))
        .where(WorkboardTicketLink.predecessor_id == ticket_id)
        .cte("downstream", recursive=True)
    )
    downstream = downstream.union(
        select(WorkboardTicketLink.successor_id).join(
            downstream, WorkboardTicketLink.predecessor_id == downstream.c.id
        )
    )
    return bool(await db.scalar(select(exists().where(downstream.c.id.in_(list(before))))))


async def _linked(
    db: AsyncSession, *, here: UUID, following: bool, reader_id: UUID, shown: int | None = None
) -> tuple[list[WorkboardTicket], int, int]:
    """The tickets on one side of ``here``, as the reader may read them.

    Args:
        db: The caller's session.
        here: The ticket read.
        following: True for the tickets that come after it, False for those before.
        reader_id: Whose sight decides.
        shown: How many visible tickets to list at most; None for every one.

    Returns:
        The visible tickets listed, oldest first; how many more are visible
        beyond them; how many the reader cannot see — the two counts exact.
    """
    if following:
        own, other = WorkboardTicketLink.predecessor_id, WorkboardTicketLink.successor_id
    else:
        own, other = WorkboardTicketLink.successor_id, WorkboardTicketLink.predecessor_id
    visible = visible_predicate(reader_id)
    in_sight, total = (
        await db.execute(
            select(func.count().filter(visible), func.count())
            .select_from(WorkboardTicketLink)
            .join(WorkboardTicket, other == WorkboardTicket.id)
            .where(own == here)
        )
    ).one()
    listed = list(
        (
            await db.scalars(
                select(WorkboardTicket)
                .join(WorkboardTicketLink, other == WorkboardTicket.id)
                .where(own == here, visible)
                .order_by(WorkboardTicket.created_at, WorkboardTicket.id)
                .limit(shown)
            )
        ).all()
    )
    return listed, int(in_sight) - len(listed), int(total) - int(in_sight)


async def read_links(db: AsyncSession, ticket_id: UUID, reader_id: UUID) -> LinkView:
    """The tickets around one ticket, as ``reader_id`` sees them.

    Args:
        db: The caller's session.
        ticket_id: A ticket the caller already checked the reader may see.
        reader_id: The reader.

    Returns:
        The tickets it comes after and those that come after it, each with its
        hidden count. The first side is whole: what a ticket may come after is
        bounded by the write (``WORKBOARD_MAX_PREDECESSORS_PER_TICKET``, at most
        the list a reader is shown). The second is listed up to
        ``WORKBOARD_SUCCESSORS_SHOWN_MAX``, the rest counted.
    """
    after, _, after_hidden = await _linked(db, here=ticket_id, following=False, reader_id=reader_id)
    then, then_more, then_hidden = await _linked(
        db,
        here=ticket_id,
        following=True,
        reader_id=reader_id,
        shown=WORKBOARD_SUCCESSORS_SHOWN_MAX,
    )
    return LinkView(
        after=after,
        after_hidden=after_hidden,
        then=then,
        then_more=then_more,
        then_hidden=then_hidden,
    )


async def read_handoff(
    db: AsyncSession, ticket_id: UUID, holder_id: UUID
) -> list[tuple[str, str | None]]:
    """What each ticket this one comes after delivered, as the run's holder sees them.

    A run executes on its holder's account: a ticket outside the holder's board —
    the owner's own, when a peer's LIA runs this one — hands nothing over, or the
    run would read, and could repeat, another account's work. Only a CLOSED ticket
    hands anything over: the claim took this one once every ticket before it was
    done, and one reopened since has no accepted result to build on.

    Args:
        db: The caller's session.
        ticket_id: The ticket about to run.
        holder_id: The account the run executes on.

    Returns:
        (title, LIA's last result on it or None), in the order they closed.
    """
    before = list(
        (
            await db.scalars(
                select(WorkboardTicket)
                .join(WorkboardTicketLink, WorkboardTicketLink.predecessor_id == WorkboardTicket.id)
                .where(
                    WorkboardTicketLink.successor_id == ticket_id,
                    WorkboardTicket.status.in_(CLOSED_STATUSES),
                    # The holder's OWN tickets: a run never reads what its
                    # account only sees as an administrator.
                    personal_predicate(holder_id),
                )
                .order_by(WorkboardTicket.status_changed_at, WorkboardTicket.id)
            )
        ).all()
    )
    results = await latest_lia_comments(db, [ticket.id for ticket in before])
    return [(ticket.title, results.get(ticket.id)) for ticket in before]
