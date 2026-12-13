"""The companion's sun on a REAL Redis: the newer read stays, kept until its last day has set.

Readers of the days at the person's place offer them at their own pace, from several
workers. Only the script on the server keeps an older read from replacing a newer one
(ADR-294, follow-up of 2026-12-11); only a real Redis says how long the days are kept.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from src.domains.connectors.companion_sun import (
    companion_sun_key,
    publish_companion_sun,
    read_companion_sun,
)
from src.infrastructure.cache.redis import get_redis_cache

pytestmark = pytest.mark.integration


def _days(first_sunrise: datetime, count: int) -> list[dict[str, Any]]:
    return [
        {
            "date": (first_sunrise + timedelta(days=offset)).date().isoformat(),
            "sunrise": int((first_sunrise + timedelta(days=offset)).timestamp()),
            "sunset": int((first_sunrise + timedelta(days=offset, hours=9)).timestamp()),
        }
        for offset in range(count)
    ]


async def test_a_newer_read_replaces_an_older_one_and_never_the_reverse() -> None:
    user = uuid4()
    redis = await get_redis_cache()
    now = datetime.now(UTC)
    sunrise = now.replace(microsecond=0) - timedelta(hours=1)
    try:
        assert await publish_companion_sun(user, _days(sunrise, 2), now=now) is True
        later = now + timedelta(seconds=5)
        assert await publish_companion_sun(user, _days(sunrise, 3), now=later) is True
        # An older read landing late keeps the newer one.
        assert await publish_companion_sun(user, _days(sunrise, 1), now=now) is False

        days = await read_companion_sun(user, later)
        assert [day.sunrise for day in days] == [
            sunrise + timedelta(days=offset) for offset in range(3)
        ]
        # Kept a day beyond the last kept sunset (its night), and no longer.
        ttl_ms = await redis.pttl(companion_sun_key(user))
        last_night_ends = sunrise + timedelta(days=3, hours=9)
        expected_ms = (last_night_ends - later) / timedelta(milliseconds=1)
        assert expected_ms - 5_000 <= ttl_ms <= expected_ms
    finally:
        await redis.delete(companion_sun_key(user))


async def test_racing_readers_leave_the_newest_read() -> None:
    user = uuid4()
    redis = await get_redis_cache()
    now = datetime.now(UTC)
    sunrise = now.replace(microsecond=0) - timedelta(hours=1)
    try:
        await asyncio.gather(
            *(
                publish_companion_sun(
                    user, _days(sunrise, count), now=now + timedelta(seconds=count)
                )
                for count in range(1, 6)
            )
        )

        stored = await redis.get(companion_sun_key(user))
        assert stored is not None
        # The newest read held five days; every older one fewer.
        assert len(json.loads(stored)["days"]) == 5
    finally:
        await redis.delete(companion_sun_key(user))
