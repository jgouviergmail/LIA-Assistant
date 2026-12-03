"""Two independent workers and publication revocation at the dispatch boundary."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.news.admission import NewsAdmission
from src.domains.news.job_models import NewsJobCall
from src.domains.news.job_state import NewsCallState, NewsJobClaim, NewsJobState
from src.domains.news.jobs_repository import NewsJobsRepository
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


async def test_two_workers_claim_and_dispatch_only_once(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        receipt = await NewsAdmission(db).admit_plan(owner, request(), plan(), now=NOW)
        await db.commit()

    async def take() -> NewsJobClaim | None:
        async with AsyncSession(async_engine) as db:
            claim = await NewsJobsRepository(db).claim_job(receipt.job_id, now=NOW)
            await db.commit()
            return claim

    claims = [claim for claim in await asyncio.gather(take(), take()) if claim is not None]
    assert len(claims) == 1

    async def send() -> bool:
        async with AsyncSession(async_engine) as db:
            try:
                await NewsAdmission(db).mark_call_dispatched(
                    claims[0], receipt.call_ids[0], now=NOW
                )
                await db.commit()
                return True
            except BaseAPIException:
                await db.rollback()
                return False

    assert sorted(await asyncio.gather(send(), send())) == [False, True]


async def test_an_expired_unsent_claim_is_fenced_but_a_sent_call_is_never_age_reclaimed(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    admission, jobs = NewsAdmission(db_session), NewsJobsRepository(db_session)
    receipt = await admission.admit_plan(owner.id, request(), plan(), now=NOW)
    old = await jobs.claim_job(receipt.job_id, now=NOW)
    assert old is not None
    later = NOW + timedelta(seconds=settings.news_claim_seconds + 1)
    replacement = await jobs.claim_job(receipt.job_id, now=later)
    assert replacement is not None and replacement.fence > old.fence
    with pytest.raises(BaseAPIException):
        await admission.mark_call_dispatched(old, receipt.call_ids[0], now=later)
    assert not await jobs.settle_job(old, NewsJobState.CANCELLED, now=later)
    await admission.mark_call_dispatched(replacement, receipt.call_ids[0], now=later)
    assert await jobs.claim_job(receipt.job_id, now=later + timedelta(days=10)) is None


async def test_cancellation_releases_only_units_that_certainly_never_left(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    admission, jobs = NewsAdmission(db_session), NewsJobsRepository(db_session)
    receipt = await admission.admit_plan(owner.id, request(), plan(calls=2), now=NOW)
    claim = await jobs.claim_job(receipt.job_id, now=NOW)
    assert claim is not None
    await admission.mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
    assert await jobs.settle_job(claim, NewsJobState.CANCELLED, now=NOW)
    calls = [
        await db_session.get(NewsJobCall, identity, populate_existing=True)
        for identity in receipt.call_ids
    ]
    assert calls[0] is not None and calls[0].state == NewsCallState.UNKNOWN
    assert calls[0].actual_eur is None and calls[0].reserved_eur > 0
    assert calls[1] is not None and calls[1].state == NewsCallState.RELEASED
    with pytest.raises(BaseAPIException):
        await admission.mark_call_dispatched(claim, receipt.call_ids[1], now=NOW)


async def test_next_day_or_price_change_rechecks_the_whole_remaining_plan(
    priced_news: None,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await person(db_session)
    admission, jobs = NewsAdmission(db_session), NewsJobsRepository(db_session)
    receipt = await admission.admit_plan(owner.id, request(), plan(calls=2), now=NOW)
    later = NOW + timedelta(days=1)
    claim = await jobs.claim_job(receipt.job_id, now=later)
    assert claim is not None
    monkeypatch.setattr(settings, "news_account_daily_eur", receipt.reserved_eur / 2)
    with pytest.raises(BaseAPIException) as refusal:
        await admission.mark_call_dispatched(claim, receipt.call_ids[0], now=later)
    assert refusal.value.status_code == 429
    for identity in receipt.call_ids:
        call = await db_session.get(NewsJobCall, identity, populate_existing=True)
        assert call is not None and call.state == NewsCallState.RESERVED


async def test_one_account_cannot_start_a_second_parallel_call(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    admission, jobs = NewsAdmission(db_session), NewsJobsRepository(db_session)
    first = await admission.admit_plan(owner.id, request(), plan(), now=NOW)
    second = await admission.admit_plan(owner.id, request(), plan(), now=NOW)
    first_claim = await jobs.claim_job(first.job_id, now=NOW)
    second_claim = await jobs.claim_job(second.job_id, now=NOW)
    assert first_claim is not None and second_claim is not None
    await admission.mark_call_dispatched(first_claim, first.call_ids[0], now=NOW)
    with pytest.raises(BaseAPIException) as refusal:
        await admission.mark_call_dispatched(second_claim, second.call_ids[0], now=NOW)
    assert refusal.value.status_code == 409


async def test_tariff_change_reprices_every_remaining_unit_before_any_dispatch(
    priced_news: None,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await person(db_session)
    admission, jobs = NewsAdmission(db_session), NewsJobsRepository(db_session)
    prepared = plan(calls=2)
    receipt = await admission.admit_plan(owner.id, request(), prepared, now=NOW)
    claim = await jobs.claim_job(receipt.job_id, now=NOW)
    assert claim is not None
    monkeypatch.setattr(
        pricing_cache,
        "_local_cache",
        PricingCacheData(
            {prepared.config.model: CachedModelPrice(4.0, 0.0, 1.0)}, 1.0, NOW.timestamp()
        ),
    )
    with pytest.raises(BaseAPIException):
        await admission.mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
    monkeypatch.setattr(
        pricing_cache,
        "_local_cache",
        PricingCacheData(
            {prepared.config.model: CachedModelPrice(1.5, 0.0, 1.0)}, 1.0, NOW.timestamp()
        ),
    )
    await admission.mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
    for identity in receipt.call_ids:
        call = await db_session.get(NewsJobCall, identity, populate_existing=True)
        assert call is not None and call.reserved_eur == Decimal(".375")
