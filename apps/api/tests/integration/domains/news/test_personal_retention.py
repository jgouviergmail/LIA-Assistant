"""Personal horizons on a shared source never erase another subscriber's evidence."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.exceptions import BaseAPIException
from src.domains.news.contracts import NewsSourceKind
from src.domains.news.library import NewsLibrary
from src.domains.news.lifecycle import expire_articles, expire_personal_views, purge_tombstones
from src.domains.news.management import read_sources
from src.domains.news.models import NewsArticle, NewsSource, NewsSubscription
from src.domains.news.preferences import NewsPreferencesService
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsPreferencesPatch
from src.domains.news.translation.models import NewsTranslation
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import candidate, person

pytestmark = pytest.mark.integration


async def test_cleanup_rechecks_a_concurrently_extended_horizon_after_its_commit(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    now = datetime.now(UTC)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        reference, _ = await projected(db, owner, 0, "Retained evidence", observed_at=now)
        row = await db.get(NewsArticle, reference.article_id)
        assert row is not None
        row.first_seen_at = now - timedelta(days=2)
        await NewsPreferencesService(db).save_preferences(
            owner, NewsPreferencesPatch(retention_days=1), expected_version=0
        )
        await db.commit()
    observed_pid: asyncio.Future[int] = asyncio.get_running_loop().create_future()

    async def cleanup() -> int:
        async with AsyncSession(async_engine) as db:
            pid = await db.scalar(text("SELECT pg_backend_pid()"))
            assert isinstance(pid, int)
            observed_pid.set_result(pid)
            result = await expire_articles(db, now=now)
            await db.commit()
            return result

    async with AsyncSession(async_engine) as editor:
        await NewsPreferencesService(editor).save_preferences(
            owner, NewsPreferencesPatch(retention_days=3), expected_version=1
        )
        task = asyncio.create_task(cleanup())
        try:
            pid = await asyncio.wait_for(observed_pid, timeout=5)
            async with asyncio.timeout(5):
                while True:
                    async with AsyncSession(async_engine) as observer:
                        waiting = await observer.scalar(
                            text("SELECT wait_event FROM pg_stat_activity WHERE pid=:pid"),
                            {"pid": pid},
                        )
                    if waiting == "advisory":
                        break
                    await asyncio.sleep(0.01)
            await editor.commit()
            assert await asyncio.wait_for(task, timeout=5) == 0
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    async with AsyncSession(async_engine) as db:
        assert (await NewsRepository(db).read_article(owner, reference)).title is not None


async def test_shorter_horizon_withdraws_access_but_keeps_saved_copies_and_other_readers(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    first, second = await person(db_session), await person(db_session)
    preferences = NewsPreferencesService(db_session)
    for owner, days in ((first, 1), (second, 3)):
        await preferences.save_preferences(
            owner.id,
            NewsPreferencesPatch(retention_days=days, tombstone_days=days),
            expected_version=0,
        )
    source = NewsSource(public_url=candidate().url, kind=NewsSourceKind.RSS)
    db_session.add(source)
    await db_session.flush()
    db_session.add_all(
        [
            NewsSubscription(user_id=owner.id, source_id=source.id, paused=True)
            for owner in (first, second)
        ]
    )
    await db_session.flush()
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(source.id, now=now)
    assert claim is not None
    ref = (await repo.apply_article_batch(claim, candidate().feed, fetched_at=now)).revisions[0]
    saved = await NewsLibrary(db_session).save_article(first.id, ref)
    article = await db_session.get(NewsArticle, ref.article_id)
    assert article is not None
    article.first_seen_at = now - timedelta(days=2)
    await db_session.flush()
    with pytest.raises(BaseAPIException) as expired:
        await repo.read_article(first.id, ref)
    assert expired.value.status_code == 404
    assert (await read_sources(db_session, first.id))[0].article_count == 0
    assert (await repo.read_article(second.id, ref)).title == candidate().feed.items[0].title
    assert (
        await read_news_page(db_session, first.id, NewsQuery(), language="en", now=now)
    ).total == 0
    assert (
        await read_news_page(db_session, second.id, NewsQuery(), language="en", now=now)
    ).total == 1
    assert await expire_articles(db_session, now=now) == 0
    assert (await NewsLibrary(db_session).read_saved(first.id, saved.id)).title is not None
    # Increasing the horizon restores access while another subscriber kept the original.
    await preferences.save_preferences(
        first.id, NewsPreferencesPatch(retention_days=4), expected_version=1
    )
    assert (await repo.read_article(first.id, ref)).title is not None
    assert await expire_articles(db_session, now=now + timedelta(days=1, seconds=1)) == 0
    expired_at = now + timedelta(days=2, seconds=1)
    assert await expire_articles(db_session, now=expired_at) == 1
    source.last_success_at = expired_at + timedelta(days=2)
    await db_session.flush()
    assert await purge_tombstones(db_session, now=expired_at + timedelta(days=2)) == 0
    source.last_success_at = expired_at + timedelta(days=3, seconds=1)
    await db_session.flush()
    assert await purge_tombstones(db_session, now=source.last_success_at) == 1
    assert (await NewsLibrary(db_session).read_saved(first.id, saved.id)).title is not None


async def test_personal_cleanup_removes_only_the_expired_unsaved_projection(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    owner, other = await person(db_session), await person(db_session)
    preferences = NewsPreferencesService(db_session)
    for who, days in ((owner, 1), (other, 3)):
        await preferences.save_preferences(
            who.id, NewsPreferencesPatch(retention_days=days), expected_version=0
        )
    first, _ = await projected(db_session, owner.id, 0, "First translated title", observed_at=now)
    second, _ = await projected(db_session, other.id, 1, "Other translated title", observed_at=now)
    copy = await NewsLibrary(db_session).save_article(owner.id, first)
    for ref in (first, second):
        article = await db_session.get(NewsArticle, ref.article_id)
        assert article is not None
        article.first_seen_at = now - timedelta(days=2)
    await db_session.flush()
    assert await expire_personal_views(db_session, now=now) == 1
    remaining = (await db_session.scalars(select(NewsTranslation))).all()
    assert {(row.user_id, row.saved_id, row.revision_id) for row in remaining} == {
        (owner.id, copy.id, None),
        (other.id, None, second.revision_id),
    }
    assert await expire_personal_views(db_session, now=now) == 0
