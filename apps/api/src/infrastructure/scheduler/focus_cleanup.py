"""Bounded SQL retention; a sweep settles clocks but never starts work or calls a model."""

from sqlalchemy import delete, select

from src.core.constants import FOCUS_CLEANUP_BATCH
from src.domains.focus.measurements import measure_focus
from src.domains.focus.models import FocusCommandReceipt, FocusInterval
from src.domains.focus.repository import database_now, lock_owner
from src.domains.focus.retention import purge_expired_payloads, purge_owner
from src.infrastructure.database.session import get_db_context


async def cleanup_focus() -> None:
    """Reconcile a bounded owner batch, then remove payload-free expired identities."""
    async with get_db_context() as db:
        now = await database_now(db)
        owners = list(
            (
                await db.scalars(
                    select(FocusInterval.user_id)
                    .where(FocusInterval.expires_at <= now)
                    .distinct()
                    .order_by(FocusInterval.user_id)
                    .limit(FOCUS_CLEANUP_BATCH)
                )
            ).all()
        )
    for owner in owners:
        async with get_db_context() as db:
            # Account deletion owns its own purge. A removed account has no intervals.
            await lock_owner(db, owner, require_active=False)
            await purge_owner(db, owner)
    async with get_db_context() as db:
        now = await database_now(db)
        receipts = (
            select(FocusCommandReceipt.id)
            .where(FocusCommandReceipt.expires_at <= now)
            .order_by(FocusCommandReceipt.expires_at, FocusCommandReceipt.id)
            .limit(FOCUS_CLEANUP_BATCH)
        )
        await db.execute(delete(FocusCommandReceipt).where(FocusCommandReceipt.id.in_(receipts)))
    async with get_db_context() as db:
        await purge_expired_payloads(db)
    async with get_db_context() as db:
        await measure_focus(db)
