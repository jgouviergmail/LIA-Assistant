"""News image URLs grant no authority beyond the real account/database/cache boundary."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.news import images
from src.domains.news.article_service import read_news_article
from src.domains.news.content import open_content, seal_content
from src.domains.news.contracts import NewsContentKind
from src.domains.news.errors import NewsError, refuse
from src.domains.news.models import NewsArticleRevision
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation.schemas import NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from src.infrastructure.web_content.html import ImageCandidate, NewsBlock
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_api import news_http
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import NOW
from tests.integration.domains.news.test_translation_jobs import article, translation_tariff

pytestmark = pytest.mark.integration
__all__ = ["news_http", "translation_tariff"]


async def test_transient_image_failure_never_poison_caches_a_valid_picture(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The next read succeeds immediately after a bounded renderer or publisher refusal."""
    client, owner = news_http
    monkeypatch.setattr(settings, "news_enabled", True)
    async with AsyncSession(async_engine) as db:
        ref, _ = await projected(db, owner, 0, None, observed_at=datetime.now(UTC))
        row = await db.get(NewsArticleRevision, ref.revision_id)
        assert row is not None
        row.content_encrypted = seal_content(
            open_content(row.content_encrypted).model_copy(
                update={"images": (ImageCandidate("https://public.example/transient.png", ""),)}
            )
        )
        await db.commit()
    attempts = 0

    async def fetch(url: str) -> bytes:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            refuse(NewsError.BUSY, 503)
        return b"valid-image"

    monkeypatch.setattr(images, "_fetch_picture", fetch)
    url = f"/news/articles/{ref.article_id}/image?revision_id={ref.revision_id}"
    assert (await client.get(url)).status_code == 503
    assert (await client.get(url)).content == b"valid-image"
    assert (await client.get(url)).content == b"valid-image"
    assert attempts == 2


async def test_image_authorizes_every_cache_hit_and_never_takes_a_caller_url(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, owner = news_http
    monkeypatch.setattr(settings, "news_enabled", True)
    async with AsyncSession(async_engine) as db:
        ref, subscription = await projected(db, owner, 0, None, observed_at=datetime.now(UTC))
        row = await db.get(NewsArticleRevision, ref.revision_id)
        assert row is not None
        content = open_content(row.content_encrypted).model_copy(
            update={"images": (ImageCandidate("https://public.example/article.png", ""),)}
        )
        row.content_encrypted = seal_content(content)
        row.has_image = True
        subscription_id = subscription.id
        await db.commit()
    fetch = AsyncMock(return_value=b"safe-webp-fixture")
    monkeypatch.setattr(images, "_fetch_picture", fetch)
    url = f"/news/articles/{ref.article_id}/image?revision_id={ref.revision_id}"
    first = await client.get(url)
    assert first.status_code == 200 and first.content == b"safe-webp-fixture"
    assert first.headers["cache-control"] == "private, no-store"
    assert first.headers["content-type"] == "image/webp"
    fetch.assert_awaited_once_with("https://public.example/article.png")
    assert (await client.get(url)).status_code == 200
    assert fetch.await_count == 1
    assert (
        await client.get(f"/news/articles/{uuid4()}/image?revision_id={ref.revision_id}")
    ).status_code == 404
    response = await client.delete(f"/news/sources/{subscription_id}?expected_version=1")
    assert response.status_code == 204
    assert (await client.get(url)).status_code == 404
    assert fetch.await_count == 1


@pytest.mark.parametrize("revoke", ["disable", "unsubscribe"])
async def test_picture_fetch_rechecks_authority_before_cache_publication(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    revoke: str,
) -> None:
    client, owner = news_http
    monkeypatch.setattr(settings, "news_enabled", True)
    async with AsyncSession(async_engine) as db:
        ref, subscription = await projected(db, owner, 0, None, observed_at=datetime.now(UTC))
        row = await db.get(NewsArticleRevision, ref.revision_id)
        assert row is not None
        row.content_encrypted = seal_content(
            open_content(row.content_encrypted).model_copy(
                update={"images": (ImageCandidate("https://public.example/late.png", ""),)}
            )
        )
        subscription_id = subscription.id
        await db.commit()
    started, release = asyncio.Event(), asyncio.Event()

    async def fetch(url: str) -> bytes:
        started.set()
        await release.wait()
        return b"safe-webp-fixture"

    monkeypatch.setattr(images, "_fetch_picture", fetch)
    async with asyncio.timeout(10), asyncio.TaskGroup() as group:
        request = group.create_task(
            client.get(f"/news/articles/{ref.article_id}/image?revision_id={ref.revision_id}")
        )
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            if revoke == "disable":
                monkeypatch.setattr(settings, "news_enabled", False)
            else:
                assert (
                    await client.delete(f"/news/sources/{subscription_id}?expected_version=1")
                ).status_code == 204
        finally:
            release.set()
        assert (await request).status_code == (403 if revoke == "disable" else 404)


async def test_a_text_read_from_its_page_lets_the_card_ask_for_the_page_picture(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The list asks what the reader asks: the picture a read page offers reaches the card."""
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    context = NewsReadContext(owner=owner, language="fr")

    async def card() -> bool | None:
        async with AsyncSession(async_engine) as db:
            page = await read_news_page(db, owner, NewsQuery(), language="fr", now=NOW)
        (item,) = page.items
        return item.has_image

    async def reader() -> bool:
        async with AsyncSession(async_engine) as db:
            return (await read_news_article(db, context, ref)).has_image

    # The feed declared no picture: the card asks for none, and the reader shows none.
    assert await card() is False
    assert await reader() is False

    async def page_read(source: NewsStoredContent) -> NewsStoredContent:
        return source.model_copy(
            update={
                "blocks": (NewsBlock("whole", "paragraph", "The whole text of the report."),),
                "images": (ImageCandidate("https://public.example/page.png", ""),),
                "content_kind": NewsContentKind.FULL,
            }
        )

    monkeypatch.setattr("src.domains.news.translation.service.acquire_body", page_read)
    await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    # The page's pictures are not indexed: the card leaves the choice to the image door,
    # which serves the very picture the reader shows.
    assert await card() is None
    assert await reader() is True
    assert await images._reference(context, ref) == "https://public.example/page.png"
