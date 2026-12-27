"""A heartbeat notification opens from the conversation it lands in (owner decision 2026-12-08).

The interest notification already does (ADR-407): a message dropped in the middle of a
conversation, out of any context, reads as noise. The heartbeat also carries alerts,
read first on a lock screen: an urgent one — rated high, or a departure advice, the one
let through while the person writes — starts on the substance, and the conversation is
not even read. The words come from the shared door (``shared/conversation_opening``),
read only once a message is about to be written, and filed on the heartbeat's surface.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from langchain_core.messages import AIMessage

from src.core.config import settings
from src.core.prompt_store import read_prompt_file
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.heartbeat import opening
from src.domains.heartbeat import prompts as heartbeat_prompts
from src.domains.heartbeat.departure import SOURCE_LABEL
from src.domains.heartbeat.opening import (
    conversation_for,
    conversation_section,
    opens_from_conversation,
)
from src.domains.heartbeat.proactive_task import HeartbeatProactiveTask
from src.domains.heartbeat.prompt_lines import heartbeat_lines
from src.domains.heartbeat.schemas import HeartbeatContext, HeartbeatDecision, HeartbeatTarget
from src.domains.shared.conversation_opening import ConversationReading
from tests.helpers.model_answers import NO_ANSWER, in_blocks

pytestmark = pytest.mark.unit

USER = uuid4()
PARIS = ZoneInfo("Europe/Paris")
#: 18:15 in Paris; the exchanges were written at 18:02 and 18:03 there.
NOW = datetime(2026, 12, 8, 18, 15, tzinfo=PARIS)
EXCHANGES = (
    Exchange(
        written_at=datetime(2026, 12, 8, 17, 2, tzinfo=UTC),
        role="user",
        text="Can you book a table for two on Friday?",
    ),
    Exchange(
        written_at=datetime(2026, 12, 8, 17, 3, tzinfo=UTC),
        role="assistant",
        text="Done: Friday at 8 pm, a table for two.",
    ),
)


def _decision(priority: str = "medium", *sources: str) -> HeartbeatDecision:
    return HeartbeatDecision(
        action="notify",
        reason="rain on the way home",
        message_draft="Rain from 17:00, take an umbrella.",
        priority=priority,  # type: ignore[arg-type]
        sources_used=list(sources or ("WEATHER_CHANGES",)),  # type: ignore[arg-type]
    )


def _reading(exchanges: tuple[Exchange, ...] | None) -> tuple[ConversationReading, list[int]]:
    """A conversation that reads as given, and how many times it was read."""
    reads: list[int] = []

    async def read() -> tuple[Exchange, ...] | None:
        reads.append(1)
        return exchanges

    return read, reads


async def _written(reply: AIMessage) -> tuple[str, int]:
    """The message made of one reply, and what it cost to read the prompt."""
    context = HeartbeatContext()
    context.user_local_time = NOW
    reply = reply.model_copy(
        update={"usage_metadata": {"input_tokens": 900, "output_tokens": 9, "total_tokens": 909}}
    )
    with (
        patch("src.infrastructure.llm.get_llm", return_value=MagicMock()),
        patch(
            "src.infrastructure.llm.invoke_helpers.invoke_with_instrumentation",
            AsyncMock(return_value=reply),
        ),
    ):
        message, tokens_in, *_rest = await heartbeat_prompts.generate_heartbeat_message(
            "draft", context, "en"
        )
    return message, tokens_in


class TestTheMessageIsAFinishedAnswer:
    async def test_it_is_the_words_of_the_answer(self) -> None:
        assert await _written(in_blocks("Rain from five.")) == ("Rain from five.", 900)

    @pytest.mark.parametrize("reply", NO_ANSWER)
    async def test_an_unfinished_one_says_nothing_and_is_billed(self, reply: AIMessage) -> None:
        assert await _written(reply) == ("", 900)


async def _written_prompt(conversation: ConversationReading | None = None) -> str:
    """The system prompt the message model is asked with."""
    invoke = AsyncMock(
        return_value=AIMessage(
            content="On a different note: rain from five, take an umbrella.",
            usage_metadata={"input_tokens": 900, "output_tokens": 20, "total_tokens": 920},
        )
    )
    context = HeartbeatContext()
    context.user_local_time = NOW
    with (
        patch("src.infrastructure.llm.get_llm", return_value=MagicMock()),
        patch("src.infrastructure.llm.invoke_helpers.invoke_with_instrumentation", invoke),
    ):
        if conversation is None:
            await heartbeat_prompts.generate_heartbeat_message("draft", context, "en")
        else:
            await heartbeat_prompts.generate_heartbeat_message(
                "draft", context, "en", conversation=conversation
            )
    system = invoke.await_args.kwargs["messages"][0]
    return str(system.content)


class TestWhichNotificationsOpenFromTheConversation:
    def test_a_notification_that_is_not_urgent_opens_from_it(self) -> None:
        assert opens_from_conversation(_decision("medium"))

    def test_an_urgent_alert_starts_on_the_substance(self) -> None:
        assert not opens_from_conversation(_decision("high"))

    def test_a_departure_advice_starts_on_the_substance_whatever_its_rating(self) -> None:
        """The one notification let through while the person writes is time-critical."""
        assert not opens_from_conversation(
            _decision("medium", SOURCE_LABEL, "UPCOMING_CALENDAR_EVENTS")
        )


class TestWhatIsRead:
    async def test_an_urgent_alert_never_reads_the_conversation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def read(user_id: UUID, **kwargs: Any) -> tuple[Exchange, ...]:
            raise AssertionError("an urgent alert must not read the conversation")

        monkeypatch.setattr(opening, "read_opening_exchanges", read)

        assert await conversation_for(USER, _decision("high"))() == ()

    async def test_a_notification_that_opens_reads_through_the_shared_door_with_its_own_bounds(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: dict[str, Any] = {}

        async def read(user_id: UUID, **kwargs: Any) -> tuple[Exchange, ...]:
            asked.update(user_id=user_id, **kwargs)
            return EXCHANGES

        monkeypatch.setattr(opening, "read_opening_exchanges", read)

        assert await conversation_for(USER, _decision("medium"))() == EXCHANGES
        assert asked == {
            "user_id": USER,
            "surface": "heartbeat",
            "limit": settings.heartbeat_opening_exchanges,
            "max_chars": settings.heartbeat_opening_exchange_chars,
        }

    @pytest.mark.parametrize(
        "decision",
        [_decision("medium"), _decision("high"), _decision("medium", SOURCE_LABEL)],
        ids=["opens", "urgent", "departure"],
    )
    async def test_the_task_hands_the_writer_what_the_decision_allows_and_reads_nothing_itself(
        self, monkeypatch: pytest.MonkeyPatch, decision: HeartbeatDecision
    ) -> None:
        """Read when the writer asks, once a message is about to be written — never before."""
        surfaces: list[str] = []

        async def read(user_id: UUID, **kwargs: Any) -> tuple[Exchange, ...]:
            surfaces.append(kwargs["surface"])
            return EXCHANGES

        monkeypatch.setattr(opening, "read_opening_exchanges", read)
        task = HeartbeatProactiveTask()
        target = HeartbeatTarget(context=HeartbeatContext(), decision=decision)
        with (
            patch(
                "src.domains.heartbeat.proactive_task.generate_heartbeat_message",
                new=AsyncMock(return_value=("Rain from five.", 20, 10, 0, 0, ())),
            ) as writer,
            patch.object(task, "_get_user_personality", new=AsyncMock(return_value=None)),
        ):
            await task.generate_content(USER, target, "en")

        assert surfaces == []
        await writer.await_args.kwargs["conversation"]()
        assert surfaces == (["heartbeat"] if opens_from_conversation(decision) else [])


class TestWhatTheModelIsShown:
    async def test_the_conversation_is_shown_stamped_in_the_persons_zone_like_the_present(
        self,
    ) -> None:
        conversation, reads = _reading(EXCHANGES)

        prompt = await _written_prompt(conversation)

        assert "Current time: Tue 08 Dec 2026, 18:15 (Europe/Paris)" in prompt
        assert (
            "[Tue 08 Dec 2026, 18:02] The person: Can you book a table for two on Friday?\n"
            "[Tue 08 Dec 2026, 18:03] You: Done: Friday at 8 pm, a table for two."
        ) in prompt
        # Below the marker: the static prefix stays one for every person (ADR-309).
        head = heartbeat_lines()["conversation_head"]
        assert prompt.index("--- DYNAMIC CONTEXT") < prompt.index(head)
        assert reads == [1]

    async def test_a_notification_with_nothing_to_open_from_is_shown_no_conversation(
        self,
    ) -> None:
        assert heartbeat_lines()["conversation_head"] not in await _written_prompt()

    async def test_an_empty_conversation_is_shown_none_either(self) -> None:
        conversation, _reads = _reading(())

        assert heartbeat_lines()["conversation_head"] not in await _written_prompt(conversation)

    @pytest.mark.parametrize("nothing", [(), []], ids=["tuple", "list"])
    def test_nothing_to_open_from_is_no_section_whatever_holds_it(self, nothing: Any) -> None:
        assert conversation_section(nothing, PARIS) == ""

    async def test_an_unreadable_conversation_is_said_never_shown_as_empty(self) -> None:
        conversation, _reads = _reading(None)

        prompt = await _written_prompt(conversation)

        assert heartbeat_lines()["conversation_head"] in prompt
        assert "could not be read" in prompt

    async def test_a_withdrawn_message_never_reads_the_conversation(self) -> None:
        """An SMS withdrawn before the writing: nothing written, nothing read nor filed."""
        conversation, reads = _reading(EXCHANGES)
        with patch.object(heartbeat_prompts, "sms_signal_current", AsyncMock(return_value=False)):
            written = await heartbeat_prompts.generate_heartbeat_message(
                "draft", HeartbeatContext(), "en", conversation=conversation
            )

        assert written[0] == "" and reads == []

    def test_the_rules_name_the_section_the_conversation_is_shown_under(self) -> None:
        """A rule that names a section nobody shows would teach the model nothing."""
        label = heartbeat_lines()["conversation_head"].split("(")[0].strip()
        static = read_prompt_file("heartbeat_message_prompt").split("--- DYNAMIC CONTEXT")[0]

        assert label and label in static


def test_the_opening_is_bounded_by_settings_an_operator_can_reach() -> None:
    """How much of the conversation is read: settings, never constants (0 reads none)."""
    fields = type(settings).model_fields
    assert {"heartbeat_opening_exchanges", "heartbeat_opening_exchange_chars"} <= set(fields)
    assert 0 <= settings.heartbeat_opening_exchanges <= 20
    assert 80 <= settings.heartbeat_opening_exchange_chars <= 2000
