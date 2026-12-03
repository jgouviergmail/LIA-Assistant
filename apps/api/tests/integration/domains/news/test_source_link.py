"""A direct source link resolves only the reader's immutable authorized evidence."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.news.content import open_content, seal_content
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsArticleRevision
from tests.integration.domains.news.test_api import news_http
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import person

pytestmark = pytest.mark.integration
__all__ = ["news_http"]


async def test_source_links_authorize_live_and_independent_saved_evidence(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
) -> None:
    client, owner = news_http
    async with AsyncSession(async_engine) as db:
        ref, subscription = await projected(db, owner, 0, None, observed_at=datetime.now(UTC))
        row = await db.get(NewsArticleRevision, ref.revision_id)
        assert row is not None
        row.content_encrypted = seal_content(
            open_content(row.content_encrypted).model_copy(
                update={"url": "https://public.example/article?edition=2"}
            )
        )
        await db.flush()
        assert ref.article_id is not None and ref.revision_id is not None
        saved = await NewsLibrary(db).save_article(
            owner, NewsArticleRef(ref.article_id, ref.revision_id)
        )
        saved_id, subscription_id = saved.id, subscription.id
        await db.commit()
    url = f"/news/articles/{ref.article_id}/source?revision_id={ref.revision_id}"
    result = await client.get(url, follow_redirects=False)
    assert result.status_code == 303
    assert result.headers["location"] == "https://public.example/article?edition=2"
    assert result.headers["cache-control"] == "private, no-store"
    assert (await client.get(f"/news/saved/{uuid4()}/source")).status_code == 404
    assert (
        await client.delete(f"/news/sources/{subscription_id}?expected_version=1")
    ).status_code == 204
    assert (await client.get(url)).status_code == 404
    copy = await client.get(f"/news/saved/{saved_id}/source", follow_redirects=False)
    assert copy.status_code == 303
    assert copy.headers["location"] == result.headers["location"]


async def test_source_links_hide_other_accounts_and_refuse_unusable_destinations(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    client, owner = news_http
    async with AsyncSession(async_engine) as db:
        stranger = await person(db)
        committed_user_ids.append(stranger.id)
        other, _ = await projected(db, stranger.id, 0, None, observed_at=datetime.now(UTC))
        own, _ = await projected(db, owner, 0, None, observed_at=datetime.now(UTC))
        row = await db.get(NewsArticleRevision, own.revision_id)
        assert row is not None
        row.content_encrypted = seal_content(
            open_content(row.content_encrypted).model_copy(update={"url": "javascript:alert(1)"})
        )
        await db.commit()
    for ref in (other, own):
        response = await client.get(
            f"/news/articles/{ref.article_id}/source?revision_id={ref.revision_id}",
            follow_redirects=False,
        )
        assert response.status_code == 404
        assert "location" not in response.headers
