"""Free rehearsal controls; accepting one never dispatches a model."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.conversations.live_models import LiveReservation
from src.domains.language_learning.service import LearnerService
from src.domains.training import commands
from src.domains.training.authority import lock_authority
from src.domains.training.context import approved_source
from src.domains.training.errors import refuse
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.execution_store import revoke_executions
from src.domains.training.features import training_policy
from src.domains.training.grants import fingerprint
from src.domains.training.live_ownership import has_live_producer, revoke_live
from src.domains.training.models import TrainingAttempt
from src.domains.training.policy import AttemptState, TransitionRefused, transition
from src.domains.training.repository import TrainingRepository
from src.domains.training.research_policy import require_prior_research
from src.domains.training.retention import settle_expired_active
from src.domains.training.schemas import (
    AttemptContent,
    CommandResult,
    ControlCommand,
    SourceSelection,
)
from src.infrastructure.account_exports import get_account_exports


async def move(db: AsyncSession, row: TrainingAttempt, action: str, now: datetime) -> None:
    """Apply a free control to the attempt and withdraw every producer it had.

    Raises:
        BaseAPIException: The control is illegal in this phase (409) or the attempt
            expired (410).
    """
    try:
        state = transition(
            AttemptState(
                phase=row.phase,
                created_at=row.created_at,
                expires_at=row.expires_at,
                started_at=row.started_at,
                stopped_at=row.stopped_at,
                outcome=row.outcome,
            ),
            action,
            now,
        )
    except TransitionRefused as error:
        refuse(str(error), 410 if now >= row.expires_at else 409)
    await revoke_executions(db, TrainingExecution.attempt_id == row.id, now)
    await revoke_live(db, LiveReservation.attempt_id == row.id, now)
    row.phase, row.started_at = state.phase, state.started_at
    row.stopped_at, row.outcome = state.stopped_at, state.outcome
    row.updated_at = now


class TrainingControls:
    """Commit explicit personal controls with their replay receipt in one transaction."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = TrainingRepository(db)

    async def apply(self, owner: UUID, identity: UUID, command: ControlCommand) -> CommandResult:
        """Recheck revision and source, preserving the preparation's fixed deadline."""
        digest = fingerprint(command.action, identity, command.model_dump_json())
        old = await commands.replay(self.db, owner, command.command_id, digest)
        if old is not None:
            return old
        new_act = command.action in {"start", "resume"}
        feature = (await self.repository.owned(owner, identity)).feature
        hint = (
            await self.db.scalar(
                select(TrainingAttempt.source_ticket_id).where(
                    TrainingAttempt.id == identity, TrainingAttempt.user_id == owner
                )
            )
            if new_act
            else None
        )
        authority = await lock_authority(
            self.db, owner, new_act=new_act, ticket=hint, feature=feature
        )
        old = await commands.replay(self.db, owner, command.command_id, digest)
        if old is not None:
            return old
        row = await self.repository.owned(owner, identity)
        if row.revision != command.revision:
            refuse("training_revision_conflict")
        if new_act:
            await self._admit_start(owner, row, command.action, hint, authority.now)
        await move(self.db, row, command.action, authority.now)
        row.revision += 1
        if new_act and row.practice_language is not None:
            # The quarter opens on the language practised last.
            await LearnerService(self.db).mark_practised(
                owner, row.practice_language, authority.now
            )
        await get_account_exports().invalidate(self.db, owner)
        return await commands.record(
            self.db,
            owner,
            command.command_id,
            identity,
            command.action,
            digest,
            row.revision,
            authority.now,
        )

    async def _admit_start(
        self, owner: UUID, row: TrainingAttempt, action: str, hint: UUID | None, now: datetime
    ) -> None:
        """Check a start or resume; a start may open the session with what it begins from."""
        payload = await self.repository.payload(owner, row, now)
        content = AttemptContent.model_validate_json(decrypt_data(payload.content_encrypted))
        opened = False
        if action == "start":
            require_prior_research(content)
            opened = training_policy(row.feature).begin(content, now)
        if row.modality == "live" and content.preparation.research_during:
            refuse("training_research_live_unavailable")
        await settle_expired_active(self.db, owner, now)
        await self._can_start(owner, row, hint)
        if opened:
            payload.content_encrypted = encrypt_data(content.model_dump_json())
            payload.updated_at = now

    async def _can_start(self, owner: UUID, row: TrainingAttempt, hint: UUID | None) -> None:
        """Admit only one active attempt, and only the exact currently visible source."""
        if await has_live_producer(self.db, owner):
            refuse("training_producer_busy")
        if (
            await self.db.scalar(
                select(TrainingExecution.id).where(
                    TrainingExecution.user_id == owner, TrainingExecution.closed_at.is_(None)
                )
            )
            is not None
        ):
            refuse("training_producer_busy")
        if row.source_ticket_id != hint:
            refuse("training_revision_conflict")
        if row.source_kind == "workboard_ticket":
            if row.source_ticket_id is None or row.source_digest is None:
                refuse("training_source_unavailable", 410)
            await approved_source(
                self.db,
                owner,
                SourceSelection(ticket_id=row.source_ticket_id, digest=row.source_digest),
            )
        # One open session per feature, and for a language per practised language:
        # Italian and Spanish run side by side, never two Italian ones (ADR-396).
        active = await self.db.scalar(
            select(TrainingAttempt.id).where(
                TrainingAttempt.user_id == owner,
                TrainingAttempt.id != row.id,
                TrainingAttempt.feature == row.feature,
                TrainingAttempt.practice_language.is_not_distinct_from(row.practice_language),
                TrainingAttempt.phase.in_(("practising", "paused")),
            )
        )
        if active is not None:
            refuse("training_active_attempt_exists")
