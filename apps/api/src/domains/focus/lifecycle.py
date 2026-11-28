"""Atomic SQL privacy revocation; blocking emits no event or targeted invalidation."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.focus.models import FocusInterval
from src.domains.focus.policy import settle_interval
from src.domains.focus.repository import apply_timing, database_now, timing
from src.domains.focus.revocation import withdraw_attempts
from src.domains.focus.shared_lifecycle import withdraw_members
from src.domains.shared.focus_lifecycle import install_focus_lifecycle


class NativeFocusLifecycle:
    """The caller already holds its native account, pair or source fences."""

    async def account(self, db: AsyncSession, owner: UUID) -> None:
        """Settle personal timing without erasing explicitly retained copies."""
        rows = (
            await db.scalars(
                select(FocusInterval)
                .where(FocusInterval.user_id == owner)
                .order_by(FocusInterval.id)
                .with_for_update()
            )
        ).all()
        now = await database_now(db)
        for row in rows:
            apply_timing(row, settle_interval(timing(row), "stop", now))
            row.generation += 1
            row.revision += 1
        await withdraw_members(db, {owner})
        await withdraw_attempts(db, owner=owner, account_sources=True)

    async def pair(self, db: AsyncSession, first: UUID, second: UUID) -> None:
        """Withdraw both sides from their common rhythms, with no disclosure side effect."""
        await withdraw_members(db, {first, second}, together=True)

    async def source(self, db: AsyncSession, ticket: UUID) -> None:
        """Withdraw derived transient prose and every archive which could contain it."""
        await withdraw_attempts(db, ticket=ticket)


install_focus_lifecycle(NativeFocusLifecycle())
