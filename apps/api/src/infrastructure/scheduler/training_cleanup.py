"""Bounded private rehearsal retention, independent of feature switches."""

from datetime import datetime

from sqlalchemy import func, select

from src.core.constants import TRAINING_CLEANUP_BATCH
from src.domains.training.models import TrainingAttempt
from src.domains.training.repository import lock_owner
from src.domains.training.retention import purge_owner, purge_receipts
from src.infrastructure.database.session import get_db_context


async def cleanup_training() -> None:
    """Erase expired preparations; no model, provider or learning path runs here."""
    async with get_db_context() as db:
        owners = list(
            (
                await db.scalars(
                    select(TrainingAttempt.user_id)
                    .where(TrainingAttempt.expires_at <= func.clock_timestamp())
                    .distinct()
                    .order_by(TrainingAttempt.user_id)
                    .limit(TRAINING_CLEANUP_BATCH)
                )
            ).all()
        )
    for owner in owners:
        async with get_db_context() as db:
            now = await lock_owner(db, owner, require_active=False)
            await purge_owner(db, owner, now)
    async with get_db_context() as db:
        now = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        if not isinstance(now, datetime):
            raise TypeError("database_clock_required")
        await purge_receipts(db, now)
