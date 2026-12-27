"""The feed's News and health on real PostgreSQL (ADR-422)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.local_day import local_midnight, local_today
from src.domains.feed.preferences import FeedPreferences
from src.domains.feed.schemas import FeedTarget
from src.domains.feed.sources import news
from src.domains.feed.sources.base import source_context
from src.domains.feed.sources.health import HealthSource
from src.domains.feed.sources.news import NewsSource
from src.domains.health_metrics.models import HealthSample
from src.domains.news.categories import NewsCategory
from src.domains.news.labels.automatic import file_label
from src.domains.news.labels.verdict import LabelVerdict
from src.domains.news.models import NewsPreferences
from src.domains.news.translation.evidence import PREVIEW_BLOCK
from src.domains.news.translation.schemas import NewsFigureMark
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.feed.conftest import SessionFactory, context_for
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import NOW, person

pytestmark = pytest.mark.integration


def _same_session(db: AsyncSession) -> Callable[[], AbstractAsyncContextManager[AsyncSession]]:
    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield db

    return session


async def _reader(db: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> User:
    monkeypatch.setattr(settings, "news_enabled", True)
    for door in ("news_snapshot", "get_db_context"):
        monkeypatch.setattr(news, door, _same_session(db))
    owner = await person(db)
    owner.language = "fr"
    await db.flush()
    return owner


async def test_news_cards_are_the_readable_articles_of_the_window(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    ctx = source_context(owner, FeedPreferences(), NOW)
    assert not await NewsSource().available(ctx)  # follows no source yet

    readable, _ = await projected(db_session, owner.id, 0, "Lisible")
    await projected(db_session, owner.id, 1, None)  # still awaiting its translation
    await projected(db_session, owner.id, 2, "Trop ancien", observed_at=NOW - timedelta(days=30))

    assert await NewsSource().available(ctx)
    result = await NewsSource().read(ctx, None)

    # An undated article is placed by its first observation: inside the window, it is a card.
    assert [card.title for card in result.cards] == ["Lisible"]
    assert result.total == 1
    card = result.cards[0]
    assert card.excerpt == "Un compte rendu disponible."
    # The card opens the article in News as News names it: the article at its revision
    # (measured 2026-12-16: the article alone opened News' « no longer available » page).
    assert card.target == FeedTarget(
        type="news_article",
        params={"article_id": str(readable.article_id), "revision_id": str(readable.revision_id)},
    )
    assert card.illustration is not None and card.illustration.type == "news"


async def test_a_card_says_that_a_figure_of_its_words_is_in_doubt(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    doubt = NewsFigureMark(block_id=PREVIEW_BLOCK, original="千二百の測定")
    await projected(db_session, owner.id, 0, "Climat", marks=(doubt,))
    await projected(db_session, owner.id, 1, "Marché")
    ctx = source_context(owner, FeedPreferences(), NOW)

    cards = (await NewsSource().read(ctx, None)).cards

    assert {card.title: card.facts[0].values.get("figures_to_check") for card in cards} == {
        "Climat": True,
        "Marché": None,
    }


async def test_favourite_categories_narrow_the_news_while_categories_are_on(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _reader(db_session, monkeypatch)
    for index, title, category in (
        (0, "Match", NewsCategory.SPORT),
        (1, "Budget", NewsCategory.POLITICS),
    ):
        ref, _ = await projected(db_session, owner.id, index, title)
        await file_label(db_session, owner.id, ref.revision_id, LabelVerdict((category,), False))
    ctx = source_context(owner, FeedPreferences(), NOW)

    # No favourite: every article of the person's sources, never nothing.
    assert {card.title for card in (await NewsSource().read(ctx, None)).cards} == {
        "Match",
        "Budget",
    }

    db_session.add(NewsPreferences(user_id=owner.id, favourite_categories=["sport"], version=1))
    await db_session.flush()
    narrowed = await NewsSource().read(ctx, None)
    assert [card.title for card in narrowed.cards] == ["Match"]
    assert narrowed.cards[0].facts[0].values["category"] == "sport"

    await db_session.execute(
        update(NewsPreferences)
        .where(NewsPreferences.user_id == owner.id)
        .values(categories_enabled=False)
    )
    assert {card.title for card in (await NewsSource().read(ctx, None)).cards} == {
        "Match",
        "Budget",
    }


async def test_a_health_card_is_a_completed_day_on_the_persons_wall(
    sessions: SessionFactory, async_engine: Any, committed_user_ids: list[UUID]
) -> None:
    # Far from UTC: the person's day is not the server's.
    zone = ZoneInfo("Pacific/Auckland")
    owner = await commit_owner(async_engine, committed_user_ids)
    async with sessions() as db:
        await db.execute(update(User).where(User.id == owner).values(timezone=zone.key))
    now = datetime.now(UTC)
    today = local_today(now, zone)

    async def counted(day_back: int, kind: str, hour: int, value: int) -> None:
        start = local_midnight(today - timedelta(days=day_back), zone) + timedelta(hours=hour)
        async with sessions() as db:
            db.add(
                HealthSample(
                    user_id=owner,
                    kind=kind,
                    date_start=start,
                    date_end=start + timedelta(minutes=1),
                    value=value,
                )
            )

    ctx = await context_for(sessions, owner, now)
    assert not await HealthSource().available(ctx)  # nothing ever received

    await counted(0, "steps", 1, 500)  # today: not over, never a card
    await counted(2, "steps", 9, 6000)
    await counted(2, "heart_rate", 9, 70)
    await counted(3, "steps", 9, 4000)
    await counted(4, "heart_rate", 9, 60)  # a day with a heart rate alone is a day

    assert await HealthSource().available(ctx)
    result = await HealthSource().read(ctx, None)

    days = [today - timedelta(days=back) for back in (2, 3, 4)]
    assert [card.item_key for card in result.cards] == [f"day:{day.isoformat()}" for day in days]
    assert result.total == 3
    facts = result.cards[0].facts[0].values
    assert facts == {
        "date": days[0].isoformat(),
        "steps": 6000,
        "heart_rate": 70.0,
        "steps_vs_previous_pct": 50,
    }
    assert result.cards[2].facts[0].values["steps"] is None
    illustration = result.cards[0].illustration
    assert illustration is not None and illustration.data["focus"] == days[0].isoformat()
