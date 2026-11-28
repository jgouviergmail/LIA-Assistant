"""Free private close joins native ownership without reading words or entering ordinary relay."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_execution import ExecutionPhase, TrainingLiveTarget
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.conversations.live_authority import detached
from src.domains.conversations.live_models import LiveReservation
from src.domains.conversations.reservation_repository import ConversationReservationRepository
from src.domains.training import commands
from src.domains.training.errors import refuse
from src.domains.training.grants import fingerprint
from src.domains.training.live_schemas import TrainingLiveClose, TrainingLiveStatus
from src.domains.training.live_usage import record_observation
from src.domains.training.models import TrainingAttempt
from src.domains.training.policy import AttemptState, reconcile, transition
from src.domains.training.repository import lock_owner
from src.infrastructure.account_exports import get_account_exports
from src.infrastructure.database.session import get_db_context
from src.infrastructure.streaming.reservation_work import release_closed_record


def status_of(row: LiveReservation) -> TrainingLiveStatus:
    """Expose operational closure, including after erasure, without a cached credential or words."""
    if row.attempt_id is None or row.generation is None:
        refuse("training_live_unavailable", 404)
    return TrainingLiveStatus(
        session_id=UUID(row.stream_id),
        attempt_id=row.attempt_id,
        generation=row.generation,
        phase=row.phase,
        revoked=row.revoked_at is not None,
        closed_at=row.closed_at,
    )


async def release_closed_cache(owner: UUID, session: UUID) -> None:
    """Retryable cleanup after committed closure; Redis waits hold no SQL transaction."""
    async with get_db_context() as db:
        row = await db.scalar(
            select(LiveReservation).where(
                LiveReservation.user_id == owner,
                LiveReservation.stream_id == session.hex,
                LiveReservation.attempt_id.is_not(None),
                LiveReservation.phase == ExecutionPhase.CLOSED,
            )
        )
        admission = await detached(db, row) if row is not None else None
    if admission is not None:
        await release_closed_record(admission)


async def _settle_attempt(
    db: AsyncSession, target: TrainingLiveTarget, request: TrainingLiveClose, now: datetime
) -> int:
    """Settle only this generation; erased content and newer connections are never recreated."""
    row = await db.scalar(
        select(TrainingAttempt)
        .where(
            TrainingAttempt.id == target.attempt_id,
            TrainingAttempt.user_id == target.owner_id,
        )
        .execution_options(populate_existing=True)
    )
    if row is None:
        return target.revision
    if row.live_generation != target.generation or row.phase not in {"practising", "paused"}:
        return row.revision
    state = reconcile(
        AttemptState(
            phase=row.phase,
            created_at=row.created_at,
            expires_at=row.expires_at,
            started_at=row.started_at,
            stopped_at=row.stopped_at,
            outcome=row.outcome,
        ),
        now,
    )
    if state.phase != "closed" and not (state.phase == "paused" and request.action == "pause"):
        state = transition(state, request.action, now)
    row.phase, row.stopped_at, row.outcome = state.phase, state.stopped_at, state.outcome
    row.revision += 1
    row.updated_at = now
    await get_account_exports().invalidate(db, target.owner_id)
    return row.revision


async def close_connection(
    db: AsyncSession, owner: UUID, session: UUID, request: TrainingLiveClose
) -> TrainingLiveStatus:
    """Commit withdrawal, disposition, join and replay receipt in one short SQL transaction.

    Closing does not need Redis or current feature/source access. The account and
    training fences precede the parent row, as for erasure. An unfinished opening
    can drain, but its actual contribution still owns capacity; unknown work stays
    quarantined until its worker is explicitly recovered.
    """
    now = await lock_owner(db, owner, require_active=False)
    row = await db.scalar(
        select(LiveReservation)
        .where(
            LiveReservation.user_id == owner,
            LiveReservation.stream_id == session.hex,
            LiveReservation.attempt_id.is_not(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None or row.generation != request.generation:
        refuse("training_live_unavailable", 404)
    admission = await detached(db, row)
    target = admission.destination
    if not isinstance(target, TrainingLiveTarget):
        refuse("training_live_unavailable", 404)
    await record_observation(
        db,
        owner,
        session,
        request.generation,
        request.usage,
        finalized=True,
        conversation_id=request.provider_conversation_id,
    )
    digest = fingerprint("live_close", session, request.model_dump_json())
    if await commands.replay(db, owner, request.command_id, digest) is not None:
        return status_of(row)
    revision = await _settle_attempt(db, target, request, now)
    row.revoked_at = row.revoked_at or now
    row.updated_at = now
    if row.phase == ExecutionPhase.RUNNING:
        repository = ConversationReservationRepository(db)
        closing = await repository.begin_closing(admission, worker_id=WORKER_BOOT_ID)
        await repository.finish(closing)
    await commands.record(
        db, owner, request.command_id, target.attempt_id, "live_close", digest, revision, now
    )
    return status_of(row)
