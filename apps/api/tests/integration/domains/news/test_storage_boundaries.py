"""SQL invariants and account caps resist cross-reference and concurrent writes."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsArticle, NewsArticleRevision, NewsSavedArticle, NewsSource
from src.domains.news.repository import NewsRepository
from src.domains.news.sources_service import NewsSourcesService
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


async def _ingest(db: AsyncSession, owner: UUID, path: str) -> NewsArticleRef:
    source = await NewsSourcesService(db).subscribe_source(
        owner, candidate(path=path), command_id=uuid4()
    )
    repo = NewsRepository(db)
    claim = await repo.claim_source(source.source_id, now=NOW)
    assert claim is not None
    return (await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)).revisions[0]


async def test_database_refuses_a_current_revision_belonging_to_another_article(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    first, second = await _ingest(db_session, owner.id, "/one"), await _ingest(
        db_session, owner.id, "/two"
    )
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(
                update(NewsArticle)
                .where(NewsArticle.id == first.article_id)
                .values(current_revision_id=second.revision_id)
            )
            await db_session.execute(
                text("SET CONSTRAINTS fk_news_article_current_revision IMMEDIATE")
            )
    assert (await NewsRepository(db_session).read_article(owner.id, first)).title == "First report"


async def test_two_saves_cannot_overspend_one_remaining_copy_slot(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_saved_max", 1)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        first, second = await _ingest(db, owner, "/one"), await _ingest(db, owner, "/two")
        await db.commit()

    async def keep(reference: NewsArticleRef) -> int:
        async with AsyncSession(async_engine) as db:
            try:
                await NewsLibrary(db).save_article(owner, reference)
                await db.commit()
                return 200
            except BaseAPIException as error:
                await db.rollback()
                return error.status_code

    assert sorted(await asyncio.gather(keep(first), keep(second))) == [200, 409]
    async with AsyncSession(async_engine) as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(NewsSavedArticle)
                .where(NewsSavedArticle.user_id == owner)
            )
            == settings.news_saved_max
        )


async def test_byte_budget_refusal_writes_no_copy(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await person(db_session)
    reference = await _ingest(db_session, owner.id, "/one")
    content = await NewsRepository(db_session).read_article(owner.id, reference)
    monkeypatch.setattr(
        settings, "news_saved_max_bytes", len(content.model_dump_json().encode()) - 1
    )
    with pytest.raises(BaseAPIException) as refusal:
        await NewsLibrary(db_session).save_article(owner.id, reference)
    assert refusal.value.status_code == 409
    assert await db_session.scalar(select(func.count()).select_from(NewsSavedArticle)) == 0


async def test_deleted_owner_cannot_publish_after_a_claim_has_committed(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        source = await NewsSourcesService(db).subscribe_source(
            owner, candidate(), command_id=uuid4()
        )
        claim = await NewsRepository(db).claim_source(source.source_id, now=NOW)
        assert claim is not None
        await db.commit()
    async with AsyncSession(async_engine) as deleting:
        await deleting.execute(update(User).where(User.id == owner).values(deleted_at=NOW))
        await deleting.commit()
    async with AsyncSession(async_engine) as late:
        with pytest.raises(BaseAPIException) as refusal:
            await NewsRepository(late).apply_article_batch(claim, candidate().feed, fetched_at=NOW)
        assert refusal.value.status_code == 403
        assert await late.scalar(select(func.count()).select_from(NewsArticleRevision)) == 0


async def test_source_cap_does_not_leave_an_orphan_and_duplicate_still_joins(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_sources_max", 1)
    owner = await person(db_session)
    service = NewsSourcesService(db_session)
    original = await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    with pytest.raises(BaseAPIException) as refusal:
        await service.subscribe_source(owner.id, candidate(path="/other"), command_id=uuid4())
    assert refusal.value.status_code == 409
    assert (
        await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    ).id == original.id
    assert (
        await db_session.scalar(select(func.count()).select_from(NewsSource))
        == settings.news_sources_max
    )
