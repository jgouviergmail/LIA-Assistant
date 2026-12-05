"""Reserve once, dispatch once and publish only under the same private authority."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_EVIDENCE_MAX_ITEMS
from src.core.exceptions import BaseAPIException
from src.core.security.utils import encrypt_data
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.training import commands
from src.domains.training.active_context import read_active_context
from src.domains.training.errors import TrainingFailure, refuse
from src.domains.training.evidence import ActorReply, Evidence
from src.domains.training.execution_models import ExecutionOutcome, TrainingExecution, UsageState
from src.domains.training.execution_store import admit_capacity, owned_execution
from src.domains.training.features import training_policy
from src.domains.training.feedback import Feedback, FeedbackRecord
from src.domains.training.grants import fingerprint
from src.domains.training.language_publication import publish_answer
from src.domains.training.language_quarter import LanguageAnswer
from src.domains.training.live_ownership import has_live_producer
from src.domains.training.models import TrainingAttempt, TrainingPayload
from src.domains.training.repository import TrainingRepository, database_now
from src.domains.training.research_policy import admit_research, research_input_digest
from src.domains.training.research_schemas import ResearchRecord, ResearchResult
from src.domains.training.run_schemas import RunRequest
from src.domains.training.schemas import AttemptContent, CommandResult
from src.domains.training.types import TrainingFeature
from src.infrastructure.account_exports import get_account_exports
from src.infrastructure.database.worker_liveness import boot_holds_its_lock


@dataclass(frozen=True)
class Producer:
    """Only the winning reservation receives this execution token; replay receives none."""

    id: UUID
    owner: UUID
    attempt: UUID
    token: UUID
    run_id: str
    feature: TrainingFeature


@dataclass(frozen=True)
class Dispatch:
    """Explicit private input detached before a provider wait, without ordinary context."""

    producer: Producer
    purpose: str
    content: AttemptContent


def _phase_allows(purpose: str, phase: str) -> bool:
    """Actor and coach never share the same conversational phase."""
    return (purpose, phase) in {
        ("prepare", "preparing"),
        ("actor", "practising"),
        ("feedback", "review"),
        ("help", "practising"),
        ("help", "paused"),
        ("research_before", "preparing"),
        ("research_during", "practising"),
    }


def _admit_research(content: AttemptContent, request: RunRequest) -> None:
    """Each option authorizes only its own research phase, never a chat utterance."""
    if request.purpose == "research_before" or request.purpose == "research_during":
        admit_research(content, request.purpose, request.text)


def _admit_opening(content: AttemptContent, request: RunRequest) -> None:
    """Only an explicit fresh actor-first preparation can claim one opening."""
    if not request.opening:
        return
    if content.preparation.opener != "actor" or content.evidence or content.opening_claimed:
        refuse("training_transition_refused")
    content.opening_claimed = True


async def _admit_role(
    db: AsyncSession, row: TrainingAttempt, content: AttemptContent, request: RunRequest
) -> bool:
    """Validate role, modality and the policy's prerequisites before reserving any capacity.

    Returns:
        True when the policy staged the call's private input in the content.
    """
    policy = training_policy(row.feature)
    policy.require_purpose(request.purpose)
    if not _phase_allows(request.purpose, row.phase):
        refuse("training_transition_refused")
    if request.purpose in {"actor", "research_during"} and row.modality != "written":
        refuse("training_transition_refused")
    staged = await policy.admit(db, row, content, request)
    _admit_opening(content, request)
    _admit_research(content, request)
    return staged


def _add_person_turn(content: AttemptContent, request: RunRequest, now: datetime) -> None:
    """A written actor request carries the person's turn: it joins the dialogue first.

    Raises:
        BaseAPIException: ``training_evidence_limit`` when the turn and its reply would not fit.
    """
    if request.text is None or request.purpose != "actor":
        return
    if len(content.evidence) + 2 > TRAINING_EVIDENCE_MAX_ITEMS:
        refuse("training_evidence_limit", 422)
    content.evidence = [
        *content.evidence,
        Evidence(
            id=uuid4(),
            sequence=len(content.evidence) + 1,
            speaker="person",
            provenance="typed",
            text=request.text,
            created_at=now,
        ),
    ]


class TrainingExecutions:
    """Every method is one short caller-owned SQL transaction, with no provider call."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = TrainingRepository(db)

    async def reserve(
        self, owner: UUID, identity: UUID, request: RunRequest
    ) -> tuple[CommandResult, Producer | None]:
        """A committed person turn and its producer are one command, even after lost acknowledgment."""
        digest = fingerprint(request.purpose, identity, request.model_dump_json())
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old, None
        authority, row, payload, content = await read_active_context(self.db, owner, identity)
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old, None
        if row.revision != request.revision:
            refuse("training_revision_conflict")
        if (
            request.purpose == "help"
            and row.modality == "live"
            and (row.phase != "paused" or await has_live_producer(self.db, owner, identity))
        ):
            refuse("training_producer_busy")
        staged = await _admit_role(self.db, row, content, request)
        await admit_capacity(self.db, owner, identity, authority.now)
        _add_person_turn(content, request, authority.now)
        if (
            staged
            or request.opening
            or request.text is not None
            or content.research_input is not None
        ):
            payload.content_encrypted = encrypt_data(content.model_dump_json())
            payload.updated_at = authority.now
        row.revision += 1
        row.updated_at = authority.now
        execution_id, token = uuid4(), uuid4()
        producer = Producer(
            execution_id, owner, identity, token, "training_" + execution_id.hex, row.feature
        )
        self.db.add(
            TrainingExecution(
                id=execution_id,
                user_id=owner,
                attempt_id=identity,
                run_id=producer.run_id,
                owner_token=token,
                worker_boot_id=WORKER_BOOT_ID,
                # The server attests, in this very transaction, that this boot holds its
                # liveness lock: only then is the slot freed once the boot is gone.
                liveness_attested=await boot_holds_its_lock(self.db, WORKER_BOOT_ID),
                revision=row.revision,
                capability_revision=authority.capability_revision,
                feature=row.feature,
                source_revision=authority.source_revision,
                purpose=request.purpose,
                phase="reserved",
                usage_state="pending",
                created_at=authority.now,
                updated_at=authority.now,
            )
        )
        await get_account_exports().invalidate(self.db, owner)
        result = await commands.record(
            self.db,
            owner,
            request.command_id,
            identity,
            request.purpose,
            digest,
            row.revision,
            authority.now,
            execution_id,
        )
        return result, producer

    async def _live_context(
        self, producer: Producer, *, record_read: bool = False
    ) -> tuple[TrainingExecution, TrainingAttempt, TrainingPayload, AttemptContent]:
        """An old token, changed capability or changed content cannot spend or publish."""
        authority, row, payload, content = await read_active_context(
            self.db, producer.owner, producer.attempt, record_read=record_read
        )
        execution = await owned_execution(self.db, producer.owner, producer.id)
        if (
            execution.owner_token != producer.token
            or execution.worker_boot_id != WORKER_BOOT_ID
            or execution.revoked_at is not None
            or execution.closed_at is not None
            or execution.attempt_id != row.id
            or execution.revision != row.revision
            or execution.capability_revision != authority.capability_revision
            or execution.feature != row.feature
            or producer.feature != row.feature
            or execution.source_revision != authority.source_revision
            or not _phase_allows(execution.purpose, row.phase)
        ):
            refuse("training_execution_revoked")
        return execution, row, payload, content

    async def dispatch(self, producer: Producer, *, send: bool = True) -> Dispatch:
        """Mark the single external send after all admission and request validation."""
        execution, _, _, content = await self._live_context(producer, record_read=not send)
        if execution.phase != "reserved" or execution.dispatched_at is not None:
            refuse("training_already_dispatched")
        if send:
            execution.phase = "running"
            execution.dispatched_at = await database_now(self.db)
        return Dispatch(producer, execution.purpose, content)

    async def may_continue(self, producer: Producer) -> bool:
        """A cross-worker watcher rechecks fresh SQL authority without retaining a session."""
        try:
            await self._live_context(producer)
            return True
        except BaseAPIException:
            return False

    async def _seal(
        self,
        producer: Producer,
        execution: TrainingExecution,
        row: TrainingAttempt,
        payload: TrainingPayload,
        content: AttemptContent,
        now: datetime,
    ) -> None:
        """Store the published content once: a new revision, the execution acknowledged."""
        payload.content_encrypted = encrypt_data(content.model_dump_json())
        payload.updated_at = row.updated_at = now
        row.revision += 1
        execution.published_at = now
        await get_account_exports().invalidate(self.db, producer.owner)

    async def publish_actor(
        self, producer: Producer, answer: ActorReply, *, omitted: int = 0
    ) -> bool:
        """Publish once, with a new acknowledged segment; closing capacity remains separate.

        The segment keeps how many of the earliest turns the reply was written without.
        """
        try:
            execution, row, payload, content = await self._live_context(producer)
        except BaseAPIException:
            return False
        if (
            execution.purpose != "actor"
            or execution.phase != "running"
            or execution.published_at is not None
        ):
            return False
        now = await database_now(self.db)
        content.evidence = [
            *content.evidence,
            Evidence(
                id=uuid4(),
                sequence=len(content.evidence) + 1,
                speaker="actor",
                provenance="generated",
                text=answer.text,
                created_at=now,
                omitted_turns=omitted,
            ),
        ]
        await self._seal(producer, execution, row, payload, content, now)
        return True

    async def publish_language(
        self, producer: Producer, answer: LanguageAnswer, *, omitted: int = 0
    ) -> bool:
        """Publish a language call's checked answer once, with what a debrief teaches.

        ``omitted`` is how many of the earliest turns the call was sent without (its window).

        Raises:
            InvocationRefused: The answer kept nothing usable after its local checks; the
                transaction rolls back and nothing is published.
        """
        try:
            execution, row, payload, content = await self._live_context(producer)
        except BaseAPIException:
            return False
        if execution.phase != "running" or execution.published_at is not None:
            return False
        now = await database_now(self.db)
        if not await publish_answer(self.db, execution, row, content, answer, now, omitted=omitted):
            return False
        await self._seal(producer, execution, row, payload, content, now)
        return True

    async def publish_feedback(
        self, producer: Producer, answer: Feedback, *, omitted: int = 0
    ) -> bool:
        """Validate every quotation against current evidence before acknowledging a coach result.

        The coach read the latest turns, its ``omitted`` earliest left out: its quotations are
        held to those, and the record keeps exactly them.
        """
        try:
            execution, row, payload, content = await self._live_context(producer)
        except BaseAPIException:
            return False
        if (
            execution.purpose != "feedback"
            or execution.phase != "running"
            or execution.published_at is not None
        ):
            return False
        validate = training_policy(row.feature).validate_feedback
        if validate is None:
            return False
        read = training_policy(row.feature).dialogue(content.evidence)[omitted:]
        validated = validate(answer, read)
        now = await database_now(self.db)
        content.feedback.append(
            FeedbackRecord(
                execution_id=execution.id,
                created_at=now,
                feedback=validated,
                evidence_ids=[piece.id for piece in read],
                evidence_revision=row.revision,
                policy_version=content.policy_version,
                slot=training_policy(row.feature).slot_for("feedback"),
                omitted_turns=omitted,
            )
        )
        await self._seal(producer, execution, row, payload, content, now)
        return True

    async def publish_research(self, producer: Producer, answer: ResearchResult) -> bool:
        """Acknowledge public sources once without adding simulated dialogue or coaching."""
        try:
            execution, row, payload, content = await self._live_context(producer)
        except BaseAPIException:
            return False
        if (
            execution.purpose not in {"research_before", "research_during"}
            or execution.phase != "running"
            or execution.published_at is not None
        ):
            return False
        now = await database_now(self.db)
        if content.research_input is None or content.research_input.purpose != execution.purpose:
            return False
        content.research.append(
            ResearchRecord.model_validate(
                {
                    **answer.model_dump(),
                    "purpose": execution.purpose,
                    "execution_id": execution.id,
                    "created_at": now,
                    "input_digest": research_input_digest(content, content.research_input.draft),
                    "draft": content.research_input.draft,
                    "evidence_count": len(content.evidence),
                }
            )
        )
        content.research_input = None
        await self._seal(producer, execution, row, payload, content, now)
        return True

    async def close(
        self,
        producer: Producer,
        *,
        outcome: ExecutionOutcome,
        usage_state: UsageState,
        decision_available: bool,
        failure_code: TrainingFailure | None = None,
    ) -> None:
        """Called only after the invocation and its owned finalizers have joined."""
        execution = await owned_execution(self.db, producer.owner, producer.id)
        if (
            execution.owner_token != producer.token
            or execution.worker_boot_id != WORKER_BOOT_ID
            or execution.closed_at is not None
        ):
            return
        execution.phase, execution.outcome = "closed", outcome
        execution.closed_at = execution.updated_at = await database_now(self.db)
        execution.usage_state, execution.decision_available = usage_state, decision_available
        execution.failure_code = failure_code
