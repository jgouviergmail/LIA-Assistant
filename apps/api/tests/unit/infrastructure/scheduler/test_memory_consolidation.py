"""
Unit tests for the memory consolidation helpers and the settling of one account.

Covers:
- _pick_survivor: deterministic cascade (importance > completeness > recency)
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
    _pick_survivor,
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
class TestPickSurvivor:
    """Deterministic cascade: importance > completeness > recency."""

    def test_higher_importance_wins(self):
        mem_a = _make_memory(id_="a", importance=0.9, content="short")
        mem_b = _make_memory(id_="b", importance=0.5, content="a much longer content")

        survivor, loser = _pick_survivor(mem_a, mem_b)

        assert survivor.id == "a"
        assert loser.id == "b"

    def test_higher_importance_wins_regardless_of_order(self):
        """Symmetry check: reversing the argument order should flip nothing."""
        mem_low = _make_memory(id_="low", importance=0.5)
        mem_high = _make_memory(id_="high", importance=0.9)

        survivor_ab, _ = _pick_survivor(mem_low, mem_high)
        survivor_ba, _ = _pick_survivor(mem_high, mem_low)

        assert survivor_ab.id == "high"
        assert survivor_ba.id == "high"

    def test_longer_content_wins_when_importance_equal(self):
        mem_short = _make_memory(id_="short", importance=0.7, content="short")
        mem_long = _make_memory(id_="long", importance=0.7, content="a much longer content string")

        survivor, loser = _pick_survivor(mem_short, mem_long)

        assert survivor.id == "long"
        assert loser.id == "short"

    def test_recency_wins_when_importance_and_length_equal(self):
        mem_old = _make_memory(id_="old", importance=0.7, content="same", age_days=30)
        mem_new = _make_memory(id_="new", importance=0.7, content="same", age_days=5)

        survivor, loser = _pick_survivor(mem_old, mem_new)

        assert survivor.id == "new"
        assert loser.id == "old"

    def test_none_created_at_loses_to_dated_memory(self):
        """Defensive: a memory with no created_at shouldn't win the recency tiebreaker."""
        mem_dated = _make_memory(id_="dated", importance=0.7, content="same", age_days=10)
        mem_undated = _make_memory(id_="undated", importance=0.7, content="same")
        mem_undated.created_at = None

        survivor, _ = _pick_survivor(mem_dated, mem_undated)

        assert survivor.id == "dated"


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


def _row(id_: str, *, importance: float = 0.7, category: str = "preference") -> SimpleNamespace:
    row = _make_memory(id_=id_, importance=importance, category=category)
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

    async def test_a_consumed_row_is_never_stamped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        merge = AsyncMock(return_value=True)
        monkeypatch.setattr(memory_consolidation, "_apply_merge", merge)
        loser, survivor = _row("a", importance=0.5), _row("b", importance=0.9)
        repo = _FakeRepo([loser, survivor], {"a": [(survivor, 0.97)]})

        outcome = await _consolidate_account(repo, "u", _thresholds())

        assert outcome.merges_applied == 1
        assert repo.stamped == ["b"]
        merge.assert_awaited_once_with(repo, survivor, loser)

    async def test_a_withdrawn_merge_leaves_its_row_unchecked(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(memory_consolidation, "_apply_merge", AsyncMock(return_value=False))
        a, b = _row("a", importance=0.9), _row("b", importance=0.5)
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
