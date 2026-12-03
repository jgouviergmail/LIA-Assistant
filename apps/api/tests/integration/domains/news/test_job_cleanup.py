"""Maintenance cannot erase unknown money or the evidence needed to finish a crashed job."""

from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news.admission import NewsAdmission
from src.domains.news.call_receipts import NewsCallReceipts
from src.domains.news.job_lifecycle import purge_closed_calls, release_unsent_orphans
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsCallPermit, NewsCallState, NewsJobState, NewsUnit
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.runner import NewsCallResult, run_news_unit
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_native_receipts import usage
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


async def test_orphan_unsent_work_releases_but_sent_unknown_has_no_ttl(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    receipt = await NewsAdmission(db_session).admit_plan(
        owner.id, request(), plan(calls=2), now=NOW
    )
    claim = await NewsJobsRepository(db_session).claim_job(receipt.job_id, now=NOW)
    assert claim is not None
    await NewsAdmission(db_session).mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
    await db_session.execute(delete(NewsJob).where(NewsJob.id == receipt.job_id))
    await NewsCallReceipts(db_session).mark_unknown(receipt.call_ids[0])
    assert await release_unsent_orphans(db_session, now=NOW) == 1
    assert (
        await purge_closed_calls(
            db_session, now=NOW + timedelta(days=settings.news_receipt_retention_days + 1)
        )
        == 1
    )
    assert await db_session.get(NewsJobCall, receipt.call_ids[1], populate_existing=True) is None
    call = await db_session.get(NewsJobCall, receipt.call_ids[0], populate_existing=True)
    assert call is not None and call.state == NewsCallState.UNKNOWN and call.actual_eur is None
    assert call.user_id == owner.id and call.billing_run_id == receipt.job_id


async def test_crash_after_native_application_keeps_evidence_and_recovers_without_provider(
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
    sent = 0

    async def invoke(
        permit: NewsCallPermit, unit: NewsUnit, config: LLMAgentConfig
    ) -> NewsCallResult:
        nonlocal sent
        sent += 1
        return NewsCallResult(await usage(owner, receipt.job_id), '{"validated":"fixture"}')

    async def crash_after_reconciliation(identity: UUID) -> bool:
        assert await reconcile_news_call(identity)
        raise ConnectionError("simulated crash after reconciliation")

    with pytest.raises(ConnectionError):
        await run_news_unit(claim, invoke=invoke, reconcile=crash_after_reconciliation, now=NOW)
    later = NOW + timedelta(days=settings.news_receipt_retention_days + 1)
    async with AsyncSession(async_engine) as db:
        assert await purge_closed_calls(db, now=later) == 0
        replacement = await NewsJobsRepository(db).claim_job(receipt.job_id, now=later)
        assert replacement is not None
        await db.commit()
    await run_news_unit(replacement, invoke=invoke, reconcile=reconcile_news_call, now=later)
    assert sent == 1
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsJob, receipt.job_id)
        assert row is not None and row.state == NewsJobState.SUCCEEDED
