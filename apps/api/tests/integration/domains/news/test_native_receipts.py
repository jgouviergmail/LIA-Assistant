"""News recovery uses the real native ledger, without ever recalling a provider."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.batch_repository import UsageBatchConflict
from src.domains.chat.models import TokenUsageLog
from src.domains.chat.service import TrackingContext
from src.domains.chat.tracking_batch import UsageBatch
from src.domains.chat.tracking_persistence import freeze_usage
from src.domains.news.admission import NewsAdmission
from src.domains.news.call_receipts import NewsCallReceipts
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsCallState
from src.domains.news.jobs_repository import NewsJobsRepository
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_storage import NOW

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


async def usage(owner: UUID, job: UUID, *, amount: float = 0.03) -> UsageBatch:
    tracker = TrackingContext(
        f"news:{job}", owner, "news", None, auto_commit=False, publish_run_records=False
    )
    await tracker.record_node_tokens(
        "news_translation",
        "fixture-model",
        11,
        7,
        0,
        cost_usd=amount,
        cost_eur=amount,
        usd_to_eur_rate=Decimal(1),
        started_at=NOW.timestamp(),
    )
    return freeze_usage(tracker)


async def dispatched(engine: AsyncEngine, owner: UUID) -> tuple[UUID, UUID]:
    async with AsyncSession(engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(), now=NOW)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        assert claim is not None
        await NewsAdmission(db).mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
        await db.commit()
        return receipt.job_id, receipt.call_ids[0]


async def test_received_but_unapplied_usage_keeps_hold_then_concurrent_recovery_bills_once(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    job, call = await dispatched(async_engine, owner)
    batch = await usage(owner, job)
    async with AsyncSession(async_engine) as db:
        await NewsCallReceipts(db).receive(call, batch)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        assert not await NewsCallReceipts(db).reconcile(call, batch.id)
        row = await db.get(NewsJobCall, call, populate_existing=True)
        assert row is not None and row.actual_eur is None and row.state == NewsCallState.RECEIVED
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TokenUsageLog)
                .where(TokenUsageLog.run_id == batch.run_id)
            )
            == 0
        )
    assert all(await asyncio.gather(reconcile_news_call(call), reconcile_news_call(call)))
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJobCall, call)
        assert row is not None and row.state == NewsCallState.APPLIED
        assert row.actual_eur == Decimal(".03") and row.received_at == batch.received_at
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TokenUsageLog)
                .where(TokenUsageLog.run_id == batch.run_id)
            )
            == 1
        )


async def test_receipt_and_news_link_rollback_together_then_replay_exact_envelope(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    job, call = await dispatched(async_engine, owner)
    batch = await usage(owner, job)
    async with AsyncSession(async_engine) as db:
        await NewsCallReceipts(db).receive(call, batch)
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJobCall, call)
        assert row is not None and row.native_batch_id is None
        assert await db.get(UsagePersistenceBatch, batch.id) is None
        await NewsCallReceipts(db).receive(call, batch)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        await NewsCallReceipts(db).receive(call, batch)
        with pytest.raises(UsageBatchConflict):
            await NewsCallReceipts(db).receive(
                call,
                batch.model_copy(update={"received_at": batch.received_at + timedelta(seconds=1)}),
            )
    assert await reconcile_news_call(call)


async def test_erased_job_keeps_financial_identity_and_late_actual_may_exceed_bound(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    job, call = await dispatched(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await db.execute(delete(NewsJob).where(NewsJob.id == job))
        await db.commit()
    batch = await usage(owner, job, amount=2.0)
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJobCall, call)
        assert row is not None and row.job_id is None and row.user_id == owner
        await NewsCallReceipts(db).receive(call, batch)
        await db.commit()
    assert await reconcile_news_call(call)
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJobCall, call)
        assert (
            row is not None and row.actual_eur == Decimal(2) and row.actual_eur > row.reserved_eur
        )
        assert await db.get(NewsJob, job) is None


async def test_a_call_cannot_attach_another_accounts_or_runs_bill(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    job, call = await dispatched(async_engine, owner)
    batch = await usage(owner, job)
    for changed in (
        batch.model_copy(update={"user_id": uuid4()}),
        batch.model_copy(update={"run_id": "news:foreign"}),
    ):
        async with AsyncSession(async_engine) as db:
            with pytest.raises(UsageBatchConflict):
                await NewsCallReceipts(db).receive(call, changed)
    async with AsyncSession(async_engine) as db:
        assert await db.get(UsagePersistenceBatch, batch.id) is None
