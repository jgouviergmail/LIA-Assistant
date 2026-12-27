"""
Unit tests for the memory consolidation helpers and the settling of one account.

Covers:
- _replacement: a memory replaces an older one whose every word it says
- _should_skip: category/emotional divergence rules
- _consolidate_account: which memories a pass stamps as compared, which it leaves
  pending, and how the pair budget is spent (ADR-405)

The SQL (exact similarity, active set, the conditional stamp) is exercised on real
PostgreSQL in tests/integration/test_memory_consolidation_incremental.py.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.infrastructure.scheduler import memory_consolidation
from src.infrastructure.scheduler.memory_consolidation import (
    _consolidate_account,
    _replacement,
    _should_skip,
    _Thresholds,
)


def _make_memory(
    *,
    id_: str = "uuid",
    importance: float = 0.7,
    content: str = "content",
    category: str = "preference",
    emotional_weight: int = 0,
    age_days: int = 0,
):
    return SimpleNamespace(
        id=id_,
        importance=importance,
        content=content,
        category=category,
        emotional_weight=emotional_weight,
        created_at=datetime.now(UTC) - timedelta(days=age_days),
    )


@pytest.mark.unit
class TestWhatReplacesWhat:
    """The older memory leaves only when the newer one says everything it said."""

    def test_the_newer_that_adds_to_the_older_replaces_it_whatever_their_importance(self):
        older = _make_memory(content="I live in Lyon", importance=0.9, age_days=30)
        newer = _make_memory(content="I live in Lyon with my sister", importance=0.5)

        assert _replacement(older, newer) == (newer, older)
        assert _replacement(newer, older) == (newer, older)

    def test_the_newer_of_two_that_say_the_same_replaces_the_other(self):
        older = _make_memory(content="I live in Lyon.", age_days=30)
        newer = _make_memory(content="I live in Lyon", age_days=5)

        assert _replacement(older, newer) == (newer, older)

    def test_the_last_thing_said_is_never_replaced_by_an_older_memory(self):
        """« I drink coffee » after « I do not drink coffee »: the older one says every word."""
        older = _make_memory(content="I do not drink coffee", importance=0.9, age_days=30)
        newer = _make_memory(content="I drink coffee", importance=0.5)

        assert _replacement(older, newer) is None
        assert _replacement(newer, older) is None

    def test_two_facts_that_read_alike_both_stay(self):
        peanuts = _make_memory(content="I am allergic to peanuts", age_days=30)
        pollen = _make_memory(content="I am allergic to pollen")

        assert _replacement(peanuts, pollen) is None

    def test_of_two_memories_filed_at_the_same_instant_the_one_that_says_more_stays(self):
        """An import files its rows together: no order says which was said last."""
        short = _make_memory(content="I live in Lyon")
        long = _make_memory(content="I live in Lyon with my sister")
        long.created_at = short.created_at

        assert _replacement(short, long) == (long, short)
        assert _replacement(long, short) == (long, short)


@pytest.mark.unit
class TestShouldSkip:
    """Skip rules: category divergence and emotional weight gap."""

    EMOTIONAL_DIFF_SKIP = 5

    def test_same_category_similar_weights_not_skipped(self):
        mem_a = _make_memory(category="preference", emotional_weight=3)
        mem_b = _make_memory(category="preference", emotional_weight=5)

        result = _should_skip(mem_a, mem_b, self.EMOTIONAL_DIFF_SKIP)

        assert result is None

    def test_different_categories_skipped(self):
        mem_a = _make_memory(category="preference", emotional_weight=3)
        mem_b = _make_memory(category="event", emotional_weight=3)

        result = _should_skip(mem_a, mem_b, self.EMOTIONAL_DIFF_SKIP)

        assert result == "categories_differ"

    def test_emotional_diff_exceeding_threshold_skipped(self):
        mem_a = _make_memory(category="sensitivity", emotional_weight=-7)
        mem_b = _make_memory(category="sensitivity", emotional_weight=2)

        result = _should_skip(mem_a, mem_b, self.EMOTIONAL_DIFF_SKIP)

        assert result == "emotional_diff"

    def test_emotional_diff_at_threshold_not_skipped(self):
        """Boundary: |weight_a - weight_b| == threshold → not skipped (> only)."""
        mem_a = _make_memory(category="preference", emotional_weight=0)
        mem_b = _make_memory(category="preference", emotional_weight=5)

        result = _should_skip(mem_a, mem_b, self.EMOTIONAL_DIFF_SKIP)

        assert result is None

    def test_category_check_precedes_emotional_check(self):
        """When both fail, category reason takes priority."""
        mem_a = _make_memory(category="preference", emotional_weight=-7)
        mem_b = _make_memory(category="event", emotional_weight=5)

        result = _should_skip(mem_a, mem_b, self.EMOTIONAL_DIFF_SKIP)

        assert result == "categories_differ"


@pytest.mark.unit
class TestApplyMerge:
    """Invalid pair identities are refused before any SQL; PG tests cover writes."""

    @pytest.mark.parametrize("same_owner", [True, False])
    async def test_same_memory_or_foreign_owner_cannot_be_merged(self, same_owner):
        from unittest.mock import AsyncMock, MagicMock
        from uuid import uuid4

        from src.infrastructure.scheduler.memory_consolidation import _apply_merge

        repo = MagicMock()
        repo.db.execute = AsyncMock()
        survivor = MagicMock(id=uuid4(), user_id=uuid4())
        loser = MagicMock(
            id=survivor.id if same_owner else uuid4(),
            user_id=survivor.user_id if same_owner else uuid4(),
        )
        assert await _apply_merge(repo, survivor, loser) is False
        repo.db.execute.assert_not_awaited()


class _FakeRepo:
    """One account's three statements over an in-memory store."""

    def __init__(
        self,
        unchecked: list[SimpleNamespace],
        neighbours: dict[str, list[tuple[SimpleNamespace, float]]],
        *,
        stamp_ok: bool = True,
    ) -> None:
        self.db = None
        self._unchecked = unchecked
        self._neighbours = neighbours
        self._stamp_ok = stamp_ok
        self.stamped: list[str] = []

    async def get_unchecked_for_consolidation(self, user_id: str) -> list[SimpleNamespace]:
        return list(self._unchecked)

    async def find_near_duplicates(
        self, memory_id: str, user_id: str, similarity_threshold: float, limit: int
    ) -> list[tuple[SimpleNamespace, float]]:
        return self._neighbours.get(memory_id, [])[:limit]

    async def mark_consolidation_checked(
        self, memory_id: str, user_id: str, seen_updated_at: datetime
    ) -> bool:
        if self._stamp_ok:
            self.stamped.append(memory_id)
        return self._stamp_ok


def _row(
    id_: str,
    *,
    importance: float = 0.7,
    category: str = "preference",
    content: str = "content",
    age_days: int = 0,
) -> SimpleNamespace:
    row = _make_memory(
        id_=id_, importance=importance, category=category, content=content, age_days=age_days
    )
    row.updated_at = row.created_at
    return row


def _thresholds(max_pairs: int = 50) -> _Thresholds:
    return _Thresholds(similarity=0.9, max_pairs=max_pairs, emotional_diff_skip=5)


@pytest.mark.unit
class TestSettlingAnAccount:
    async def test_a_row_without_neighbours_is_stamped_without_spending_budget(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        merge = AsyncMock(return_value=True)
        monkeypatch.setattr(memory_consolidation, "_apply_merge", merge)
        repo = _FakeRepo([_row("a"), _row("b")], {})

        outcome = await _consolidate_account(repo, "u", _thresholds(max_pairs=1))

        assert repo.stamped == ["a", "b"]
        assert (outcome.memories_checked, outcome.pairs_found) == (2, 0)
        merge.assert_not_awaited()

    async def test_the_pair_budget_leaves_rows_with_unexamined_pairs_pending(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(memory_consolidation, "_apply_merge", AsyncMock(return_value=True))
        a = _row("a", category="preference")
        x, y = _row("x", category="personal"), _row("y", category="event")
        repo = _FakeRepo([a, _row("b")], {"a": [(x, 0.95), (y, 0.93)]})

        outcome = await _consolidate_account(repo, "u", _thresholds(max_pairs=1))

        assert (outcome.pairs_found, outcome.skipped_categories_differ) == (1, 1)
        assert repo.stamped == ["b"]
        assert (outcome.memories_checked, outcome.memories_pending) == (1, 1)

    async def test_a_pair_examined_from_one_side_is_not_examined_again(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(memory_consolidation, "_apply_merge", AsyncMock(return_value=True))
        a, b = _row("a", category="preference"), _row("b", category="personal")
        repo = _FakeRepo([a, b], {"a": [(b, 0.95)], "b": [(a, 0.95)]})

        outcome = await _consolidate_account(repo, "u", _thresholds())

        assert outcome.pairs_found == 1
        assert repo.stamped == ["a", "b"]

    async def test_facts_that_only_read_alike_are_settled_and_use_up_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """They stay for good: were each a pair of the budget, a store holding many of
        them would keep the oldest pending and never reach the others."""
        merge = AsyncMock(return_value=True)
        monkeypatch.setattr(memory_consolidation, "_apply_merge", merge)
        march = _row("march", content="A weekend in Lyon in March", age_days=9)
        others = [
            _row(month, content=f"A weekend in Lyon in {month}")
            for month in ("May", "June", "July")
        ]
        told_twice = _row("again", content="A weekend in Lyon in March with Lea")
        repo = _FakeRepo(
            [march, *others],
            {"march": [*((other, 0.96) for other in others), (told_twice, 0.95)]},
        )

        outcome = await _consolidate_account(repo, "u", _thresholds(max_pairs=4))

        assert (outcome.skipped_distinct, outcome.merges_applied) == (3, 1)
        assert outcome.pairs_found == 4
        assert repo.stamped == ["May", "June", "July"]
        merge.assert_awaited_once_with(repo, told_twice, march)

    async def test_distinct_facts_leave_the_budget_to_the_pairs_that_need_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        merge = AsyncMock(return_value=True)
        monkeypatch.setattr(memory_consolidation, "_apply_merge", merge)
        peanuts = _row("peanuts", content="Allergic to peanuts", age_days=9)
        pollen = _row("pollen", content="Allergic to pollen", age_days=8)
        lyon, again = _row("lyon", content="In Lyon", age_days=7), _row("again", content="in Lyon")
        repo = _FakeRepo([peanuts, lyon], {"peanuts": [(pollen, 0.95)], "lyon": [(again, 0.99)]})

        outcome = await _consolidate_account(repo, "u", _thresholds(max_pairs=1))

        assert (outcome.skipped_distinct, outcome.merges_applied) == (1, 1)
        assert repo.stamped == ["peanuts"]

    async def test_a_consumed_row_is_never_stamped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        merge = AsyncMock(return_value=True)
        monkeypatch.setattr(memory_consolidation, "_apply_merge", merge)
        loser, survivor = _row("a", age_days=9), _row("b")
        repo = _FakeRepo([loser, survivor], {"a": [(survivor, 0.97)]})

        outcome = await _consolidate_account(repo, "u", _thresholds())

        assert outcome.merges_applied == 1
        assert repo.stamped == ["b"]
        merge.assert_awaited_once_with(repo, survivor, loser)

    async def test_a_withdrawn_merge_leaves_its_row_unchecked(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(memory_consolidation, "_apply_merge", AsyncMock(return_value=False))
        a, b = _row("a", age_days=9), _row("b")
        repo = _FakeRepo([a], {"a": [(b, 0.97)]})

        outcome = await _consolidate_account(repo, "u", _thresholds())

        assert repo.stamped == []
        assert (outcome.skipped_changed, outcome.memories_pending) == (1, 1)

    async def test_a_row_changed_since_the_read_keeps_no_stamp(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(memory_consolidation, "_apply_merge", AsyncMock(return_value=True))
        repo = _FakeRepo([_row("a")], {}, stamp_ok=False)

        outcome = await _consolidate_account(repo, "u", _thresholds())

        assert (outcome.memories_checked, outcome.memories_pending) == (0, 1)
