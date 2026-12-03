"""Private News exports, explicit account purge and independent kept copies."""

from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import encrypt_data
from src.domains.account_export.builder import _row_to_dict, _table_query, exportable_tables
from src.domains.news.contracts import NewsSourceKind
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsArticle, NewsSavedArticle, NewsSource, NewsSubscription
from src.domains.news.repository import NewsRepository
from src.domains.news.sources_service import NewsSourcesService
from src.domains.users.account_deletion_service import build_purge_statements
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


async def test_account_purge_removes_private_news_and_keeps_other_accounts(
    db_session: AsyncSession,
) -> None:
    owner, other = await person(db_session), await person(db_session)
    service = NewsSourcesService(db_session)
    source = await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    await service.subscribe_source(other.id, candidate(), command_id=uuid4())
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(source.source_id, now=NOW)
    assert claim is not None
    ingested = await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)
    await NewsLibrary(db_session).save_article(owner.id, ingested.revisions[0])
    for _, statement in build_purge_statements(owner.id):
        await db_session.execute(statement)
    assert (
        await db_session.scalar(
            select(func.count()).select_from(NewsSource).where(NewsSource.user_id == owner.id)
        )
        == 0
    )
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(NewsSavedArticle)
            .where(NewsSavedArticle.user_id == owner.id)
        )
        == 0
    )
    assert await db_session.scalar(select(func.count()).select_from(NewsArticle)) == 0
    assert (
        await db_session.scalar(
            select(func.count()).select_from(NewsSource).where(NewsSource.user_id == other.id)
        )
        == 1
    )


async def test_portable_source_export_is_readable_owned_and_excludes_claim_tokens(
    db_session: AsyncSession,
) -> None:
    owner, other = await person(db_session), await person(db_session)
    service = NewsSourcesService(db_session)
    await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    await service.subscribe_source(other.id, candidate(path="/other"), command_id=uuid4())
    assert "news_sources" in exportable_tables()
    rows = (await db_session.execute(_table_query("news_sources", owner.id))).all()
    assert len(rows) == 1
    content = _row_to_dict("news_sources", rows[0], owner.id)
    assert content["url_encrypted"] == candidate().url
    assert "claim_token" not in content and "claim_fence" not in content
    assert "news_source_commands" not in exportable_tables()


async def test_catalogue_source_export_follows_only_the_persons_subscription(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    selected = NewsSource(public_url="https://public.example/feed", kind=NewsSourceKind.RSS)
    unselected = NewsSource(public_url="https://unselected.example/feed", kind=NewsSourceKind.RSS)
    db_session.add_all([selected, unselected])
    await db_session.flush()
    db_session.add(NewsSubscription(user_id=owner.id, source_id=selected.id))
    await db_session.flush()
    rows = (await db_session.execute(_table_query("news_sources", owner.id))).all()
    assert len(rows) == 1
    assert _row_to_dict("news_sources", rows[0], owner.id)["public_url"] == selected.public_url


async def test_portable_copy_attribution_is_readable_and_shared_refresh_owner_is_private(
    db_session: AsyncSession,
) -> None:
    owner, other = await person(db_session), await person(db_session)
    source = NewsSource(
        public_url="https://public.example/feed",
        kind=NewsSourceKind.RSS,
        manual_requested_by=other.id,
        manual_requested_at=NOW,
    )
    db_session.add(source)
    await db_session.flush()
    db_session.add(NewsSubscription(user_id=owner.id, source_id=source.id))
    await db_session.flush()
    rows = (await db_session.execute(_table_query("news_sources", owner.id))).all()
    exported = _row_to_dict("news_sources", rows[0], owner.id)
    assert "manual_requested_by" not in exported
    assert "manual_requested_at" not in exported
    private = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    repository = NewsRepository(db_session)
    claim = await repository.claim_source(private.source_id, now=NOW)
    assert claim is not None
    ingested = await repository.apply_article_batch(claim, candidate().feed, fetched_at=NOW)
    copy = await NewsLibrary(db_session).save_article(owner.id, ingested.revisions[0])
    copy.source_label_encrypted = encrypt_data("Ma publication")
    await db_session.flush()
    rows = (await db_session.execute(_table_query("news_saved_articles", owner.id))).all()
    assert (
        _row_to_dict("news_saved_articles", rows[0], owner.id)["source_label_encrypted"]
        == "Ma publication"
    )
