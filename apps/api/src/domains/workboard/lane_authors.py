"""Whose names an administrator reads on the tickets the administration holds (ADR-276).

A board carries ids, never names: a peer's name comes from the reader's own
connections. An administrator reads tickets of accounts they are not connected
to, and « each ticket naming its author » is the owner's decision (2026-12-22)
— so the names travel with the page and with the detail, for that reader alone.

Two guards, one per layer:

- only a ticket THE ADMINISTRATION HOLDS names anybody: who wrote or touched an
  ordinary ticket is nobody's to learn through this door;
- the names are read by a statement that checks the reader's role itself
  (``users.administrators.names_for_administrator``): the list of ids asked for
  is no authority.
"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.users.administrators import names_for_administrator
from src.domains.workboard.constants import AssigneeKind
from src.domains.workboard.models import WorkboardTicket


def named_accounts(
    reader_id: UUID, tickets: Iterable[WorkboardTicket], acted: Iterable[UUID | None] = ()
) -> set[UUID]:
    """The accounts these tickets name to an administrator: their authors, and who acted.

    Args:
        reader_id: The reader, who needs no name for themselves.
        tickets: The tickets read.
        acted: The accounts that commented on them or changed them (None for
            LIA and for the system), counted only when a ticket names its author.

    Returns:
        The accounts to name; empty when none of the tickets is held by the
        administration.
    """
    authors = {
        ticket.owner_user_id
        for ticket in tickets
        if ticket.assignee_kind == AssigneeKind.ADMIN.value
    }
    if not authors:
        return set()
    return (authors | {account for account in acted if account is not None}) - {reader_id}


async def lane_authors(
    db: AsyncSession,
    reader_id: UUID,
    tickets: Iterable[WorkboardTicket],
    *,
    acted: Iterable[UUID | None] = (),
) -> dict[UUID, str]:
    """Name, to an administrator, the accounts behind the tickets the administration holds.

    Args:
        db: The caller's session.
        reader_id: The reader.
        tickets: The tickets of the page, or the one of the detail.
        acted: The accounts that commented on them or changed them.

    Returns:
        Account id → name; empty for a reader who is not an administrator, and
        when nothing read is held by the administration (no statement is run).
    """
    return await names_for_administrator(db, reader_id, named_accounts(reader_id, tickets, acted))


__all__ = ["lane_authors", "named_accounts"]
