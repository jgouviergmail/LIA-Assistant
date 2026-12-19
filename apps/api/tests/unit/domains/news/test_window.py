"""A WINDOW of the person's News: what the feed and the heartbeat both read.

The selection is the person's, not the reader's: their favourite categories narrow it
when they chose some and their categories are switched on, words READY to be read. A
category switch asked with no favourite matches nothing (``query_filters``), so each
reader re-writing that condition is how one of them ends up telling nothing at all — it
is written once, here. The statement itself is proven on PostgreSQL through the feed
(``tests/integration/domains/feed/test_news_and_health_sources.py``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from src.domains.news import window
from src.domains.news.categories import NewsCategory
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.window import read_window

pytestmark = pytest.mark.unit

OWNER = uuid4()
NOW = datetime(2026, 12, 15, 20, 0, tzinfo=UTC)
SINCE = NOW - timedelta(hours=24)


@pytest.fixture
def page(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The page's door and the stored choices doubled; the query built is what is read."""
    held: dict[str, Any] = {"row": None, "asked": []}

    class _Repository:
        def __init__(self, _db: object) -> None:
            pass

        async def read(self, _owner: object) -> object:
            return held["row"]

    async def read_news_page(_db: object, owner: object, query: NewsQuery, **asked: Any) -> str:
        held["asked"].append((owner, query, asked))
        return "the page"

    monkeypatch.setattr(window, "NewsPreferencesRepository", _Repository)
    monkeypatch.setattr(window, "read_news_page", read_news_page)
    return held


def _choices(*, categories_enabled: bool, favourites: list[str]) -> SimpleNamespace:
    return SimpleNamespace(
        enabled=True,
        frequency_minutes=60,
        digest_enabled=False,
        topics_enabled=False,
        grouping_enabled=False,
        categories_enabled=categories_enabled,
        curation_enabled=False,
        favourite_categories=favourites,
        version=1,
        topics_max=None,
        retention_days=None,
        tombstone_days=None,
        sweep_seconds=None,
        account_daily_eur=None,
    )


async def _read(**overrides: Any) -> None:
    asked: dict[str, Any] = {"language": "fr", "now": NOW, "since": SINCE, "limit": 5, **overrides}
    # The door hands back the page's own answer, untouched.
    assert await read_window(object(), OWNER, **asked) == "the page"  # type: ignore[arg-type]


class TestThePersonsOwnSelection:
    async def test_their_favourite_categories_narrow_it_while_categories_are_on(
        self, page: dict[str, Any]
    ) -> None:
        category = next(iter(NewsCategory)).value
        page["row"] = _choices(categories_enabled=True, favourites=[category])

        await _read()

        ((owner, query, asked),) = page["asked"]
        assert owner == OWNER
        assert query.my_categories is True
        assert asked == {"language": "fr", "now": NOW, "since": SINCE}

    @pytest.mark.parametrize(
        ("categories_enabled", "has_favourite"),
        [(True, False), (False, True), (False, False)],
        ids=["no favourite", "categories off", "neither"],
    )
    async def test_otherwise_every_article_of_their_sources(
        self, page: dict[str, Any], categories_enabled: bool, has_favourite: bool
    ) -> None:
        """A category switch asked with no favourite matches nothing: never asked."""
        chosen = [next(iter(NewsCategory)).value] if has_favourite else []
        page["row"] = _choices(categories_enabled=categories_enabled, favourites=chosen)

        await _read()

        ((_owner, query, _asked),) = page["asked"]
        assert query.my_categories is False

    async def test_a_person_who_never_chose_reads_every_article(self, page: dict[str, Any]) -> None:
        await _read()

        ((_owner, query, _asked),) = page["asked"]
        assert query.my_categories is False


class TestWhatAWindowReads:
    async def test_words_ready_to_be_read_and_the_readers_own_bound(
        self, page: dict[str, Any]
    ) -> None:
        await _read(limit=3)

        ((_owner, query, _asked),) = page["asked"]
        assert (query.translation, query.limit, query.read, query.surface) == (
            "ready",
            3,
            "all",
            "feed",
        )

    async def test_a_reader_may_keep_to_what_is_still_unread(self, page: dict[str, Any]) -> None:
        await _read(unread_only=True)

        ((_owner, query, _asked),) = page["asked"]
        assert query.read == "unread"
