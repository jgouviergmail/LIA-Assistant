"""Operator-attested local executor closure; this module has no provider call path."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.repository import database_now
from src.infrastructure.account_exports import get_account_exports


async def close_stopped_worker(db: AsyncSession, worker: UUID, attested: UUID) -> int:
    """Close only an explicitly attested boot; age, lease and client loss prove nothing."""
    if worker != attested:
        raise ValueError("focus_worker_stop_attestation_required")
    rows = (
        await db.scalars(
            select(FocusExecution)
            .where(
                FocusExecution.worker_boot_id == worker,
                FocusExecution.closed_at.is_(None),
            )
            .order_by(FocusExecution.id)
            .with_for_update()
        )
    ).all()
    now = await database_now(db)
    for execution in rows:
        execution.phase = "closed"
        execution.outcome = "not_sent" if execution.dispatched_at is None else "unknown"
        execution.usage_state = "not_sent" if execution.dispatched_at is None else "unavailable"
        execution.closed_at = execution.revoked_at = now
        execution.operator_closed = True
        payload = await db.get(FocusAttempt, execution.id)
        if payload is not None:
            payload.input_encrypted = payload.result_encrypted = None
            payload.source_ticket_id = None
    for owner in sorted({row.user_id for row in rows}):
        await get_account_exports().invalidate(db, owner)
    return len(rows)
