"""Private destination authority for the single native Live contribution owner."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.core.conversation_execution import ExecutionPhase, ExecutionRevoked, TrainingLiveTarget
from src.core.exceptions import BaseAPIException
from src.core.training import TrainingFeature
from src.core.training_live import install_training_live
from src.domains.conversations.live_models import LiveReservation
from src.domains.training import commands
from src.domains.training.active_context import read_active_context
from src.domains.training.budgets import check_attempt_budget
from src.domains.training.errors import refuse
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.grants import fingerprint
from src.infrastructure.account_exports import get_account_exports


async def has_live_producer(db: AsyncSession, owner: UUID, attempt: UUID | None = None) -> bool:
    """A missing Redis record or erased attempt never releases native work."""
    statement = select(
        exists().where(
            LiveReservation.user_id == owner,
            LiveReservation.attempt_id.is_not(None),
            LiveReservation.phase != ExecutionPhase.CLOSED,
        )
    )
    if attempt is not None:
        statement = select(
            exists().where(
                LiveReservation.user_id == owner,
                LiveReservation.attempt_id == attempt,
                LiveReservation.phase != ExecutionPhase.CLOSED,
            )
        )
    return bool(await db.scalar(statement))


async def revoke_live(db: AsyncSession, predicate: ColumnElement[bool], now: datetime) -> None:
    """A source writer withdraws authority without taking an earlier Live fence or claiming a join."""
    await db.execute(
        update(LiveReservation)
        .where(
            predicate,
            LiveReservation.attempt_id.is_not(None),
            LiveReservation.phase != ExecutionPhase.CLOSED,
            LiveReservation.revoked_at.is_(None),
        )
        .values(revoked_at=now, updated_at=now)
    )


class NativeTrainingAuthority:
    """No prompt, provider, graph, conversation or learning code runs through this port."""

    async def prepare(
        self, db: AsyncSession, owner: UUID, attempt: UUID, revision: int, command: UUID
    ) -> TrainingLiveTarget:
        """Freeze a new generation; the caller already holds the native admission fence."""
        authority, row, _, _ = await read_active_context(db, owner, attempt, live=True)
        if authority.live_revision is None:
            raise ExecutionRevoked()
        digest = fingerprint("live_open", attempt, str(revision))
        if await commands.replay(db, owner, command, digest) is not None:
            refuse("training_live_connection_spent")
        if row.revision != revision:
            refuse("training_revision_conflict")
        if row.modality != "live" or row.phase != "practising":
            refuse("training_transition_refused")
        unfinished = await db.scalar(
            select(TrainingExecution.id).where(
                TrainingExecution.user_id == owner,
                TrainingExecution.closed_at.is_(None),
            )
        )
        if unfinished is not None or await has_live_producer(db, owner):
            refuse("training_producer_busy")
        await check_attempt_budget(db, owner, attempt, authority.now)
        row.live_generation += 1
        row.revision += 1
        row.live_revision = row.revision
        row.updated_at = authority.now
        await get_account_exports().invalidate(db, owner)
        await commands.record(
            db, owner, command, attempt, "live_open", digest, row.revision, authority.now, command
        )
        return TrainingLiveTarget(
            owner,
            TrainingFeature(row.feature),
            row.id,
            row.live_revision,
            row.live_generation,
            authority.capability_revision,
            authority.source_revision,
            authority.live_revision,
        )

    async def hold(self, db: AsyncSession, target: TrainingLiveTarget) -> None:
        """New evidence may advance the row; only the frozen connection generation authorizes it."""
        try:
            authority, row, _, _ = await read_active_context(
                db, target.owner_id, target.attempt_id, live=True
            )
        except BaseAPIException:
            raise ExecutionRevoked() from None
        if (
            row.feature != target.feature
            or row.modality != "live"
            or row.phase != "practising"
            or row.live_generation != target.generation
            or row.live_revision != target.revision
            or authority.capability_revision != target.capability_revision
            or authority.source_revision != target.source_revision
            or authority.live_revision != target.live_capability_revision
        ):
            raise ExecutionRevoked()


install_training_live(NativeTrainingAuthority())
