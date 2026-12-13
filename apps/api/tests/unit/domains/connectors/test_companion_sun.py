"""The sun at the person's place, for the companion (owner request 2026-12-11).

The avatar's night used to follow fixed civil bands (night from 22:00 to 05:00 on the
account's clock), so a December evening at 17:30 still drew a sun and a day's light.
The provider's daily summaries LIA already reads carry each day's sunrise and sunset:
every read of the days at the person's OWN place keeps them, through one door, for as
long as they say something of the days to come — never asking a provider itself.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.constants import COMPANION_SUN_CACHE_PREFIX, COMPANION_SUN_MAX_DAYS
from src.domains.connectors import companion_weather
from src.domains.connectors.companion_sun import (
    CompanionSunDay,
    companion_sun_key,
    publish_companion_sun,
    read_companion_sun,
    sun_days,
)
from src.infrastructure.cache.key_families import KeyScope, scope_of

pytestmark = pytest.mark.unit

MODULE = "src.domains.connectors.companion_sun"
#: 11 December, Paris: the sun rises at 07:39 UTC and sets at 15:53 UTC.
NOW = datetime(2026, 12, 11, 12, tzinfo=UTC)


def _epoch(moment: datetime) -> int:
    return int(moment.timestamp())


def day(offset: int, **overrides: Any) -> dict[str, Any]:
    """One provider day as ``daily_summary`` gives it, ``offset`` days after the 11th."""
    date = (NOW + timedelta(days=offset)).date()
    sunrise = datetime(date.year, date.month, date.day, 7, 39, tzinfo=UTC)
    summary: dict[str, Any] = {
        "date": date.isoformat(),
        "temp_min": 1.0,
        "temp_max": 6.0,
        "sunrise": _epoch(sunrise),
        "sunset": _epoch(sunrise + timedelta(hours=8, minutes=14)),
    }
    summary.update(overrides)
    return summary


def test_reads_each_days_sun_in_order_and_nothing_else() -> None:
    days = sun_days([day(1), day(0)])

    assert days == (
        CompanionSunDay(
            sunrise=datetime(2026, 12, 11, 7, 39, tzinfo=UTC),
            sunset=datetime(2026, 12, 11, 15, 53, tzinfo=UTC),
        ),
        CompanionSunDay(
            sunrise=datetime(2026, 12, 12, 7, 39, tzinfo=UTC),
            sunset=datetime(2026, 12, 12, 15, 53, tzinfo=UTC),
        ),
    )
    # The place stays out: an instant pair says nothing of where it was read.
    assert set(CompanionSunDay.model_fields) == {"sunrise", "sunset"}


@pytest.mark.parametrize(
    "broken",
    [
        # Polar night or day: the provider leaves a time out, never a guessed one.
        {"sunrise": None},
        {"sunset": None},
        {"sunrise": "07:39"},
        {"sunrise": True},
        {"sunrise": float("nan")},
        {"sunrise": 10**20},
        # A day whose sun sets before it rises, or that lasts longer than a day.
        {"sunset": _epoch(datetime(2026, 12, 11, 6, tzinfo=UTC))},
        {"sunset": _epoch(datetime(2026, 12, 12, 9, tzinfo=UTC))},
    ],
)
def test_a_day_without_a_readable_sun_is_left_out(broken: dict[str, Any]) -> None:
    summary = day(0)
    for key, value in broken.items():
        if value is None:
            summary.pop(key)
        else:
            summary[key] = value

    assert sun_days([summary, day(1)]) == sun_days([day(1)])


def test_keeps_at_most_the_declared_number_of_days_once_each() -> None:
    summaries = [day(offset) for offset in range(COMPANION_SUN_MAX_DAYS + 3)] + [day(0)]

    days = sun_days(summaries)

    assert len(days) == COMPANION_SUN_MAX_DAYS
    assert len(set(days)) == len(days)
    assert days[0].sunrise.date().isoformat() == "2026-12-11"


def test_anything_but_summaries_is_no_sun() -> None:
    assert sun_days([None, "x", 3, {"date": "2026-12-11"}]) == ()


def test_the_key_is_the_accounts_own_and_a_declared_cache() -> None:
    user = uuid4()

    key = companion_sun_key(user)

    assert key == f"{COMPANION_SUN_CACHE_PREFIX}:{user}"
    assert scope_of(key) == KeyScope.USER_CACHE


def _redis(eval_answer: int) -> MagicMock:
    redis = MagicMock()
    redis.eval = AsyncMock(return_value=eval_answer)
    return redis


async def test_the_days_are_kept_until_a_day_after_the_last_one_has_set() -> None:
    user = uuid4()
    redis = _redis(1)
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=redis)):
        assert await publish_companion_sun(user, [day(0), day(1)], now=NOW) is True

    script, keys, key, payload, observed_ms, ttl_ms = redis.eval.await_args.args
    # The same keep-newer rule as the weather: an older read never replaces a newer one.
    assert script == companion_weather.KEEP_NEWER_SCRIPT
    assert (keys, key) == (1, companion_sun_key(user))
    stored = json.loads(payload)
    assert stored["observed_ms"] == int(observed_ms) == int(NOW.timestamp() * 1000)
    assert [entry["sunrise"] for entry in stored["days"]] == [
        "2026-12-11T07:39:00Z",
        "2026-12-12T07:39:00Z",
    ]
    # The night after the last kept sunset is still said: kept a day beyond it.
    last_sunset = datetime(2026, 12, 12, 15, 53, tzinfo=UTC)
    assert int(ttl_ms) == int((last_sunset + timedelta(days=1) - NOW).total_seconds() * 1000)


async def test_a_day_that_set_more_than_a_day_ago_is_not_kept() -> None:
    redis = _redis(1)
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=redis)):
        # Yesterday's sun set 20 hours ago: its night is the one under way, it stays.
        assert await publish_companion_sun(uuid4(), [day(-2), day(-1), day(0)], now=NOW) is True

    stored = json.loads(redis.eval.await_args.args[3])
    assert [entry["sunset"] for entry in stored["days"]] == [
        "2026-12-10T15:53:00Z",
        "2026-12-11T15:53:00Z",
    ]


@pytest.mark.parametrize("summaries", [[], [day(-2)], None, "days", [{"date": "x"}]])
async def test_nothing_to_say_of_the_days_to_come_touches_nothing(summaries: object) -> None:
    redis = _redis(1)
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=redis)):
        assert await publish_companion_sun(uuid4(), summaries, now=NOW) is False

    redis.eval.assert_not_awaited()


async def test_an_older_read_does_not_replace_the_newer() -> None:
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=_redis(0))):
        assert await publish_companion_sun(uuid4(), [day(0)], now=NOW) is False


async def test_a_failure_never_fails_the_read_that_offered_it() -> None:
    redis = _redis(1)
    redis.eval = AsyncMock(side_effect=ConnectionError("down"))
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=redis)):
        assert await publish_companion_sun(uuid4(), [day(0)], now=NOW) is False


def _stored(*days: dict[str, Any]) -> bytes:
    kept = sun_days(list(days))
    return json.dumps(
        {"observed_ms": 0, "days": [json.loads(entry.model_dump_json()) for entry in kept]}
    ).encode()


async def test_reads_back_the_nights_day_the_lights_and_the_next_three_at_most() -> None:
    redis = MagicMock()
    redis.get = AsyncMock(return_value=_stored(day(-2), day(-1), day(0), day(1), day(2)))
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=redis)):
        days = await read_companion_sun(uuid4(), NOW)

    assert [entry.sunset.date().isoformat() for entry in days] == [
        "2026-12-10",
        "2026-12-11",
        "2026-12-12",
    ]


async def test_the_night_after_the_last_sunset_is_said_then_nothing() -> None:
    redis = MagicMock()
    redis.get = AsyncMock(return_value=_stored(day(0)))
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=redis)):
        assert len(await read_companion_sun(uuid4(), NOW + timedelta(hours=6))) == 1
        assert await read_companion_sun(uuid4(), NOW + timedelta(hours=28)) == []


@pytest.mark.parametrize(
    "raw",
    [
        None,
        b"{broken",
        b'{"days": [{"sunrise": "x", "sunset": "y"}]}',
        b'{"days": "none"}',
        b"[]",
    ],
)
async def test_nothing_or_garbage_reads_as_no_sun(raw: bytes | None) -> None:
    redis = MagicMock()
    redis.get = AsyncMock(return_value=raw)
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=redis)):
        assert await read_companion_sun(uuid4(), NOW) == []


async def test_an_unreachable_cache_reads_as_no_sun() -> None:
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(side_effect=ConnectionError("down"))):
        assert await read_companion_sun(uuid4(), NOW) == []
