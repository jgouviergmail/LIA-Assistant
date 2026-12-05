"""The Workboard card: what on the person's board needs them (ADR-276).

A local read beside the provider cards of ``fetchers.py``, with the same contract:
a populated ``WorkboardData``, or ``ConnectorNotConfiguredError`` when the instance
switched the workboard off — read at call time (ADR-280). Its own session, opened
through ``get_db_context()`` and closed before returning, because the briefing
gathers its fetchers in parallel and an ``AsyncSession`` is never shared across
concurrent tasks.
"""

from __future__ import annotations

from datetime import datetime
from itertools import chain
from uuid import UUID

from src.core.config import settings
from src.core.time_utils import now_utc
from src.domains.briefing.exceptions import ConnectorNotConfiguredError
from src.domains.briefing.schemas import WorkboardData, WorkboardPreviews, WorkboardTicketItem
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.workboard.category_service import WorkboardCategoryService
from src.domains.workboard.constants import CLOSED_STATUSES
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.repository import WorkboardRepository
from src.domains.workboard.summary_queries import TicketNeed, read_attention, read_needs
from src.infrastructure.database.session import get_db_context


async def _require_workboard() -> None:
    """Refuse a board the instance switched off, read AT CALL TIME (ADR-280).

    Raises:
        ConnectorNotConfiguredError: when the workboard is switched off.
    """
    if not await is_capability_enabled(PlatformCapability.WORKBOARD):
        raise ConnectorNotConfiguredError("workboard")


async def fetch_board_needs(*, user_id: UUID, limit: int) -> list[TicketNeed]:
    """Every ticket needing the person and WHY — what a routine watching the board reads.

    The « needs me » set alone, its two reasons told apart (ADR-322 amendment
    2026-12-04): none of the card's aggregates, which a check made every few
    minutes has no use for. A local read: one session, closed before returning.

    Args:
        user_id: Whose board.
        limit: How many tickets are read at most, those waiting on them first.

    Returns:
        The tickets and their reasons.

    Raises:
        ConnectorNotConfiguredError: when the instance switched the workboard off.
    """
    await _require_workboard()
    async with get_db_context() as db:
        return await read_needs(db, user_id, now_utc(), limit=limit)


async def fetch_workboard(*, user_id: UUID) -> WorkboardData:
    """What on the person's workboard needs their attention.

    Exact aggregates over the whole board (ADR-185) — waiting on them, held by
    them, by LIA, by peers, late, open — plus the first tickets waiting on them.
    The workboard's own statements keep the card, board and hub in agreement
    on every figure. A local read: one session, closed before returning.

    Args:
        user_id: Whose board.

    Returns:
        The card's figures and its first tickets.

    Raises:
        ConnectorNotConfiguredError: when the instance switched the workboard
            off — read AT CALL TIME, so a switch flipped after boot hides the
            card on the next load (ADR-280).
    """
    await _require_workboard()
    now = now_utc()
    async with get_db_context() as db:
        figures = await read_attention(
            WorkboardRepository(db),
            user_id,
            now,
            limit=settings.briefing_max_workboard_items,
        )
        # Off the board the lane is a badge: one read names the category of
        # every ticket the card shows, and none when nothing on it is filed.
        shown = [*figures.needs_me_first, *chain.from_iterable(figures.previews.values())]
        names = await WorkboardCategoryService(db).names_for(user_id, shown)
        items = [_workboard_item(ticket, now, names) for ticket in figures.needs_me_first]
        previews = WorkboardPreviews.model_validate(
            {
                key: [_workboard_item(ticket, now, names) for ticket in tickets]
                for key, tickets in figures.previews.items()
            }
        )
    return WorkboardData(
        needs_me=figures.needs_me,
        held_by_me=figures.held_by_me,
        held_by_lia=figures.held_by_lia,
        held_by_peers=figures.held_by_peers,
        overdue=figures.overdue,
        open_total=figures.open_total,
        items=items,
        previews=previews,
    )


def _workboard_item(
    ticket: WorkboardTicket, now: datetime, names: dict[UUID, str]
) -> WorkboardTicketItem:
    """The same read-only ticket projection for legacy rows and grouped previews."""
    return WorkboardTicketItem(
        # A category deleted between the two reads is simply not named.
        category=names.get(ticket.category_id) if ticket.category_id is not None else None,
        id=str(ticket.id),
        title=ticket.title,
        status=ticket.status,
        due_at=ticket.due_at,
        overdue=ticket.due_at is not None
        and ticket.due_at < now
        and ticket.status not in CLOSED_STATUSES,
    )
