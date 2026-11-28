"""Short owner-fenced SQL reads and deterministic reconciliation."""

from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import and_, func, literal, or_, select, true, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import FOCUS_LOCK_SCOPE
from src.core.repository import BaseRepository
from src.domains.focus.content import advance_content_duration
from src.domains.focus.errors import refuse
from src.domains.focus.models import FocusInterval, FocusOutcome
from src.domains.focus.policy import IntervalState, Phase, settle_interval
from src.domains.users.models import User
from src.infrastructure.database.owner_lock import hold_owner_lock

#: The phases a session can still leave on its own clock or by a command.
UNFINISHED_PHASES: tuple[Phase, ...] = ("prepared", "active", "paused")

#: The phases holding the account's ONE open clock (`uq_focus_open_clock_owner`):
#: a paused session waits beside it and never blocks a new preparation
#: (owner rule 2026-11-19); resuming one needs the clock free.
OPEN_CLOCK_PHASES: tuple[Phase, ...] = ("prepared", "active")


async def lock_owner(db: AsyncSession, owner: UUID, *, require_active: bool = True) -> None:
    """Fence soft deletion before acquiring the domain's owner lock."""
    actor = await db.scalar(
        select(User)
        .where(User.id == owner)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if actor is None or (require_active and (not actor.is_active or actor.is_deleted)):
        refuse("focus_unavailable", 404)
    await hold_owner_lock(db, FOCUS_LOCK_SCOPE, owner)


async def database_now(db: AsyncSession) -> datetime:
    """Sample the actual clock after waiting, never transaction-start now()."""
    value: datetime = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    return value


def timing(row: FocusInterval) -> IntervalState:
    """Project only persisted temporal fields into the pure state machine."""
    return IntervalState(
        phase=cast(Phase, row.phase),
        duration_seconds=row.duration_seconds,
        resume_seconds=row.resume_seconds,
        expires_at=row.expires_at,
        started_at=row.started_at,
        deadline_at=row.deadline_at,
        paused_at=row.paused_at,
        ended_at=row.ended_at,
        reason=row.reason,
    )


def apply_timing(row: FocusInterval, state: IntervalState) -> None:
    """Write the entire timing snapshot without mutating JSON or extending an end."""
    if row.content_encrypted is not None:
        row.content_encrypted = advance_content_duration(
            row.content_encrypted, timing(row) if row.phase is not None else None, state
        )
    row.phase, row.reason = state.phase, state.reason
    row.started_at, row.deadline_at = state.started_at, state.deadline_at
    row.paused_at = state.paused_at
    row.ended_at, row.expires_at = state.ended_at, state.expires_at


class FocusRepository(BaseRepository[FocusInterval]):
    """Every row is constrained by its owner, including guessed-id requests."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, FocusInterval)

    async def page(
        self, owner: UUID, now: datetime, offset: int, limit: int
    ) -> tuple[list[tuple[FocusInterval | None, FocusOutcome | None]], int]:
        """Page one timeline: a kept recap replaces its interval, including after expiry.

        The exact total and both kinds of rows come from one filtered SQL statement.
        A retained record uses its explicit saving instant; an unkept preparation
        uses its creation instant. Neither ordering depends on source survival.
        """
        interval_visible = and_(
            FocusInterval.user_id == owner,
            FocusInterval.expires_at > now,
            FocusInterval.deleted_at.is_(None),
            FocusInterval.content_encrypted.is_not(None),
        )
        kept = (
            select(FocusOutcome.id)
            .where(FocusOutcome.interval_id == FocusInterval.id, FocusOutcome.user_id == owner)
            .exists()
        )
        filtered = union_all(
            select(
                FocusInterval.id.label("identity"),
                FocusInterval.created_at.label("date"),
                FocusInterval.id.label("interval_id"),
                literal(None, FocusOutcome.id.type).label("outcome_id"),
            ).where(interval_visible, ~kept),
            select(
                FocusOutcome.id.label("identity"),
                FocusOutcome.created_at.label("date"),
                FocusOutcome.interval_id,
                FocusOutcome.id.label("outcome_id"),
            ).where(FocusOutcome.user_id == owner),
        ).cte("focus_history")
        page = (
            select(filtered)
            .order_by(filtered.c.date.desc(), filtered.c.identity.desc())
            .offset(offset)
            .limit(limit)
            .cte("focus_page")
        )
        total = select(func.count().label("total")).select_from(filtered).cte("focus_total")
        result = (
            await self.db.execute(
                select(FocusInterval, FocusOutcome, total.c.total)
                .select_from(total)
                .outerjoin(page, true())
                .outerjoin(
                    FocusInterval, and_(FocusInterval.id == page.c.interval_id, interval_visible)
                )
                .outerjoin(FocusOutcome, FocusOutcome.id == page.c.outcome_id)
                .order_by(page.c.date.desc(), page.c.identity.desc())
            )
        ).all()
        return [(interval, outcome) for interval, outcome, _ in result if interval or outcome], int(
            result[0][2]
        )

    async def owned(self, owner: UUID, identity: UUID) -> FocusInterval:
        """Read one current owner row under its SQL row lock or return neutral absence."""
        row = await self.db.scalar(
            select(FocusInterval)
            .where(FocusInterval.id == identity, FocusInterval.user_id == owner)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            refuse("focus_unavailable", 404)
        return row

    async def reconcile(self, owner: UUID, now: datetime) -> list[FocusInterval]:
        """Settle overdue clocks and erase lapsed content within the caller's owner fence.

        Only the rows that can still change are read and locked: an unfinished
        session, and a lapsed one that still holds its words. A session kept
        until its owner deletes it is neither, so a history that only grows
        costs a view nothing.

        Returns:
            The rows read — every unfinished session of the owner is among them.
        """
        rows = list(
            (
                await self.db.scalars(
                    select(FocusInterval)
                    .where(
                        FocusInterval.user_id == owner,
                        or_(
                            FocusInterval.phase.in_(UNFINISHED_PHASES),
                            and_(
                                FocusInterval.expires_at <= now,
                                FocusInterval.content_encrypted.is_not(None),
                            ),
                        ),
                    )
                    .order_by(FocusInterval.id)
                    .with_for_update()
                )
            ).all()
        )
        for row in rows:
            previous = timing(row)
            state = settle_interval(previous, "read", now)
            if state != previous:
                apply_timing(row, state)
                row.revision += 1
                row.generation += 1
            if row.expires_at <= now and row.content_encrypted is not None:
                row.content_encrypted = None
                row.ticket_id = None
                row.generation += 1
        await self.db.flush()
        return rows
