"""Card actions describe the encrypted evidence without decrypting every page's bodies."""

import importlib.util
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsArticleRevision, NewsSavedArticle
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.repository import NewsRepository
from src.domains.news.sources_service import NewsSourcesService
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("url", [None, "https://example.org/article", "javascript:alert(1)"])
async def test_live_and_saved_cards_offer_only_a_usable_source(
    db_session: AsyncSession, url: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await person(db_session)
    discovered = candidate()
    feed = replace(discovered.feed, items=(replace(discovered.feed.items[0], url=url),))
    subscription = await NewsSourcesService(db_session).subscribe_source(
        owner.id, replace(discovered, feed=feed), command_id=uuid4()
    )
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(subscription.source_id, now=NOW)
    assert claim is not None
    ingested = await repo.apply_article_batch(claim, feed, fetched_at=NOW)
    page = await read_news_page(db_session, owner.id, NewsQuery(), language="fr", now=NOW)
    assert page.total == 1
    assert page.items[0].has_source is (url == "https://example.org/article")
    copy = await NewsLibrary(db_session).save_article(owner.id, ingested.revisions[0])
    copy_id, encrypted = copy.id, copy.content_encrypted
    path = (
        Path(__file__).resolve().parents[4]
        / "alembic/versions/2026_12_01_1830-e18a4c39d756_news_source_availability.py"
    )
    spec = importlib.util.spec_from_file_location("news_source_migration", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def replay(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        monkeypatch.setattr(module, "_BATCH", 1)
        module.downgrade()
        module.upgrade()

    await (await db_session.connection()).run_sync(replay)
    db_session.expire_all()
    copy = await db_session.get(NewsSavedArticle, copy_id)
    revision = await db_session.get(NewsArticleRevision, ingested.revisions[0].revision_id)
    assert copy is not None and copy.content_encrypted == encrypted
    assert revision is not None and revision.has_source == page.items[0].has_source
    saved = await read_news_page(
        db_session, copy.user_id, NewsQuery(surface="saved"), language="fr", now=datetime.now(UTC)
    )
    assert saved.total == 1 and saved.items[0].has_source == page.items[0].has_source
