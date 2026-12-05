"""Bound and persist one paid dispatch per owner command."""

import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    WRITING_ASSIST_ADMISSION_SCOPE,
    WRITING_ASSIST_LEASE_GRACE_SECONDS,
    WRITING_ASSIST_RECENT_RECEIPTS,
    WRITING_ASSIST_RUN_PREFIX,
    WRITING_ASSIST_WITHDRAWN_IN_FLIGHT_MAX,
    WRITING_FIGURE_KIND_ASSIST,
    WRITING_FIGURE_KINDS,
    WRITING_MICROS_PER_EUR,
)
from src.domains.writing.assist_schemas import NOTE_OPERATIONS, AssistCommand, AssistReceipt
from src.domains.writing.errors import refuse
from src.domains.writing.models import WritingAssistJob
from src.domains.writing.review import WritingReview
from src.domains.writing.review_schemas import EditAnchor, ProposedEdit
from src.domains.writing.review_scope import (
    capture_scope,
    require_editable_scope,
    scope_intersects_protection,
)
from src.domains.writing.schemas import DocumentView
from src.domains.writing.service import WritingService, command_fingerprint
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock


@dataclass(frozen=True)
class WritingDispatch:
    """Immutable context and authority acquired before a model call."""

    owner: UUID
    document: UUID
    job: UUID
    started_at: datetime
    snapshot: DocumentView
    anchor: EditAnchor
    command: AssistCommand
    scope_protected: bool = False


def assist_run_id(job_id: UUID) -> str:
    """Link one request to the same ledger in which the runner accounts for it."""
    return f"{WRITING_ASSIST_RUN_PREFIX}{job_id.hex}"


def assist_receipt(job: WritingAssistJob, now: datetime) -> AssistReceipt:
    """Project the persisted outcome and the effective expiry of a live job."""
    expired = job.state == "running" and job.deadline_at <= now
    # A finished figure published a picture, never a proposal.
    proposed = job.state == "ready" and job.kind not in WRITING_FIGURE_KINDS
    return AssistReceipt.model_validate(
        {
            "id": job.id,
            "state": "unknown" if expired else job.state,
            "proposal_id": job.id if proposed else None,
            "error_code": "writing_assist_unknown" if expired else job.error_code,
        }
    )


def _require_matching_command(
    recorded: str, command: AssistCommand, document: UUID, digest: str
) -> None:
    """Replay pre-upgrade receipts whose omitted scope serialized as an empty list."""
    if hmac.compare_digest(recorded, digest):
        return
    if command.reference_spaces is None:
        legacy = command.model_copy(update={"reference_spaces": ()})
        if hmac.compare_digest(recorded, command_fingerprint(legacy, document)):
            return
    refuse("writing_command_reused")


def _exceeds_budget(reserved_micros: int, budget_eur: Decimal) -> bool:
    """Compare the stored integer reservation to its exact euro ceiling."""
    return budget_eur > 0 and reserved_micros > budget_eur * WRITING_MICROS_PER_EUR


class WritingJobs:
    """Own short transactions around a generation and its independent decision."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.documents = WritingService(db)

    async def _quota(self, owner: UUID, now: datetime, cost: int) -> None:
        """Refuse a request the account or the instance cannot take right now.

        Two questions are kept apart. The person is busy while a request they still wait
        for is running; one they withdrew no longer holds them back. Its provider call
        may still be in flight, though: until the runner settles it, it keeps its place
        among the instance's concurrent calls, and its reservation and its place among
        the day's requests are counted whatever its state. Stopping and correcting works
        at once, but only ``WRITING_ASSIST_WITHDRAWN_IN_FLIGHT_MAX`` withdrawn calls may
        still be in flight when the next one starts: an account never stacks them.

        Args:
            owner: Account asking.
            now: Admission instant.
            cost: Conservative upper cost of the new request, in millionths of a euro.

        Raises:
            BaseAPIException: 429 ``writing_assist_busy``, ``writing_assist_quota`` or
                ``writing_assist_instance_quota``.
        """
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        job = WritingAssistJob
        runs_for_user = job.user_id == owner
        active = job.finished_at.is_(None) & (job.deadline_at > now)
        awaited = active & (job.state == "running")
        reserved_today = func.coalesce(func.sum(job.cost_micros).filter(job.created_at >= day), 0)
        count, personal, total, pending, unsettled, instance_pending = (
            await self.db.execute(
                select(
                    func.count().filter(runs_for_user & (job.created_at >= day)),
                    func.coalesce(
                        func.sum(job.cost_micros).filter(runs_for_user & (job.created_at >= day)), 0
                    ),
                    reserved_today,
                    func.count().filter(runs_for_user & awaited),
                    func.count().filter(runs_for_user & active),
                    func.count().filter(active),
                ).where((job.created_at >= day) | active)
            )
        ).one()
        active_limit = settings.writing_assist_instance_active
        if (
            pending > 0
            or unsettled > WRITING_ASSIST_WITHDRAWN_IN_FLIGHT_MAX
            or (active_limit and instance_pending >= active_limit)
        ):
            refuse("writing_assist_busy", 429)
        request_limit = settings.writing_assist_day_requests
        user_budget = settings.writing_assist_user_daily_budget_eur
        if (request_limit and count >= request_limit) or _exceeds_budget(
            personal + cost, user_budget
        ):
            refuse("writing_assist_quota", 429)
        if _exceeds_budget(total + cost, settings.writing_assist_instance_daily_budget_eur):
            refuse("writing_assist_instance_quota", 429)

    async def admit(
        self,
        owner: UUID,
        document: UUID,
        command: AssistCommand,
        *,
        cost_micros: int,
        timeout: float,
    ) -> tuple[AssistReceipt, WritingDispatch | None]:
        """Reserve a conservative upper cost and return exactly one dispatch ticket."""
        await hold_owner_lock(self.db, WRITING_ASSIST_ADMISSION_SCOPE, INSTANCE_OWNER)
        await self.documents.lock_writer(owner)
        row = await self.documents.repository.owned(owner, document)
        digest = command_fingerprint(command, document)
        known = await self.db.scalar(
            select(WritingAssistJob).where(
                WritingAssistJob.user_id == owner, WritingAssistJob.command_id == command.command_id
            )
        )
        now = datetime.now(UTC)
        if known is not None:
            _require_matching_command(known.fingerprint, command, document, digest)
            return assist_receipt(known, now), None
        self.documents.require_head(row, command.expected_revision)
        await WritingReview(self.db).check_capacity(document, row.revision)
        await self._quota(owner, now, cost_micros)
        snapshot = await self.documents.read(owner, document, command.expected_revision)
        content = snapshot.to_content()
        anchor = capture_scope(content, command.scope)
        if command.operation not in NOTE_OPERATIONS:
            # A reading task may anchor a locked paragraph. An edit of it could never be
            # published, so it is refused here, before anything is reserved or spent.
            require_editable_scope(content, anchor)
        job = WritingAssistJob(
            id=uuid4(),
            user_id=owner,
            document_id=document,
            command_id=command.command_id,
            fingerprint=digest,
            state="running",
            kind=WRITING_FIGURE_KIND_ASSIST,
            cost_micros=cost_micros,
            deadline_at=now + timedelta(seconds=timeout + WRITING_ASSIST_LEASE_GRACE_SECONDS),
        )
        self.db.add(job)
        await self.db.flush()
        return assist_receipt(job, now), WritingDispatch(
            owner,
            document,
            job.id,
            now,
            snapshot,
            anchor,
            command,
            scope_protected=scope_intersects_protection(content, anchor),
        )

    async def _owned(
        self,
        owner: UUID,
        document: UUID,
        job: UUID,
        *,
        kinds: tuple[str, ...] = (WRITING_FIGURE_KIND_ASSIST,),
    ) -> WritingAssistJob:
        """The owner's job of one of ``kinds``: an assist's routes never reach a figure."""
        await self.documents.repository.owned(owner, document)
        row = await self.db.scalar(
            select(WritingAssistJob).where(
                WritingAssistJob.id == job,
                WritingAssistJob.document_id == document,
                WritingAssistJob.user_id == owner,
                WritingAssistJob.kind.in_(kinds),
            )
        )
        if row is None:
            refuse("writing_assist_not_found", 404)
        return row

    async def read(self, owner: UUID, document: UUID, job: UUID) -> AssistReceipt:
        """Read the same generation after a reconnect or a lost acknowledgement."""
        row = await self._owned(owner, document, job)
        return assist_receipt(row, datetime.now(UTC))

    async def recent(self, owner: UUID, document: UUID) -> list[AssistReceipt]:
        """Find the latest receipts after opening the workspace on another device.

        A figure is no proposal to reconnect to: its own receipt is read by its own route.
        """
        await self.documents.repository.owned(owner, document)
        jobs = await self.db.scalars(
            select(WritingAssistJob)
            .where(
                WritingAssistJob.user_id == owner,
                WritingAssistJob.document_id == document,
                WritingAssistJob.kind == WRITING_FIGURE_KIND_ASSIST,
            )
            .order_by(WritingAssistJob.created_at.desc(), WritingAssistJob.id.desc())
            .limit(WRITING_ASSIST_RECENT_RECEIPTS)
        )
        now = datetime.now(UTC)
        return [assist_receipt(job, now) for job in jobs]

    async def cancel(self, owner: UUID, document: UUID, job: UUID) -> AssistReceipt:
        """Withdraw publication authority without claiming the provider stopped."""
        await self.documents.lock_writer(owner, require_enabled=False)
        row = await self._owned(owner, document, job)
        now = datetime.now(UTC)
        if row.state == "running" and row.deadline_at > now:
            row.state = "cancelled"
        return assist_receipt(row, now)

    async def publish(self, dispatch: WritingDispatch, change: ProposedEdit) -> bool:
        """Publish a pending proposal only while the job still has authority."""
        await self.documents.lock_writer(dispatch.owner)
        row = await self._owned(dispatch.owner, dispatch.document, dispatch.job)
        if row.state != "running" or row.deadline_at <= datetime.now(UTC):
            return False
        await WritingReview(self.db).propose(
            dispatch.owner,
            dispatch.document,
            dispatch.command.expected_revision,
            dispatch.command.scope,
            change,
            proposal_id=dispatch.job,
        )
        row.state = "ready"
        row.finished_at = datetime.now(UTC)
        return True

    async def fail(
        self, dispatch: WritingDispatch, state: Literal["failed", "unknown"], reason: str
    ) -> None:
        """Close a dispatched generation without reviving a withdrawn request."""
        await self.close_job(dispatch.owner, dispatch.job, state, reason)

    async def close_job(
        self, owner: UUID, job: UUID, state: Literal["failed", "unknown"], reason: str
    ) -> None:
        """Close one job that published nothing, whatever it was to produce.

        Args:
            owner: The account the job belongs to.
            job: The job.
            state: How it ended.
            reason: The bounded code its receipt carries.
        """
        row = await self.db.scalar(
            select(WritingAssistJob)
            .where(WritingAssistJob.id == job, WritingAssistJob.user_id == owner)
            .with_for_update()
        )
        if row is None or row.finished_at is not None:
            return
        row.finished_at = datetime.now(UTC)
        if row.state == "running":
            row.state = state
            row.error_code = reason
