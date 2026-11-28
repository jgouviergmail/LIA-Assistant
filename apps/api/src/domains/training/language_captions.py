"""Owner-confirmed wording stays separate from the original private voice observation."""

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_EVIDENCE_MAX_ITEMS
from src.core.security.utils import encrypt_data
from src.core.training import TrainingFeature
from src.domains.training import commands
from src.domains.training.active_context import read_active_context
from src.domains.training.errors import refuse
from src.domains.training.evidence import Evidence
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.grants import fingerprint
from src.domains.training.live_ownership import has_live_producer
from src.domains.training.schemas import CommandResult, ConfirmCaption
from src.infrastructure.account_exports import get_account_exports


def _require_original(evidence: list[Evidence], segment: UUID) -> None:
    """Resolve one previously unconfirmed learner caption under the attempt lock."""
    origin = next((piece for piece in evidence if piece.id == segment), None)
    if (
        origin is None
        or origin.live is None
        or origin.speaker != "person"
        or any(piece.confirmed_from == segment for piece in evidence)
    ):
        refuse("training_evidence_required")


async def confirm_caption(
    db: AsyncSession, owner: UUID, identity: UUID, segment: UUID, request: ConfirmCaption
) -> CommandResult:
    """A stopped producer and the revision actually reviewed are prerequisites for a new fact."""
    digest = fingerprint("confirm_caption", identity, f"{segment}:{request.model_dump_json()}")
    old = await commands.replay(db, owner, request.command_id, digest)
    if old is not None:
        return old
    authority, row, payload, content = await read_active_context(db, owner, identity)
    old = await commands.replay(db, owner, request.command_id, digest)
    if old is not None:
        return old
    if row.feature != TrainingFeature.LANGUAGE or row.phase not in {"paused", "review"}:
        refuse("training_transition_refused")
    if row.revision != request.revision:
        refuse("training_revision_conflict")
    running = await db.scalar(
        select(TrainingExecution.id).where(
            TrainingExecution.attempt_id == identity, TrainingExecution.closed_at.is_(None)
        )
    )
    if running or await has_live_producer(db, owner, identity):
        refuse("training_producer_busy")
    if len(content.evidence) >= TRAINING_EVIDENCE_MAX_ITEMS:
        refuse("training_evidence_limit")
    _require_original(content.evidence, segment)
    correction = Evidence(
        id=uuid4(),
        sequence=len(content.evidence) + 1,
        speaker="person",
        provenance="typed",
        confirmed_from=segment,
        text=request.text,
        created_at=authority.now,
    )
    content.evidence = [*content.evidence, correction]
    payload.content_encrypted = encrypt_data(content.model_dump_json())
    payload.updated_at = row.updated_at = authority.now
    row.revision += 1
    await get_account_exports().invalidate(db, owner)
    return await commands.record(
        db,
        owner,
        request.command_id,
        identity,
        "confirm_caption",
        digest,
        row.revision,
        authority.now,
    )
