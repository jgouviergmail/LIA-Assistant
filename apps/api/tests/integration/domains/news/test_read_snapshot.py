"""Concurrent topic edits cannot mix selection rules and counts; external waits hold no SQL lease."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.schemas import NewsStoredContent, NewsTopicRules
from src.domains.news.snapshot import news_snapshot
from src.domains.news.topics import NewsTopicsService
from src.domains.news.translation.schemas import NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import NOW
from tests.integration.domains.news.test_translation_jobs import article

pytestmark = pytest.mark.integration


async def test_rules_and_rows_remain_one_snapshot_through_a_concurrent_topic_edit(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as writer:
        for index, title in enumerate(("Solaire un", "Solaire deux", "Éolien")):
            await projected(writer, owner, index, title)
        topic = await NewsTopicsService(writer).save_topic(
            owner, NewsTopicRules(label="Science", include=("solaire",)), expected_version=0
        )
        identity = topic.id
        await writer.commit()
    query = NewsQuery(topic_ids=(identity,), limit=1)
    async with news_snapshot() as reader:
        first = await read_news_page(reader, owner, query, language="fr", now=NOW)
        async with AsyncSession(async_engine) as writer:
            await NewsTopicsService(writer).save_topic(
                owner,
                NewsTopicRules(label="Science", include=("éolien",)),
                topic_id=identity,
                expected_version=1,
            )
            await writer.commit()
        continuing = await read_news_page(
            reader,
            owner,
            query.model_copy(update={"cursor": first.next_cursor}),
            language="fr",
            now=NOW,
        )
        assert first.total == continuing.total == 2
        assert first.items[0].id != continuing.items[0].id
    async with news_snapshot() as reader:
        current = await read_news_page(reader, owner, query, language="fr", now=NOW)
        assert current.total == 1 and current.items[0].title == "Éolien"
        with pytest.raises(BaseAPIException) as error:
            await read_news_page(
                reader,
                owner,
                query.model_copy(update={"cursor": first.next_cursor}),
                language="fr",
                now=NOW,
            )
        assert error.value.status_code == 409


async def test_explicit_body_acquisition_releases_its_authorization_transaction(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    ref = await article(async_engine, owner)
    monkeypatch.setattr(settings, "news_enabled", True)
    entered, finish = asyncio.Event(), asyncio.Event()

    async def blocked_read(source: NewsStoredContent) -> NewsStoredContent:
        entered.set()
        await finish.wait()
        return source

    monkeypatch.setattr("src.domains.news.translation.service.acquire_body", blocked_read)
    task = asyncio.create_task(
        ensure_translation(
            NewsReadContext(owner=owner, language="fr"),
            ref,
            part=TranslationPart.BODY,
            command_id=uuid4(),
        )
    )
    signal = asyncio.create_task(entered.wait())
    try:
        completed, _ = await asyncio.wait(
            (task, signal), timeout=10, return_when=asyncio.FIRST_COMPLETED
        )
        if task in completed:
            await task
        assert signal in completed
        async with AsyncSession(async_engine) as observer:
            held = await observer.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND state='idle in transaction'"
                )
            )
            assert held == 0
    finally:
        task.cancel()
        signal.cancel()
        await asyncio.gather(task, signal, return_exceptions=True)
