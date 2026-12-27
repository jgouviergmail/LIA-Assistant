"""An account with many queued requests cannot monopolize scheduler admissions."""

from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.news.admission import NewsAdmission
from src.domains.news.job_state import NewsJobState
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.scheduling import claim_due_jobs
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


async def test_round_robin_selects_one_per_account_then_other_accounts_go_first(
    priced_news: None,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owners = [await person(db_session) for _ in range(3)]
    admission, jobs = NewsAdmission(db_session), NewsJobsRepository(db_session)
    for owner in owners:
        for _ in range(3):
            await admission.admit_plan(owner.id, request(), plan(tokens=1), now=NOW)
    first = await claim_due_jobs(db_session, now=NOW, limit=1)
    assert len(first) == 1
    await jobs.settle_job(first[0], NewsJobState.QUEUED, now=NOW)
    second = await claim_due_jobs(db_session, now=NOW + timedelta(seconds=1), limit=2)
    assert len(second) == 2
    assert len({claim.user_id for claim in first + second}) == 3


async def test_an_active_call_excludes_its_account_from_the_next_pass(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    owner, other = await person(db_session), await person(db_session)
    admission, jobs = NewsAdmission(db_session), NewsJobsRepository(db_session)
    receipt = await admission.admit_plan(owner.id, request(), plan(tokens=1), now=NOW)
    await admission.admit_plan(owner.id, request(), plan(tokens=1), now=NOW)
    await admission.admit_plan(other.id, request(), plan(tokens=1), now=NOW)
    claim = await jobs.claim_job(receipt.job_id, now=NOW)
    assert claim is not None
    await admission.mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
    ready = await claim_due_jobs(db_session, now=NOW, limit=2)
    assert [item.user_id for item in ready] == [other.id]


async def test_the_limit_bounds_the_instance_when_passes_overlap(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    """Passes overlap (ADR-402 amendment 2026-12-26): what the others hold counts first."""
    owners = [await person(db_session) for _ in range(3)]
    admission, jobs = NewsAdmission(db_session), NewsJobsRepository(db_session)
    receipts = [
        await admission.admit_plan(owner.id, request(), plan(tokens=1), now=NOW) for owner in owners
    ]
    held = await jobs.claim_job(receipts[0].job_id, now=NOW)
    assert held is not None

    second_pass = await claim_due_jobs(db_session, now=NOW, limit=2)
    third_pass = await claim_due_jobs(db_session, now=NOW, limit=2)

    assert len(second_pass) == 1
    assert third_pass == ()
