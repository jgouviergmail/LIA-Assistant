"""Voice-only exchanges reach the memory and the interests at the end, each as a
typed turn would, under the person's switch, on the session's run id (ADR-299 R4,
ADR-301 — one learning for both carriers)."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from src.infrastructure.scheduler.voice_learning import (
    schedule_voice_learning,
    voice_turn_messages,
)

pytestmark = pytest.mark.unit

MODULE = "src.infrastructure.scheduler.voice_learning"
ROWS = [("user", "a"), ("assistant", "b")]


def _tracking(tracking: object) -> None:
    tracking.return_value.__aenter__ = AsyncMock(return_value=None)  # type: ignore[attr-defined]
    tracking.return_value.__aexit__ = AsyncMock(return_value=False)  # type: ignore[attr-defined]


def _words(call: Any) -> list[str]:
    """The messages one extraction was handed, in order."""
    return [message.content for message in call.args[1]]


async def _learnt_from(rows: list[tuple[str, str]]) -> tuple[AsyncMock, AsyncMock]:
    """Run the learning of a session on doubles of the two extractors."""
    with (
        patch(f"{MODULE}.extract_memories_background", AsyncMock(return_value=0)) as memories,
        patch(f"{MODULE}.extract_interests_background", AsyncMock(return_value=0)) as interests,
        patch(f"{MODULE}.TrackingContext") as tracking,
    ):
        _tracking(tracking)
        await schedule_voice_learning(
            user_id=uuid.uuid4(),
            memory_enabled=True,
            conversation_id=uuid.uuid4(),
            run_id="live_session_x",
            rows=rows,
            language="en",
            run_inline=True,
            timezone="UTC",
        )
    return memories, interests


def test_rows_become_messages_in_order_and_blanks_are_dropped() -> None:
    messages = voice_turn_messages([("user", "hello"), ("assistant", "hi"), ("user", "  ")])
    assert [type(m) for m in messages] == [HumanMessage, AIMessage]


async def test_nothing_runs_on_no_rows() -> None:
    with patch(f"{MODULE}.TrackingContext") as tracking:
        await schedule_voice_learning(
            user_id=uuid.uuid4(),
            memory_enabled=True,
            conversation_id=uuid.uuid4(),
            run_id="live_session_x",
            rows=[],
            language="fr",
            run_inline=True,
            timezone="UTC",
        )
    tracking.assert_not_called()


async def test_memory_is_skipped_when_the_person_switched_it_off() -> None:
    with (
        patch(f"{MODULE}.extract_memories_background", AsyncMock()) as memories,
        patch(f"{MODULE}.extract_interests_background", AsyncMock()) as interests,
        patch(f"{MODULE}.TrackingContext") as tracking,
    ):
        _tracking(tracking)
        await schedule_voice_learning(
            user_id=uuid.uuid4(),
            memory_enabled=False,
            conversation_id=uuid.uuid4(),
            run_id="live_session_x",
            rows=ROWS,
            language="fr",
            run_inline=True,
            timezone="UTC",
        )
    memories.assert_not_awaited()
    interests.assert_awaited_once()


async def test_both_run_under_the_session_run_id() -> None:
    with (
        patch(f"{MODULE}.extract_memories_background", AsyncMock(return_value=1)) as memories,
        patch(f"{MODULE}.extract_interests_background", AsyncMock(return_value=0)) as interests,
        patch(f"{MODULE}.TrackingContext") as tracking,
    ):
        _tracking(tracking)
        await schedule_voice_learning(
            user_id=uuid.uuid4(),
            memory_enabled=True,
            conversation_id=uuid.uuid4(),
            run_id="live_session_x",
            rows=ROWS,
            language="fr",
            run_inline=True,
            timezone="UTC",
        )
    assert memories.call_args.kwargs["parent_run_id"] == "live_session_x"
    assert interests.call_args.kwargs["parent_run_id"] == "live_session_x"
    assert tracking.call_args.args[0] == "live_session_x"


async def test_everything_the_person_said_is_learnt_as_typed_turns_are() -> None:
    """The extractors read the LAST message alone: a session handed whole taught its last words."""
    rows = [
        ("user", "We are moving to Lyon in June"),
        ("assistant", "A big change!"),
        ("user", "My sister is coming to help us"),
        ("assistant", "Good to know."),
    ]
    first = ["We are moving to Lyon in June"]
    second = [*first, "A big change!", "My sister is coming to help us"]

    memories, interests = await _learnt_from(rows)

    assert [_words(call) for call in memories.await_args_list] == [first, second]
    assert [_words(call) for call in interests.await_args_list] == [first, second]


async def test_a_word_that_tells_nothing_costs_no_call() -> None:
    """A typed « ok » is skipped before any provider call; a spoken one is too."""
    rows = [
        ("user", "ok"),
        ("assistant", "So, what is new?"),
        ("user", "I have started learning the cello"),
        ("assistant", "Lovely!"),
        ("user", "merci"),
    ]

    memories, interests = await _learnt_from(rows)

    heard = ["ok", "So, what is new?", "I have started learning the cello"]
    assert [_words(call) for call in memories.await_args_list] == [heard]
    assert [_words(call) for call in interests.await_args_list] == [heard]


async def test_a_failing_extractor_never_raises() -> None:
    with (
        patch(f"{MODULE}.extract_memories_background", AsyncMock(side_effect=RuntimeError("x"))),
        patch(f"{MODULE}.TrackingContext") as tracking,
    ):
        _tracking(tracking)
        await schedule_voice_learning(
            user_id=uuid.uuid4(),
            memory_enabled=True,
            conversation_id=uuid.uuid4(),
            run_id="r",
            rows=ROWS,
            language="fr",
            run_inline=True,
            timezone="UTC",
        )


async def test_the_card_is_restated_once_the_learning_persisted_its_spend() -> None:
    """The learning spends under the session's run AFTER the card: the card follows."""
    order: list[str] = []
    after = AsyncMock(side_effect=lambda: order.append("restated"))
    with (
        patch(f"{MODULE}.extract_memories_background", AsyncMock(return_value=1)),
        patch(f"{MODULE}.extract_interests_background", AsyncMock(return_value=0)),
        patch(f"{MODULE}.TrackingContext") as tracking,
    ):
        _tracking(tracking)
        tracking.return_value.__aexit__ = AsyncMock(
            side_effect=lambda *_: order.append("persisted") or False
        )
        await schedule_voice_learning(
            user_id=uuid.uuid4(),
            memory_enabled=True,
            conversation_id=uuid.uuid4(),
            run_id="live_session_x",
            rows=ROWS,
            language="fr",
            run_inline=True,
            after=after,
            timezone="UTC",
        )
    assert order == ["persisted", "restated"]


async def test_a_failed_learning_still_restates_what_it_spent() -> None:
    """The tracker persists on failure too, so the card still takes that spend."""
    after = AsyncMock()
    with (
        patch(f"{MODULE}.extract_memories_background", AsyncMock(side_effect=RuntimeError("x"))),
        patch(f"{MODULE}.TrackingContext") as tracking,
    ):
        _tracking(tracking)
        await schedule_voice_learning(
            user_id=uuid.uuid4(),
            memory_enabled=True,
            conversation_id=uuid.uuid4(),
            run_id="r",
            rows=ROWS,
            language="fr",
            run_inline=True,
            after=after,
            timezone="UTC",
        )
    after.assert_awaited_once()


async def test_no_learning_restates_nothing() -> None:
    after = AsyncMock()
    await schedule_voice_learning(
        user_id=uuid.uuid4(),
        memory_enabled=True,
        conversation_id=uuid.uuid4(),
        run_id="r",
        rows=[],
        language="fr",
        run_inline=True,
        after=after,
        timezone="UTC",
    )
    after.assert_not_awaited()
