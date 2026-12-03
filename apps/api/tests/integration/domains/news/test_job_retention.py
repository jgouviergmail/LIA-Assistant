"""Content expiry must preserve exact money, unknown debt and command idempotency."""

from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.news.admission import NewsAdmission
from src.domains.news.call_receipts import NewsCallReceipts
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.job_lifecycle import (
    expire_job_content,
    purge_closed_calls,
    purge_job_tombstones,
)
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsJobState
from src.domains.news.job_view import read_job_view
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.library import NewsLibrary
from src.domains.news.lifecycle import expire_articles
from src.domains.news.translation.publication import publish_translation
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation, read_translation
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_native_receipts import dispatched, usage
from tests.integration.domains.news.test_storage import NOW
from tests.integration.domains.news.test_translation_jobs import (
    article,
    finish_job,
    translation_tariff,
)

pytestmark = pytest.mark.integration
__all__ = ["priced_news", "translation_tariff"]


async def test_expired_words_leave_exact_invoice_until_the_settled_job_is_removed(
    priced_news: None, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    job, call = await dispatched(async_engine, owner)
    batch = await usage(owner, job)
    async with AsyncSession(async_engine) as db:
        await NewsCallReceipts(db).receive(call, batch)
        await db.commit()
    assert await reconcile_news_call(call)
    expired = NOW + timedelta(days=settings.news_retention_days + 1)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsJob)
            .where(NewsJob.id == job)
            .values(state=NewsJobState.SUCCEEDED, token=None, claimed_at=None, updated_at=NOW)
        )
        before = await read_job_view(db, owner, job)
        assert before.usage.billed_eur == Decimal(".03")
        assert await purge_closed_calls(db, now=expired) == 0
        assert await expire_job_content(db, now=expired) == 1
        after = await read_job_view(db, owner, job)
        assert after == before
        row = await db.get(NewsJob, job, populate_existing=True)
        assert row is not None and row.plan_encrypted is None and row.results_encrypted is None
        with pytest.raises(BaseAPIException) as refusal:
            await NewsJobsRepository(db).read_plan(owner, job)
        assert refusal.value.status_code == 404
        assert await purge_job_tombstones(db, now=expired) == 1
        with pytest.raises(BaseAPIException) as absent:
            await read_job_view(db, owner, job)
        assert absent.value.status_code == 404
        assert (
            await purge_closed_calls(
                db, now=expired + timedelta(days=settings.news_receipt_retention_days + 1)
            )
            == 1
        )
        assert await db.get(NewsJobCall, call, populate_existing=True) is None
        assert await db.get(UsagePersistenceBatch, batch.id) is not None


async def test_unknown_debt_keeps_wordless_command_and_cannot_be_readmitted(
    priced_news: None, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    command = request()
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, command, plan(), now=NOW)
        claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
        assert claim is not None
        await NewsAdmission(db).mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
        await NewsCallReceipts(db).mark_unknown(receipt.call_ids[0])
        await db.execute(
            update(NewsJob)
            .where(NewsJob.id == receipt.job_id)
            .values(state=NewsJobState.UNCERTAIN, token=None, claimed_at=None, updated_at=NOW)
        )
        expired = NOW + timedelta(days=settings.news_retention_days + 1)
        assert await expire_job_content(db, now=expired) == 1
        distant = expired + timedelta(days=settings.news_tombstone_days * 2)
        assert await purge_job_tombstones(db, now=distant) == 0
        assert await purge_closed_calls(db, now=distant) == 0
        replay = await NewsAdmission(db).admit_plan(owner, command, plan(), now=distant)
        assert replay.job_id == receipt.job_id and replay.call_ids == receipt.call_ids
        row = await db.scalar(select(NewsJob).where(NewsJob.id == receipt.job_id))
        assert row is not None and row.plan_encrypted is None
        view = await read_job_view(db, owner, receipt.job_id)
        assert not view.usage.final and view.reserved_eur > 0


async def test_live_and_saved_paid_projections_survive_until_last_reference_is_removed(
    translation_tariff: None, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    context = NewsReadContext(owner, "en")
    receipt = await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    await finish_job(async_engine, owner, receipt.job_id)
    expired = NOW + timedelta(days=settings.news_retention_days + 1)
    async with AsyncSession(async_engine) as db:
        await db.execute(update(NewsJob).where(NewsJob.id == receipt.job_id).values(updated_at=NOW))
        # A completed job whose publication crashed still owns the evidence needed to recover.
        assert await expire_job_content(db, now=expired) == 0
        await db.commit()
    assert await publish_translation(owner, receipt.job_id)
    expected = await read_translation(context, ref, part=TranslationPart.BODY)
    assert expected is not None and ref.article_id is not None and ref.revision_id is not None
    async with AsyncSession(async_engine) as db:
        saved = await NewsLibrary(db).save_article(
            owner, NewsArticleRef(ref.article_id, ref.revision_id)
        )
        saved_ref = NewsContentRef(saved_id=saved.id)
        assert await expire_articles(db, now=expired) == 1
        assert await expire_job_content(db, now=expired) == 0
        assert await purge_closed_calls(db, now=expired) == 0
        await db.commit()
    assert await read_translation(context, saved_ref, part=TranslationPart.BODY) == expected
    async with AsyncSession(async_engine) as db:
        assert saved_ref.saved_id is not None
        await NewsLibrary(db).delete_saved(owner, saved_ref.saved_id)
        assert await expire_job_content(db, now=expired) == 1
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        # A failed housekeeping transaction cannot half erase the retained copy.
        row = await db.get(NewsJob, receipt.job_id)
        assert row is not None and row.plan_encrypted is not None
    assert await read_translation(context, saved_ref, part=TranslationPart.BODY) == expected
