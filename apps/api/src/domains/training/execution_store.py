"""Content-free execution reads, revocation and bounded producer admission."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.core.config import settings
from src.core.constants import TRAINING_PRODUCER_LOCK_SCOPE
from src.domains.training.budgets import check_attempt_budget
from src.domains.training.errors import refuse
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.live_ownership import has_live_producer
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock


async def owned_execution(db: AsyncSession, owner: UUID, identity: UUID) -> TrainingExecution:
    """Discover unfinished work without joining a possibly erased account or payload."""
    row = await db.scalar(
        select(TrainingExecution)
        .where(
            TrainingExecution.id == identity,
            TrainingExecution.user_id == owner,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        refuse("training_execution_unavailable", 404)
    return row


async def revoke_executions(
    db: AsyncSession, predicate: ColumnElement[bool], now: datetime
) -> None:
    """Withdraw authority while leaving every unfinished slot occupied by its real owner."""
    await db.execute(
        update(TrainingExecution)
        .where(
            predicate,
            TrainingExecution.closed_at.is_(None),
            TrainingExecution.revoked_at.is_(None),
        )
        .values(revoked_at=now, updated_at=now)
    )


async def admit_capacity(db: AsyncSession, owner: UUID, attempt: UUID, now: datetime) -> None:
    """No queue, timeout takeover or reset-on-erasure of unfinished work."""
    if await has_live_producer(db, owner):
        refuse("training_producer_busy")
    await hold_owner_lock(db, TRAINING_PRODUCER_LOCK_SCOPE, INSTANCE_OWNER)
    open_count = await db.scalar(
        select(func.count())
        .select_from(TrainingExecution)
        .where(TrainingExecution.closed_at.is_(None))
    )
    own = await db.scalar(
        select(TrainingExecution.id).where(
            TrainingExecution.user_id == owner, TrainingExecution.closed_at.is_(None)
        )
    )
    if own is not None or (open_count or 0) >= settings.training_producers_max:
        refuse("training_producer_busy")
    await check_attempt_budget(db, owner, attempt, now)
