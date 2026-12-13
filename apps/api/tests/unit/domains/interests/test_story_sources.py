"""The three places an interest's stories are searched (ADR-407).

Each source is exercised at its client's seam: whom it applies to, what it asks its
service, what it answers — and that a service that cannot answer RAISES rather than
reading as « nothing found ».
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.core.config import settings
from src.domains.connectors.instance_search import WebLink
from src.domains.connectors.models import ConnectorType
from src.domains.interests.helpers import ConnectorKeyUnreadable
from src.domains.interests.services.content_sources import base as source_base
from src.domains.interests.services.content_sources import brave_source, perplexity_source
from src.domains.interests.services.content_sources import searxng_source as instance_source
from src.domains.interests.services.content_sources.base import ConnectorKeys, recency_covering
from src.domains.interests.services.content_sources.brave_source import BraveSearchContentSource
from src.domains.interests.services.content_sources.perplexity_source import (
    PerplexityContentSource,
)
from src.domains.interests.services.content_sources.searxng_source import SearXNGContentSource
from src.domains.interests.stories import brave_day_range

pytestmark = pytest.mark.unit

NOW = datetime(2026, 9, 28, 9, 0, tzinfo=UTC)
USER = str(uuid4())
BRAVE, PERPLEXITY = ConnectorType.BRAVE_SEARCH, ConnectorType.PERPLEXITY


def _keys(
    monkeypatch: pytest.MonkeyPatch, keys: dict[ConnectorType, str | Exception]
) -> list[tuple[str, ConnectorType]]:
    """The person's own keys, as the connector store answers them; returns every read made."""
    reads: list[tuple[str, ConnectorType]] = []

    async def read(user_id: str, connector: ConnectorType) -> str | None:
        reads.append((user_id, connector))
        found = keys.get(connector)
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(source_base, "read_connector_api_key", read)
    return reads


class TestTheKeysOfOneSearch:
    """A search reads each of the person's keys once, and never reads a failure as none."""

    async def test_every_source_of_a_search_shares_one_read_of_each_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reads = _keys(monkeypatch, {BRAVE: "key"})
        keys = ConnectorKeys()
        sources = [
            BraveSearchContentSource(keys),
            PerplexityContentSource(keys),
            SearXNGContentSource(keys),
        ]

        for source in (*sources, *sources):
            await source.applies(USER)

        assert sorted(reads) == sorted([(USER, BRAVE), (USER, PERPLEXITY)])

    async def test_each_person_has_their_own_keys(self, monkeypatch: pytest.MonkeyPatch) -> None:
        reads = _keys(monkeypatch, {BRAVE: "key"})
        keys = ConnectorKeys()
        other = str(uuid4())

        await keys.get(USER, BRAVE)
        await keys.get(other, BRAVE)

        assert reads == [(USER, BRAVE), (other, BRAVE)]

    async def test_no_key_is_an_answer_kept_like_a_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reads = _keys(monkeypatch, {})
        keys = ConnectorKeys()

        assert await keys.get(USER, PERPLEXITY) is None
        assert await keys.get(USER, PERPLEXITY) is None
        assert reads == [(USER, PERPLEXITY)]

    async def test_an_unreadable_key_raises_every_time_and_is_never_kept(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reads = _keys(monkeypatch, {BRAVE: ConnectorKeyUnreadable(BRAVE)})
        keys = ConnectorKeys()

        for _ in range(2):
            with pytest.raises(ConnectorKeyUnreadable):
                await keys.get(USER, BRAVE)
        assert reads == [(USER, BRAVE), (USER, BRAVE)]

    async def test_forgotten_keys_are_read_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        reads = _keys(monkeypatch, {BRAVE: "key"})
        keys = ConnectorKeys()

        await keys.get(USER, BRAVE)
        keys.forget()
        await keys.get(USER, BRAVE)

        assert reads == [(USER, BRAVE), (USER, BRAVE)]

    @pytest.mark.parametrize(
        "source",
        [BraveSearchContentSource, PerplexityContentSource, SearXNGContentSource],
    )
    async def test_a_source_whose_key_cannot_be_read_says_so_never_that_it_does_not_apply(
        self, monkeypatch: pytest.MonkeyPatch, source: Any
    ) -> None:
        _keys(monkeypatch, {BRAVE: ConnectorKeyUnreadable(BRAVE), PERPLEXITY: RuntimeError()})

        async def instance_search_available() -> bool:
            return True

        monkeypatch.setattr(instance_source, "instance_search_available", instance_search_available)
        # The instance's search never stands in for a Brave key it could not read.
        with pytest.raises((ConnectorKeyUnreadable, RuntimeError)):
            await source().applies(USER)


class FakeBrave:
    made: list[FakeBrave] = []
    answer: dict[str, Any] | Exception = {}

    def __init__(self, api_key: str, language: str | None = None, user_id: Any = None) -> None:
        self.api_key, self.language, self.user_id = api_key, language, user_id
        self.asked: list[dict[str, Any]] = []
        self.closed = False
        FakeBrave.made.append(self)

    async def search_or_raise(self, **kwargs: Any) -> dict[str, Any]:
        self.asked.append(kwargs)
        if isinstance(FakeBrave.answer, Exception):
            raise FakeBrave.answer
        return FakeBrave.answer

    async def close(self) -> None:
        self.closed = True


class TestBrave:
    @pytest.fixture(autouse=True)
    def _client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        FakeBrave.made, FakeBrave.answer = [], {}
        monkeypatch.setattr(brave_source, "BraveSearchClient", FakeBrave)

    async def test_it_applies_only_to_a_person_with_their_own_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _keys(monkeypatch, {})
        assert not await BraveSearchContentSource().applies(USER)
        assert not await BraveSearchContentSource().applies(None)
        _keys(monkeypatch, {BRAVE: "key"})
        assert await BraveSearchContentSource().applies(USER)

    async def test_it_asks_the_news_of_the_days_a_story_is_worth_telling(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _keys(monkeypatch, {BRAVE: "key"})
        FakeBrave.answer = {
            "results": [
                {
                    "url": "https://example.org/a",
                    "title": "A result",
                    "description": "It reports something.",
                    "page_age": "2026-09-27T10:00:00",
                    "profile": {"name": "Example Daily"},
                }
            ]
        }
        source = BraveSearchContentSource()

        [story] = await source.search("deep sea", user_id=USER, language="fr", found_at=NOW)

        [client] = FakeBrave.made
        assert (client.api_key, client.language, client.user_id) == ("key", "fr", UUID(USER))
        assert client.asked == [
            {
                "query": "deep sea",
                "endpoint": "news",
                "count": settings.interest_story_search_count,
                "freshness": brave_day_range(
                    NOW, timedelta(days=settings.interest_story_max_age_days)
                ),
            }
        ]
        assert (story.title, story.outlet) == ("A result", "Example Daily")

    async def test_a_service_that_cannot_answer_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _keys(monkeypatch, {BRAVE: "key"})
        FakeBrave.answer = ConnectionError("down")
        with pytest.raises(ConnectionError):
            await BraveSearchContentSource().search(
                "deep sea", user_id=USER, language="en", found_at=NOW
            )

    async def test_searching_with_no_key_is_a_failure_not_an_empty_search(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _keys(monkeypatch, {})
        with pytest.raises(LookupError):
            await BraveSearchContentSource().search(
                "deep sea", user_id=USER, language="en", found_at=NOW
            )

    async def test_one_client_serves_a_person_for_the_sweep_and_is_closed_with_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reads = _keys(monkeypatch, {BRAVE: "key"})
        source = BraveSearchContentSource()
        await source.search("a", user_id=USER, language="en", found_at=NOW)
        await source.search("b", user_id=USER, language="en", found_at=NOW)
        [client] = FakeBrave.made
        assert reads == [(USER, BRAVE)]
        await source.close()
        assert client.closed


class FakePerplexity:
    made: list[FakePerplexity] = []
    answer: dict[str, Any] = {}

    def __init__(self, api_key: str, user_id: Any = None) -> None:
        self.api_key, self.user_id = api_key, user_id
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.closed = False
        FakePerplexity.made.append(self)

    async def search(self, query: str, **kwargs: Any) -> dict[str, Any]:
        self.asked.append((query, kwargs))
        return FakePerplexity.answer

    async def close(self) -> None:
        self.closed = True


class TestPerplexity:
    @pytest.fixture(autouse=True)
    def _client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        FakePerplexity.made, FakePerplexity.answer = [], {}
        monkeypatch.setattr(perplexity_source, "PerplexityClient", FakePerplexity)

    async def test_it_applies_only_to_a_person_with_their_own_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _keys(monkeypatch, {})
        assert not await PerplexityContentSource().applies(USER)
        _keys(monkeypatch, {PERPLEXITY: "key"})
        assert await PerplexityContentSource().applies(USER)

    async def test_the_articles_its_answer_rests_on_are_the_stories(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _keys(monkeypatch, {PERPLEXITY: "key"})
        FakePerplexity.answer = {
            "answer": "A synthesis nobody reads here.",
            "search_results": [
                {"url": "https://example.org/a", "title": "First", "date": "2026-09-27"}
            ],
        }
        source = PerplexityContentSource()

        [story] = await source.search("deep sea", user_id=USER, language="en", found_at=NOW)

        [client] = FakePerplexity.made
        assert client.asked == [
            (
                "deep sea",
                {
                    "search_recency_filter": recency_covering(settings.interest_story_max_age_days),
                    "return_citations": True,
                },
            )
        ]
        assert story.title == "First"

    async def test_searching_with_no_key_is_a_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _keys(monkeypatch, {})
        with pytest.raises(LookupError):
            await PerplexityContentSource().search(
                "deep sea", user_id=USER, language="en", found_at=NOW
            )


class TestInstanceSearch:
    @pytest.fixture
    def searches(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        asked: list[dict[str, Any]] = []

        async def search(query: str, **kwargs: Any) -> list[WebLink]:
            asked.append({"query": query, **kwargs})
            return [
                WebLink(
                    title="A result",
                    url="https://example.org/a",
                    snippet="It reports something.",
                    note="3 hours ago · Example Daily",
                ),
                WebLink(title="", url="https://example.org/b", snippet="", note=""),
                WebLink(
                    title="A dated result",
                    url="https://example.org/c",
                    snippet="It reports more.",
                    note="",
                    published="2026-09-27T21:15:00",
                ),
                WebLink(
                    title="A result dated in a way nobody reads",
                    url="https://example.org/d",
                    snippet="",
                    note="",
                    published="last Tuesday",
                ),
            ]

        monkeypatch.setattr(instance_source, "search_instance", search)
        return asked

    async def test_it_serves_only_a_person_with_no_brave_key_on_an_instance_that_searches(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        available = {"value": True}

        async def instance_search_available() -> bool:
            return available["value"]

        monkeypatch.setattr(instance_source, "instance_search_available", instance_search_available)

        _keys(monkeypatch, {})
        assert await SearXNGContentSource().applies(USER)
        available["value"] = False
        assert not await SearXNGContentSource().applies(USER)
        available["value"] = True
        _keys(monkeypatch, {BRAVE: "key"})
        assert not await SearXNGContentSource().applies(USER)  # their own choice wins (ADR-307)

    async def test_it_searches_the_news_and_dates_a_story_by_the_engine_else_when_found(
        self, searches: list[dict[str, Any]]
    ) -> None:
        story, dated, unreadable = await SearXNGContentSource().search(
            "deep sea", user_id=USER, language="fr", found_at=NOW
        )

        assert searches == [
            {
                "query": "deep sea",
                "user_id": UUID(USER),
                "language": "fr",
                "count": settings.interest_story_search_count,
                "recency": recency_covering(settings.interest_story_max_age_days),
                "news": True,
            }
        ]
        # No machine date: the engine's own line travels with the excerpt it dates.
        assert story.published_at == NOW
        assert story.summary == "[3 hours ago · Example Daily] It reports something."
        assert story.outlet == "example.org"
        # A date the engine gave dates the story (read as UTC when it names no zone), so the
        # age a story is worth telling at applies to it; one nobody can read is not guessed.
        assert dated.published_at == datetime(2026, 9, 27, 21, 15, tzinfo=UTC)
        assert unreadable.published_at == NOW
