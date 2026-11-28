"""Owner-fenced reads with post-lock time and no network waits."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_LOCK_SCOPE
from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.domains.training.errors import refuse
from src.domains.training.lineage import lineage_valid
from src.domains.training.models import TrainingAttempt, TrainingPayload
from src.domains.users.models import User
from src.infrastructure.database.owner_lock import hold_owner_lock


async def lock_owner(db: AsyncSession, owner: UUID, *, require_active: bool = True) -> datetime:
    """Fence account deactivation before training; sample time only after both locks."""
    actor = await db.scalar(
        select(User)
        .where(User.id == owner)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if actor is None or (require_active and (not actor.is_active or actor.is_deleted)):
        refuse("training_unavailable", 404)
    await hold_owner_lock(db, TRAINING_LOCK_SCOPE, owner)
    return await database_now(db)


async def database_now(db: AsyncSession) -> datetime:
    """Read the database wall clock after acquiring the transaction's fences."""
    now: datetime = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    return now


class TrainingRepository(BaseRepository[TrainingAttempt]):
    """Every returned payload is owner-constrained and joined to its lifetime."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, TrainingAttempt)

    async def owned(self, owner: UUID, identity: UUID) -> TrainingAttempt:
        """Read a private attempt, hiding existence from every other account."""
        row = await self.db.scalar(
            select(TrainingAttempt)
            .where(TrainingAttempt.id == identity, TrainingAttempt.user_id == owner)
            .execution_options(populate_existing=True)
        )
        check_resource_ownership_by_user_id(row, owner, "training_attempt", hide_existence=True)
        if row is None:
            refuse("training_unavailable", 404)
        return row

    async def payload(self, owner: UUID, row: TrainingAttempt, now: datetime) -> TrainingPayload:
        """Refuse before decryption when cleanup has not yet erased expired bytes."""
        if row.expires_at <= now:
            refuse("training_expired", 410)
        valid = await self.db.scalar(
            select(TrainingAttempt.id).where(
                TrainingAttempt.id == row.id, lineage_valid(TrainingAttempt.id, owner)
            )
        )
        if valid is None:
            refuse("training_source_unavailable", 410)
        payload = await self.db.scalar(
            select(TrainingPayload)
            .where(TrainingPayload.id == row.id, TrainingPayload.user_id == owner)
            .execution_options(populate_existing=True)
        )
        if payload is None:
            refuse("training_unavailable", 410)
        return payload
