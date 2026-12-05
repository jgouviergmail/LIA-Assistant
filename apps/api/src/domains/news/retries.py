"""A certainly-unsent failure closes one receipt before a separately admitted attempt."""

from datetime import UTC, datetime, timedelta
from random import uniform
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import AuthorizationError, BaseAPIException
from src.domains.news.budget import enforce_news_room, lock_news_spend
from src.domains.news.call_receipts import NewsCallReceipts
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsCallPlan, NewsCallState, NewsJobClaim, NewsJobState
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.preferences import NewsPreferencesService
from src.domains.news.pricing import price_plan
from src.domains.news.work_policy import work_allowed
from src.infrastructure.database.session import get_db_context
from src.infrastructure.utils.retry_after import retry_after_seconds


class NewsCallNotSent(Exception):
    """Explicit proof that no generation ran: local admission or deterministic HTTP refusal."""


class NewsProviderBackpressure(NewsCallNotSent):
    """A 429 refused generation; another attempt needs its own admission after the stated delay."""

    def __init__(self, retry_after: str | None) -> None:
        super().__init__("news_provider_backpressure")
        self.retry_after = retry_after


class NewsCallCancelledBeforeStart(NewsCallNotSent):
    """The executor was stopped before the provider call began: nothing left, nothing refused it.

    The reservation is released like any unsent attempt, the work waits for another one, and
    the run that was stopped stays cancelled (the cancellation is its cause).
    """

    def __init__(self) -> None:
        super().__init__("news_cancelled_before_start")


async def close_unsent_attempt(
    claim: NewsJobClaim,
    call_id: UUID,
    *,
    retryable: bool,
    now: datetime,
    retry_after: str | None = None,
) -> None:
    """Release independently of the account; a retry retains one hold and its own call ID.

    Only the central transport classifier or a local preflight proof invokes this.
    No timeout, status-5xx inference or lost response can release a reservation.
    A retry rejoins scheduling, never sleeps while holding a transaction or client.
    """
    async with get_db_context() as db:
        await NewsCallReceipts(db).release_not_sent(call_id, now=now)
    try:
        async with get_db_context() as db:
            await lock_news_spend(db, claim.user_id)
            jobs = NewsJobsRepository(db)
            job = await jobs.claimed(claim)
            call = await db.get(NewsJobCall, call_id)
            if job is None or call is None or call.state != NewsCallState.RELEASED:
                return
            if (
                retryable
                and call.attempt < settings.llm_transient_retry_max
                and await work_allowed(db, claim.user_id, job.operation, job.work_class)
            ):
                # The original whole-plan hold was released above. Re-admission
                # below asks the current account allowance, including intervening work.
                plan = await jobs.read_plan(claim.user_id, claim.job_id)
                try:
                    await _reserve_retry(db, job, call, plan, now=now)
                except BaseAPIException:
                    await jobs.settle_job(claim, NewsJobState.FAILED, now=now)
                else:
                    await jobs.settle_job(claim, NewsJobState.QUEUED, now=now)
                    cadence = (
                        await NewsPreferencesService(db).read_preferences(claim.user_id)
                    ).sweep_seconds
                    delay: float = max(cadence, retry_after_seconds(retry_after, now=now) or 0)
                    # Preserve a publisher's delay, even beyond one day; malformed or
                    # extreme dates cannot overflow the durable timestamp.
                    if retry_after is not None:
                        delay += uniform(0, cadence)
                    room = (datetime.max.replace(tzinfo=UTC) - now).total_seconds() - 1
                    job.due_at = now + timedelta(seconds=min(delay, room))
            else:
                await jobs.settle_job(claim, NewsJobState.FAILED, now=now)
    except AuthorizationError:
        return


async def _reserve_retry(
    db: AsyncSession, job: NewsJob, call: NewsJobCall, plan: NewsCallPlan, *, now: datetime
) -> None:
    """The next attempt owns a new tariff snapshot, ceiling and immutable receipt."""
    price = price_plan(plan)
    amount = price.amounts[call.ordinal]
    await enforce_news_room(db, job.user_id, job.work_class, amount, now=now)
    db.add(
        NewsJobCall(
            user_id=call.user_id,
            billing_run_id=call.billing_run_id,
            job_id=call.job_id,
            work_class=call.work_class,
            ordinal=call.ordinal,
            attempt=call.attempt + 1,
            state=NewsCallState.RESERVED,
            reserved_eur=amount,
            admitted_at=now,
            tariff_digest=price.digest,
        )
    )
    await db.flush()
