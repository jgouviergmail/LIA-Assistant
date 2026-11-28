"""What LIA last wrote on a ticket: one reading for every reader (ADR-276).

A ``waiting`` ticket carries its question in the run's own comment, a
``validating`` one carries what was delivered, and a done ticket hands over its
result to the ticket that comes after it (lot 29a). The nudges, the repository
and that handoff all read it here, so « LIA's latest word » cannot mean two
things.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.workboard.constants import ActorKind
from src.domains.workboard.models import WorkboardComment


async def latest_lia_comments(db: AsyncSession, ticket_ids: list[UUID]) -> dict[UUID, str]:
    """What LIA last wrote on each of these tickets.

    One query for the whole set, newest first, so the first row seen per ticket
    is the latest; the primary key closes the order.

    Args:
        db: The caller's session.
        ticket_ids: The tickets to read.

    Returns:
        Ticket id -> the body of LIA's latest comment; absent when LIA never
        wrote on it.
    """
    if not ticket_ids:
        return {}
    stmt = (
        select(WorkboardComment)
        .where(
            WorkboardComment.ticket_id.in_(ticket_ids),
            WorkboardComment.author_kind == ActorKind.LIA.value,
        )
        .order_by(
            WorkboardComment.ticket_id,
            WorkboardComment.created_at.desc(),
            WorkboardComment.id.desc(),
        )
    )
    latest: dict[UUID, str] = {}
    for comment in (await db.execute(stmt)).scalars().all():
        latest.setdefault(comment.ticket_id, comment.body)
    return latest
