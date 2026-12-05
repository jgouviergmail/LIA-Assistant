"""Whole-plan admission and outstanding debt, across genuine SQL transactions."""

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.chat.models import TokenUsageLog
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.news.admission import NewsAdmission
from src.domains.news.budget import news_room
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import (
    NewsCallPlan,
    NewsJobRequest,
    NewsOperation,
    NewsUnit,
    NewsWorkClass,
)
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.labels.verdict import JUDGED_AS
from src.domains.news.models import NewsPreferences
from src.domains.users.models import User
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration


@pytest.fixture
def priced_news(monkeypatch: pytest.MonkeyPatch) -> None:
    """Finite synthetic tariffs, with a different provider output cost of zero."""
    config = LLM_DEFAULTS["discussion_decision"]
    monkeypatch.setattr(
        pricing_cache,
        "_local_cache",
        PricingCacheData(
            {config.model: CachedModelPrice(1.0, 0.0, 1.0)},
            1.0,
            NOW.timestamp(),
        ),
    )
    monkeypatch.setattr(settings, "news_enabled", True)
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    monkeypatch.setattr(settings, "news_account_daily_eur", Decimal("1"))


def request(
    *, identity: str | None = None, work_class: NewsWorkClass = NewsWorkClass.INTERACTIVE
) -> NewsJobRequest:
    operation = {
        NewsWorkClass.INTERACTIVE: NewsOperation.TRANSLATE_BODY,
        NewsWorkClass.AUTOMATIC: NewsOperation.TRANSLATE_METADATA,
        NewsWorkClass.OPTIONAL: NewsOperation.DIGEST,
    }[work_class]
    return NewsJobRequest(
        command_id=uuid4(),
        operation=operation,
        identity=identity or uuid4().hex * 2,
        work_class=work_class,
    )


def plan(*, tokens: int = 200_000, calls: int = 1) -> NewsCallPlan:
    """Each default call reserves EUR .25, including the production margin."""
    return NewsCallPlan(
        config=LLM_DEFAULTS["discussion_decision"],
        units=tuple(
            NewsUnit(system="fixture", user="fixture", input_tokens=tokens) for _ in range(calls)
        ),
    )


async def test_whole_plan_refused_before_any_row_or_provider(
    priced_news: None, db_session: AsyncSession
) -> None:
    owner = await person(db_session)
    with pytest.raises(BaseAPIException) as refusal:
        await NewsAdmission(db_session).admit_plan(
            owner.id, request(), plan(tokens=500_000, calls=2), now=NOW
        )
    assert refusal.value.status_code == 429
    assert await db_session.scalar(select(func.count()).select_from(NewsJob)) == 0
    assert await db_session.scalar(select(func.count()).select_from(NewsJobCall)) == 0


async def test_command_and_content_replays_keep_winning_configuration(
    priced_news: None, db_session: AsyncSession
) -> None:
    owner = await person(db_session)
    admission = NewsAdmission(db_session)
    command = request()
    first = await admission.admit_plan(owner.id, command, plan(), now=NOW)
    changed = plan().model_copy(
        update={"config": plan().config.model_copy(update={"max_tokens": 9})}
    )
    assert (await admission.admit_plan(owner.id, command, changed, now=NOW)).job_id == first.job_id
    alias = command.model_copy(update={"command_id": uuid4()})
    assert (await admission.admit_plan(owner.id, alias, changed, now=NOW)).job_id == first.job_id
    with pytest.raises(BaseAPIException) as refusal:
        await admission.admit_plan(
            owner.id, alias.model_copy(update={"identity": "0" * 64}), plan(), now=NOW
        )
    assert refusal.value.status_code == 409
    assert await db_session.scalar(select(func.count()).select_from(NewsJobCall)) == 1
    assert (
        await NewsJobsRepository(db_session).read_plan(owner.id, first.job_id)
    ).config.max_tokens == plan().config.max_tokens


async def test_automatic_and_optional_shares_leave_interactive_room(
    priced_news: None, db_session: AsyncSession
) -> None:
    owner = await person(db_session)
    db_session.add(NewsPreferences(user_id=owner.id, enabled=True, digest_enabled=True))
    await db_session.flush()
    admission = NewsAdmission(db_session)
    await admission.admit_plan(
        owner.id, request(work_class=NewsWorkClass.OPTIONAL), plan(tokens=80_000), now=NOW
    )
    with pytest.raises(BaseAPIException):
        await admission.admit_plan(
            owner.id, request(work_class=NewsWorkClass.OPTIONAL), plan(tokens=8_000), now=NOW
        )
    await admission.admit_plan(
        owner.id, request(work_class=NewsWorkClass.AUTOMATIC), plan(tokens=320_000), now=NOW
    )
    with pytest.raises(BaseAPIException):
        await admission.admit_plan(
            owner.id, request(work_class=NewsWorkClass.AUTOMATIC), plan(tokens=8_000), now=NOW
        )
    await admission.admit_plan(owner.id, request(), plan(tokens=400_000), now=NOW)


async def test_the_day_s_category_judgements_draw_on_the_automatic_share(
    priced_news: None, db_session: AsyncSession
) -> None:
    """A judgement is automatic work: it takes the room a title translation would take."""
    owner = await person(db_session)
    db_session.add(NewsPreferences(user_id=owner.id, enabled=True))
    share = settings.news_account_daily_eur * settings.news_background_share

    def judged(eur: Decimal, *, at: datetime) -> TokenUsageLog:
        return TokenUsageLog(
            user_id=owner.id,
            run_id="news_labels:fixture",
            node_name="fixture",
            model_name="fixture-model",
            cost_eur=eur,
            llm_type=JUDGED_AS,
            created_at=at,
        )

    # Yesterday's judgements weigh nothing today; today's take the automatic share.
    db_session.add(judged(share, at=NOW - timedelta(days=1)))
    await db_session.flush()
    assert await news_room(db_session, owner.id, NewsWorkClass.AUTOMATIC, now=NOW) == share
    db_session.add(judged(share, at=NOW))
    await db_session.flush()

    assert await news_room(db_session, owner.id, NewsWorkClass.AUTOMATIC, now=NOW) == 0
    with pytest.raises(BaseAPIException) as refusal:
        await NewsAdmission(db_session).admit_plan(
            owner.id, request(work_class=NewsWorkClass.AUTOMATIC), plan(tokens=8_000), now=NOW
        )
    assert refusal.value.status_code == 429
    # What the person asks for keeps the rest of the day.
    assert await news_room(db_session, owner.id, NewsWorkClass.INTERACTIVE, now=NOW) == (
        settings.news_account_daily_eur - share
    )


async def test_previous_day_debt_survives_deletion_without_charging_another_account(
    priced_news: None, db_session: AsyncSession
) -> None:
    owner, other = await person(db_session), await person(db_session)
    receipt = await NewsAdmission(db_session).admit_plan(
        owner.id, request(), plan(tokens=600_000), now=NOW
    )
    claim = await NewsJobsRepository(db_session).claim_job(receipt.job_id, now=NOW)
    assert claim is not None
    await NewsAdmission(db_session).mark_call_dispatched(claim, receipt.call_ids[0], now=NOW)
    with pytest.raises(BaseAPIException) as still_owed:
        await NewsAdmission(db_session).admit_plan(
            owner.id, request(), plan(tokens=400_000), now=NOW + timedelta(days=1)
        )
    assert still_owed.value.status_code == 429
    await db_session.execute(delete(User).where(User.id == owner.id))
    await db_session.flush()
    other_receipt = await NewsAdmission(db_session).admit_plan(
        other.id, request(), plan(tokens=400_000), now=NOW + timedelta(days=1)
    )
    assert other_receipt.reserved_eur == Decimal(".5")
    call = await db_session.get(NewsJobCall, receipt.call_ids[0], populate_existing=True)
    assert call is not None and call.user_id == owner.id and call.job_id is None
    assert call.reserved_eur == Decimal(".75")


async def test_two_workers_cannot_admit_above_the_same_account_ceiling(
    priced_news: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)

    async def admit(owner: UUID) -> bool:
        async with AsyncSession(async_engine) as db:
            try:
                await NewsAdmission(db).admit_plan(owner, request(), plan(tokens=600_000), now=NOW)
                await db.commit()
                return True
            except BaseAPIException:
                await db.rollback()
                return False

    assert sorted(await asyncio.gather(admit(owner), admit(owner))) == [False, True]
