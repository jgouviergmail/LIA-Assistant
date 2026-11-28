"""One native Live account fence and immutable destination, without transport I/O."""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.core.constants import CONVERSATION_OWNER_LOCK_SCOPE, LIVE_ADMISSION_LOCK_SCOPE
from src.core.conversation_execution import (
    ExecutionKind,
    ExecutionPhase,
    ExecutionRevoked,
    LiveAdmission,
    LiveOccupied,
    RunAdmission,
    TrainingLiveTarget,
)
from src.core.conversation_target import ConversationRef
from src.core.training import TrainingFeature
from src.core.training_live import training_live
from src.domains.conversations.execution_models import ConversationExecution
from src.domains.conversations.live_models import LiveReservation
from src.domains.users.conversation_authority import hold_conversation_source
from src.infrastructure.database.owner_lock import hold_owner_lock


async def hold_live_admission(db: AsyncSession, owner: UUID) -> None:
    """Take the native fence before any destination source or account lock."""
    await hold_owner_lock(db, LIVE_ADMISSION_LOCK_SCOPE, owner)


def native_admission(admission: RunAdmission | LiveAdmission) -> LiveAdmission:
    """Adapt an ordinary child identity without fabricating a training conversation."""
    if isinstance(admission, LiveAdmission):
        return admission
    if admission.kind != ExecutionKind.LIVE:
        raise ExecutionRevoked()
    return LiveAdmission(
        admission.activity_id,
        admission.target,
        admission.run_id,
        admission.stream_id,
        admission.worker_id,
        admission.owner_token,
        admission.fence,
    )


async def require_free_live(db: AsyncSession, owner: UUID) -> None:
    """Read occupancy under the account fence; an unknown worker never expires."""
    active = await db.scalar(
        select(LiveReservation.id).where(
            LiveReservation.user_id == owner,
            LiveReservation.phase != ExecutionPhase.CLOSED,
        )
    )
    if active is not None:
        raise LiveOccupied()


async def claim_ordinary(db: AsyncSession, admission: RunAdmission) -> None:
    """Insert the common claim in the transaction that inserted its protected child."""
    authority = native_admission(admission)
    db.add(
        LiveReservation(
            id=authority.activity_id,
            user_id=authority.owner_id,
            ordinary_execution_id=authority.activity_id,
            fence=authority.fence,
            owner_token=authority.owner_token,
            worker_id=authority.worker_id,
            run_id=authority.run_id,
            stream_id=authority.stream_id,
        )
    )
    await db.flush()


async def detached(db: AsyncSession, row: LiveReservation) -> LiveAdmission:
    """Resolve only the stored discriminant; no missing target falls back to Main."""
    if row.ordinary_execution_id is not None:
        child = await db.get(ConversationExecution, row.ordinary_execution_id)
        if child is None or child.user_id != row.user_id or child.kind != ExecutionKind.LIVE:
            raise ExecutionRevoked()
        destination: ConversationRef | TrainingLiveTarget = ConversationRef(
            child.user_id,
            child.conversation_id,
            child.conversation_kind,
            child.conversation_revision,
            child.runtime_id,
        )
    else:
        if (
            row.feature is None
            or row.attempt_id is None
            or row.attempt_revision is None
            or row.generation is None
            or row.capability_revision is None
            or row.live_capability_revision is None
        ):
            raise ExecutionRevoked()
        destination = TrainingLiveTarget(
            row.user_id,
            TrainingFeature(row.feature),
            row.attempt_id,
            row.attempt_revision,
            row.generation,
            row.capability_revision,
            row.source_revision,
            row.live_capability_revision,
        )
    return LiveAdmission(
        row.id,
        destination,
        row.run_id,
        row.stream_id,
        row.worker_id,
        row.owner_token,
        row.fence,
    )


def owned(admission: RunAdmission | LiveAdmission) -> tuple[ColumnElement[bool], ...]:
    """Prove the native token, boot, fence, stream and discriminated destination."""
    authority = native_admission(admission)
    row = LiveReservation
    common = (
        row.id == authority.activity_id,
        row.user_id == authority.owner_id,
        row.worker_id == authority.worker_id,
        row.owner_token == authority.owner_token,
        row.fence == authority.fence,
        row.stream_id == authority.stream_id,
    )
    if isinstance(authority.destination, ConversationRef):
        return (*common, row.ordinary_execution_id == authority.activity_id)
    target = authority.destination
    return (
        *common,
        row.ordinary_execution_id.is_(None),
        row.feature == target.feature,
        row.attempt_id == target.attempt_id,
        row.attempt_revision == target.revision,
        row.generation == target.generation,
        row.capability_revision == target.capability_revision,
        row.source_revision == target.source_revision,
        row.live_capability_revision == target.live_capability_revision,
    )


async def hold_destination(db: AsyncSession, admission: RunAdmission | LiveAdmission) -> None:
    """Acquire destination authority after the Live fence and before its row."""
    authority = native_admission(admission)
    await hold_live_admission(db, authority.owner_id)
    if isinstance(authority.destination, ConversationRef):
        await hold_owner_lock(db, CONVERSATION_OWNER_LOCK_SCOPE, authority.owner_id)
        await hold_conversation_source(db, authority.owner_id, authority.destination)
    else:
        await training_live().hold(db, authority.destination)


async def sync_ordinary_phase(db: AsyncSession, row: LiveReservation) -> None:
    """Settle both protections atomically; only the common worker ledger decides."""
    if row.ordinary_execution_id is not None:
        await db.execute(
            update(ConversationExecution)
            .where(
                ConversationExecution.id == row.ordinary_execution_id,
                ConversationExecution.user_id == row.user_id,
                ConversationExecution.kind == ExecutionKind.LIVE,
            )
            .values(phase=row.phase, closed_at=row.closed_at)
        )
