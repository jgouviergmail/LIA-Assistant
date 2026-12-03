"""A dispatched call whose executor is gone is said unknown; it never holds its account.

The executor closes its own call when the call's wall clock ends, at the latest. A worker
killed in between (a reload, a deploy, an out-of-memory kill) leaves the call dispatched:
the sweep says what the executor would have said, keeps the money held, sends nothing again
and gives the account, and the instance's concurrency, back to the work that waits.
"""

from datetime import datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import LLM_RUN_BOUND_MARGIN_SECONDS
from src.core.exceptions import BaseAPIException
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news.admission import NewsAdmission
from src.domains.news.call_receipts import NewsCallReceipts
from src.domains.news.job_lifecycle import close_lost_dispatches
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import (
    NewsCallPermit,
    NewsCallState,
    NewsJobState,
    NewsUnit,
    NewsWorkClass,
)
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.models import NewsPreferences
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.domains.news.scheduling import claim_due_jobs
from src.domains.users.models import User
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_native_receipts import dispatched, usage
from tests.integration.domains.news.test_storage import NOW

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


def _deadline() -> datetime:
    """When a call dispatched at ``NOW`` has no executor left: its own clock, then the margin."""
    timeout = plan().config.timeout_seconds
    assert timeout is not None
    return NOW + timedelta(seconds=timeout + LLM_RUN_BOUND_MARGIN_SECONDS)


async def test_a_call_past_its_own_clock_is_said_unknown_and_its_account_is_served_again(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    job, call = await dispatched(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        waiting = await NewsAdmission(db).admit_plan(owner, request(), plan(tokens=1), now=NOW)
        await db.commit()
    lost_at = _deadline()

    # While the call can still have an executor, nothing is inferred and the account waits.
    async with AsyncSession(async_engine) as db:
        assert await close_lost_dispatches(db, now=lost_at - timedelta(seconds=1)) == ()
        assert await claim_due_jobs(db, now=lost_at - timedelta(seconds=1), limit=4) == ()
        await db.commit()

    async with AsyncSession(async_engine) as db:
        assert await close_lost_dispatches(db, now=lost_at) == ((owner, job),)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJobCall, call)
        assert row is not None and row.state == NewsCallState.UNKNOWN
        # The money stays held: an unknown outcome is no proof that nothing was billed.
        assert row.settled_at is None and row.actual_eur is None
        closed = await db.get(NewsJob, job)
        assert closed is not None and closed.state == NewsJobState.UNCERTAIN
        assert closed.token is None and closed.claimed_at is None
        # Nothing is sent again: the lost job is never reclaimed, whatever its age.
        assert await NewsJobsRepository(db).claim_job(job, now=lost_at + timedelta(days=2)) is None
        # The account's other work is served at once.
        served = await claim_due_jobs(db, now=lost_at, limit=4)
        assert [claim.job_id for claim in served] == [waiting.job_id]
        await db.commit()
    # A second pass finds nothing left to close.
    async with AsyncSession(async_engine) as db:
        assert await close_lost_dispatches(db, now=lost_at + timedelta(hours=1)) == ()


async def test_a_late_receipt_still_wins_and_is_billed_exactly(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    job, call = await dispatched(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await close_lost_dispatches(db, now=_deadline())
        await db.commit()
    async with AsyncSession(async_engine) as db:
        await NewsCallReceipts(db).receive(call, await usage(owner, job))
        await db.commit()
    assert await reconcile_news_call(call)
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJobCall, call)
        assert row is not None and row.state == NewsCallState.APPLIED
        assert row.actual_eur is not None and row.settled_at is not None
        closed = await db.get(NewsJob, job)
        assert closed is not None and closed.state == NewsJobState.UNCERTAIN


async def test_an_executor_that_outlives_the_sweep_is_billed_and_publishes_nothing(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(), now=NOW)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        assert claim is not None
        await db.commit()

    async def slow(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        # The sweep runs while this executor still waits: it must close without a fault.
        async with AsyncSession(async_engine) as db:
            assert await close_lost_dispatches(db, now=_deadline()) == ((owner, receipt.job_id),)
            await db.commit()
        return NewsCallResult(await usage(owner, receipt.job_id), '{"validated":"fixture"}')

    assert not await run_news_unit(claim, invoke=slow, reconcile=reconcile_news_call, now=NOW)
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJobCall, receipt.call_ids[0])
        assert row is not None and row.state == NewsCallState.APPLIED
        closed = await db.get(NewsJob, receipt.job_id)
        assert closed is not None and closed.state == NewsJobState.UNCERTAIN
        assert closed.results_encrypted is None


async def test_a_lost_call_gives_the_instance_its_concurrency_back(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_llm_concurrency", 1)
    lost_owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    await dispatched(async_engine, lost_owner)
    lost_at = _deadline()
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(other, request(), plan(tokens=1), now=NOW)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=lost_at)
        assert claim is not None
        with pytest.raises(BaseAPIException) as busy:
            await NewsAdmission(db).mark_call_dispatched(claim, receipt.call_ids[0], now=lost_at)
        assert busy.value.status_code == 409
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        await close_lost_dispatches(db, now=lost_at)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=lost_at)
        assert claim is not None
        permit = await NewsAdmission(db).mark_call_dispatched(
            claim, receipt.call_ids[0], now=lost_at
        )
        assert permit.call_id == receipt.call_ids[0]


async def test_a_lost_call_of_an_erased_account_is_closed_too(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    _, call = await dispatched(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await db.execute(delete(User).where(User.id == owner))
        await db.commit()
    async with AsyncSession(async_engine) as db:
        # No job is left to close: the call alone says what happened to the money.
        assert await close_lost_dispatches(db, now=_deadline()) == ()
        await db.commit()
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJobCall, call)
        assert row is not None and row.state == NewsCallState.UNKNOWN and row.job_id is None


async def test_every_dispatch_declares_when_it_is_lost(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    _, call = await dispatched(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJobCall, call)
        assert row is not None and row.dispatch_deadline_at == _deadline()


async def test_an_uncertain_automatic_job_does_not_freeze_its_function(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        db.add(NewsPreferences(user_id=owner, enabled=True, digest_enabled=True))
        admission = NewsAdmission(db)
        first = await admission.admit_plan(
            owner, request(work_class=NewsWorkClass.OPTIONAL), plan(tokens=1), now=NOW
        )
        # While a digest waits or runs, no second one is admitted: one at a time.
        with pytest.raises(BaseAPIException) as busy:
            await admission.admit_plan(
                owner, request(work_class=NewsWorkClass.OPTIONAL), plan(tokens=1), now=NOW
            )
        assert busy.value.status_code == 409
        claim = await NewsJobsRepository(db).claim_job(first.job_id, now=NOW)
        assert claim is not None
        await admission.mark_call_dispatched(claim, first.call_ids[0], now=NOW)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        assert await close_lost_dispatches(db, now=_deadline()) == ((owner, first.job_id),)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        # Another corpus is another act: it is admitted, the unknown one is never sent again.
        later = await NewsAdmission(db).admit_plan(
            owner, request(work_class=NewsWorkClass.OPTIONAL), plan(tokens=1), now=_deadline()
        )
        assert later.job_id != first.job_id and later.state == NewsJobState.QUEUED
        states = set(await db.scalars(select(NewsJob.state).where(NewsJob.user_id == owner)))
        assert states == {NewsJobState.UNCERTAIN, NewsJobState.QUEUED}
