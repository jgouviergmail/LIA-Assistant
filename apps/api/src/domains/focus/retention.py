"""Bounded physical retention; unknown producer ownership never expires.

A session kept until its owner deletes it never lapses, so no sweep ever
matches it: what leaves here is what a deployment promised a deadline, and
what its owner deleted (which lapsed at that instant).
"""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import FOCUS_CLEANUP_BATCH, FOCUS_RECEIPT_SECONDS
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.models import FocusInterval
from src.domains.focus.repository import FocusRepository, database_now
from src.domains.focus.shared_models import FocusMembership, FocusRhythm


async def purge_owner(db: AsyncSession, owner: UUID) -> None:
    """Settle one account's overdue clocks, then remove its lapsed identities.

    Args:
        db: A transaction already holding the owner fence.
        owner: The account swept.
    """
    now = await database_now(db)
    await FocusRepository(db).reconcile(owner, now)
    lapsed = (
        select(FocusInterval.id)
        .where(FocusInterval.user_id == owner, FocusInterval.expires_at <= now)
        .order_by(FocusInterval.expires_at, FocusInterval.id)
        .limit(FOCUS_CLEANUP_BATCH)
    )
    await db.execute(delete(FocusInterval).where(FocusInterval.id.in_(lapsed)))


async def purge_expired_payloads(db: AsyncSession) -> None:
    """Delete bounded old payload batches; a live execution remains discoverable and occupied."""
    now = await database_now(db)
    attempts = (
        select(FocusAttempt.id)
        .where(FocusAttempt.expires_at <= now)
        .order_by(FocusAttempt.expires_at, FocusAttempt.id)
        .limit(FOCUS_CLEANUP_BATCH)
    )
    await db.execute(delete(FocusAttempt).where(FocusAttempt.id.in_(attempts)))
    memberships = (
        select(FocusMembership.id)
        .where(FocusMembership.expires_at <= now)
        .order_by(FocusMembership.expires_at, FocusMembership.id)
        .limit(FOCUS_CLEANUP_BATCH)
    )
    await db.execute(delete(FocusMembership).where(FocusMembership.id.in_(memberships)))
    rhythms = (
        select(FocusRhythm.id)
        .where(FocusRhythm.expires_at <= now)
        .order_by(FocusRhythm.expires_at, FocusRhythm.id)
        .limit(FOCUS_CLEANUP_BATCH)
    )
    await db.execute(delete(FocusRhythm).where(FocusRhythm.id.in_(rhythms)))
    settled = (
        select(FocusExecution.id)
        .where(
            FocusExecution.closed_at < now - timedelta(seconds=FOCUS_RECEIPT_SECONDS),
            ~select(FocusAttempt.id).where(FocusAttempt.id == FocusExecution.id).exists(),
        )
        .order_by(FocusExecution.closed_at, FocusExecution.id)
        .limit(FOCUS_CLEANUP_BATCH)
    )
    await db.execute(delete(FocusExecution).where(FocusExecution.id.in_(settled)))
