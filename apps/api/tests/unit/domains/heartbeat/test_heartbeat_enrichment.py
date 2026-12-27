"""Tests for heartbeat interest enrichment (ADR-135, ADR-407).

Bench 2026-07-18 proved the chain end-to-end (Perplexity -> "The Backrooms
(Kane Parsons)" -> concrete notification 2/2). These tests pin the wiring:
facts are fetched only for interest-centered heartbeats, they are dated
ARTICLES the person was not told yet (no model is called), links are
appended, the stories are handed on to be remembered, and every failure
path falls open to the plain draft.
"""

import uuid
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.config import settings
from src.domains.heartbeat.proactive_task import HeartbeatProactiveTask
from src.domains.interests.services.content_sources.base import StoryRequest
from src.domains.interests.services.content_sources.story_finder import (
    SearchOutcome,
    StorySearch,
)
from src.domains.interests.stories import InterestStory, interest_story, story_keys


def _story(slug: str) -> InterestStory:
    found_at = datetime(2026, 9, 28, 9, 0, tzinfo=UTC)
    story = interest_story(
        url=f"https://example.org/{slug}",
        title=f"Headline about {slug}",
        summary="What it reports.",
        outlet="Example Daily",
        published_at=found_at,
        found_at=found_at,
    )
    assert story is not None
    return story


class _Finder:
    """The story search at its seam: it answers what it was given, and is closed."""

    def __init__(self, search: StorySearch) -> None:
        self._search = search
        self.requests: list[StoryRequest] = []
        self.closed = False

    async def find(self, request: StoryRequest) -> StorySearch:
        self.requests.append(request)
        return self._search

    async def close(self) -> None:
        self.closed = True


def _target(topic: str | None) -> MagicMock:
    target = MagicMock()
    target.context.sms = None
    target.decision.message_draft = "vague draft"
    target.decision.reason = "r"
    target.decision.priority = "low"
    target.decision.sources_used = ["USER_INTERESTS"]
    target.decision.interest_topic = topic
    target.decision_tokens_in = 10
    target.decision_tokens_out = 5
    target.decision_tokens_cache = 0
    target.decision_tokens_cache_write = 0
    target.billing_records = ()
    # Written in one call, as without the work (a worked message carries its text).
    target.prepared_message = None
    return target


@pytest.mark.unit
class TestEnrichment:
    async def test_facts_injected_and_links_appended(self) -> None:
        task = HeartbeatProactiveTask()
        with (
            patch(
                "src.domains.heartbeat.proactive_task.generate_heartbeat_message",
                new=AsyncMock(return_value=("msg with The Backrooms", 20, 10, 0, 0, ())),
            ) as gen_msg,
            patch.object(
                task,
                "_fetch_interest_facts",
                new=AsyncMock(return_value=("FACTS...", ["https://a24.com/x"], ["k1", "k2"])),
            ),
            patch.object(task, "_get_user_personality", new=AsyncMock(return_value=None)),
        ):
            result = await task.generate_content(uuid.uuid4(), _target("Cinéma A24"), "fr")

        assert result.success
        assert "a24.com" in (result.content or "")
        assert result.metadata["interest_topic"] == "Cinéma A24"
        assert gen_msg.await_args.kwargs["facts_block"] == "FACTS..."
        # What the facts came from travels on, to be remembered as told.
        assert result.metadata["story_keys"] == ["k1", "k2"]
        # decision + message: the enrichment calls no model
        assert result.tokens_in == 10 + 20
        assert result.tokens_out == 5 + 10

    @pytest.mark.parametrize("message", ["", " \n"])
    async def test_links_alone_are_no_notification(self, message: str) -> None:
        """The model wrote nothing: its sources under an empty message told the person
        that something had been found, and never what."""
        task = HeartbeatProactiveTask()
        with (
            patch(
                "src.domains.heartbeat.proactive_task.generate_heartbeat_message",
                new=AsyncMock(return_value=(message, 20, 10, 0, 0, ())),
            ),
            patch.object(
                task,
                "_fetch_interest_facts",
                new=AsyncMock(return_value=("FACTS...", ["https://a24.com/x"], ["k1"])),
            ),
            patch.object(task, "_get_user_personality", new=AsyncMock(return_value=None)),
        ):
            result = await task.generate_content(uuid.uuid4(), _target("Cinéma A24"), "fr")

        assert not result.success
        assert "a24.com" not in (result.content or "")
        # What it cost is billed all the same.
        assert result.tokens_in == 10 + 20

    async def test_enrichment_failure_falls_open(self) -> None:
        task = HeartbeatProactiveTask()
        with (
            patch(
                "src.domains.heartbeat.proactive_task.generate_heartbeat_message",
                new=AsyncMock(return_value=("plain msg", 20, 10, 0, 0, ())),
            ) as gen_msg,
            patch.object(task, "_fetch_interest_facts", new=AsyncMock(return_value=None)),
            patch.object(task, "_get_user_personality", new=AsyncMock(return_value=None)),
        ):
            result = await task.generate_content(uuid.uuid4(), _target("Cinéma A24"), "fr")

        assert result.success
        assert result.content == "plain msg"
        assert gen_msg.await_args.kwargs["facts_block"] is None

    async def test_the_fetch_is_bounded_by_its_own_setting(self) -> None:
        """A search of the person's sources calls no model: no slot lifts its bound."""
        seen: list[float] = []

        async def bound(work: Any, timeout: float) -> Any:
            seen.append(timeout)
            work.close()
            raise TimeoutError

        task = HeartbeatProactiveTask()
        with (
            patch.object(
                task,
                "_resolve_interest_for_enrichment",
                new=AsyncMock(return_value=(None, frozenset())),
            ),
            patch("src.domains.heartbeat.proactive_task.asyncio.wait_for", new=bound),
        ):
            assert await task._fetch_interest_facts(uuid.uuid4(), "Cinéma A24", "fr") is None

        assert seen == [settings.heartbeat_enrichment_timeout_seconds]

    async def test_no_topic_means_no_enrichment_call(self) -> None:
        task = HeartbeatProactiveTask()
        with (
            patch(
                "src.domains.heartbeat.proactive_task.generate_heartbeat_message",
                new=AsyncMock(return_value=("plain msg", 20, 10, 0, 0, ())),
            ),
            patch.object(task, "_fetch_interest_facts", new=AsyncMock()) as fetch,
            patch.object(task, "_get_user_personality", new=AsyncMock(return_value=None)),
        ):
            result = await task.generate_content(uuid.uuid4(), _target(None), "fr")

        fetch.assert_not_awaited()
        assert result.metadata["interest_topic"] is None

    async def test_sms_in_view_does_not_withhold_the_enrichment(self) -> None:
        """An SMS in the context is personal data like a mail (ADR-357 amendment
        2026-10-23): the interest-centred heartbeat is enriched and keeps its topic."""
        task = HeartbeatProactiveTask()
        target = _target("Cinéma A24")
        target.context.sms = MagicMock()
        with (
            patch(
                "src.domains.heartbeat.proactive_task.generate_heartbeat_message",
                new=AsyncMock(return_value=("msg", 20, 10, 0, 0, ())),
            ),
            patch.object(task, "_fetch_interest_facts", new=AsyncMock(return_value=None)) as fetch,
            patch.object(task, "_get_user_personality", new=AsyncMock(return_value=None)),
        ):
            result = await task.generate_content(uuid.uuid4(), target, "fr")

        fetch.assert_awaited_once()
        assert result.metadata["interest_topic"] == "Cinéma A24"

    async def test_the_facts_are_the_stories_left_to_tell_and_no_more_than_the_links_show(
        self,
    ) -> None:
        """Symmetry with the interest flow: the search leaves out what the person
        was told, and what the message may cite is what its links will show and
        what is then remembered (ADR-135, ADR-407)."""
        task = HeartbeatProactiveTask()
        interest_id = uuid.uuid4()
        told = frozenset({"a" * 40})
        found = tuple(_story(f"s{k}") for k in range(settings.interest_sources_max_links + 2))
        finder = _Finder(StorySearch(SearchOutcome.FOUND, stories=found, source="brave"))

        with (
            patch(
                "src.domains.interests.services.content_sources.story_finder.InterestStoryFinder",
                return_value=finder,
            ),
            patch.object(
                task,
                "_resolve_interest_for_enrichment",
                new=AsyncMock(return_value=(interest_id, told)),
            ),
        ):
            result = await task._fetch_interest_facts(uuid.uuid4(), "Cinéma A24", "fr")

        assert result is not None
        facts, citations, keys = result
        shown = found[: settings.interest_sources_max_links]
        assert citations == [story.url for story in shown]
        assert keys == story_keys(shown)
        assert all(story.title in facts for story in shown)
        assert found[-1].title not in facts
        [request] = finder.requests
        assert request.told_keys == told and request.interest_id == str(interest_id)
        assert (request.topic, request.user_language) == ("Cinéma A24", "fr")
        assert finder.closed

    @pytest.mark.parametrize(
        ("outcome", "counted"),
        [
            (SearchOutcome.NO_SOURCE, "empty"),
            (SearchOutcome.NOTHING_NEW, "empty"),
            # Sources that could not answer, or tell, are an outage — never « nothing ».
            (SearchOutcome.UNAVAILABLE, "error"),
        ],
    )
    async def test_no_story_means_no_facts_never_a_text_made_up(
        self, outcome: SearchOutcome, counted: str
    ) -> None:
        """A person no search source serves gets the plain draft, not a model's prose
        presented as facts."""
        task = HeartbeatProactiveTask()
        finder = _Finder(StorySearch(outcome))
        metric = MagicMock()
        with (
            patch(
                "src.domains.interests.services.content_sources.story_finder.InterestStoryFinder",
                return_value=finder,
            ),
            patch.object(
                task,
                "_resolve_interest_for_enrichment",
                new=AsyncMock(return_value=(None, frozenset())),
            ),
            patch("src.domains.heartbeat.proactive_task.heartbeat_enrichment_total", metric),
        ):
            assert await task._fetch_interest_facts(uuid.uuid4(), "Cinéma A24", "fr") is None
        assert finder.closed
        metric.labels.assert_called_once_with(outcome=counted)

    async def test_facts_without_citations_appends_no_links(self) -> None:
        task = HeartbeatProactiveTask()
        with (
            patch(
                "src.domains.heartbeat.proactive_task.generate_heartbeat_message",
                new=AsyncMock(return_value=("msg", 20, 10, 0, 0, ())),
            ),
            patch.object(
                task,
                "_fetch_interest_facts",
                new=AsyncMock(return_value=("FACTS...", [], [])),
            ),
            patch.object(task, "_get_user_personality", new=AsyncMock(return_value=None)),
        ):
            result = await task.generate_content(uuid.uuid4(), _target("Cinéma A24"), "fr")

        assert result.content == "msg"


@pytest.mark.unit
class TestWhatWasToldIsReadLikeTheInterestFlow:
    """Both flows read the told stories over ONE memory (ADR-407).

    A memory of its own, shorter than the interest flow's, would let the heartbeat
    tell again a story a notification had told.
    """

    async def test_the_told_stories_are_read_from_the_shared_memory_start(self) -> None:
        user_id, interest_id = uuid.uuid4(), uuid.uuid4()
        memory_start = datetime(2026, 8, 1, 0, 0, tzinfo=UTC)
        asked: dict[str, Any] = {}

        class Ledger:
            def __init__(self, db: Any) -> None:
                self._db = db

            async def get_told_story_keys(self, user: Any, *, since: datetime) -> frozenset[str]:
                asked["user"], asked["since"] = user, since
                return frozenset({"k1"})

        class Interests:
            def __init__(self, db: Any) -> None:
                self._db = db

            async def get_by_user_and_topic_ci(self, user: Any, topic: str) -> Any:
                return MagicMock(id=interest_id)

        session = MagicMock()
        session.__aenter__ = AsyncMock(return_value=object())
        session.__aexit__ = AsyncMock(return_value=False)
        with (
            patch("src.domains.heartbeat.proactive_task.get_db_context", return_value=session),
            patch(
                "src.domains.interests.notification_repository.InterestNotificationRepository",
                Ledger,
            ),
            patch("src.domains.interests.repository.InterestRepository", Interests),
            patch(
                "src.domains.interests.services.content_sources.story_finder.told_memory_start",
                return_value=memory_start,
            ) as door,
        ):
            resolved = await HeartbeatProactiveTask()._resolve_interest_for_enrichment(
                user_id, "Cinéma A24"
            )

        assert resolved == (interest_id, frozenset({"k1"}))
        assert (asked["user"], asked["since"]) == (user_id, memory_start)
        assert door.call_count == 1


@pytest.mark.unit
class TestEnrichmentMetrics:
    """Observability parity with ADR-131: the fail-open rate must be visible."""

    def test_metric_exists_with_outcome_label(self) -> None:
        from src.infrastructure.observability.metrics_registry import (
            heartbeat_enrichment_total,
        )

        # Counter is labelled by outcome so the fail-open rate is measurable.
        heartbeat_enrichment_total.labels(outcome="success")
        heartbeat_enrichment_total.labels(outcome="empty")
        heartbeat_enrichment_total.labels(outcome="error")
        heartbeat_enrichment_total.labels(outcome="disabled")


@pytest.mark.unit
class TestAFailedMessageHandsBackWhatWasSpent:
    """The decision was paid for before the message failed.

    ``generate_heartbeat_message`` raises on a provider error, and the runner
    bills a sweep only from the result it gets back: the exception used to take
    the decision's tokens with it (ADR-272). The enrichment spends nothing: it
    reads the person's own search sources (ADR-407).
    """

    async def test_the_failure_carries_what_the_decision_cost(self) -> None:
        task = HeartbeatProactiveTask()
        with (
            patch(
                "src.domains.heartbeat.proactive_task.generate_heartbeat_message",
                new=AsyncMock(side_effect=RuntimeError("provider down")),
            ),
            patch.object(
                task,
                "_fetch_interest_facts",
                new=AsyncMock(return_value=("FACTS...", [], [])),
            ),
            patch.object(task, "_get_user_personality", new=AsyncMock(return_value=None)),
        ):
            result = await task.generate_content(uuid.uuid4(), _target("Cinéma A24"), "fr")

        assert not result.success
        assert (result.tokens_in, result.tokens_out) == (10, 5)
        assert result.model_name
