"""A feed never proves the whole article, and a kept copy claims no more than it holds.

Before 2026-12-13 a feed's body made its record « full » and its page was never read (ADR-402
amendment (s)). Such a record keeps its stored kind until it expires: whatever reads it says
what a feed may claim (`contracts.feed_evidence`), and so does a copy kept from it. A copy kept
after its page was read holds the whole article and says so.
"""

import dataclasses
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.news.article_service import read_news_article
from src.domains.news.contracts import NewsArticleRef, NewsContentKind
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsSavedArticle
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.sources.discovery import DiscoveryCandidate
from src.domains.news.sources.parsing import parse_public_feed
from src.domains.news.sources_service import NewsSourcesService
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from src.infrastructure.web_content.html import NewsBlock
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW
from tests.unit.domains.news.test_original_language import FRENCH

pytestmark = pytest.mark.integration

#: The account reads its own language: the body is published with no model and no tariff.
LANGUAGE = "fr"
FULL_FILTER = NewsQuery(content_kind=NewsContentKind.FULL)


async def _ingest(engine: AsyncEngine, owner: UUID, kind: NewsContentKind) -> NewsContentRef:
    """One French article whose record was stored as `kind` (« full » before 2026-12-13)."""
    payload = json.dumps(
        {
            "version": "https://jsonfeed.org/version/1.1",
            "title": "Science",
            "language": "fr-CA",
            "items": [
                {"id": "evidence", "title": "Une découverte", "summary": FRENCH},
            ],
        }
    ).encode()
    url = "https://example.org/news.json"
    feed = parse_public_feed(payload, source_url=url, fetched_at=NOW)
    feed = dataclasses.replace(
        feed, items=tuple(dataclasses.replace(item, content_kind=kind) for item in feed.items)
    )
    async with AsyncSession(engine) as db:
        sub = await NewsSourcesService(db).subscribe_source(
            owner, DiscoveryCandidate(url, feed), command_id=uuid4()
        )
        repo = NewsRepository(db)
        claim = await repo.claim_source(sub.source_id, now=NOW)
        assert claim is not None
        batch = await repo.apply_article_batch(claim, feed, fetched_at=NOW)
        head = batch.revisions[0]
        await db.commit()
    return NewsContentRef(article_id=head.article_id, revision_id=head.revision_id)


async def _keep(engine: AsyncEngine, owner: UUID, ref: NewsContentRef) -> NewsContentRef:
    assert ref.article_id is not None and ref.revision_id is not None
    async with AsyncSession(engine) as db:
        saved = await NewsLibrary(db).save_article(
            owner, NewsArticleRef(ref.article_id, ref.revision_id)
        )
        kept = NewsContentRef(saved_id=saved.id)
        await db.commit()
    return kept


async def _kinds(
    engine: AsyncEngine, owner: UUID, ref: NewsContentRef
) -> tuple[list[NewsContentKind], int, NewsContentKind]:
    """What the list, its « full » filter and the reader say of the article (or of its copy)."""
    surface = "saved" if ref.saved_id is not None else "feed"
    # A kept copy is stamped by the real clock: its page is read after THAT instant.
    now = datetime.now(UTC) + timedelta(days=1) if surface == "saved" else NOW
    async with AsyncSession(engine) as db:
        page = await read_news_page(
            db, owner, NewsQuery(surface=surface), language=LANGUAGE, now=now
        )
        selected = await read_news_page(
            db,
            owner,
            FULL_FILTER.model_copy(update={"surface": surface}),
            language=LANGUAGE,
            now=now,
        )
        view = await read_news_article(db, NewsReadContext(owner, LANGUAGE), ref)
    return [item.content_kind for item in page.items], selected.total, view.content_kind


async def test_a_record_a_feed_declared_whole_reads_as_the_excerpt_it_is(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """The list, its filter and the unopened reader never claim a whole a feed cannot prove."""
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await _ingest(async_engine, owner, NewsContentKind.FULL)
    assert await _kinds(async_engine, owner, ref) == (
        [NewsContentKind.EXCERPT],
        0,
        NewsContentKind.EXCERPT,
    )


async def test_a_copy_kept_from_such_a_record_claims_no_more_than_it(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """Kept before anyone opened it, the copy holds the feed's words: an excerpt."""
    owner = await commit_owner(async_engine, committed_user_ids)
    kept = await _keep(
        async_engine, owner, await _ingest(async_engine, owner, NewsContentKind.FULL)
    )
    async with AsyncSession(async_engine) as db:
        stored = await db.scalar(
            select(NewsSavedArticle.content_kind).where(NewsSavedArticle.id == kept.saved_id)
        )
    assert stored == NewsContentKind.EXCERPT
    assert await _kinds(async_engine, owner, kept) == (
        [NewsContentKind.EXCERPT],
        0,
        NewsContentKind.EXCERPT,
    )


async def test_a_copy_kept_after_its_page_was_read_holds_the_whole_article(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The page read at its opening is the article: its copy says « full » everywhere."""
    owner = await commit_owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "news_enabled", True)

    async def page_read(source: NewsStoredContent) -> NewsStoredContent:
        return source.model_copy(
            update={
                "blocks": (NewsBlock("whole", "paragraph", FRENCH + " " + FRENCH),),
                "content_kind": NewsContentKind.FULL,
            }
        )

    monkeypatch.setattr("src.domains.news.translation.service.acquire_body", page_read)
    ref = await _ingest(async_engine, owner, NewsContentKind.EXCERPT)
    context = NewsReadContext(owner, LANGUAGE)
    await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    # The opened article's record still says what its feed gave; its reader, what was read.
    assert await _kinds(async_engine, owner, ref) == (
        [NewsContentKind.EXCERPT],
        0,
        NewsContentKind.FULL,
    )
    kept = await _keep(async_engine, owner, ref)
    assert await _kinds(async_engine, owner, kept) == (
        [NewsContentKind.FULL],
        1,
        NewsContentKind.FULL,
    )
