"""When an account's calendar is read again for its anticipated moments (owner decision 2026-12-12).

Detection and service are two clocks: the sweep serves every few minutes, and reads a calendar
to detect at most every ``moments_detect_interval_minutes``, or sooner when an event it read ends
(a follow-up is filed once its event has ended). What is pinned:

- **an account just read is not read again** until its mark lapses;
- **the mark lapses at the interval, or when the next event ends**, whichever comes first;
- **a Redis that cannot answer is a pass that reads**: never fewer reads than needed, never
  more than before the two clocks.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.moments.cadence import detection_done, detection_due, hold_seconds

pytestmark = pytest.mark.unit

_MODULE = "src.domains.moments.cadence"
USER = uuid4()
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


class _FakeRedis:
    def __init__(self, *, broken: bool = False) -> None:
        self.store: dict[str, str] = {}
        self.ttl: dict[str, int] = {}
        self.broken = broken

    async def exists(self, key: str) -> int:
        if self.broken:
            raise ConnectionError("redis is down")
        return int(key in self.store)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        if self.broken:
            raise ConnectionError("redis is down")
        assert ex, "a mark is never kept without a TTL"
        self.store[key] = value
        self.ttl[key] = ex
        return True


def _interval() -> int:
    return settings.moments_detect_interval_minutes * 60


class TestTheClock:
    async def test_an_account_never_read_is_due(self) -> None:
        with patch(f"{_MODULE}.get_redis_cache", new=AsyncMock(return_value=_FakeRedis())):
            assert await detection_due(USER) is True

    async def test_an_account_just_read_is_not_due(self) -> None:
        redis = _FakeRedis()
        with patch(f"{_MODULE}.get_redis_cache", new=AsyncMock(return_value=redis)):
            await detection_done(USER, now=NOW, next_end=None)

            assert await detection_due(USER) is False
        assert list(redis.ttl.values()) == [_interval()]

    async def test_a_redis_that_cannot_answer_is_a_pass_that_reads(self) -> None:
        broken = AsyncMock(return_value=_FakeRedis(broken=True))
        with patch(f"{_MODULE}.get_redis_cache", new=broken):
            await detection_done(USER, now=NOW, next_end=None)

            assert await detection_due(USER) is True


class TestHowLongItWaits:
    def test_the_interval_when_no_event_ends_sooner(self) -> None:
        assert hold_seconds(NOW, None) == _interval()

    def test_until_the_next_event_ends_when_it_is_sooner(self) -> None:
        assert hold_seconds(NOW, NOW + timedelta(minutes=7)) == 7 * 60

    def test_an_end_past_the_interval_waits_the_interval(self) -> None:
        later = NOW + timedelta(seconds=_interval() + 600)

        assert hold_seconds(NOW, later) == _interval()

    def test_never_less_than_a_second(self) -> None:
        assert hold_seconds(NOW, NOW + timedelta(milliseconds=200)) == 1
