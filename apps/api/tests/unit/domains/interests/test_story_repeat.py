"""A story about to be told is held against what was already told — observed, never applied."""

import asyncio
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.constants import JEV_STORY_REPEAT_MESSAGES_MAX
from src.core.time_utils import now_utc
from src.domains.interests import story_repeat as module
from src.domains.interests.services.content_sources.story_finder import told_memory_start
from src.domains.interests.sources import build_sources_block
from src.domains.interests.stories import InterestStory, interest_story
from src.domains.llm_config import jev_statistics_sink as sink_module
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot
from src.domains.llm_config.jev_statistics_sink import JevStatisticsSink
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import NoulAnswer

pytestmark = pytest.mark.unit

USER = uuid4()
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
USAGE = JevUsage.STORY_REPEAT.value
TOLD = (
    "A probe landed on an asteroid, Space Daily reported."
    + build_sources_block(["https://space.example/a"], "en", max_links=1),
)


def _story(title: str, summary: str = "") -> InterestStory:
    story = interest_story(
        url=f"https://news.example/{abs(hash(title))}",
        title=title,
        summary=summary,
        outlet="Example News",
        published_at=NOW,
        found_at=NOW,
    )
    assert story is not None
    return story


def _noul(value: float) -> NoulAnswer:
    return NoulAnswer(type="noul", noul=value)


@pytest.fixture
def sink() -> Iterator[JevStatisticsSink]:
    fresh = JevStatisticsSink()
    with patch.object(sink_module, "_SINK", fresh):
        yield fresh


@pytest.fixture
def world() -> Iterator[dict[str, AsyncMock]]:
    """The usage switched on, one message already sent, one answer per story."""
    doubles = {
        "snapshot": AsyncMock(return_value=JevSnapshot(True, "ready", None)),
        "messages": AsyncMock(return_value=TOLD),
        "choose": AsyncMock(
            return_value=DecisionAttempt(outcome="success", nouls={"story1": _noul(0.04)})
        ),
        "debug": AsyncMock(),
    }
    with (
        patch.object(module, "load_jev_snapshot", doubles["snapshot"]),
        patch.object(module, "_messages_already_sent", doubles["messages"]),
        patch.object(module, "choose_many_with_jev", doubles["choose"]),
        patch.object(module, "record_action", doubles["debug"]),
    ):
        yield doubles


async def test_each_story_told_is_compared_with_the_writer_who_told_it(
    sink: JevStatisticsSink, world: dict[str, AsyncMock]
) -> None:
    """The writer tells what it finds new: « already told » at 0.93 is a possible repeat."""
    world["choose"].return_value = DecisionAttempt(
        outcome="success", nouls={"story1": _noul(0.04), "story2": _noul(0.93)}
    )
    await module.observe_story_repeats(
        USER, [_story("A rover starts drilling"), _story("The probe is on the asteroid")], now=NOW
    )
    day = now_utc().date()
    batch = sink.take()
    assert batch.fallback == {
        (day, USAGE, "repeat", 4, True): 1,
        (day, USAGE, "repeat", 7, False): 1,
    }
    assert batch.outcomes == {(day, USAGE, "observed"): 1}
    sent = world["choose"].await_args.kwargs
    assert list(sent["questions"]) == ["story1", "story2"]
    assert "`stories.story2`" in str(sent["questions"]["story2"].instructions)
    assert sent["user_id"] == USER
    recorded = world["debug"].await_args.kwargs
    assert recorded["action"] == "observed"
    # The diagnostic panel names each answer by its story's headline (ADR-325 §5).
    assert recorded["decision_labels"]() == {
        "story1": "A rover starts drilling",
        "story2": "The probe is on the asteroid",
    }


async def test_a_switched_off_usage_reads_nothing_of_the_person(
    sink: JevStatisticsSink, world: dict[str, AsyncMock]
) -> None:
    world["snapshot"].return_value = JevSnapshot(False, "ready", None)
    await module.observe_story_repeats(USER, [_story("A rover starts drilling")], now=NOW)
    world["messages"].assert_not_awaited()
    world["choose"].assert_not_awaited()
    assert sink.pending_rows == 0


async def test_nothing_to_hold_a_story_against_asks_and_spends_nothing(
    world: dict[str, AsyncMock],
) -> None:
    world["messages"].return_value = ()
    await module.observe_story_repeats(USER, [_story("A rover starts drilling")], now=NOW)
    world["choose"].assert_not_awaited()
    # A note written from knowledge tells no article: nothing is even looked up.
    world["snapshot"].reset_mock()
    await module.observe_story_repeats(USER, [], now=NOW)
    world["snapshot"].assert_not_awaited()


@pytest.mark.parametrize("broken", ["snapshot", "messages", "choose", "debug"])
async def test_an_observation_that_breaks_leaves_the_telling_alone(
    sink: JevStatisticsSink, world: dict[str, AsyncMock], broken: str
) -> None:
    world[broken].side_effect = RuntimeError("synthetic failure")
    await module.observe_story_repeats(USER, [_story("A rover starts drilling")], now=NOW)
    assert sink.take().fallback == {}


async def test_a_provider_that_did_not_answer_is_counted_and_compares_nothing(
    sink: JevStatisticsSink, world: dict[str, AsyncMock]
) -> None:
    world["choose"].return_value = DecisionAttempt(outcome="timeout")
    await module.observe_story_repeats(USER, [_story("A rover starts drilling")], now=NOW)
    batch = sink.take()
    assert batch.outcomes == {(now_utc().date(), USAGE, "timeout"): 1}
    assert batch.fallback == {}


async def test_a_cancelled_sweep_is_never_swallowed(world: dict[str, AsyncMock]) -> None:
    world["choose"].side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await module.observe_story_repeats(USER, [_story("A rover starts drilling")], now=NOW)


def test_the_state_shows_the_messages_without_their_links_and_numbers_the_stories() -> None:
    state: dict[str, Any] = module.repeat_state(
        [_story("The probe is on the asteroid", "It touched down on Tuesday.")], TOLD
    )
    assert state["already_told"] == ["A probe landed on an asteroid, Space Daily reported."]
    assert state["stories"] == {
        "story1": {
            "title": "The probe is on the asteroid",
            "summary": "It touched down on Tuesday.",
        }
    }


async def test_the_messages_are_read_across_interests_as_far_back_as_the_shared_memory() -> None:
    """The writer is shown ONE interest's last messages; this reads the person's, bounded."""
    repository = MagicMock()
    repository.get_recent_messages = AsyncMock(return_value=("told",))

    @asynccontextmanager
    async def session() -> Any:
        yield "db"

    with (
        patch.object(module, "get_db_context", session),
        patch.object(module, "InterestNotificationRepository", return_value=repository) as built,
    ):
        assert await module._messages_already_sent(USER, NOW) == ("told",)
    built.assert_called_once_with("db")
    repository.get_recent_messages.assert_awaited_once_with(
        USER, since=told_memory_start(NOW), limit=JEV_STORY_REPEAT_MESSAGES_MAX
    )
