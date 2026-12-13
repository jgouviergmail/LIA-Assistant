"""The one writer of an interest notification (ADR-407).

Three things are pinned: what the model is SHOWN (ages read on the person's own
calendar, its recent words without their links, every placeholder produced), what
its answer is HELD to (an abstention, or a message whose articles are known), and
what a call costs and passes on.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from src.core.config import settings
from src.core.constants import DYNAMIC_CONTEXT_MARKER
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.interests import writer as module
from src.domains.interests.sources import build_sources_block
from src.domains.interests.stories import InterestStory, interest_story
from src.domains.interests.writer import (
    InterestMessage,
    WritingBrief,
    render_material,
    render_prompt,
    render_recent_tellings,
    settle,
    write_telling,
)
from tests.helpers.owner_identity import FICTIONAL_OWNER, install_owner_identity

pytestmark = pytest.mark.unit

#: 07:30 in Auckland (UTC+13 in December): the day there is already the 9th.
NOW = datetime(2026, 12, 8, 18, 30, tzinfo=UTC)
ZONE = "Pacific/Auckland"
USER = uuid4()


def _story(
    slug: str, *, published: datetime | None, summary: str = "What it reports."
) -> InterestStory:
    story = interest_story(
        url=f"https://example.org/{slug}",
        title=f"Headline about {slug}",
        summary=summary,
        outlet="Example Daily",
        published_at=published,
        found_at=NOW,
    )
    assert story is not None
    return story


def _brief(**over: Any) -> WritingBrief:
    values: dict[str, Any] = {
        "user_id": USER,
        "topic": "deep-sea exploration",
        "category": "science",
        "user_language": "en",
        "user_timezone": ZONE,
        "now": NOW,
    }
    return WritingBrief(**{**values, **over})


class TestWhatTheWriterIsShown:
    def test_an_article_is_aged_on_the_persons_own_calendar(self) -> None:
        """11:00 UTC on the 8th is already the 9th in Auckland: « today » there.

        Read in UTC it would be « today » too; 09:00 UTC on the 7th is the 7th at
        22:00 in Auckland, two calendar days before the 9th — where UTC says one.
        """
        stories = (
            _story("today", published=datetime(2026, 12, 8, 11, 0, tzinfo=UTC)),
            _story("two-days", published=datetime(2026, 12, 7, 9, 0, tzinfo=UTC)),
            _story("yesterday", published=datetime(2026, 12, 7, 12, 0, tzinfo=UTC)),
        )
        material = render_material(_brief(stories=stories))
        heads = [line for line in material.splitlines() if line.startswith("[")]
        assert heads == [
            "[1] Example Daily — published today",
            "[2] Example Daily — published 2 days ago",
            "[3] Example Daily — published yesterday",
        ]

    def test_a_story_no_service_dated_is_not_dated(self) -> None:
        material = render_material(_brief(stories=(_story("a", published=None),)))
        assert "[1] Example Daily — published at an unknown date" in material

    def test_an_article_shows_its_headline_and_what_it_reports(self) -> None:
        material = render_material(
            _brief(stories=(_story("a", published=NOW - timedelta(hours=1), summary=""),))
        )
        assert "Title: Headline about a" in material
        assert "What it reports" not in material  # nothing to report: no empty line

    def test_no_article_is_said_in_so_many_words(self) -> None:
        assert render_material(_brief()).startswith("No article is available")

    def test_its_recent_words_are_shown_without_their_links_on_one_line(self) -> None:
        delivered = "The first line.\n\nThe second." + build_sources_block(
            ["https://example.org/a"], "en", 3
        )
        brief = _brief(recent_tellings=((NOW - timedelta(days=3), delivered), (NOW, "  ")))
        assert render_recent_tellings(brief) == "- (3 days ago) The first line. The second."

    def test_no_recent_word_is_said_too(self) -> None:
        assert render_recent_tellings(_brief()) == "(none yet)"

    async def test_the_prompt_produces_every_placeholder_and_keeps_the_person_below_the_marker(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def inner_state(user_id: Any) -> str:
            return "curious, a little tired"

        async def portrait(user_id: Any) -> str:
            return "<portrait>likes precise numbers</portrait>"

        monkeypatch.setattr(module, "_inner_state", inner_state)
        monkeypatch.setattr(module, "_portrait", portrait)
        install_owner_identity(monkeypatch, module, FICTIONAL_OWNER)
        brief = _brief(
            topic="alpine botany",
            user_language="fr",
            personality_instruction="Dry wit, never unkind.",
            stories=(_story("a", published=NOW - timedelta(hours=1)),),
            recent_exchanges=(
                Exchange(written_at=NOW, role="user", text="Remind me to water the ferns"),
            ),
        )

        prompt = await render_prompt(brief)

        assert "{" not in prompt and "}" not in prompt
        static, _, dynamic = prompt.partition(DYNAMIC_CONTEXT_MARKER)
        # What every call repeats: the instructions, and the length the setting states.
        assert f"about {settings.interest_message_target_words} words" in static
        # What belongs to this person and this call sits below the marker, never above.
        for owned in (
            "Dry wit, never unkind.",
            "curious, a little tired",
            "alpine botany",
            "Headline about a",
            # The present in the shape of a stamp, the zone named (ADR-381), and the
            # conversation stamped the same way by the shared door (``recent_exchanges``).
            "Wed 09 Dec 2026, 07:30 (Pacific/Auckland)",
            "[Wed 09 Dec 2026, 07:30] The person: Remind me to water the ferns",
            "likes precise numbers",
            # Who the person is (ADR-412): theirs, so below the marker too.
            "robin.work@example.test",
        ):
            assert owned in dynamic and owned not in static
        assert "French" in dynamic or "français" in dynamic.lower()


class TestWhatItsAnswerIsHeldTo:
    STORIES = (
        _story("a", published=NOW - timedelta(hours=1)),
        _story("b", published=NOW - timedelta(hours=2)),
    )

    def test_a_message_tells_the_articles_it_names(self) -> None:
        answer = InterestMessage(worth_telling=True, articles=[2], message="  Something new.  ")
        told = settle(answer, self.STORIES)
        assert told.message == "Something new." and told.stories == (self.STORIES[1],)

    def test_an_abstention_sends_nothing_even_with_words(self) -> None:
        answer = InterestMessage(worth_telling=False, articles=[1], message="Words anyway.")
        assert not settle(answer, self.STORIES).worth_telling

    def test_no_words_is_an_abstention(self) -> None:
        answer = InterestMessage(worth_telling=True, articles=[1], message="   ")
        assert not settle(answer, self.STORIES).worth_telling

    @pytest.mark.parametrize("articles", [[], [0], [3], [-1, 99]])
    def test_a_message_whose_articles_are_unknown_is_never_sent(self, articles: list[int]) -> None:
        """Its links and the memory of what was told would be guesses."""
        answer = InterestMessage(worth_telling=True, articles=articles, message="Something.")
        assert not settle(answer, self.STORIES).worth_telling

    def test_a_number_named_twice_or_out_of_range_is_repaired(self) -> None:
        answer = InterestMessage(worth_telling=True, articles=[2, 2, 7, 1], message="Something.")
        assert settle(answer, self.STORIES).stories == (self.STORIES[1], self.STORIES[0])

    def test_a_note_from_knowledge_names_no_article(self) -> None:
        answer = InterestMessage(worth_telling=True, articles=[4], message="How it works.")
        told = settle(answer, ())
        assert told.message == "How it works." and told.stories == ()


class TestOneCall:
    @pytest.fixture
    def door(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
        """The structured door and what surrounds it, at their seams."""
        seen: dict[str, Any] = {
            "answer": InterestMessage(worth_telling=True, articles=[1], message="New.")
        }

        class Capture:
            tokens_in, tokens_out, tokens_cache, tokens_cache_write = 900, 60, 700, 0

            def __init__(self, model_name: str) -> None:
                seen["capture_model"] = model_name

            def get_billing_records(self, model_name: str) -> tuple[Any, ...]:
                return ()

        class Spend:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                seen["spend_guard"] = kwargs

            async def __aenter__(self) -> None:
                return None

            async def __aexit__(self, *exc: Any) -> bool:
                return False

        async def structured(**kwargs: Any) -> InterestMessage:
            seen["door"] = kwargs
            if isinstance(seen["answer"], Exception):
                raise seen["answer"]
            return seen["answer"]

        async def rendered(brief: WritingBrief) -> str:
            return f"Instructions.\n{DYNAMIC_CONTEXT_MARKER}\nThis call's data."

        monkeypatch.setattr(module, "get_llm", lambda slot: object())
        monkeypatch.setattr(module, "model_name_of", lambda llm: "writer-model")
        monkeypatch.setattr(module, "TokenCaptureHandler", Capture)
        monkeypatch.setattr(module, "capture_spend_on_failure", Spend)
        monkeypatch.setattr(module, "get_structured_output", structured)
        monkeypatch.setattr(module, "render_prompt", rendered)
        monkeypatch.setattr(module, "ambient_run_id", lambda: "run-1")
        return seen

    async def test_a_message_comes_back_with_what_it_cost(self, door: dict[str, Any]) -> None:
        stories = (_story("a", published=NOW - timedelta(hours=1)),)

        written = await write_telling(_brief(stories=stories))

        assert written.worth_telling and written.stories == stories
        assert (written.spend.tokens_in, written.spend.tokens_out, written.spend.tokens_cache) == (
            900,
            60,
            700,
        )
        assert written.spend.model_name == "writer-model"
        # The static part is the instruction, the call's data the question (ADR-309).
        system, human = door["door"]["messages"]
        assert isinstance(system, SystemMessage) and isinstance(human, HumanMessage)
        assert door["door"]["schema"] is InterestMessage
        assert door["door"]["user_id"] == str(USER)
        # A call that breaks settles its spend under the sweep's own run.
        assert door["spend_guard"]["run_id"] == "run-1"
        assert door["spend_guard"]["user_id"] == USER

    async def test_an_abstention_still_says_what_it_cost(self, door: dict[str, Any]) -> None:
        door["answer"] = InterestMessage(worth_telling=False, articles=[], message="")
        written = await write_telling(_brief(stories=(_story("a", published=None),)))
        assert not written.worth_telling
        assert written.spend.tokens_in == 900

    async def test_a_call_that_breaks_raises_and_writes_nothing(self, door: dict[str, Any]) -> None:
        door["answer"] = TimeoutError("the provider did not answer")
        with pytest.raises(TimeoutError):
            await write_telling(_brief())
