"""Explicit independent outcome adoption, without a model, transcript copy or learning."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security.utils import encrypt_data
from src.core.training import TrainingFeature
from src.domains.training import commands
from src.domains.training.errors import refuse
from src.domains.training.grants import fingerprint
from src.domains.training.live_usage import purge_unreferenced_usage
from src.domains.training.mail_withdrawal import withdraw_mail
from src.domains.training.models import TrainingSavedOutcome
from src.domains.training.repository import database_now, lock_owner
from src.domains.training.saved_repository import SavedOutcomeRepository, saved_content
from src.domains.training.saved_schemas import (
    RetainedObservation,
    SavedContent,
    SavedOutcomeView,
    SaveOutcome,
    UpdateSavedOutcome,
)
from src.domains.training.schemas import AttemptView, CommandResult, RevisionCommand
from src.domains.training.service import TrainingService
from src.domains.training.usage import read_attempt_usage
from src.infrastructure.account_exports import get_account_exports


def _selected_content(source: AttemptView, request: SaveOutcome) -> SavedContent:
    """Only explicitly chosen fields cross the retention boundary; a quote stays exact.

    A language session keeps what it taught in the notebook, never in a saved selection.
    """
    if source.feature == TrainingFeature.LANGUAGE:
        refuse("training_feature_conflict")
    feedback = next(
        (
            item.feedback
            for item in source.feedback
            if item.execution_id == request.feedback_execution_id
        ),
        None,
    )
    observations: list[RetainedObservation] = []
    for selected in request.observations:
        if feedback is None or selected.index >= len(feedback.observations):
            refuse("training_saved_source_changed")
        original = feedback.observations[selected.index]
        if selected.quote is not None and selected.quote not in original.quote:
            refuse("training_saved_quote_invalid", 422)
        observations.append(
            RetainedObservation(
                criterion=original.criterion, comment=selected.comment, quote=selected.quote
            )
        )
    return SavedContent(
        title=source.preparation.title,
        overall_assessment=request.overall_assessment,
        observations=observations,
        wording=request.wording,
        next_goal=request.next_goal,
        notes=request.notes,
    )


def _lapsed(deadline: datetime | None, now: datetime) -> bool:
    """Whether a published deadline has passed; a rehearsal kept until deleted has none."""
    return deadline is not None and deadline <= now


class TrainingSaved:
    """All methods run in a short caller-owned transaction, even when creation is disabled."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = SavedOutcomeRepository(db)

    async def save(self, owner: UUID, identity: UUID, request: SaveOutcome) -> CommandResult:
        """Create or explicitly replace selected words at both source and saved revisions."""
        digest = fingerprint("save_outcome", identity, request.model_dump_json())
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        # The existing read fences the source and owner, rechecks expiry/ACL and never calls a model.
        source = await TrainingService(self.db).read(owner, identity)
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        if source.revision != request.revision or source.phase not in {"review", "closed"}:
            refuse("training_revision_conflict")
        content = _selected_content(source, request)
        now = await lock_owner(self.db, owner)
        if _lapsed(source.expires_at, now):
            refuse("training_expired", 410)
        row = await self._adopt_row(owner, source, request.saved_revision)
        row.content_encrypted = encrypt_data(content.model_dump_json())
        row.updated_at = now
        await withdraw_mail(self.db, "saved", row.id)
        await get_account_exports().invalidate(self.db, owner)
        if _lapsed(source.expires_at, await database_now(self.db)):
            refuse("training_expired", 410)
        return await commands.record(
            self.db, owner, request.command_id, row.id, "save_outcome", digest, row.revision, now
        )

    async def _adopt_row(
        self, owner: UUID, source: AttemptView, revision: int | None
    ) -> TrainingSavedOutcome:
        """One retained selection per repetition; replacement never ignores an intervening edit."""
        row = await self.repository.for_attempt(owner, source.id)
        if row is not None:
            if row.revision != revision:
                refuse("training_revision_conflict")
            row.revision += 1
            return row
        if revision is not None:
            refuse("training_revision_conflict")
        count = await self.db.scalar(
            select(func.count())
            .select_from(TrainingSavedOutcome)
            .where(TrainingSavedOutcome.user_id == owner)
        )
        if (count or 0) >= settings.training_saved_max:
            refuse("training_saved_limit", 422)
        now = await lock_owner(self.db, owner)
        row = TrainingSavedOutcome(
            id=uuid4(),
            user_id=owner,
            feature=source.feature,
            exercise_id=source.exercise_id,
            origin_attempt_id=source.id,
            origin_attempt_ref=source.id,
            origin_created_at=source.created_at,
            origin_modality=source.modality,
            revision=1,
            created_at=now,
            updated_at=now,
            content_encrypted="",
        )
        self.db.add(row)
        return row

    async def read(self, owner: UUID, identity: UUID) -> SavedOutcomeView:
        """A saved copy remains readable independently of the original scene and its capability."""
        await lock_owner(self.db, owner)
        return await self._view(owner, await self.repository.owned(owner, identity))

    async def for_attempt(self, owner: UUID, identity: UUID) -> SavedOutcomeView | None:
        """Read the selected copy even if the originating transient attempt has expired."""
        await lock_owner(self.db, owner)
        row = await self.repository.for_attempt(owner, identity)
        return await self._view(owner, row) if row is not None else None

    async def _view(self, owner: UUID, row: TrainingSavedOutcome) -> SavedOutcomeView:
        """Read native costs from the immutable attempt identity, without copying a second bill."""
        usage = await read_attempt_usage(self.db, owner, [row.origin_attempt_ref])
        return SavedOutcomeView(
            id=row.id,
            revision=row.revision,
            exercise_id=row.exercise_id,
            origin_attempt_ref=row.origin_attempt_ref,
            origin_created_at=row.origin_created_at,
            origin_modality=row.origin_modality,
            created_at=row.created_at,
            updated_at=row.updated_at,
            content=saved_content(row),
            usage=usage[row.origin_attempt_ref],
        )

    async def edit(self, owner: UUID, identity: UUID, request: UpdateSavedOutcome) -> CommandResult:
        """Remove or edit selected elements independently, without resurrecting discarded quotes."""
        digest = fingerprint("edit_saved", identity, request.model_dump_json())
        now = await lock_owner(self.db, owner)
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        row = await self.repository.owned(owner, identity)
        if row.revision != request.revision:
            refuse("training_revision_conflict")
        content = saved_content(row)
        observations = []
        for selected in request.observations:
            if selected.index >= len(content.observations):
                refuse("training_saved_source_changed")
            original = content.observations[selected.index]
            if selected.quote is not None and selected.quote not in (original.quote or ""):
                refuse("training_saved_quote_invalid", 422)
            observations.append(
                RetainedObservation(
                    criterion=original.criterion, comment=selected.comment, quote=selected.quote
                )
            )
        content = SavedContent(
            title=content.title,
            overall_assessment=request.overall_assessment,
            observations=observations,
            wording=request.wording,
            next_goal=request.next_goal,
            notes=request.notes,
        )
        row.content_encrypted = encrypt_data(content.model_dump_json())
        row.revision += 1
        row.updated_at = now
        await withdraw_mail(self.db, "saved", row.id)
        await get_account_exports().invalidate(self.db, owner)
        return await commands.record(
            self.db, owner, request.command_id, identity, "edit_saved", digest, row.revision, now
        )

    async def delete(self, owner: UUID, identity: UUID, request: RevisionCommand) -> CommandResult:
        """Delete only this selected copy, preserving its original scene and sibling repetitions."""
        digest = fingerprint("delete_saved", identity, request.model_dump_json())
        now = await lock_owner(self.db, owner)
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        row = await self.repository.owned(owner, identity)
        if row.revision != request.revision:
            refuse("training_revision_conflict")
        revision = row.revision + 1
        await withdraw_mail(self.db, "saved", row.id)
        await get_account_exports().invalidate(self.db, owner)
        await self.db.delete(row)
        await purge_unreferenced_usage(self.db, owner, [row.origin_attempt_ref])
        return await commands.record(
            self.db, owner, request.command_id, identity, "delete_saved", digest, revision, now
        )
