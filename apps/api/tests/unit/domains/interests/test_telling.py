"""Preparing what LIA tells about ONE interest (ADR-407): the telling, or why there is none.

The search and the writer stand at their seams; what is pinned is what each outcome
MEANS — whether the interest rests, whether anything is sent, who is billed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.interests import telling as module
from src.domains.interests.models import UserInterest
from src.domains.interests.services.content_sources.base import StoryRequest
from src.domains.interests.services.content_sources.story_finder import SearchOutcome, StorySearch
from src.domains.interests.stories import InterestStory, interest_story
from src.domains.interests.telling import (
    KNOWLEDGE_SOURCE,
    Reader,
    TellingOutcome,
    prepare_telling,
)
from src.domains.interests.writer import WritingBrief, WritingSpend, WrittenTelling

pytestmark = pytest.mark.unit

NOW = datetime(2026, 9, 28, 9, 0, tzinfo=UTC)
EXCHANGES = (Exchange(written_at=None, role="user", text="Thanks, that will do."),)
READER = Reader(
    user_id=uuid4(),
    language="fr",
    timezone="Europe/Madrid",
    personality_instruction="Warm and direct.",
    locality="Lyon",
)


class Conversation:
    """Where the conversation stands, at its seam: what it answers and how often it is read."""

    def __init__(self) -> None:
        self.reads = 0

    async def __call__(self) -> tuple[Exchange, ...]:
        self.reads += 1
        return EXCHANGES


SPEND = WritingSpend(tokens_in=900, tokens_out=60, model_name="writer-model")
TOLD_KEYS = frozenset({"a" * 40})
RECENT = ((NOW - timedelta(days=2), "What was said two days ago."),)


def _story(slug: str) -> InterestStory:
    story = interest_story(
        url=f"https://example.org/{slug}",
        title=f"Headline about {slug}",
        summary="",
        outlet="Example Daily",
        published_at=NOW - timedelta(hours=2),
        found_at=NOW,
    )
    assert story is not None
    return story


def _interest() -> UserInterest:
    return UserInterest(
        id=uuid4(), user_id=READER.user_id, topic="deep-sea exploration", category="science"
    )


class FakeFinder:
    def __init__(self, search: StorySearch) -> None:
        self._search = search
        self.requests: list[StoryRequest] = []

    async def find(self, request: StoryRequest) -> StorySearch:
        self.requests.append(request)
        return self._search


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The ledger, the writer and the tracker, at their seams."""
    seen: dict[str, Any] = {"briefs": [], "billed": [], "observed": [], "written": None}

    async def told_so_far(reader: Reader, interest_id: Any, now: datetime) -> Any:
        return TOLD_KEYS, RECENT

    async def write(brief: WritingBrief) -> WrittenTelling:
        seen["briefs"].append(brief)
        if isinstance(seen["written"], Exception):
            raise seen["written"]
        return seen["written"]

    async def track(**kwargs: Any) -> str:
        seen["billed"].append(kwargs)
        return "run"

    async def observe(user_id: Any, stories: Any, *, now: datetime) -> None:
        seen["observed"].append((user_id, stories, now))

    monkeypatch.setattr(module, "_told_so_far", told_so_far)
    monkeypatch.setattr(module, "write_telling", write)
    monkeypatch.setattr(module, "observe_story_repeats", observe)
    monkeypatch.setattr(module, "track_proactive_tokens", track)
    monkeypatch.setattr(module, "ambient_run_id", lambda: "run-1")
    return seen


async def test_stories_found_and_written_are_a_telling(world: dict[str, Any]) -> None:
    stories = (_story("a"), _story("b"))
    world["written"] = WrittenTelling(message="Something new.", stories=stories[:1], spend=SPEND)
    finder = FakeFinder(StorySearch(SearchOutcome.FOUND, stories=stories, source="brave"))
    interest = _interest()
    conversation = Conversation()

    preparation = await prepare_telling(
        interest, READER, finder=finder, now=NOW, conversation=conversation
    )

    assert preparation.outcome is TellingOutcome.TOLD
    telling = preparation.telling
    assert telling is not None
    assert (telling.id, telling.message, telling.source) == (interest.id, "Something new.", "brave")
    assert telling.stories == stories[:1] and telling.spend == SPEND
    # A message that is sent is billed by the runner, with its target: not here.
    assert world["billed"] == []
    # The stories the message tells — not the others found — are held against what was told.
    assert world["observed"] == [(READER.user_id, stories[:1], NOW)]
    # The search is asked with what the person was already told, in their words and place.
    [request] = finder.requests
    assert (request.topic, request.user_language, request.locality) == (
        "deep-sea exploration",
        "fr",
        "Lyon",
    )
    assert request.told_keys == TOLD_KEYS and request.now == NOW
    # The writer is shown every story found, its own recent words, and who it writes as.
    [brief] = world["briefs"]
    assert brief.stories == stories and brief.recent_tellings == RECENT
    # And where the conversation stands, so the message does not drop in out of nowhere.
    assert brief.recent_exchanges == EXCHANGES and conversation.reads == 1
    assert (brief.user_timezone, brief.personality_instruction) == (
        "Europe/Madrid",
        "Warm and direct.",
    )


@pytest.mark.parametrize(
    ("search", "reads"),
    [
        (StorySearch(SearchOutcome.NOTHING_NEW), 0),
        (StorySearch(SearchOutcome.UNAVAILABLE), 0),
        (StorySearch(SearchOutcome.NO_SOURCE), 1),
    ],
    ids=["nothing_new", "unavailable", "a_note_from_knowledge_is_written"],
)
async def test_the_conversation_is_read_only_when_a_message_is_written(
    world: dict[str, Any], search: StorySearch, reads: int
) -> None:
    """Reading it is a consultation of the person's words: never one that serves nothing."""
    world["written"] = WrittenTelling(message="", stories=(), spend=SPEND)
    conversation = Conversation()

    await prepare_telling(
        _interest(), READER, finder=FakeFinder(search), now=NOW, conversation=conversation
    )

    assert conversation.reads == reads


async def test_nothing_new_rests_the_interest_and_asks_no_writer(world: dict[str, Any]) -> None:
    finder = FakeFinder(StorySearch(SearchOutcome.NOTHING_NEW))
    preparation = await prepare_telling(_interest(), READER, finder=finder, now=NOW)
    assert preparation.outcome is TellingOutcome.NOTHING_NEW
    assert preparation.outcome.rests_the_interest
    assert preparation.telling is None and world["briefs"] == []


async def test_an_outage_says_nothing_about_the_interest(world: dict[str, Any]) -> None:
    finder = FakeFinder(StorySearch(SearchOutcome.UNAVAILABLE))
    preparation = await prepare_telling(_interest(), READER, finder=finder, now=NOW)
    assert preparation.outcome is TellingOutcome.UNAVAILABLE
    assert not preparation.outcome.rests_the_interest
    assert world["briefs"] == []


async def test_an_abstention_rests_the_interest_and_is_billed_under_the_sweeps_run(
    world: dict[str, Any],
) -> None:
    world["written"] = WrittenTelling(message="", stories=(), spend=SPEND)
    finder = FakeFinder(StorySearch(SearchOutcome.FOUND, stories=(_story("a"),), source="brave"))
    interest = _interest()

    preparation = await prepare_telling(interest, READER, finder=finder, now=NOW)
    assert world["observed"] == []  # nothing is told: there is nothing to hold against it

    assert preparation.outcome is TellingOutcome.NOT_WORTH
    assert preparation.outcome.rests_the_interest and preparation.telling is None
    [bill] = world["billed"]
    assert (bill["user_id"], bill["task_type"], bill["run_id"]) == (
        READER.user_id,
        "interest",
        "run-1",
    )
    assert (bill["tokens_in"], bill["tokens_out"], bill["model_name"]) == (900, 60, "writer-model")
    assert bill["target_id"] == str(interest.id) and bill["source"] == "proactive"


async def test_an_abstention_that_cost_nothing_bills_nothing(world: dict[str, Any]) -> None:
    world["written"] = WrittenTelling(message="", stories=(), spend=WritingSpend())
    finder = FakeFinder(StorySearch(SearchOutcome.FOUND, stories=(_story("a"),), source="brave"))
    await prepare_telling(_interest(), READER, finder=finder, now=NOW)
    assert world["billed"] == []


async def test_a_writing_that_breaks_sends_nothing_and_does_not_rest_the_interest(
    world: dict[str, Any],
) -> None:
    """Never the search results in the message's place (production, 2026-12-02)."""
    world["written"] = TimeoutError("the provider did not answer")
    finder = FakeFinder(StorySearch(SearchOutcome.FOUND, stories=(_story("a"),), source="brave"))

    preparation = await prepare_telling(_interest(), READER, finder=finder, now=NOW)

    assert preparation.outcome is TellingOutcome.FAILED
    assert preparation.telling is None and not preparation.outcome.rests_the_interest


async def test_a_person_no_source_serves_is_told_from_knowledge(world: dict[str, Any]) -> None:
    world["written"] = WrittenTelling(message="How it works.", stories=(), spend=SPEND)
    finder = FakeFinder(StorySearch(SearchOutcome.NO_SOURCE))

    preparation = await prepare_telling(_interest(), READER, finder=finder, now=NOW)

    assert preparation.outcome is TellingOutcome.TOLD
    assert preparation.telling is not None
    assert preparation.telling.source == KNOWLEDGE_SOURCE and preparation.telling.stories == ()
    # The same writer, shown no article.
    assert world["briefs"][0].stories == ()


async def test_a_tracker_that_breaks_never_breaks_the_pass(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(**kwargs: Any) -> str:
        raise RuntimeError("ledger down")

    monkeypatch.setattr(module, "track_proactive_tokens", broken)
    world["written"] = WrittenTelling(message="", stories=(), spend=SPEND)
    finder = FakeFinder(StorySearch(SearchOutcome.FOUND, stories=(_story("a"),), source="brave"))
    preparation = await prepare_telling(_interest(), READER, finder=finder, now=NOW)
    assert preparation.outcome is TellingOutcome.NOT_WORTH


async def test_what_was_told_is_read_as_far_back_as_the_shared_memory_reaches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One reading of how long a told story is remembered: the finder module's."""
    asked: dict[str, Any] = {}

    class Ledger:
        def __init__(self, db: Any) -> None:
            asked["db"] = db

        async def get_told_story_keys(self, user_id: Any, *, since: datetime) -> frozenset[str]:
            asked["since"] = since
            return TOLD_KEYS

        async def get_recent_tellings(self, interest_id: Any, *, limit: int) -> Any:
            asked["limit"] = limit
            return RECENT

    @asynccontextmanager
    async def session() -> AsyncIterator[str]:
        yield "session"

    monkeypatch.setattr(module, "get_db_context", session)
    monkeypatch.setattr(module, "InterestNotificationRepository", Ledger)
    monkeypatch.setattr(module, "told_memory_start", lambda now: now - timedelta(days=123))

    told, recent = await module._told_so_far(READER, uuid4(), NOW)

    assert asked["since"] == NOW - timedelta(days=123)
    assert (told, recent) == (TOLD_KEYS, RECENT)
    assert asked["limit"] == settings.interest_recent_tellings_shown
