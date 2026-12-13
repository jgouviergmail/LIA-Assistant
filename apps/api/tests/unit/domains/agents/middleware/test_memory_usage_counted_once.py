"""A memory shown several times in one turn is used once (2026-12-07).

The count is shown to the person (« 952× » beside a memory). A ReAct turn built its
profile twice, at the router's entry and in the loop's setup, and counted every
memory twice; completing the prefetched profile with the people a turn designates
would have added a third build. The turn now remembers what it already counted.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

import pytest

from src.core.config import settings
from src.domains.agents.middleware import memory_injection
from src.domains.memories.models import Memory
from tests.helpers.runtime_context import installed_runtime_context, no_runtime_context

pytestmark = pytest.mark.unit

OWNER = uuid4()


def _memory(content: str) -> Memory:
    return Memory(
        id=uuid4(),
        user_id=OWNER,
        category="preference",
        pinned=True,
        importance=0.9,
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
        last_accessed_at=None,
        usage_count=0,
        invalidated_at=None,
        content=content,
        emotional_weight=0,
        trigger_topic="",
    )


COFFEE = _memory("I take my coffee black")
TEA = _memory("I drink green tea in the afternoon")


class _Counter:
    """The usage update, stubbed: records the ids each call would count."""

    def __init__(self) -> None:
        self.counted: list[list[UUID]] = []

    def update(self, memory_ids: list[UUID]) -> str:
        self.counted.append(list(memory_ids))
        return "update scheduled"


async def _show(counter: _Counter, *memories: Memory, score: float | None = None) -> None:
    """Give memories to the model as a search found them, at the injection floor."""
    if score is None:
        score = settings.memory_min_search_score
    with (
        patch.object(memory_injection, "_update_usage_stats_db", counter.update),
        patch.object(memory_injection, "safe_fire_and_forget", Mock()),
    ):
        await memory_injection.track_memory_usage(
            str(OWNER), [(memory, score) for memory in memories]
        )


async def test_a_memory_shown_twice_in_one_turn_counts_once() -> None:
    counter = _Counter()

    with installed_runtime_context(user_id=OWNER, memory_enabled=True):
        await _show(counter, COFFEE, TEA)
        await _show(counter, COFFEE)
        await _show(counter, COFFEE, TEA)

    assert counter.counted == [[COFFEE.id, TEA.id]]


async def test_only_what_the_turn_has_not_counted_is_counted() -> None:
    counter = _Counter()

    with installed_runtime_context(user_id=OWNER, memory_enabled=True):
        await _show(counter, COFFEE)
        await _show(counter, COFFEE, TEA)

    assert counter.counted == [[COFFEE.id], [TEA.id]]


async def test_each_turn_counts_for_itself() -> None:
    counter = _Counter()

    for _turn in range(2):
        with installed_runtime_context(user_id=OWNER, memory_enabled=True):
            await _show(counter, COFFEE)

    assert counter.counted == [[COFFEE.id], [COFFEE.id]]


async def test_outside_a_turn_every_use_counts() -> None:
    counter = _Counter()

    with no_runtime_context():
        await _show(counter, COFFEE)
        await _show(counter, COFFEE)

    assert counter.counted == [[COFFEE.id], [COFFEE.id]]


class TestWhatARecallIs:
    """A recall is a fact given to the model by a search (ADR-415).

    The count of days of a passing fact starts again at each recall, so what counts
    must be what the model was given: there is no second, higher bar above the floor
    the search runs with.
    """

    async def test_a_fact_found_at_the_injection_floor_is_recalled(self) -> None:
        counter = _Counter()

        with no_runtime_context():
            await _show(counter, COFFEE, score=settings.memory_min_search_score)

        assert counter.counted == [[COFFEE.id]]

    async def test_the_recency_fallback_is_no_recall(self) -> None:
        """A message with no vector shows the most recent memories: nothing chose them."""
        counter = _Counter()

        with no_runtime_context():
            await _show(counter, COFFEE, TEA, score=0.0)

        assert counter.counted == []

    async def test_a_turn_counts_what_was_found_beside_what_was_only_recent(self) -> None:
        counter = _Counter()

        with (
            no_runtime_context(),
            patch.object(memory_injection, "_update_usage_stats_db", counter.update),
            patch.object(memory_injection, "safe_fire_and_forget", Mock()),
        ):
            await memory_injection.track_memory_usage(
                str(OWNER), [(COFFEE, 0.0), (TEA, settings.memory_min_search_score)]
            )

        assert counter.counted == [[TEA.id]]
