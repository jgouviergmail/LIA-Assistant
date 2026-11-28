"""Short private preparation transactions; no model, graph or provider calls."""

import asyncio
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.retention import published_deadline
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.training import checkpoints, commands, lineage
from src.domains.training.authority import lock_authority
from src.domains.training.context import approved_source, selected_ticket
from src.domains.training.errors import refuse
from src.domains.training.features import training_policy
from src.domains.training.grants import fingerprint, issue_grant, verify_grant
from src.domains.training.language_outputs import PARTNER_ONLY, CardView
from src.domains.training.live_usage import purge_unreferenced_usage
from src.domains.training.models import TrainingAttempt, TrainingCommandReceipt, TrainingPayload
from src.domains.training.policy import prepare
from src.domains.training.repository import TrainingRepository
from src.domains.training.saved_repository import SavedOutcomeRepository
from src.domains.training.scene_fit import require_scene_fits
from src.domains.training.schemas import (
    AttemptContent,
    AttemptView,
    CommandResult,
    CreateAttempt,
    GrantView,
    Preparation,
    RevisionCommand,
    SourcePreview,
    SourceSelection,
    UpdatePreparation,
)
from src.domains.training.types import TrainingFeature
from src.domains.training.usage import read_attempt_usage
from src.domains.training.withdrawal import withdraw
from src.infrastructure.account_exports import get_account_exports


class TrainingService:
    """Serve explicitly supplied rehearsal content under native account authority."""

    def __init__(
        self, db: AsyncSession, feature: TrainingFeature = TrainingFeature.THEATRE
    ) -> None:
        self.db = db
        self.repository = TrainingRepository(db)
        self.policy = training_policy(feature)

    async def grant(self, owner: UUID) -> GrantView:
        """Issue an expiring identity, without creating work or starting a model."""
        return issue_grant(
            owner,
            (await lock_authority(self.db, owner, new_act=True, feature=self.policy.feature)).now,
            self.policy.feature,
        )

    async def ticket_preview(self, owner: UUID, identity: UUID) -> SourcePreview:
        """Read one native ticket under exactly the authority used by creation."""
        self.policy.require_source("workboard_ticket")
        await lock_authority(
            self.db, owner, new_act=True, ticket=identity, feature=self.policy.feature
        )
        return await selected_ticket(self.db, owner, identity)

    async def create(self, owner: UUID, request: CreateAttempt) -> CommandResult:
        """Create once; a lost acknowledgment remains replayable after deletion."""
        digest = fingerprint(
            self.policy.create_fingerprint, request.resource_id, request.model_dump_json()
        )
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        self.policy.require_preparation(request.preparation)
        self.policy.require_source(self._source_kind(request.preparation, request.source))
        hint = (
            await checkpoints.source_hint(self.db, owner, request.checkpoint_id)
            if request.checkpoint_id
            else request.source.ticket_id if request.source else None
        )
        now = (
            await lock_authority(
                self.db,
                owner,
                new_act=True,
                ticket=hint,
                feature=self.policy.feature,
            )
        ).now
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        verify_grant(request.grant, owner, request.resource_id, now, self.policy.feature)
        consumed = await self.db.scalar(
            select(TrainingCommandReceipt.id).where(
                TrainingCommandReceipt.resource_id == request.resource_id,
                TrainingCommandReceipt.operation == "create",
            )
        )
        if consumed is not None:
            refuse("training_grant_used")
        await commands.check_creation_budget(
            self.db, owner, now, self.policy.feature, self.policy.creations_per_day()
        )
        inherited = (
            await checkpoints.resolve(self.db, owner, request.checkpoint_id, now, hint)
            if request.checkpoint_id
            else None
        )
        source = await approved_source(self.db, owner, request.source)
        preparation = await self.policy.resolve_preparation(self.db, owner, request.preparation)
        content = AttemptContent(
            preparation=preparation,
            source=source,
            policy_version=self.policy.prompt_version(),
        )
        if inherited is not None:
            if inherited.parent.feature != self.policy.feature:
                refuse("training_feature_conflict")
            self._inherited_preparation(inherited.content, preparation, request.source)
            content.policy_version = inherited.content.policy_version
            content.evidence = inherited.prefix
            content.inherited_evidence_count = len(inherited.prefix)
            # A retry replays the same scene: the paid card it was played from comes with it.
            content.card = inherited.content.card
        # A scene no call could read is said now, before the person plays it (scene_fit).
        await asyncio.to_thread(require_scene_fits, self.policy, content)
        state = prepare(
            now,
            retention_seconds=self.policy.retention_seconds(),
            inherited_expires_at=inherited.expires_at if inherited else None,
        )
        exercise_id = inherited.parent.exercise_id if inherited else uuid4()
        if request.saved_goal is not None:
            exercise_id = await SavedOutcomeRepository(self.db).continuation(
                owner, request.saved_goal, self.policy.feature
            )
        row = TrainingAttempt(
            id=request.resource_id,
            user_id=owner,
            feature=self.policy.feature,
            practice_language=self._practised(preparation),
            modality=request.modality,
            exercise_id=exercise_id,
            parent_attempt_id=inherited.parent.id if inherited else None,
            revision=1,
            phase=state.phase,
            created_at=state.created_at,
            updated_at=now,
            expires_at=state.expires_at,
        )
        self._source(row, preparation, source)
        self.db.add(row)
        await self.db.flush()
        if inherited is not None:
            await lineage.inherit(self.db, owner, inherited.parent.id, row.id, now)
        self.db.add(
            TrainingPayload(
                id=row.id,
                user_id=owner,
                content_encrypted=encrypt_data(content.model_dump_json()),
                created_at=now,
                updated_at=now,
            )
        )
        return await commands.record(
            self.db,
            owner,
            request.command_id,
            row.id,
            "create",
            digest,
            row.revision,
            now,
            feature=self.policy.feature,
        )

    async def read(self, owner: UUID, identity: UUID) -> AttemptView:
        """Read only under current ownership and lifetime, without sliding expiry."""
        hint = await self.db.scalar(
            select(TrainingAttempt.source_ticket_id).where(
                TrainingAttempt.id == identity, TrainingAttempt.user_id == owner
            )
        )
        now = (await lock_authority(self.db, owner, ticket=hint)).now
        row = await self.repository.owned(owner, identity)
        payload = await self.repository.payload(owner, row, now)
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
        content = AttemptContent.model_validate_json(decrypt_data(payload.content_encrypted))
        return AttemptView(
            id=row.id,
            usage=(await read_attempt_usage(self.db, owner, [identity]))[identity],
            opening_claimed=content.opening_claimed,
            feature=row.feature,
            modality=row.modality,
            live_generation=row.live_generation,
            exercise_id=row.exercise_id,
            parent_attempt_id=row.parent_attempt_id,
            inherited_evidence_count=content.inherited_evidence_count,
            revision=row.revision,
            phase=row.phase,
            policy_version=content.policy_version,
            created_at=row.created_at,
            expires_at=published_deadline(row.expires_at),
            started_at=row.started_at,
            preparation=content.preparation,
            card=(
                CardView.model_validate(content.card.model_dump(exclude=set(PARTNER_ONLY)))
                if content.card
                else None
            ),
            drill=content.drill,
            drill_answers=content.drill_answers,
            inline_notes=content.inline_notes,
            debriefs=content.debriefs,
            help=content.help,
            research=content.research,
            notes=content.notes,
            source=content.source,
            evidence=content.evidence,
            feedback=content.feedback,
        )

    async def edit(self, owner: UUID, identity: UUID, request: UpdatePreparation) -> CommandResult:
        """Replace preparing words at the expected revision; never extend retention.

        The modality changes here too, before the start: nothing spoken is held yet. What the
        coach prepared and was paid for stays while what it was prepared from stays.
        """
        digest = fingerprint("edit", identity, request.model_dump_json())
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        feature = (await self.repository.owned(owner, identity)).feature
        training_policy(feature).require_preparation(request.preparation)
        training_policy(feature).require_source(
            self._source_kind(request.preparation, request.source)
        )
        now = (
            await lock_authority(
                self.db,
                owner,
                new_act=True,
                ticket=request.source.ticket_id if request.source else None,
                feature=feature,
            )
        ).now
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        row = await self.repository.owned(owner, identity)
        payload = await self.repository.payload(owner, row, now)
        self._revision(row, request)
        if row.phase != "preparing":
            refuse("training_transition_refused")
        modality = request.modality or row.modality
        immersion = request.preparation.immersion
        # An exercise set has no partner to speak with, whichever door changes it.
        if modality == "live" and immersion is not None and immersion.activity == "drill":
            refuse("language_drill_written_only", 422)
        source = await approved_source(self.db, owner, request.source)
        original = AttemptContent.model_validate_json(decrypt_data(payload.content_encrypted))
        preparation = await training_policy(feature).resolve_preparation(
            self.db, owner, request.preparation
        )
        if row.parent_attempt_id is not None:
            self._inherited_preparation(original, preparation, request.source)
        content = AttemptContent(
            preparation=preparation,
            source=source,
            policy_version=original.policy_version,
            evidence=original.evidence,
            inherited_evidence_count=original.inherited_evidence_count,
        )
        if training_policy(feature).keeps_preparation(original.preparation, preparation):
            # A paid card or exercise set stays while what it was prepared from stays.
            content.card, content.drill = original.card, original.drill
        await asyncio.to_thread(require_scene_fits, training_policy(feature), content)
        await get_account_exports().invalidate(self.db, owner)
        self._source(row, preparation, source)
        # The per-language open-session rule reads this column: it follows the edit.
        row.practice_language = self._practised(preparation)
        row.modality = modality
        payload.content_encrypted = encrypt_data(content.model_dump_json())
        payload.updated_at = row.updated_at = now
        row.revision += 1
        return await commands.record(
            self.db, owner, request.command_id, identity, "edit", digest, row.revision, now
        )

    async def delete(self, owner: UUID, identity: UUID, request: RevisionCommand) -> CommandResult:
        """Erase preparing content atomically, retaining only the bounded receipt."""
        digest = fingerprint("delete", identity, request.model_dump_json())
        now = (await lock_authority(self.db, owner)).now
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        row = await self.repository.owned(owner, identity)
        self._revision(row, request)
        revision = row.revision + 1
        await withdraw(self.db, TrainingAttempt.id == identity)
        await self.db.delete(row)
        await purge_unreferenced_usage(self.db, owner, [identity])
        return await commands.record(
            self.db, owner, request.command_id, identity, "delete", digest, revision, now
        )

    @staticmethod
    def _inherited_preparation(
        content: AttemptContent, preparation: Preparation, source: SourceSelection | None
    ) -> None:
        """A prefix keeps its scenario, language and single source; another needs a fresh exercise."""
        expected = (
            SourceSelection(ticket_id=content.source.ticket_id, digest=content.source.digest)
            if content.source
            else None
        )
        if (
            source != expected
            or preparation.immersion != content.preparation.immersion
            or preparation.documents != content.preparation.documents
            or preparation.scenario != content.preparation.scenario
            # The inherited dialogue was held in it: the exchange goes on in the same language.
            or preparation.exchange_language != content.preparation.exchange_language
            or (
                preparation.scenario == "custom"
                and preparation.situation != content.preparation.situation
            )
        ):
            refuse("training_inherited_context_conflict")

    @staticmethod
    def _practised(preparation: Preparation) -> str | None:
        """The practised language a session competes in; the Theatre has none."""
        return preparation.immersion.language if preparation.immersion else None

    @staticmethod
    def _source(
        row: TrainingAttempt, preparation: Preparation, source: SourcePreview | None
    ) -> None:
        """Record provenance independently of the nullable source FK."""
        row.source_kind = TrainingService._source_kind(preparation, source)
        row.source_ticket_id = source.ticket_id if source else None
        row.source_digest = source.digest if source else None

    @staticmethod
    def _source_kind(preparation: Preparation, source: SourceSelection | None) -> str:
        """Derive declared provenance from explicit inputs only."""
        volunteered = (
            preparation.documents
            or preparation.context
            or (preparation.scenario == "custom" and preparation.situation)
        )
        return "workboard_ticket" if source else "volunteered" if volunteered else "none"

    @staticmethod
    def _revision(row: TrainingAttempt, request: RevisionCommand) -> None:
        """Refuse a stale tab without replacing the owner's current words."""
        if row.revision != request.revision:
            refuse("training_revision_conflict")
