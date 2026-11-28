"""Operator-attested stopped-boot recovery; no age-based takeover or provider retry."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.training.execution_models import TrainingExecution
from src.domains.training.repository import database_now


async def close_stopped_worker(db: AsyncSession, worker: UUID, attested: UUID) -> int:
    """Close only the exact stopped boot attested by an operator, never infer its death."""
    if worker != attested:
        raise ValueError("training_worker_stop_attestation_required")
    rows = (
        await db.scalars(
            select(TrainingExecution)
            .where(
                TrainingExecution.worker_boot_id == worker,
                TrainingExecution.closed_at.is_(None),
            )
            .order_by(TrainingExecution.id)
            .with_for_update()
        )
    ).all()
    now = await database_now(db)
    for row in rows:
        row.phase = "closed"
        row.outcome = "not_sent" if row.dispatched_at is None else "unknown"
        row.usage_state = "not_sent" if row.dispatched_at is None else "unavailable"
        row.closed_at = row.revoked_at = row.updated_at = now
        row.operator_closed = True
    return len(rows)
