"""Automatic translation is fair across accounts, bounded, and respects source visibility."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsWorkClass
from src.domains.news.models import NewsPreferences
from src.domains.news.translation.automatic import prepare_news_metadata, take_metadata_candidates
from src.domains.news.translation.schemas import NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW
from tests.integration.domains.news.test_translation_jobs import article, translation_tariff

pytestmark = pytest.mark.integration
__all__ = ["translation_tariff"]


async def test_an_account_whose_budget_refuses_cannot_starve_the_next_account(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owners = [await commit_owner(async_engine, committed_user_ids) for _ in range(2)]
    for owner in owners:
        await article(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        db.add_all([NewsPreferences(user_id=owner, enabled=True) for owner in owners])
        await db.commit()
    async with AsyncSession(async_engine) as db:
        first = await take_metadata_candidates(db, now=NOW, limit=1)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        second = await take_metadata_candidates(db, now=NOW, limit=1)
        await db.commit()
    assert len(first) == len(second) == 1
    assert first[0][0].owner != second[0][0].owner


async def test_legacy_language_spelling_does_not_repeat_an_already_prepared_article(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    await ensure_translation(
        NewsReadContext(owner, "zh-CN"), ref, part=TranslationPart.METADATA, command_id=uuid4()
    )
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="zh"))
        db.add(NewsPreferences(user_id=owner, enabled=True))
        await db.commit()
    async with AsyncSession(async_engine) as db:
        assert await take_metadata_candidates(db, now=NOW, limit=1) == ()


@pytest.mark.parametrize("budget_refuses", [False, True])
async def test_metadata_sweep_prepares_only_one_bounded_automatic_job(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    budget_refuses: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await article(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        db.add(NewsPreferences(user_id=owner, enabled=True))
        await db.commit()
    if budget_refuses:
        monkeypatch.setattr(settings, "news_account_daily_eur", 0)
    await prepare_news_metadata(now=NOW)
    await prepare_news_metadata(now=NOW)
    async with AsyncSession(async_engine) as db:
        jobs = (await db.scalars(select(NewsJob).where(NewsJob.user_id == owner))).all()
        assert len(jobs) == (0 if budget_refuses else 1)
        assert all(job.work_class == NewsWorkClass.AUTOMATIC for job in jobs)
