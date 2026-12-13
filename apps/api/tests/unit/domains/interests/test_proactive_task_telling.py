"""What one pass of the interest sweep does with its draws (ADR-407).

``select_target`` prepares a TELLING. The draw, the preparation and the stamp stand at
the task's own seams; what is pinned is the pass: an interest with nothing to tell
rests and another is drawn, a source that cannot answer ends the pass, and a pass with
nothing worth telling selects nothing — then what the telling becomes once delivered.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from prometheus_client import REGISTRY

from src.core.config import settings
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.interests import proactive_task as module
from src.domains.interests.models import UserInterest
from src.domains.interests.proactive_task import InterestProactiveTask
from src.domains.interests.stories import InterestStory, interest_story, story_keys
from src.domains.interests.telling import (
    InterestTelling,
    Preparation,
    Reader,
    TellingOutcome,
)
from src.domains.interests.writer import WritingSpend
from src.infrastructure.proactive.base import ProactiveSelectionError, ProactiveTaskResult

pytestmark = pytest.mark.unit

USER = uuid4()
NOW = datetime(2026, 9, 28, 9, 0, tzinfo=UTC)
SPEND = WritingSpend(
    tokens_in=900, tokens_out=60, tokens_cache=700, tokens_cache_write=5, model_name="writer-model"
)


def _interest(topic: str = "deep-sea exploration") -> UserInterest:
    return UserInterest(id=uuid4(), user_id=USER, topic=topic, category="science")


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


def _telling(
    interest: UserInterest, *stories: InterestStory, source: str = "brave"
) -> InterestTelling:
    return InterestTelling(
        interest=interest, message="Something new.", stories=stories, source=source, spend=SPEND
    )


#: The outcomes a writing was called for (the writer ran, whatever it answered).
_WRITTEN = frozenset({TellingOutcome.NOT_WORTH, TellingOutcome.FAILED})


class Pass:
    """One pass, its draws scripted: which interest each draw gives and what it comes to."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, script: list[tuple[UserInterest, Any]]
    ) -> None:
        self.script = list(script)
        self.tried_at_each_draw: list[set[UUID]] = []
        self.rested: list[UUID] = []
        self.prepared: list[UUID] = []
        self.conversation_reads = 0
        self.task = InterestProactiveTask()
        outcomes = {interest.id: outcome for interest, outcome in script}
        draws = iter(interest for interest, _ in script)

        async def reader(user_id: UUID) -> Reader:
            return Reader(user_id=user_id, language="en")

        async def recent_exchanges(user_id: UUID) -> tuple[Exchange, ...]:
            self.conversation_reads += 1
            return ()

        async def draw(user_id: UUID, tried: Any) -> UserInterest | None:
            self.tried_at_each_draw.append(set(tried))
            return next(draws, None)

        async def rest(user_id: UUID, interest_id: UUID) -> None:
            self.rested.append(interest_id)

        async def prepare(interest: UserInterest, reader: Reader, **kwargs: Any) -> Preparation:
            self.prepared.append(interest.id)
            outcome = outcomes[interest.id]
            # As the preparation does: a message about to be written reads the conversation.
            if isinstance(outcome, InterestTelling) or outcome in _WRITTEN:
                await kwargs["conversation"]()
            if isinstance(outcome, InterestTelling):
                return Preparation(TellingOutcome.TOLD, outcome)
            return Preparation(outcome)

        monkeypatch.setattr(self.task, "_reader", reader)
        monkeypatch.setattr(self.task, "_recent_exchanges", recent_exchanges)
        monkeypatch.setattr(self.task, "_draw", draw)
        monkeypatch.setattr(self.task, "_rest", rest)
        monkeypatch.setattr(module, "prepare_telling", prepare)


def _counted_value(outcome: str) -> float:
    """What the outcome counter holds for one outcome in this process."""
    value = REGISTRY.get_sample_value("interest_telling_outcomes_total", {"outcome": outcome})
    return value or 0.0


def _counted(outcome: TellingOutcome) -> float:
    return _counted_value(outcome.value)


class TestEveryDrawIsCounted:
    """Why notifications become rarer is read on the dashboard, never guessed."""

    async def test_each_draw_of_a_pass_is_counted_by_what_it_came_to(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        first, second = _interest("a"), _interest("b")
        before = {outcome: _counted(outcome) for outcome in TellingOutcome}
        one = Pass(
            monkeypatch,
            [(first, TellingOutcome.NOT_WORTH), (second, _telling(second, _story("b")))],
        )

        await one.task.select_target(USER)

        moved = {outcome: _counted(outcome) - before[outcome] for outcome in TellingOutcome}
        assert moved == {
            TellingOutcome.TOLD: 1,
            TellingOutcome.NOTHING_NEW: 0,
            TellingOutcome.NOT_WORTH: 1,
            TellingOutcome.UNAVAILABLE: 0,
            TellingOutcome.FAILED: 0,
        }

    async def test_a_pass_with_no_interest_to_draw_is_counted_too(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Every interest resting is the commonest silence: it is read, never guessed."""
        before = _counted_value("nothing_drawable")
        one = Pass(monkeypatch, [])

        assert await one.task.select_target(USER) is None
        assert _counted_value("nothing_drawable") - before == 1

    async def test_a_blind_draw_is_counted_before_the_pass_is_filed_as_failed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = _counted(TellingOutcome.UNAVAILABLE)
        one = Pass(monkeypatch, [(_interest(), TellingOutcome.UNAVAILABLE)])

        with pytest.raises(ProactiveSelectionError):
            await one.task.select_target(USER)

        assert _counted(TellingOutcome.UNAVAILABLE) - before == 1


class TestOnePass:
    async def test_an_interest_with_something_to_tell_is_the_target(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        interest = _interest()
        telling = _telling(interest, _story("a"))
        one = Pass(monkeypatch, [(interest, telling)])

        assert await one.task.select_target(USER) is telling
        assert one.rested == []

    @pytest.mark.parametrize("dry", [TellingOutcome.NOTHING_NEW, TellingOutcome.NOT_WORTH])
    async def test_an_interest_with_nothing_to_tell_rests_and_another_is_drawn(
        self, monkeypatch: pytest.MonkeyPatch, dry: TellingOutcome
    ) -> None:
        first, second = _interest("a"), _interest("b")
        telling = _telling(second, _story("b"))
        one = Pass(monkeypatch, [(first, dry), (second, telling)])

        assert await one.task.select_target(USER) is telling
        assert one.rested == [first.id]
        # The second draw is told what this pass already looked at.
        assert one.tried_at_each_draw == [set(), {first.id}]

    @pytest.mark.parametrize("blind", [TellingOutcome.UNAVAILABLE, TellingOutcome.FAILED])
    async def test_a_blind_step_ends_the_pass_as_a_failure_and_rests_nothing(
        self, monkeypatch: pytest.MonkeyPatch, blind: TellingOutcome
    ) -> None:
        """An outage or a broken writing says nothing about the interest — and is a
        failure the runner files, never a pass that looked and stayed silent (ADR-303)."""
        first, second = _interest("a"), _interest("b")
        one = Pass(monkeypatch, [(first, blind), (second, _telling(second, _story("b")))])

        with pytest.raises(ProactiveSelectionError):
            await one.task.select_target(USER)
        assert one.rested == [] and one.prepared == [first.id]

    async def test_a_pass_gives_up_after_the_draws_it_is_allowed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        interests = [_interest(f"t{k}") for k in range(settings.interest_draws_per_tick + 2)]
        one = Pass(monkeypatch, [(interest, TellingOutcome.NOTHING_NEW) for interest in interests])

        assert await one.task.select_target(USER) is None
        assert len(one.prepared) == settings.interest_draws_per_tick
        assert one.rested == [
            interest.id for interest in interests[: settings.interest_draws_per_tick]
        ]

    async def test_nothing_drawn_selects_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        one = Pass(monkeypatch, [])
        assert await one.task.select_target(USER) is None
        assert one.prepared == []

    async def test_a_pass_that_breaks_is_a_failure_with_its_cause(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        task = InterestProactiveTask()

        async def broken(user_id: UUID) -> Reader:
            raise RuntimeError("no database")

        monkeypatch.setattr(task, "_reader", broken)
        with pytest.raises(ProactiveSelectionError) as failure:
            await task.select_target(USER)
        assert isinstance(failure.value.__cause__, RuntimeError)


class TestWhatIsHandedOver:
    async def test_the_message_goes_out_with_the_links_of_what_it_tells_and_its_title(self) -> None:
        interest = _interest("deep-sea exploration")
        told = (_story("a"), _story("b"))
        result = await InterestProactiveTask().generate_content(
            USER, _telling(interest, *told), "en"
        )

        assert result.success and result.content is not None
        message, _, links = result.content.partition("\n\n")
        assert message == "Something new."
        # The links are those of the articles told, appended by the code, never written.
        assert "[example.org](https://example.org/a)" in links
        assert "[example.org](https://example.org/b)" in links
        assert result.title == "deep-sea exploration"
        assert result.source_name == "brave" and result.target_id == str(interest.id)
        assert result.metadata["citations"] == [story.url for story in told]
        # What writing it cost travels with it: the runner bills it once, delivered or not.
        assert (result.tokens_in, result.tokens_out) == (900, 60)
        assert (result.tokens_cache, result.tokens_cache_write) == (700, 5)
        assert result.model_name == "writer-model"

    async def test_a_note_from_knowledge_carries_no_link(self) -> None:
        telling = _telling(_interest(), source="llm_reflection")
        result = await InterestProactiveTask().generate_content(USER, telling, "en")
        assert result.content == "Something new."
        assert result.source_name == "llm_reflection"

    async def test_a_long_interest_is_cut_at_a_word_for_a_lock_screen(self) -> None:
        topic = "the long and winding history of medieval manuscript illumination " * 3
        result = await InterestProactiveTask().generate_content(
            USER, _telling(_interest(topic.strip())), "en"
        )
        assert result.title is not None
        assert len(
            result.title
        ) <= settings.interest_push_title_max_chars and result.title.endswith("…")


class TestWhatIsRemembered:
    async def test_the_stories_told_are_written_on_the_notifications_row(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        interest = _interest()
        told = (_story("a"), _story("b"))
        created: dict[str, Any] = {}

        class Ledger:
            def __init__(self, db: Any) -> None: ...

            async def create(self, **kwargs: Any) -> None:
                created.update(kwargs)

        class Interests:
            def __init__(self, db: Any) -> None: ...

            async def mark_notified(self, row: Any) -> None:
                created["notified"] = row.id

        class Session:
            async def commit(self) -> None:
                created["committed"] = True

        class Context:
            async def __aenter__(self) -> Session:
                return Session()

            async def __aexit__(self, *exc: Any) -> bool:
                return False

        async def locked(*args: Any, **kwargs: Any) -> UserInterest:
            return interest

        monkeypatch.setattr(module, "get_db_context", Context)
        monkeypatch.setattr(module, "InterestNotificationRepository", Ledger)
        monkeypatch.setattr(module, "InterestRepository", Interests)
        monkeypatch.setattr(module, "lock_interest_actor", locked)
        monkeypatch.setattr(module, "get_managed_interest", locked)
        result = ProactiveTaskResult(
            success=True, content="Something new.", source="brave", metadata={"run_id": "run-1"}
        )

        await InterestProactiveTask().on_notification_sent(USER, _telling(interest, *told), result)

        assert created["story_keys"] == story_keys(told)
        assert (created["run_id"], created["source"]) == ("run-1", "brave")
        assert created["content"] == "Something new." and created["interest_id"] == interest.id
        assert created["notified"] == interest.id and created["committed"]


class TestWhereTheConversationStands:
    """The writer opens from the last exchanges of the discussion the message lands in."""

    async def test_a_pass_reads_the_conversation_once_however_many_messages_it_writes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        first, second = _interest("a"), _interest("b")
        one = Pass(
            monkeypatch,
            [(first, TellingOutcome.NOT_WORTH), (second, _telling(second, _story("b")))],
        )

        await one.task.select_target(USER)

        assert one.conversation_reads == 1

    async def test_a_pass_that_writes_nothing_never_reads_the_conversation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Reading it files a consultation of the person's words: never one serving nothing."""
        one = Pass(monkeypatch, [(_interest(), TellingOutcome.NOTHING_NEW)])

        assert await one.task.select_target(USER) is None
        assert one.conversation_reads == 0

    async def test_the_conversation_is_read_through_the_shared_door_within_the_sweeps_bounds(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """How it is read, filed and said when unreadable is the door's (``recent_exchanges``)."""
        asked: dict[str, Any] = {}
        exchanges = (Exchange(written_at=NOW, role="user", text="Thanks, that will do."),)

        async def read(user_id: UUID, **kwargs: Any) -> tuple[Exchange, ...]:
            asked.update(user_id=user_id, **kwargs)
            return exchanges

        monkeypatch.setattr(module, "read_opening_exchanges", read)

        assert await InterestProactiveTask()._recent_exchanges(USER) == exchanges
        assert asked == {
            "user_id": USER,
            "surface": "interest",
            "limit": settings.interest_opening_exchanges,
            "max_chars": settings.interest_opening_exchange_chars,
        }
