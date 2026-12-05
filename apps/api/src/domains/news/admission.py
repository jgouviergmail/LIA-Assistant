"""Whole-plan News reservation, idempotent commands and committed single dispatch."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from time import monotonic
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_TRANSLATION_QUEUE_MAX
from src.core.security.utils import encrypt_data
from src.domains.news.ai.eligibility import require_assist_evidence
from src.domains.news.ai.identity import evidence_key
from src.domains.news.budget import enforce_news_room, lock_news_spend
from src.domains.news.call_clock import dispatch_deadline
from src.domains.news.errors import NewsError, refuse
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import (
    NewsCallPermit,
    NewsCallPlan,
    NewsCallState,
    NewsJobClaim,
    NewsJobReceipt,
    NewsJobRequest,
    NewsJobState,
    NewsOperation,
    NewsWorkClass,
)
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.pricing import price_plan
from src.domains.news.translation.coverage import validate_plan_coverage
from src.domains.news.translation.eligibility import require_translation_evidence
from src.domains.news.work_policy import enforce_work
from src.infrastructure.observability.metrics_news import news_admission_seconds


def _declared_deadline(plan: NewsCallPlan, ordinal: int, now: datetime) -> datetime:
    """When the call about to be dispatched will be lost: declared with its dispatch mark.

    The sweep that closes a call its executor left reads this instant alone. A plan with no
    model, or whose frozen slot declares no time, is never sent: it is refused here, and its
    units are released by the refusal.

    Args:
        plan: The job's frozen plan.
        ordinal: The unit about to be sent.
        now: The dispatch instant.

    Returns:
        The call's deadline.
    """
    if plan.config is None:
        refuse(NewsError.CONFLICT, 409)
    try:
        return dispatch_deadline(now, plan.units[ordinal], plan.config)
    except ValueError:
        refuse(NewsError.CONFLICT, 409)


class NewsAdmission:
    """No provider is reachable here; caller commits and closes the session before dispatch."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.jobs = NewsJobsRepository(db)

    async def admit_plan(
        self, owner: UUID, request: NewsJobRequest, plan: NewsCallPlan, *, now: datetime
    ) -> NewsJobReceipt:
        """Measure the whole serialized admission, including refused or replayed commands."""
        started = monotonic()
        try:
            return await self._admit_plan(owner, request, plan, now=now)
        finally:
            news_admission_seconds.observe(monotonic() - started)

    async def _admit_plan(
        self, owner: UUID, request: NewsJobRequest, plan: NewsCallPlan, *, now: datetime
    ) -> NewsJobReceipt:
        """Reserve every unit atomically, or create nothing; repeated content reuses its first plan."""
        if now.tzinfo is None:
            raise ValueError("news_aware_instant_required")
        await lock_news_spend(self.db, owner)
        replay = await self.jobs.existing_command(owner, request)
        if replay is not None:
            return await self.jobs.receipt(replay)
        canonical = await self.db.scalar(
            select(NewsJob).where(
                NewsJob.user_id == owner,
                NewsJob.operation == request.operation,
                NewsJob.operation_key == request.identity,
                NewsJob.canonical_id.is_(None),
            )
        )
        if canonical is not None:
            self.db.add(
                NewsJob(
                    user_id=owner,
                    command_id=request.command_id,
                    operation=request.operation,
                    operation_key=request.identity,
                    work_class=request.work_class,
                    canonical_id=canonical.id,
                    replaces_job_id=request.replaces_job_id,
                    state=NewsJobState.ALIAS,
                    due_at=now,
                )
            )
            await self.db.flush()
            return await self.jobs.receipt(canonical)
        await enforce_work(self.db, owner, request.operation, request.work_class)
        await self._check_replacement(owner, request)
        if plan.publication is not None:
            validate_plan_coverage(plan)
        await self._require_assist_evidence(owner, plan, request.work_class)
        if len(plan.units) > settings.news_calls_max:
            refuse(NewsError.PLAN_TOO_LARGE, 422)
        price = price_plan(plan)
        if plan.units:
            await enforce_news_room(
                self.db,
                owner,
                request.work_class,
                sum(price.amounts, Decimal(0)),
                now=now,
            )
            await self._check_automatic_backlog(owner, request)
        assist = plan.units[0].assist if plan.units else None
        row = NewsJob(
            id=uuid4(),
            user_id=owner,
            command_id=request.command_id,
            operation=request.operation,
            operation_key=request.identity,
            evidence_key=(
                evidence_key(
                    assist.evidence.language,
                    tuple(article.ref for article in assist.evidence.documents),
                )
                if assist
                else None
            ),
            assist_language=assist.evidence.language if assist else None,
            work_class=request.work_class,
            replaces_job_id=request.replaces_job_id,
            state=NewsJobState.QUEUED if plan.units else NewsJobState.SUCCEEDED,
            plan_encrypted=encrypt_data(plan.model_dump_json()),
            due_at=now,
        )
        self.db.add(row)
        await self.db.flush()
        self.db.add_all(
            [
                NewsJobCall(
                    user_id=owner,
                    billing_run_id=row.id,
                    job_id=row.id,
                    ordinal=index,
                    work_class=request.work_class,
                    state=NewsCallState.RESERVED,
                    reserved_eur=amount,
                    admitted_at=now,
                    tariff_digest=price.digest,
                )
                for index, amount in enumerate(price.amounts)
            ]
        )
        await self.db.flush()
        return await self.jobs.receipt(row)

    async def _check_automatic_backlog(self, owner: UUID, request: NewsJobRequest) -> None:
        """Bound an account's waiting automatic work, per function.

        A reading of the feed reads the current corpus: one at a time, the next one reads
        what arrived meanwhile. A title translation is one article's own work: up to
        ``NEWS_TRANSLATION_QUEUE_MAX`` wait together, so how fast foreign titles become
        readable no longer depends on how often a pass comes round. Their calls still leave
        one at a time per account, the person's own requests first (``claim_due_jobs``).

        A job whose outcome is unknown is over: it is never sent again (its identity joins
        any identical request), and it does not hold its function. Counting it here froze
        the function for the account for as long as the unknown debt stayed open.
        """
        if request.work_class == NewsWorkClass.INTERACTIVE:
            return
        bound = (
            NEWS_TRANSLATION_QUEUE_MAX
            if request.operation == NewsOperation.TRANSLATE_METADATA
            else 1
        )
        waiting = await self.db.scalar(
            select(func.count())
            .select_from(NewsJob)
            .where(
                NewsJob.user_id == owner,
                NewsJob.operation == request.operation,
                NewsJob.canonical_id.is_(None),
                NewsJob.work_class != NewsWorkClass.INTERACTIVE,
                NewsJob.state.in_((NewsJobState.QUEUED, NewsJobState.RUNNING)),
            )
        )
        if (waiting or 0) >= bound:
            # Work nobody asked for, waiting its turn: an ordinary outcome, not a refusal.
            refuse(NewsError.BUSY, 409, log_level="info")

    async def mark_call_dispatched(
        self, claim: NewsJobClaim, call_id: UUID, *, now: datetime
    ) -> NewsCallPermit:
        """Reprice all unsent units under both locks, then mark one dispatch before the network."""
        await lock_news_spend(self.db, claim.user_id)
        job = await self.jobs.claimed(claim)
        if (
            job is None
            or job.claimed_at is None
            or job.claimed_at + timedelta(seconds=settings.news_claim_seconds) <= now
        ):
            refuse(NewsError.CONFLICT, 409)
        await enforce_work(self.db, claim.user_id, job.operation, job.work_class)
        plan = await self.jobs.read_plan(job.user_id, job.id)
        if plan.publication is not None:
            await require_translation_evidence(
                self.db, job.user_id, plan.publication, job.work_class
            )
        await self._require_assist_evidence(job.user_id, plan, job.work_class)
        calls = (
            await self.db.scalars(
                select(NewsJobCall)
                .where(NewsJobCall.job_id == job.id)
                .order_by(NewsJobCall.ordinal, NewsJobCall.attempt)
                .with_for_update()
            )
        ).all()
        target = next((call for call in calls if call.id == call_id), None)
        if target is None or target.state != NewsCallState.RESERVED:
            refuse(NewsError.CONFLICT, 409)
        applied = {call.ordinal for call in calls if call.state == NewsCallState.APPLIED}
        if any(ordinal not in applied for ordinal in range(target.ordinal)):
            refuse(NewsError.CONFLICT, 409)
        deadline = _declared_deadline(plan, target.ordinal, now)
        await self._check_capacity(claim.user_id)
        await self._reprice_remaining(job, calls, now=now)
        target.state, target.dispatched_at = NewsCallState.DISPATCHED, now
        target.dispatch_deadline_at = deadline
        await self.db.flush()
        return NewsCallPermit(
            target.id, job.id, job.user_id, target.ordinal, target.reserved_eur, target.work_class
        )

    async def _reprice_remaining(
        self, job: NewsJob, calls: Sequence[NewsJobCall], *, now: datetime
    ) -> None:
        """Revalue every unsent unit together, under the already held spend fence."""
        price = price_plan(await self.jobs.read_plan(job.user_id, job.id))
        remaining = [call for call in calls if call.state == NewsCallState.RESERVED]
        delta = sum(
            (price.amounts[call.ordinal] - call.reserved_eur for call in remaining), Decimal(0)
        )
        await enforce_news_room(self.db, job.user_id, job.work_class, delta, now=now)
        for call in remaining:
            call.reserved_eur = price.amounts[call.ordinal]
            call.tariff_digest = price.digest
            call.admitted_at = now

    async def _require_assist_evidence(
        self, owner: UUID, plan: NewsCallPlan, work_class: NewsWorkClass
    ) -> None:
        """Admission and dispatch share the exact same all-evidence authority check."""
        for unit in plan.units:
            if unit.assist is not None:
                await require_assist_evidence(
                    self.db, owner, unit.assist, automatic=work_class != NewsWorkClass.INTERACTIVE
                )

    async def _check_replacement(self, owner: UUID, request: NewsJobRequest) -> None:
        """A new act cannot release a predecessor or cite another account's work."""
        if request.replaces_job_id is None:
            return
        previous = await self.jobs.owned(owner, request.replaces_job_id)
        if (
            previous.state != NewsJobState.UNCERTAIN
            or previous.operation != request.operation
            or request.work_class != NewsWorkClass.INTERACTIVE
        ):
            refuse(NewsError.CONFLICT, 409)

    async def _check_capacity(self, owner: UUID) -> None:
        """Serialized instance and account concurrency, not a process-local semaphore."""
        active = (
            await self.db.execute(
                select(NewsJobCall.user_id, func.count())
                .where(NewsJobCall.state == NewsCallState.DISPATCHED)
                .group_by(NewsJobCall.user_id)
            )
        ).all()
        if (
            any(row[0] == owner for row in active)
            or sum(row[1] for row in active) >= settings.news_llm_concurrency
        ):
            refuse(NewsError.BUSY, 409)
