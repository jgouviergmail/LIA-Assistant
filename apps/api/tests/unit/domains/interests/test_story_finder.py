"""The search for what is left to tell about an interest (ADR-407).

Fake sources stand at the contract's seam (``applies`` / ``search``): what is pinned is
the finder's own behaviour — which sources it asks, what it leaves out, why it holds
nothing, and what it files in the consultation register.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.connectors.models import ConnectorType
from src.domains.interests.helpers import ConnectorKeyUnreadable
from src.domains.interests.services.content_sources import base as source_base
from src.domains.interests.services.content_sources import searxng_source as instance_source
from src.domains.interests.services.content_sources import story_finder as module
from src.domains.interests.services.content_sources.base import StoryRequest, recency_covering
from src.domains.interests.services.content_sources.story_finder import (
    InterestStoryFinder,
    SearchOutcome,
    told_memory_start,
)
from src.domains.interests.stories import InterestStory, interest_story, story_keys
from src.domains.interests.telling import KNOWLEDGE_SOURCE
from src.infrastructure.proactive.base import ContentSource

pytestmark = pytest.mark.unit

NOW = datetime(2026, 9, 28, 9, 0, tzinfo=UTC)
USER = str(uuid4())


def _story(slug: str, *, age: timedelta = timedelta(hours=2)) -> InterestStory:
    story = interest_story(
        url=f"https://example.org/{slug}",
        title=f"Headline about {slug}",
        summary=f"What {slug} reports.",
        outlet="Example Daily",
        published_at=NOW - age,
        found_at=NOW,
    )
    assert story is not None
    return story


class FakeSource:
    """A source at the contract's seam: it applies or not, answers or raises."""

    def __init__(
        self,
        name: str,
        *,
        applies: bool | Exception = True,
        answer: list[InterestStory] | Exception | None = None,
    ) -> None:
        self.source_name = name
        self._applies = applies
        self._answer = answer if answer is not None else []
        self.asked: list[dict[str, Any]] = []
        self.closed = False

    async def applies(self, user_id: str | None) -> bool:
        if isinstance(self._applies, Exception):
            raise self._applies
        return self._applies

    async def search(
        self, topic: str, *, user_id: str, language: str, found_at: datetime
    ) -> list[InterestStory]:
        self.asked.append(
            {"topic": topic, "user_id": user_id, "language": language, "found_at": found_at}
        )
        if isinstance(self._answer, Exception):
            raise self._answer
        return list(self._answer)

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def consultations(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What the finder files in the consultation register."""
    filed: list[dict[str, Any]] = []
    monkeypatch.setattr(
        module, "record_surface_consultations", lambda **kwargs: filed.append(kwargs)
    )
    return filed


def _request(**over: Any) -> StoryRequest:
    values: dict[str, Any] = {
        "interest_id": str(uuid4()),
        "topic": "deep-sea exploration",
        "user_id": USER,
        "user_language": "en",
        "now": NOW,
    }
    return StoryRequest(**{**values, **over})


class TestOutcomes:
    async def test_stories_left_to_tell_are_found(
        self, consultations: list[dict[str, Any]]
    ) -> None:
        source = FakeSource("brave", answer=[_story("a"), _story("b", age=timedelta(hours=5))])
        search = await InterestStoryFinder([source]).find(_request())

        assert search.outcome is SearchOutcome.FOUND
        assert search.source == "brave"
        assert [story.url for story in search.stories] == [
            "https://example.org/a",
            "https://example.org/b",
        ]
        assert consultations == [
            {
                "surface": "interest",
                "user_id": USER,
                "opened": ["brave"],
                "failed": (),
                "duration_ms": consultations[0]["duration_ms"],
            }
        ]

    async def test_a_story_already_told_is_left_out(self) -> None:
        told = frozenset(story_keys([_story("a")]))
        source = FakeSource("brave", answer=[_story("a"), _story("b")])
        search = await InterestStoryFinder([source]).find(_request(told_keys=told))
        assert [story.url for story in search.stories] == ["https://example.org/b"]

    async def test_nothing_new_is_said_when_everything_was_told(
        self, consultations: list[dict[str, Any]]
    ) -> None:
        told = frozenset(story_keys([_story("a")]))
        source = FakeSource("brave", answer=[_story("a")])
        search = await InterestStoryFinder([source]).find(_request(told_keys=told))

        assert search.outcome is SearchOutcome.NOTHING_NEW
        assert search.stories == () and search.source is None
        # It ran and answered: a consultation, and not a failed one.
        assert consultations[0]["opened"] == ["brave"] and consultations[0]["failed"] == ()

    async def test_a_story_too_old_to_tell_is_nothing_new(self) -> None:
        old = _story("a", age=timedelta(days=settings.interest_story_max_age_days + 1))
        search = await InterestStoryFinder([FakeSource("brave", answer=[old])]).find(_request())
        assert search.outcome is SearchOutcome.NOTHING_NEW

    async def test_an_outage_is_never_read_as_nothing_new(
        self, consultations: list[dict[str, Any]]
    ) -> None:
        source = FakeSource("brave", answer=ConnectionError("down"))
        search = await InterestStoryFinder([source]).find(_request())

        assert search.outcome is SearchOutcome.UNAVAILABLE
        assert consultations[0]["failed"] == ["brave"]

    async def test_a_person_no_source_serves_is_told_so(
        self, consultations: list[dict[str, Any]]
    ) -> None:
        source = FakeSource("brave", applies=False)
        search = await InterestStoryFinder([source]).find(_request())

        assert search.outcome is SearchOutcome.NO_SOURCE
        # A source that would ask nothing is not run and files nothing.
        assert source.asked == [] and consultations == []

    async def test_a_source_whose_key_cannot_be_read_is_blind_never_absent(
        self, consultations: list[dict[str, Any]]
    ) -> None:
        """« Could not look » is not « did not look »: no note from knowledge in its place."""
        source = FakeSource("brave", applies=ConnectorKeyUnreadable(ConnectorType.BRAVE_SEARCH))
        search = await InterestStoryFinder([source]).find(_request())

        assert search.outcome is SearchOutcome.UNAVAILABLE
        assert search.sources_blind == ("brave",) and search.sources_tried == ()
        # Its service was never asked: nothing is filed as consulted.
        assert source.asked == [] and consultations == []

    async def test_a_blind_source_does_not_hide_what_another_found(self) -> None:
        sources = [
            FakeSource("brave", applies=RuntimeError("store down")),
            FakeSource("perplexity", answer=[_story("a")]),
        ]
        search = await InterestStoryFinder(sources).find(_request())

        assert search.outcome is SearchOutcome.FOUND and search.source == "perplexity"
        assert search.sources_blind == ("brave",)

    async def test_an_answer_beside_a_blind_source_is_nothing_new_as_beside_a_failed_one(
        self,
    ) -> None:
        sources = [
            FakeSource("brave", applies=RuntimeError("store down")),
            FakeSource("perplexity", answer=[]),
        ]
        search = await InterestStoryFinder(sources).find(_request())

        assert search.outcome is SearchOutcome.NOTHING_NEW


@pytest.fixture
def in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """The sources asked in the order given, for a test that reads the order."""
    monkeypatch.setattr(module.random, "sample", lambda sources, k: list(sources))


class TestSeveralSources:
    @pytest.mark.usefixtures("in_order")
    async def test_the_next_source_is_asked_when_the_first_has_nothing_new(self) -> None:
        told = frozenset(story_keys([_story("a")]))
        first = FakeSource("brave", answer=[_story("a")])
        second = FakeSource("perplexity", answer=[_story("b")])
        finder = InterestStoryFinder([first, second])

        search = await finder.find(_request(told_keys=told))

        assert search.outcome is SearchOutcome.FOUND and search.source == "perplexity"
        assert search.sources_tried == ("brave", "perplexity")

    async def test_one_blind_source_does_not_hide_what_another_found(self) -> None:
        finder = InterestStoryFinder(
            [
                FakeSource("brave", answer=TimeoutError()),
                FakeSource("perplexity", answer=[_story("b")]),
            ]
        )
        for _ in range(8):  # whichever order the draw asks them in
            search = await finder.find(_request())
            assert search.outcome is SearchOutcome.FOUND and search.source == "perplexity"

    async def test_one_answer_among_failures_is_nothing_new_not_an_outage(self) -> None:
        finder = InterestStoryFinder(
            [FakeSource("brave", answer=TimeoutError()), FakeSource("perplexity", answer=[])]
        )
        search = await finder.find(_request())
        assert search.outcome is SearchOutcome.NOTHING_NEW

    async def test_the_search_stops_at_the_first_source_with_a_story(self) -> None:
        sources = [
            FakeSource("brave", answer=[_story("a")]),
            FakeSource("perplexity", answer=[_story("b")]),
        ]
        await InterestStoryFinder(sources).find(_request())
        assert sum(len(source.asked) for source in sources) == 1


class TestWhatIsAsked:
    async def test_every_source_is_asked_the_same_words_at_the_same_instant(self) -> None:
        source = FakeSource("brave", answer=[_story("a")])
        await InterestStoryFinder([source]).find(_request(user_language="fr"))
        assert source.asked == [
            {"topic": "deep-sea exploration", "user_id": USER, "language": "fr", "found_at": NOW}
        ]

    async def test_a_resolved_city_anchors_the_search(self) -> None:
        source = FakeSource("brave", answer=[_story("a")])
        await InterestStoryFinder([source]).find(_request(topic="jazz", locality="Lyon"))
        asked = source.asked[0]["topic"]
        assert asked.startswith("jazz") and "Lyon" in asked

    async def test_the_writer_is_shown_no_more_than_the_setting_allows(self) -> None:
        many = [_story(f"s{k}", age=timedelta(minutes=k)) for k in range(30)]
        search = await InterestStoryFinder([FakeSource("brave", answer=many)]).find(_request())
        assert len(search.stories) == settings.interest_stories_per_telling

    async def test_closing_the_finder_closes_every_source(self) -> None:
        sources = [FakeSource("brave"), FakeSource("perplexity")]
        await InterestStoryFinder(sources).close()
        assert all(source.closed for source in sources)

    async def test_the_shipped_sources_read_each_key_once_until_the_finder_is_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """One reading of the person's keys for the sweep, forgotten when it ends."""
        reads: list[ConnectorType] = []

        async def read(user_id: str, connector: ConnectorType) -> str | None:
            reads.append(connector)
            return None

        async def no_instance_search() -> bool:
            return False

        monkeypatch.setattr(source_base, "read_connector_api_key", read)
        monkeypatch.setattr(instance_source, "instance_search_available", no_instance_search)
        finder = InterestStoryFinder()

        assert (await finder.find(_request())).outcome is SearchOutcome.NO_SOURCE
        # The instance's search asks for the Brave key the Brave source already read.
        assert sorted(reads) == sorted([ConnectorType.BRAVE_SEARCH, ConnectorType.PERPLEXITY])
        await finder.find(_request())
        assert len(reads) == 2
        await finder.close()
        await finder.find(_request())
        assert len(reads) == 4


@pytest.mark.parametrize(
    ("days", "recency"),
    [(1, "day"), (2, "week"), (7, "week"), (8, "month"), (31, "month"), (32, "year")],
)
def test_one_horizon_decides_every_services_window(days: int, recency: str) -> None:
    """The narrowest filter a service offers that still covers the horizon."""
    assert recency_covering(days) == recency


def test_every_name_a_notification_is_filed_under_is_a_declared_content_source() -> None:
    """The ledger, the metric's label and the history screen all read these names."""
    # The finder's own default list: a source shipped tomorrow is held to it too.
    shipped = {source.source_name for source in InterestStoryFinder()._sources}

    assert shipped | {KNOWLEDGE_SOURCE} <= {member.value for member in ContentSource}


#: What each recency filter reaches back to at most, as the search services define it.
_FILTER_DAYS = {"day": 1, "week": 7, "month": 31, "year": 366}


def _bounds(name: str) -> tuple[int, int]:
    """The floor and the ceiling a setting accepts, read from its own declaration."""
    metadata = type(settings).model_fields[name].metadata
    floor = next(bound.ge for bound in metadata if hasattr(bound, "ge"))
    ceiling = next(bound.le for bound in metadata if hasattr(bound, "le"))
    return floor, ceiling


def _horizons() -> list[int]:
    floor, ceiling = _bounds("interest_story_max_age_days")
    return list(range(floor, ceiling + 1))


@pytest.mark.parametrize("max_age_days", _horizons())
def test_a_told_story_is_remembered_longer_than_any_search_can_find_it(
    max_age_days: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A story a service gives no date is dated when it was found.

    Its age cannot leave it out, only the memory of what was told can: the memory
    therefore outlives the widest window any service is asked for, at every horizon
    the setting accepts and with the ledger's shortest lookback.
    """
    monkeypatch.setattr(settings, "interest_story_max_age_days", max_age_days)
    monkeypatch.setattr(
        settings, "interest_content_lookback_days", _bounds("interest_content_lookback_days")[0]
    )
    reach = max(max_age_days, _FILTER_DAYS[recency_covering(max_age_days)])

    assert told_memory_start(NOW) < NOW - timedelta(days=reach)


def test_the_memory_reaches_at_least_as_far_back_as_the_ledger_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lookback = _bounds("interest_content_lookback_days")[1]
    monkeypatch.setattr(settings, "interest_content_lookback_days", lookback)
    monkeypatch.setattr(
        settings, "interest_story_max_age_days", _bounds("interest_story_max_age_days")[0]
    )

    assert told_memory_start(NOW) <= NOW - timedelta(days=lookback)
