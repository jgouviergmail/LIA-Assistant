"""Assistant reads use real ownership, immutable revisions and passive SQL projections."""

from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from langgraph.store.memory import InMemoryStore
from sqlalchemy import Connection, ExecutionContext, delete, event, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.agents.context.manager import ToolContextManager
from src.domains.agents.news.authority import require_references
from src.domains.agents.news.reading import read_article, search_articles
from src.domains.agents.news.references import encode_ref
from src.domains.agents.news.snapshots import news_context_read_allowed
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.news_tools import get_news_article_tool, search_news_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.job_models import NewsJob
from src.domains.news.library import NewsLibrary
from src.domains.news.models import (
    NewsArticle,
    NewsArticleRevision,
    NewsArticleState,
    NewsSubscription,
)
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.repository import NewsRepository
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner
from tests.helpers.runtime_context import make_tool_runtime
from tests.integration.domains.news.test_original_publication import commit_original
from tests.integration.domains.news.test_storage import NOW, candidate, person
from tests.unit.domains.news.test_original_language import FRENCH

pytestmark = pytest.mark.integration


async def test_passive_search_detail_and_context_revoke_with_source(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    ref, subscription, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    async with AsyncSession(async_engine) as db:
        before = await db.scalar(select(func.count()).select_from(NewsJob))
    store = InMemoryStore()
    runtime = make_tool_runtime(user_id=owner, language="fr", store=store, thread_id="news-session")
    result = await search_news_tool.ainvoke({"request": {}, "runtime": runtime})
    assert isinstance(result, UnifiedToolOutput)
    assert result.success and result.structured_data["total"] == 1
    item = next(iter(result.registry_updates.values()))
    assert item.payload["id"] == encode_ref(ref)
    assert "body" not in item.payload
    assert await news_context_read_allowed(str(owner), [item.payload])
    manager = ToolContextManager()
    restored = await manager.get_list(str(owner), "news-session", "news_articles", store)
    assert restored is not None and restored.items[0]["id"] == item.id
    detail = await get_news_article_tool.ainvoke({"reference": encode_ref(ref), "runtime": runtime})
    assert isinstance(detail, UnifiedToolOutput)
    assert detail.success
    assert FRENCH in str(detail.structured_data["content"])
    assert detail.structured_data["next_offset"] is None
    async with AsyncSession(async_engine) as db:
        assert await db.scalar(select(func.count()).select_from(NewsJob)) == before
        assert await db.scalar(select(func.count()).select_from(NewsArticleState)) == 0
        await db.execute(delete(NewsSubscription).where(NewsSubscription.id == subscription))
        await db.commit()
    assert not await news_context_read_allowed(str(owner), [item.payload])

    assert await manager.get_list(str(owner), "news-session", "news_articles", store) is None
    assert (
        await manager.get_current_item(str(owner), "news-session", "news_articles", store) is None
    )
    assert not (await read_article(context, encode_ref(ref), 0)).success
    monkeypatch.setattr(settings, "news_enabled", False)
    closed = await search_news_tool.ainvoke({"request": {}, "runtime": runtime})
    assert isinstance(closed, UnifiedToolOutput) and not closed.success


async def test_corrupt_evidence_is_a_typed_failure_never_unavailable_success(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(NewsArticleRevision)
            .where(NewsArticleRevision.id == ref.revision_id)
            .values(content_encrypted="damaged-encrypted-evidence")
        )
        await db.commit()
    result = await read_article(NewsReadContext(owner, "fr"), encode_ref(ref), 0)
    assert not result.success and result.error_code == ToolErrorCode.INTERNAL_ERROR.value
    assert "damaged-encrypted-evidence" not in result.model_dump_json()


async def test_locale_owner_and_capability_are_live_and_no_translation_is_started(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    ref, _, _ = await commit_original(async_engine, owner)
    context = NewsReadContext(owner, "fr")
    result = await search_articles(context, NewsQuery())
    item = next(iter(result.registry_updates.values()))
    assert item.payload["title"] is None
    assert not await news_context_read_allowed(str(stranger), [item.payload])
    detail = await read_article(context, encode_ref(ref), 0)
    assert detail.success and detail.structured_data["content"] is None
    assert detail.structured_data["body_status"] == "not_requested"
    assert not (await read_article(NewsReadContext(stranger, "fr"), encode_ref(ref), 0)).success
    async with AsyncSession(async_engine) as db:
        assert await db.scalar(select(func.count()).select_from(NewsJob)) == 0
        await db.execute(update(User).where(User.id == owner).values(language="de"))
        await db.commit()
    assert not await news_context_read_allowed(str(owner), [item.payload])
    stale = await read_article(context, encode_ref(ref), 0)
    assert not stale.success and stale.error_code == ToolErrorCode.STALE_STATE.value
    monkeypatch.setattr(settings, "news_enabled", False)
    assert not (await search_articles(NewsReadContext(owner, "de"), NewsQuery())).success


async def test_context_authority_is_a_set_read_not_one_query_per_reference(
    db_session: AsyncSession,
) -> None:
    from src.domains.news.sources_service import NewsSourcesService

    owner = await person(db_session)
    source = candidate()
    subscription = await NewsSourcesService(db_session).subscribe_source(
        owner.id, source, command_id=uuid4()
    )
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(subscription.source_id, now=NOW)
    assert claim is not None
    feed = replace(
        source.feed, items=tuple(replace(source.feed.items[0], identity=str(i)) for i in range(40))
    )
    receipt = await repo.apply_article_batch(claim, feed, fetched_at=NOW)
    refs = tuple(
        NewsContentRef(article_id=ref.article_id, revision_id=ref.revision_id)
        for ref in receipt.revisions
    )
    statements: list[str] = []

    def observe(
        connection: Connection,
        cursor: object,
        statement: str,
        parameters: object,
        context: ExecutionContext | None,
        executemany: bool,
    ) -> None:
        statements.append(statement)

    connection = (await db_session.connection()).sync_connection
    event.listen(connection, "before_cursor_execute", observe)
    try:
        await require_references(db_session, NewsReadContext(owner.id, owner.language), refs)
    finally:
        event.remove(connection, "before_cursor_execute", observe)
    assert len(refs) == 40
    assert len(statements) == 3


async def test_retained_copy_has_its_own_authority_and_a_stale_head_is_not_substituted(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.domains.agents.news.references import decode_ref

    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    ref, subscription, _ = await commit_original(async_engine, owner)
    assert ref.article_id is not None and ref.revision_id is not None
    context = NewsReadContext(owner, "fr")
    await ensure_translation(context, ref, part=TranslationPart.BODY, command_id=uuid4())
    async with AsyncSession(async_engine) as db:
        saved = await NewsLibrary(db).save_article(
            owner, NewsArticleRef(ref.article_id, ref.revision_id)
        )
        saved_id = saved.id
        await db.execute(
            update(NewsArticle)
            .where(NewsArticle.id == ref.article_id)
            .values(current_revision_id=None)
        )
        await db.commit()
    assert not (await read_article(context, encode_ref(ref), 0)).success
    page = await search_articles(context, NewsQuery(surface="saved"))
    item = next(iter(page.registry_updates.values()))
    assert decode_ref(item.id).saved_id == saved_id
    async with AsyncSession(async_engine) as db:
        await db.execute(delete(NewsSubscription).where(NewsSubscription.id == subscription))
        await db.commit()
    assert await news_context_read_allowed(str(owner), [item.payload])
    assert (await read_article(context, item.id, 0)).structured_data["content"] == FRENCH
    async with AsyncSession(async_engine) as db:
        await NewsLibrary(db).delete_saved(owner, saved_id)
        await db.commit()
    assert not await news_context_read_allowed(str(owner), [item.payload])
