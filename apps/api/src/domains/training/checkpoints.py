"""Immutable prefix selection and explicit retry inheritance, without any provider call."""

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_CHECKPOINTS_PER_ATTEMPT
from src.core.security.utils import decrypt_data
from src.core.training import TrainingFeature
from src.domains.training import commands
from src.domains.training.authority import lock_authority
from src.domains.training.checkpoint_schemas import CheckpointRequest
from src.domains.training.context import approved_source
from src.domains.training.errors import refuse
from src.domains.training.evidence import Evidence
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.grants import fingerprint
from src.domains.training.language_quarter import admits_evidence, eligible_dialogue
from src.domains.training.live_ownership import has_live_producer
from src.domains.training.models import TrainingAttempt, TrainingCheckpoint
from src.domains.training.repository import TrainingRepository
from src.domains.training.schemas import AttemptContent, CommandResult, SourceSelection


@dataclass(frozen=True)
class Inheritance:
    """Already authorized prefix and metadata for the create-preparation transaction."""

    parent: TrainingAttempt
    content: AttemptContent
    prefix: list[Evidence]
    expires_at: datetime


def _prefix_digest(identity: UUID, pieces: list[Evidence]) -> str:
    """Bind both exact words and all acknowledged provenance to their owning attempt."""
    return fingerprint(
        "checkpoint",
        identity,
        json.dumps(
            [piece.model_dump(mode="json") for piece in pieces],
            sort_keys=True,
        ),
    )


def _prefix(content: AttemptContent, watermark: int, feature: TrainingFeature) -> list[Evidence]:
    prefix = content.evidence[:watermark]
    if feature == TrainingFeature.LANGUAGE:
        superseded = {piece.confirmed_from for piece in prefix if piece.confirmed_from}
        if any(piece.id not in superseded and not admits_evidence(piece) for piece in prefix):
            refuse("training_checkpoint_boundary")
        return [
            piece.model_copy(update={"sequence": position})
            for position, piece in enumerate(eligible_dialogue(prefix), start=1)
        ]
    return prefix


async def source_hint(db: AsyncSession, owner: UUID, checkpoint: UUID) -> UUID | None:
    """Choose the native source lock before the owner fence, then recheck after locking."""
    return await db.scalar(
        select(TrainingAttempt.source_ticket_id)
        .join(TrainingCheckpoint, TrainingCheckpoint.attempt_id == TrainingAttempt.id)
        .where(TrainingCheckpoint.id == checkpoint, TrainingCheckpoint.user_id == owner)
    )


async def _content(
    db: AsyncSession, owner: UUID, row: TrainingAttempt, now: datetime, hint: UUID | None
) -> AttemptContent:
    """Read only unexpired words with the exact still-authorized source snapshot."""
    payload = await TrainingRepository(db).payload(owner, row, now)
    if row.source_ticket_id != hint:
        refuse("training_revision_conflict")
    if row.source_kind == "workboard_ticket":
        if hint is None or row.source_digest is None:
            refuse("training_source_unavailable", 410)
        await approved_source(db, owner, SourceSelection(ticket_id=hint, digest=row.source_digest))
    return AttemptContent.model_validate_json(decrypt_data(payload.content_encrypted))


async def resolve(
    db: AsyncSession, owner: UUID, checkpoint: UUID, now: datetime, hint: UUID | None
) -> Inheritance:
    """Resolve an immutable boundary afresh; receipt replay never calls this function."""
    saved = await db.scalar(
        select(TrainingCheckpoint).where(
            TrainingCheckpoint.id == checkpoint,
            TrainingCheckpoint.user_id == owner,
        )
    )
    if saved is None:
        refuse("training_checkpoint_unavailable", 404)
    if saved.expires_at <= now:
        refuse("training_checkpoint_expired", 410)
    parent = await TrainingRepository(db).owned(owner, saved.attempt_id)
    content = await _content(db, owner, parent, now, hint)
    prefix = _prefix(content, saved.watermark, parent.feature)
    if (
        [str(piece.id) for piece in prefix] != saved.evidence_ids
        or _prefix_digest(parent.id, prefix) != saved.prefix_digest
        or content.policy_version != saved.policy_version
    ):
        refuse("training_checkpoint_unavailable", 410)
    return Inheritance(parent, content, prefix, min(parent.expires_at, saved.expires_at))


class TrainingCheckpoints:
    """Select only complete acknowledged written segments while work is settled."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(
        self, owner: UUID, identity: UUID, request: CheckpointRequest
    ) -> CommandResult:
        """Commit the checkpoint and its content-free replay receipt together."""
        digest = fingerprint("checkpoint", identity, request.model_dump_json())
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        hint = await self.db.scalar(
            select(TrainingAttempt.source_ticket_id).where(
                TrainingAttempt.id == identity,
                TrainingAttempt.user_id == owner,
            )
        )
        feature = (await TrainingRepository(self.db).owned(owner, identity)).feature
        now = (await lock_authority(self.db, owner, new_act=True, ticket=hint, feature=feature)).now
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        row = await TrainingRepository(self.db).owned(owner, identity)
        content = await _content(self.db, owner, row, now, hint)
        if row.revision != request.revision:
            refuse("training_revision_conflict")
        unfinished = await self.db.scalar(
            select(TrainingExecution.id).where(
                TrainingExecution.attempt_id == identity,
                TrainingExecution.closed_at.is_(None),
            )
        )
        if (
            row.phase not in {"paused", "review", "closed"}
            or unfinished is not None
            or await has_live_producer(self.db, owner, identity)
        ):
            refuse("training_checkpoint_unsettled")
        if request.watermark > len(content.evidence):
            refuse("training_checkpoint_boundary")
        count = await self.db.scalar(
            select(func.count())
            .select_from(TrainingCheckpoint)
            .where(
                TrainingCheckpoint.attempt_id == identity,
            )
        )
        if (count or 0) >= TRAINING_CHECKPOINTS_PER_ATTEMPT:
            refuse("training_checkpoint_limit")
        prefix = _prefix(content, request.watermark, row.feature)
        checkpoint = TrainingCheckpoint(
            id=uuid4(),
            user_id=owner,
            attempt_id=identity,
            revision=row.revision,
            watermark=request.watermark,
            evidence_ids=[str(piece.id) for piece in prefix],
            prefix_digest=_prefix_digest(identity, prefix),
            policy_version=content.policy_version,
            resistance=content.preparation.resistance,
            expires_at=row.expires_at,
            created_at=now,
            updated_at=now,
        )
        self.db.add(checkpoint)
        row.revision += 1
        row.updated_at = now
        return await commands.record(
            self.db,
            owner,
            request.command_id,
            identity,
            "checkpoint",
            digest,
            row.revision,
            now,
            checkpoint.id,
        )
