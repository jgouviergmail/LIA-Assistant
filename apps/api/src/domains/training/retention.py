"""SQL-only retention; sweep lag never grants access to expired words."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_CLEANUP_BATCH
from src.domains.conversations.live_models import LiveReservation
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.execution_store import revoke_executions
from src.domains.training.live_ownership import revoke_live
from src.domains.training.live_usage import purge_unreferenced_usage
from src.domains.training.mail_models import TrainingMailHandoff, TrainingMailPayload
from src.domains.training.mail_withdrawal import erase_mail_payloads
from src.domains.training.models import TrainingAttempt, TrainingCommandReceipt
from src.domains.training.withdrawal import withdraw


async def settle_expired_active(db: AsyncSession, owner: UUID, now: datetime) -> None:
    """An expired rehearsal cannot block a free new start while cleanup is delayed."""
    expired = select(TrainingAttempt.id).where(
        TrainingAttempt.user_id == owner,
        TrainingAttempt.expires_at <= now,
        TrainingAttempt.phase.in_(("practising", "paused")),
    )
    await revoke_executions(db, TrainingExecution.attempt_id.in_(expired), now)
    await revoke_live(db, LiveReservation.attempt_id.in_(expired), now)
    await db.execute(
        update(TrainingAttempt)
        .where(TrainingAttempt.id.in_(expired))
        .values(
            phase="closed",
            outcome="expired",
            stopped_at=func.coalesce(TrainingAttempt.stopped_at, TrainingAttempt.expires_at),
            revision=TrainingAttempt.revision + 1,
            updated_at=now,
        )
    )


async def purge_owner(db: AsyncSession, owner: UUID, now: datetime) -> None:
    """Erase a bounded expired batch under its account fence; preserve replay receipts."""
    identities = list(
        (
            await db.scalars(
                select(TrainingAttempt.id)
                .where(TrainingAttempt.user_id == owner, TrainingAttempt.expires_at <= now)
                .order_by(TrainingAttempt.expires_at, TrainingAttempt.id)
                .limit(TRAINING_CLEANUP_BATCH)
            )
        ).all()
    )
    if identities:
        await withdraw(db, TrainingAttempt.id.in_(identities))
        await db.execute(delete(TrainingAttempt).where(TrainingAttempt.id.in_(identities)))
        await purge_unreferenced_usage(db, owner, identities)


async def purge_receipts(db: AsyncSession, now: datetime) -> None:
    """Remove expired operational receipts only after every associated grant is dead."""
    identities = (
        select(TrainingCommandReceipt.id)
        .where(TrainingCommandReceipt.expires_at <= now)
        .order_by(TrainingCommandReceipt.expires_at, TrainingCommandReceipt.id)
        .limit(TRAINING_CLEANUP_BATCH)
    )
    await db.execute(
        delete(TrainingCommandReceipt).where(TrainingCommandReceipt.id.in_(identities))
    )
    expired = (
        select(TrainingMailHandoff.id)
        .where(
            TrainingMailHandoff.expires_at <= now,
            or_(
                TrainingMailHandoff.state.in_(("ready", "saved")),
                select(TrainingMailPayload.id)
                .where(TrainingMailPayload.id == TrainingMailHandoff.id)
                .exists(),
            ),
        )
        .order_by(TrainingMailHandoff.expires_at, TrainingMailHandoff.id)
        .limit(TRAINING_CLEANUP_BATCH)
    )
    await erase_mail_payloads(db, TrainingMailHandoff.id.in_(expired))
    # An uncertain provider write survives cleanup and backup; age proves no outcome.
    await db.execute(
        delete(TrainingMailHandoff).where(
            TrainingMailHandoff.id.in_(expired), TrainingMailHandoff.state.in_(("ready", "saved"))
        )
    )
