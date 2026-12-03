"""Original-language publication uses the real owned SQL path without a paid receipt."""

import asyncio
import json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsJobState
from src.domains.news.job_view import read_job_view
from src.domains.news.library import NewsLibrary
from src.domains.news.queries import read_news_page, read_news_preview
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.repository import NewsRepository
from src.domains.news.sources.discovery import DiscoveryCandidate
from src.domains.news.sources.parsing import parse_public_feed
from src.domains.news.sources_service import NewsSourcesService
from src.domains.news.translation import service
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.publication import publish_translation
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsReadContext,
    TranslationPart,
    TranslationState,
)
from src.domains.news.translation.service import ensure_translation, read_translation
from src.domains.users.models import User
from src.infrastructure.scheduler.news_runs import recover_news_publications
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW
from tests.unit.domains.news.test_original_language import FRENCH

pytestmark = pytest.mark.integration


async def commit_original(
    engine: AsyncEngine, owner: UUID, *, url: str = "https://example.org/news.json"
) -> tuple[NewsContentRef, UUID, int]:
    """Ingest through the same source parser, claim and publication as scheduled work."""
    payload = json.dumps(
        {
            "version": "https://jsonfeed.org/version/1.1",
            "title": "Science",
            "language": "fr-CA",
            "items": [
                {
                    "id": "original",
                    "title": "Une découverte",
                    "summary": FRENCH,
                    "content_text": FRENCH,
                }
            ],
        }
    ).encode()
    discovery = DiscoveryCandidate(url, parse_public_feed(payload, source_url=url, fetched_at=NOW))
    async with AsyncSession(engine) as db:
        sub = await NewsSourcesService(db).subscribe_source(owner, discovery, command_id=uuid4())
        repo = NewsRepository(db)
        claim = await repo.claim_source(sub.source_id, now=NOW)
        assert claim is not None
        batch = await repo.apply_article_batch(claim, discovery.feed, fetched_at=NOW)
        subscription_id, subscription_version = sub.id, sub.version
        ref = NewsContentRef(
            article_id=batch.revisions[0].article_id, revision_id=batch.revisions[0].revision_id
        )
        await db.commit()
    return ref, subscription_id, subscription_version


async def test_original_ready_with_no_tariff_no_budget_and_two_concurrent_readers(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "news_enabled", True)
    monkeypatch.setattr(settings, "news_account_daily_eur", 0)

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("original content must not even resolve an LLM slot")

    monkeypatch.setattr(service, "get_llm_config_for_agent", forbidden)
    ref, subscription_id, subscription_version = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    command = uuid4()
    receipts = await asyncio.gather(
        *(
            ensure_translation(context, ref, part=TranslationPart.BODY, command_id=command)
            for _ in range(2)
        )
    )
    assert receipts[0] == receipts[1]
    assert receipts[0].state == NewsJobState.SUCCEEDED
    assert receipts[0].reserved_eur == 0 and not receipts[0].call_ids
    view = await read_translation(context, ref, part=TranslationPart.BODY)
    assert view is not None and view.treatment == "original"
    assert view.title == "Une découverte" and view.blocks[0].text == FRENCH
    assert (
        await read_translation(NewsReadContext(owner, "en"), ref, part=TranslationPart.BODY) is None
    )
    metadata = await ensure_translation(
        context, ref, part=TranslationPart.METADATA, command_id=uuid4()
    )
    assert metadata.state == NewsJobState.SUCCEEDED and not metadata.call_ids
    async with AsyncSession(async_engine) as db:
        invoice = await read_job_view(db, owner, receipts[0].job_id)
        assert invoice.usage.final and invoice.usage.billed_eur == 0
        page = await read_news_page(
            db, owner, NewsQuery(search="découverte"), language="fr", now=NOW
        )
        assert page.total == 1 and page.items[0].title == view.title
        card = await read_news_preview(db, owner, language="fr", limit=1, now=NOW)
        assert card.total == card.unread == 1 and card.items[0].title == view.title
        assert (
            await db.scalar(
                select(func.count()).select_from(NewsJobCall).where(NewsJobCall.user_id == owner)
            )
            == 0
        )
        assert ref.article_id is not None and ref.revision_id is not None
        saved = await NewsLibrary(db).save_article(
            owner, NewsArticleRef(ref.article_id, ref.revision_id)
        )
        saved_ref = NewsContentRef(saved_id=saved.id)
        await NewsSourcesService(db).unsubscribe(
            owner, subscription_id, expected_version=subscription_version
        )
        await db.commit()
    retained = await read_translation(context, saved_ref, part=TranslationPart.BODY)
    assert (
        retained is not None and retained.blocks == view.blocks and retained.treatment == "original"
    )


@pytest.mark.parametrize("withdraw_language", [False, True])
async def test_cancelled_original_publication_recovers_only_current_evidence(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    withdraw_language: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "news_enabled", True)
    ref, _, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")

    async def interrupted(owner: UUID, job: UUID) -> bool:
        raise asyncio.CancelledError

    monkeypatch.setattr(service, "publish_translation", interrupted)
    with pytest.raises(asyncio.CancelledError):
        await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    async with AsyncSession(async_engine) as db:
        job = (await db.scalars(select(NewsJob).where(NewsJob.user_id == owner))).one()
        assert job.state == NewsJobState.SUCCEEDED
        if withdraw_language:
            await db.execute(update(User).where(User.id == owner).values(language="en"))
            await db.commit()
    monkeypatch.setattr(service, "publish_translation", publish_translation)
    await recover_news_publications()
    view = await read_translation(context, ref, part=TranslationPart.BODY)
    assert (view is not None) == (not withdraw_language)
    async with AsyncSession(async_engine) as db:
        state = await db.scalar(
            select(NewsTranslation.state).where(NewsTranslation.user_id == owner)
        )
        assert state == (TranslationState.STALE if withdraw_language else TranslationState.READY)
        assert (
            await db.scalar(
                select(func.count()).select_from(NewsJobCall).where(NewsJobCall.user_id == owner)
            )
            == 0
        )


async def test_original_preparation_cannot_publish_after_account_language_changed(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "news_enabled", True)
    ref, _, _ = await commit_original(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.id == owner).values(language="en"))
        await db.commit()
    with pytest.raises(BaseAPIException):
        await ensure_translation(
            NewsReadContext(owner, "fr"), ref, part=TranslationPart.BODY, command_id=uuid4()
        )
    async with AsyncSession(async_engine) as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(NewsJob).where(NewsJob.user_id == owner)
            )
            == 0
        )
