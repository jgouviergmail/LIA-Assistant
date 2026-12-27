"""A subject worked for nothing is shown to the next decisions, for a few hours only.

A pass every half hour reads the same sources: without this memory, a subject whose work
found nothing would be retained and worked again at each pass, paid calls for a silence.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.core.config import settings
from src.core.constants import HEARTBEAT_WORKED_MEMORY_MAX, REDIS_KEY_HEARTBEAT_WORKED_PREFIX
from src.domains.heartbeat.worked_memory import recent_worked, remember_worked

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
_PARIS = ZoneInfo("Europe/Paris")


class _Redis:
    """The four list commands the memory uses, on a dict."""

    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}
        self.ttl: dict[str, int] = {}

    def pipeline(self, transaction: bool = True) -> _Redis:
        return self

    async def __aenter__(self) -> _Redis:
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    def lpush(self, key: str, value: str) -> None:
        self.lists.setdefault(key, []).insert(0, value)

    def ltrim(self, key: str, start: int, end: int) -> None:
        self.lists[key] = self.lists.get(key, [])[start : end + 1]

    def expire(self, key: str, seconds: int) -> None:
        self.ttl[key] = seconds

    async def execute(self) -> None:
        return None

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        return self.lists.get(key, [])[start : end + 1]


@pytest.fixture
def redis() -> Any:
    store = _Redis()
    with patch(
        "src.domains.heartbeat.worked_memory.get_redis_cache", new=AsyncMock(return_value=store)
    ):
        yield store


async def test_a_subject_remembered_is_shown_in_the_persons_zone(redis: _Redis) -> None:
    user_id = uuid4()

    await remember_worked(user_id, "Dinner on Saturday: nothing to prepare", now=NOW)
    shown = await recent_worked(user_id, zone=_PARIS, now=NOW + timedelta(hours=1))

    assert shown == [
        {"created_at": "2026-12-26 10:00", "subject": "Dinner on Saturday: nothing to prepare"}
    ]
    key = f"{REDIS_KEY_HEARTBEAT_WORKED_PREFIX}{user_id}"
    assert redis.ttl[key] == settings.heartbeat_worked_memory_hours * 3600


async def test_a_subject_older_than_the_memory_is_no_longer_shown(redis: _Redis) -> None:
    user_id = uuid4()
    await remember_worked(user_id, "old", now=NOW)

    later = NOW + timedelta(hours=settings.heartbeat_worked_memory_hours, minutes=1)

    assert await recent_worked(user_id, zone=_PARIS, now=later) == []


async def test_only_the_newest_subjects_are_kept(redis: _Redis) -> None:
    user_id = uuid4()
    for index in range(HEARTBEAT_WORKED_MEMORY_MAX + 3):
        await remember_worked(user_id, f"subject {index}", now=NOW)

    shown = await recent_worked(user_id, zone=_PARIS, now=NOW)

    assert len(shown) == HEARTBEAT_WORKED_MEMORY_MAX
    assert shown[0]["subject"] == f"subject {HEARTBEAT_WORKED_MEMORY_MAX + 2}"


async def test_a_store_that_cannot_be_read_shows_nothing_and_stops_nothing() -> None:
    with patch(
        "src.domains.heartbeat.worked_memory.get_redis_cache",
        new=AsyncMock(side_effect=ConnectionError("down")),
    ):
        await remember_worked(uuid4(), "x", now=NOW)
        assert await recent_worked(uuid4(), zone=_PARIS, now=NOW) == []


async def test_an_entry_that_does_not_read_is_skipped(redis: _Redis) -> None:
    user_id = uuid4()
    redis.lists[f"{REDIS_KEY_HEARTBEAT_WORKED_PREFIX}{user_id}"] = ["not json", '{"at": 3}']

    assert await recent_worked(user_id, zone=_PARIS, now=NOW) == []
