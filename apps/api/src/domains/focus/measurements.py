"""Read durable facts for the operational dashboard without exposing any account or text."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.focus.attempt_models import FocusExecution
from src.domains.focus.repository import database_now
from src.infrastructure.observability.metrics_focus import (
    focus_oldest_producer_seconds,
    focus_retention_last_success_timestamp_seconds,
    focus_unclosed_producers,
    usage_batches_pending,
)


async def measure_focus(db: AsyncSession) -> None:
    """An unknown producer is measured, never released by a clock-based predicate."""
    count, oldest = (
        await db.execute(
            select(func.count(), func.min(FocusExecution.created_at)).where(
                FocusExecution.closed_at.is_(None)
            )
        )
    ).one()
    pending = await db.scalar(
        select(func.count())
        .select_from(UsagePersistenceBatch)
        .where(UsagePersistenceBatch.applied_at.is_(None))
    )
    now = await database_now(db)
    focus_unclosed_producers.set(count)
    focus_oldest_producer_seconds.set(max(0, (now - oldest).total_seconds()) if oldest else 0)
    usage_batches_pending.set(pending or 0)
    focus_retention_last_success_timestamp_seconds.set(now.timestamp())
