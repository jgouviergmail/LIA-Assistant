"""A labelling pass starts at another account each minute, and loses none."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from src.domains.news.labels.automatic import _ROTATION_SECONDS, _rotated

pytestmark = pytest.mark.unit

_AT = datetime(2026, 12, 2, 6, 0, tzinfo=UTC)


def _readers(count: int) -> list[tuple[UUID, str]]:
    return [(uuid4(), "fr") for _ in range(count)]


def test_every_account_is_served_once_whatever_the_minute() -> None:
    readers = _readers(5)
    for minute in range(12):
        rotated = _rotated(readers, _AT + timedelta(minutes=minute))
        assert sorted(rotated) == sorted(readers)


def test_each_account_opens_a_pass_in_turn() -> None:
    """Under a deadline, the account a pass starts with is the one sure to be judged."""
    readers = _readers(4)
    first = [
        _rotated(readers, _AT + timedelta(seconds=step * _ROTATION_SECONDS))[0]
        for step in range(len(readers))
    ]

    assert sorted(first) == sorted(readers)


def test_the_order_holds_within_a_minute_and_keeps_its_sequence() -> None:
    readers = _readers(3)
    early = _rotated(readers, _AT)
    late = _rotated(readers, _AT + timedelta(seconds=_ROTATION_SECONDS - 1))

    assert early == late
    # A rotation, never a shuffle: the fairness cursor's sequence is kept.
    start = readers.index(early[0])
    assert early == readers[start:] + readers[:start]


def test_no_account_is_no_error() -> None:
    assert _rotated([], _AT) == []
