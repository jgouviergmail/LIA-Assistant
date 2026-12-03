"""Background consent is re-read at the financial act; interactive requests remain explicit."""

from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.news.admission import NewsAdmission
from src.domains.news.job_state import NewsWorkClass
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.models import NewsPreferences
from tests.integration.domains.news.test_budget import plan, priced_news, request
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


async def test_optional_work_needs_its_own_opt_in_at_admission_and_dispatch(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    preferences = NewsPreferences(user_id=owner.id, enabled=True, digest_enabled=False)
    db_session.add(preferences)
    await db_session.flush()
    admission, jobs = NewsAdmission(db_session), NewsJobsRepository(db_session)
    command = request(work_class=NewsWorkClass.OPTIONAL)
    with pytest.raises(BaseAPIException) as refusal:
        await admission.admit_plan(owner.id, command, plan(tokens=1), now=NOW)
    assert refusal.value.status_code == 409
    preferences.digest_enabled = True
    await db_session.flush()
    receipt = await admission.admit_plan(owner.id, command, plan(tokens=1), now=NOW)
    claim = await jobs.claim_job(receipt.job_id, now=NOW)
    assert claim is not None
    preferences.digest_enabled = False
    await db_session.flush()
    with pytest.raises(BaseAPIException) as refusal:
        await admission.mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
    assert refusal.value.status_code == 409
    # A new command joining a retained result is a replay, never a new spending permission.
    alias = command.model_copy(update={"command_id": uuid4()})
    assert (
        await admission.admit_plan(owner.id, alias, plan(tokens=1), now=NOW)
    ).job_id == receipt.job_id


async def test_collection_pause_stops_automatic_work_but_not_explicit_article_request(
    priced_news: None,
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    admission = NewsAdmission(db_session)
    with pytest.raises(BaseAPIException):
        await admission.admit_plan(
            owner.id, request(work_class=NewsWorkClass.AUTOMATIC), plan(tokens=1), now=NOW
        )
    receipt = await admission.admit_plan(owner.id, request(), plan(tokens=1), now=NOW)
    assert receipt.call_ids


async def test_optional_operator_ceiling_does_not_disable_mandatory_translation(
    priced_news: None, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await person(db_session)
    db_session.add(NewsPreferences(user_id=owner.id, enabled=True, digest_enabled=True))
    await db_session.flush()
    monkeypatch.setattr(settings, "news_ai_enabled", False)
    admission = NewsAdmission(db_session)
    with pytest.raises(BaseAPIException) as error:
        await admission.admit_plan(
            owner.id, request(work_class=NewsWorkClass.OPTIONAL), plan(tokens=1), now=NOW
        )
    assert error.value.status_code == 409
    assert (await admission.admit_plan(owner.id, request(), plan(tokens=1), now=NOW)).call_ids
