"""One-unit executor boundaries, real native usage and cancellation without provider replay."""

import asyncio
from datetime import timedelta
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news import runner
from src.domains.news.admission import NewsAdmission
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import (
    NewsCallPermit,
    NewsCallState,
    NewsJobClaim,
    NewsJobState,
    NewsUnit,
)
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.retries import NewsCallNotSent, NewsProviderBackpressure
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.infrastructure.scheduler import news_model
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_native_receipts import usage
from tests.integration.domains.news.test_storage import NOW

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


async def test_partial_provider_usage_is_billed_but_keeps_the_unknown_hold(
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

    async def partial(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        return NewsCallResult(await usage(owner, receipt.job_id), None, usage_complete=False)

    assert not await run_news_unit(claim, invoke=partial, reconcile=reconcile_news_call, now=NOW)
    async with AsyncSession(async_engine) as db:
        call = await db.get(NewsJobCall, receipt.call_ids[0])
        assert call is not None and call.state == NewsCallState.RECEIVED
        assert call.native_batch_id is not None and call.settled_at is None
        assert call.actual_eur is None and not call.usage_complete
        job = await db.get(NewsJob, receipt.job_id)
        assert job is not None and job.state == NewsJobState.UNCERTAIN
        assert (
            await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW + timedelta(days=2))
            is None
        )
    assert not await reconcile_news_call(receipt.call_ids[0])


async def test_unit_wait_holds_no_transaction_and_replaying_its_claim_sends_nothing(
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
    sent: list[UUID] = []

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        sent.append(permit.call_id)
        async with AsyncSession(async_engine) as observer:
            assert (
                await observer.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND state='idle in transaction'"
                    )
                )
                == 0
            )
        return NewsCallResult(await usage(owner, receipt.job_id), '{"validated":"fixture"}')

    assert await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)
    assert not await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)
    assert sent == [receipt.call_ids[0]]
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJob, receipt.job_id)
        assert row is not None and row.state == NewsJobState.SUCCEEDED
        assert await NewsJobsRepository(db).read_results(owner, receipt.job_id) == (
            '{"validated":"fixture"}',
        )


async def test_cancellation_after_send_keeps_unknown_debt_without_resending(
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
    sent: list[UUID] = []

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        sent.append(permit.call_id)
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)
    assert not await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)
    assert len(sent) == 1
    async with AsyncSession(async_engine) as db:
        call = await db.get(NewsJobCall, receipt.call_ids[0])
        assert call is not None and call.state == NewsCallState.UNKNOWN and call.actual_eur is None
        job = await db.get(NewsJob, receipt.job_id)
        assert job is not None and job.state == NewsJobState.UNCERTAIN


async def test_a_cancelled_call_whose_ledger_write_failed_is_still_a_cancellation(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """The answer and its whole usage stay received for the recovery sweep; the run that was
    cancelled while its call came back ends cancelled, never as an ordinary unfinished unit."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(), now=NOW)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        assert claim is not None
        await db.commit()

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        return NewsCallResult(await usage(owner, receipt.job_id), "validated", cancelled=True)

    async def ledger_down(_call_id: UUID) -> bool:
        return False

    with pytest.raises(asyncio.CancelledError):
        await run_news_unit(claim, invoke=invoke, reconcile=ledger_down, now=NOW)
    async with AsyncSession(async_engine) as db:
        call = await db.get(NewsJobCall, receipt.call_ids[0])
        assert call is not None and call.state == NewsCallState.RECEIVED
    assert await reconcile_news_call(receipt.call_ids[0])


@pytest.mark.parametrize("attempts_left", [1, 0])
async def test_a_run_stopped_before_its_call_started_gives_the_work_back_and_stays_cancelled(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    attempts_left: int,
) -> None:
    """Nothing left and nothing refused it: the hold is released and, while an attempt is left,
    the job waits for it; the executor that was stopped ends cancelled either way, never as an
    ordinary unfinished unit."""
    monkeypatch.setattr(settings, "llm_transient_retry_max", attempts_left)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(), now=NOW)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        assert claim is not None
        await db.commit()
    stopped = True

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        if stopped:
            # The adapter's own verdict on a cancellation that lands before the provider call.
            news_model._without_invoice(asyncio.CancelledError(), started=False)
        return NewsCallResult(await usage(owner, receipt.job_id), "validated")

    with pytest.raises(asyncio.CancelledError):
        await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)
    async with AsyncSession(async_engine) as db:
        calls = (
            await db.scalars(
                select(NewsJobCall)
                .where(NewsJobCall.job_id == receipt.job_id)
                .order_by(NewsJobCall.attempt)
            )
        ).all()
        job = await db.get(NewsJob, receipt.job_id)
        assert job is not None
        if not attempts_left:
            assert [call.state for call in calls] == [NewsCallState.RELEASED]
            assert job.state == NewsJobState.FAILED
            return
        assert [call.state for call in calls] == [NewsCallState.RELEASED, NewsCallState.RESERVED]
        assert job.state == NewsJobState.QUEUED
        later = job.due_at
        next_claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=later)
        assert next_claim is not None
        await db.commit()
    stopped = False
    assert await run_news_unit(next_claim, invoke=invoke, reconcile=reconcile_news_call, now=later)
    async with AsyncSession(async_engine) as db:
        assert (await db.get(NewsJob, receipt.job_id)).state == NewsJobState.SUCCEEDED


@pytest.mark.parametrize("refusal", ["connection", "rate_limit"])
async def test_proven_unsent_attempt_has_its_own_receipt_before_one_bounded_retry(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    refusal: str,
) -> None:
    monkeypatch.setattr(settings, "llm_transient_retry_max", 1)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(), now=NOW)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        assert claim is not None
        await db.commit()
    sent: list[UUID] = []

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        sent.append(permit.call_id)
        if len(sent) == 1:
            if refusal == "rate_limit":
                raise NewsProviderBackpressure("120")
            raise httpx.ConnectError("fixture: no connection")
        return NewsCallResult(await usage(owner, receipt.job_id), "validated")

    assert not await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)
    async with AsyncSession(async_engine) as db:
        calls = (
            await db.scalars(
                select(NewsJobCall)
                .where(NewsJobCall.job_id == receipt.job_id)
                .order_by(NewsJobCall.attempt)
            )
        ).all()
        assert [call.state for call in calls] == [NewsCallState.RELEASED, NewsCallState.RESERVED]
        assert [call.attempt for call in calls] == [0, 1]
        job = await db.get(NewsJob, receipt.job_id)
        assert job is not None
        later = job.due_at
        assert later >= NOW + timedelta(
            seconds=120 if refusal == "rate_limit" else settings.news_sweep_seconds
        )
        next_claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=later)
        assert next_claim is not None
        await db.commit()
    assert await run_news_unit(next_claim, invoke=invoke, reconcile=reconcile_news_call, now=later)
    assert len(set(sent)) == 2
    async with AsyncSession(async_engine) as db:
        assert (await db.get(NewsJob, receipt.job_id)).state == NewsJobState.SUCCEEDED


async def test_exhausted_proven_unsent_attempt_releases_all_remaining_units(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "llm_transient_retry_max", 0)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(calls=2), now=NOW)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        assert claim is not None
        await db.commit()

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        raise httpx.ConnectTimeout("fixture: no connection")

    assert not await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)
    async with AsyncSession(async_engine) as db:
        assert set(
            await db.scalars(select(NewsJobCall.state).where(NewsJobCall.job_id == receipt.job_id))
        ) == {NewsCallState.RELEASED}
        assert (await db.get(NewsJob, receipt.job_id)).state == NewsJobState.FAILED


async def test_lost_receipt_commit_ack_replays_receipt_never_provider(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(), now=NOW)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        assert claim is not None
        await db.commit()
    invoked = received = 0
    original = runner._receive

    async def lost_ack(claim: NewsJobClaim, permit: NewsCallPermit, result: NewsCallResult) -> None:
        nonlocal received
        received += 1
        await original(claim, permit, result)
        if received == 1:
            raise ConnectionError("lost acknowledgement after committed native receipt")

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        nonlocal invoked
        invoked += 1
        return NewsCallResult(await usage(owner, receipt.job_id), "validated")

    monkeypatch.setattr(runner, "_receive", lost_ack)
    assert await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)
    assert invoked == 1 and received == 2
    async with AsyncSession(async_engine) as db:
        assert (await db.get(NewsJobCall, receipt.call_ids[0])).state == NewsCallState.APPLIED


@pytest.mark.parametrize("local_refusal", [True, False])
async def test_local_refusal_or_preflight_budget_cut_never_leaves_a_false_unknown_debt(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    local_refusal: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(), now=NOW)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        assert claim is not None
        await db.commit()
    invoked = 0

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        nonlocal invoked
        invoked += 1
        raise NewsCallNotSent

    if not local_refusal:
        monkeypatch.setattr(settings, "news_account_daily_eur", 0)
    assert not await run_news_unit(claim, invoke=invoke, reconcile=reconcile_news_call, now=NOW)
    assert invoked == int(local_refusal)
    async with AsyncSession(async_engine) as db:
        call = await db.get(NewsJobCall, receipt.call_ids[0])
        assert call is not None and call.state == NewsCallState.RELEASED
        assert (await db.get(NewsJob, receipt.job_id)).state == NewsJobState.FAILED
