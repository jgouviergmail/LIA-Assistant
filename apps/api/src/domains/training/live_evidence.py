"""A native generation publishes immutable caption observations into its private payload alone."""

from datetime import datetime
from uuid import UUID, uuid5

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_EVIDENCE_MAX_ITEMS
from src.core.conversation_execution import ReservedWork, TrainingLiveTarget
from src.core.security.utils import encrypt_data
from src.domains.conversations.reservation_repository import ConversationReservationRepository
from src.domains.training import commands
from src.domains.training.active_context import read_active_context
from src.domains.training.errors import refuse
from src.domains.training.evidence import Evidence
from src.domains.training.grants import fingerprint
from src.domains.training.live_schemas import LiveSegmentReport, TrainingLiveEvidence
from src.domains.training.schemas import CommandResult
from src.infrastructure.account_exports import get_account_exports


async def acknowledge(
    db: AsyncSession, work: ReservedWork, request: TrainingLiveEvidence
) -> CommandResult:
    """Recheck source/generation before any word, and preserve a replay without rewriting content."""
    target = work.admission.destination
    if not isinstance(target, TrainingLiveTarget) or request.generation != target.generation:
        refuse("training_revision_conflict")
    session = UUID(work.admission.stream_id)
    digest = fingerprint("live_evidence", session, request.model_dump_json())
    replay = await commands.replay(db, target.owner_id, request.command_id, digest)
    if replay is not None:
        return replay
    await ConversationReservationRepository(db).require_current(work, accepting=True)
    authority, row, payload, content = await read_active_context(
        db, target.owner_id, target.attempt_id, live=True
    )
    replay = await commands.replay(db, target.owner_id, request.command_id, digest)
    if replay is not None:
        return replay
    if row.revision != request.revision:
        refuse("training_revision_conflict")
    additions = merge_observations(
        content.evidence, request.segments, session, target.generation, authority.now
    )
    if additions:
        content.evidence = [*content.evidence, *additions]
        payload.content_encrypted = encrypt_data(content.model_dump_json())
        payload.updated_at = row.updated_at = authority.now
        row.revision += 1
        await get_account_exports().invalidate(db, target.owner_id)
    return await commands.record(
        db,
        target.owner_id,
        request.command_id,
        target.attempt_id,
        "live_evidence",
        digest,
        row.revision,
        authority.now,
    )


def merge_observations(
    existing: list[Evidence],
    reports: list[LiveSegmentReport],
    session: UUID,
    generation: int,
    now: datetime,
) -> list[Evidence]:
    """Return only new immutable contiguous observations; reject rewrites without changing the input."""
    observed = {
        piece.live.segment_id: piece
        for piece in existing
        if piece.live is not None and piece.live.session_id == session
    }
    position = max(
        (piece.live.sequence for piece in observed.values() if piece.live is not None), default=0
    )
    additions: list[Evidence] = []
    for report in reports:
        origin = report.origin(session, generation)
        previous = observed.get(report.segment_id)
        if previous is not None:
            if (
                previous.live != origin
                or previous.text != report.text
                or previous.speaker != report.speaker
            ):
                refuse("training_evidence_conflict")
            continue
        if report.sequence != position + 1:
            refuse("training_evidence_gap")
        piece = Evidence(
            id=uuid5(session, str(report.segment_id)),
            sequence=len(existing) + len(additions) + 1,
            speaker=report.speaker,
            provenance="transcribed",
            text=report.text,
            created_at=now,
            live=origin,
        )
        additions.append(piece)
        observed[report.segment_id] = piece
        position += 1
    if len(existing) + len(additions) > TRAINING_EVIDENCE_MAX_ITEMS:
        refuse("training_evidence_limit", 422)
    return additions
