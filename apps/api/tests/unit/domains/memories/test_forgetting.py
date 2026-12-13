"""When a passing fact fades (ADR-415).

A memory has two lifetimes. A lasting one (pinned, or a directive) never fades. A
passing fact fades once nothing recalled it for the number of days its owner chose,
counted from its last recall, or from its creation when it was never recalled. The
day it will fade is a fact the screen shows: it is computed here, once.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from src.domains.memories.forgetting import fades_at, fading_days_of
from src.domains.memories.models import Memory
from src.domains.users.models import User

pytestmark = pytest.mark.unit

_CREATED = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
_RECALLED = datetime(2026, 6, 10, 21, 30, tzinfo=UTC)


def _memory(
    *,
    category: str = "event",
    pinned: bool = False,
    last_accessed_at: datetime | None = None,
    invalidated_at: datetime | None = None,
) -> Memory:
    return Memory(
        id=uuid4(),
        user_id=uuid4(),
        category=category,
        pinned=pinned,
        content="A trip in April",
        created_at=_CREATED,
        last_accessed_at=last_accessed_at,
        invalidated_at=invalidated_at,
    )


def test_a_fact_never_recalled_fades_that_many_days_after_it_was_noted() -> None:
    assert fades_at(_memory(), 180) == _CREATED + timedelta(days=180)


def test_a_recall_starts_the_count_again() -> None:
    assert fades_at(_memory(last_accessed_at=_RECALLED), 180) == _RECALLED + timedelta(days=180)


def test_the_count_is_the_owner_s_own() -> None:
    assert fades_at(_memory(last_accessed_at=_RECALLED), 30) == _RECALLED + timedelta(days=30)


def test_a_pinned_fact_never_fades() -> None:
    assert fades_at(_memory(pinned=True), 180) is None


@pytest.mark.parametrize("pinned", [True, False])
def test_a_directive_never_fades_whatever_its_pin(pinned: bool) -> None:
    assert fades_at(_memory(category="procedural", pinned=pinned), 180) is None


def test_a_memory_that_left_the_active_set_has_no_day_to_fade() -> None:
    assert fades_at(_memory(invalidated_at=_RECALLED), 180) is None


class TestAnAccountWhoseMemoryIsOff:
    """Nothing fades for it (the nightly statement skips it), so no day is announced."""

    def test_its_facts_have_no_day_to_fade(self) -> None:
        assert fades_at(_memory(last_accessed_at=_RECALLED), None) is None

    def test_it_has_no_count_running(self) -> None:
        account = User(memory_enabled=False, memory_passing_retention_days=30)

        assert fading_days_of(account) is None

    def test_an_account_whose_memory_is_on_counts_its_own_days(self) -> None:
        account = User(memory_enabled=True, memory_passing_retention_days=30)

        assert fading_days_of(account) == 30
