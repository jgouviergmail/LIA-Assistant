"""The home reads the exact local News corpus, with no collection or model side effect."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.briefing import news_card
from src.domains.briefing.exceptions import ConnectorNotConfiguredError
from src.domains.news.contracts import NewsSourceState
from src.domains.news.job_models import NewsJob
from src.domains.news.models import NewsSource
from src.domains.news.overview import read_news_overview
from src.domains.news.preferences import NewsPreferencesService
from src.domains.news.schemas import NewsPreferencesPatch
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration


async def test_exact_counts_ready_only_rows_and_source_health_share_owned_snapshot(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    stranger = await person(db_session)
    limit = settings.briefing_max_news_items
    for index in range(limit + 4):
        _, sub = await projected(db_session, owner.id, index, f"Titre {index}" if index else None)
        if index == 1:
            source = await db_session.get(NewsSource, sub.source_id)
            assert source is not None
            source.state = NewsSourceState.DEGRADED
        if index == 2:
            sub.paused = True
    await projected(db_session, stranger.id, 100, "OTHER OWNER")
    await NewsPreferencesService(db_session).save_preferences(
        owner.id, NewsPreferencesPatch(enabled=True), expected_version=0
    )
    await db_session.flush()
    jobs = await db_session.scalar(select(func.count()).select_from(NewsJob))
    data = await read_news_overview(db_session, owner.id, language="fr", limit=limit, now=NOW)
    assert data.page.total == data.page.unread == limit + 4
    assert len(data.page.items) == limit and data.page.unsearchable == 1
    assert all(
        item.translation == "ready" and item.title != "OTHER OWNER" for item in data.page.items
    )
    assert data.sources.total == limit + 4
    assert data.sources.paused == 1 and data.sources.unavailable == 1
    assert data.sources.last_success_at == NOW
    assert data.collection == "active"
    assert data.page.next_cursor is None
    assert await db_session.scalar(select(func.count()).select_from(NewsJob)) == jobs
    other_language = await read_news_overview(
        db_session, owner.id, language="zh", limit=limit, now=NOW
    )
    assert other_language.page.language == "zh-CN" and not other_language.page.items
    assert other_language.page.total == limit + 4


async def test_operator_withdrawal_keeps_records_but_no_false_setup_offer(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await person(db_session)

    @asynccontextmanager
    async def snapshot() -> AsyncIterator[AsyncSession]:
        yield db_session

    async def disabled(capability: object) -> bool:
        return False

    monkeypatch.setattr(news_card, "news_snapshot", snapshot)
    monkeypatch.setattr(news_card, "is_capability_enabled", disabled)
    with pytest.raises(ConnectorNotConfiguredError) as absent:
        await news_card.fetch_news(user_id=owner.id, language="fr")
    assert absent.value.error_code == "connector_not_configured"
    await projected(db_session, owner.id, 0, "Record still readable")
    data = await news_card.fetch_news(user_id=owner.id, language="fr")
    assert data.collection == "disabled" and data.page.total == 1
    assert data.page.items[0].title == "Record still readable"


async def test_unconfigured_and_paused_are_distinct_from_empty_or_unavailable(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await person(db_session)

    @asynccontextmanager
    async def snapshot() -> AsyncIterator[AsyncSession]:
        yield db_session

    async def enabled(capability: object) -> bool:
        return True

    monkeypatch.setattr(news_card, "news_snapshot", snapshot)
    monkeypatch.setattr(news_card, "is_capability_enabled", enabled)
    with pytest.raises(ConnectorNotConfiguredError) as absent:
        await news_card.fetch_news(user_id=owner.id, language="fr")
    assert absent.value.error_code == "news_sources_not_configured"
    await projected(db_session, owner.id, 0, None)
    data = await news_card.fetch_news(user_id=owner.id, language="fr")
    assert data.collection == "paused" and data.page.total == 1
    assert not data.page.items and data.page.unsearchable == 1
