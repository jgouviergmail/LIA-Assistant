"""Durable acceptance and atomic once-only native ledger ingestion."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.tracking_batch import UsageBatch


class UsageBatchConflict(ValueError):
    """A persistence identity was reused for different usage; never silently accept it."""


class UsageBatchRepository(BaseRepository[UsagePersistenceBatch]):
    """A row lock serializes all ingesters of the same received usage envelope."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, UsagePersistenceBatch)

    async def accept(self, batch: UsageBatch) -> UsagePersistenceBatch:
        """Insert or verify the exact immutable envelope without acknowledging its ledger write."""
        await self.db.execute(
            insert(UsagePersistenceBatch)
            .values(
                id=batch.id,
                user_id=batch.user_id,
                run_id=batch.run_id,
                digest=batch.digest(),
                envelope=batch.model_dump_json(),
            )
            .on_conflict_do_nothing(index_elements=[UsagePersistenceBatch.id])
        )
        row = (
            await self.db.scalars(
                select(UsagePersistenceBatch)
                .where(UsagePersistenceBatch.id == batch.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).one()
        if (
            row.digest != batch.digest()
            or row.user_id != batch.user_id
            or row.run_id != batch.run_id
        ):
            raise UsageBatchConflict("usage_batch_payload_conflict")
        return row

    async def received(self, identity: UUID) -> UsageBatch | None:
        """Recover only already-received usage; this door has no provider capability."""
        row = await self.db.get(UsagePersistenceBatch, identity)
        return UsageBatch.model_validate_json(row.envelope) if row is not None else None
