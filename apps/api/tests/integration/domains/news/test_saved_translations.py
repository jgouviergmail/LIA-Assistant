"""Saved locale publication obeys the library's byte ceiling and preserves its last good view."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsSavedArticle
from src.domains.news.translation.publication import publish_translation
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation, read_translation
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_translation_jobs import (
    article,
    finish_job,
    translation_tariff,
)

pytestmark = pytest.mark.integration
__all__ = ["translation_tariff"]


@pytest.mark.parametrize("room", [False, True])
async def test_saved_locale_publication_and_replacement_account_for_the_complete_view(
    translation_tariff: None,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    room: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    assert ref.article_id is not None and ref.revision_id is not None
    async with AsyncSession(async_engine) as db:
        saved = await NewsLibrary(db).save_article(
            owner, NewsArticleRef(ref.article_id, ref.revision_id)
        )
        saved_id, original_size = saved.id, saved.stored_bytes
        await db.commit()
    saved_ref, context = NewsContentRef(saved_id=saved_id), NewsReadContext(owner, "en")
    receipt = await ensure_translation(
        context, saved_ref, part=TranslationPart.METADATA, command_id=uuid4()
    )
    await finish_job(async_engine, owner, receipt.job_id)
    if not room:
        monkeypatch.setattr(settings, "news_saved_max_bytes", original_size)
    assert await publish_translation(owner, receipt.job_id) == room
    view = await read_translation(context, saved_ref, part=TranslationPart.METADATA)
    assert (view is not None) == room
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsSavedArticle, saved_id)
        assert row is not None
        assert row.stored_bytes == original_size + (
            len(view.model_dump_json().encode()) if view else 0
        )
    if not room:
        return
    retry = await ensure_translation(
        context, saved_ref, part=TranslationPart.METADATA, command_id=uuid4(), retry_refused=True
    )
    assert await read_translation(context, saved_ref, part=TranslationPart.METADATA) == view
    await finish_job(async_engine, owner, retry.job_id)
    assert await publish_translation(owner, retry.job_id)
    replacement = await read_translation(context, saved_ref, part=TranslationPart.METADATA)
    assert replacement is not None
    async with AsyncSession(async_engine) as db:
        row = await db.get(NewsSavedArticle, saved_id)
        assert row is not None and row.stored_bytes == original_size + len(
            replacement.model_dump_json().encode()
        )
