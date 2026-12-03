"""Real Redis proves late writers cannot replace or renew a newer observation."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from src.core.constants import MEDIA_TMDB_CACHE_PREFIX, MEDIA_TMDB_LIST_TTL_SECONDS
from src.domains.media import tmdb_observation_cache
from src.domains.media.stream_models import Availability, WatchOffer
from src.domains.media.works import WorkRef
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


@pytest.fixture
async def cache(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Redis]:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None, "A disposable TEST_REDIS_URL on /15 is required"
    async with Redis.from_url(url, decode_responses=True) as client:

        async def current() -> Redis:
            return client

        monkeypatch.setattr(tmdb_observation_cache, "get_redis_cache", current)
        yield client


def _observation(stamp: datetime, provider: int = 8) -> Availability:
    return Availability(
        ref=WorkRef(kind="tv", tmdb_id=42),
        country="FR",
        observed_at=stamp,
        expires_at=stamp + timedelta(seconds=MEDIA_TMDB_LIST_TTL_SECONDS),
        offers=(WatchOffer(provider_id=provider, monetization="flatrate"),),
    )


async def test_late_old_and_equal_writes_preserve_the_newer_body_and_ttl(cache: Redis) -> None:
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:proof:{uuid4()}"
    now = datetime.now(UTC)
    old, new = _observation(now - timedelta(seconds=1), 119), _observation(now)
    try:
        assert await tmdb_observation_cache.write_observation(key, new, retention_seconds=60)
        before = await cache.pttl(key)
        await asyncio.sleep(0.02)
        assert not await tmdb_observation_cache.write_observation(key, old, retention_seconds=600)
        assert not await tmdb_observation_cache.write_observation(key, new, retention_seconds=600)
        assert await cache.pttl(key) < before
        assert await tmdb_observation_cache.read_observation(key, Availability, now=now) == new
    finally:
        await cache.delete(key)


async def test_invalid_reader_cannot_delete_a_concurrent_valid_replacement(
    cache: Redis, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:proof:{uuid4()}"
    now = datetime.now(UTC)
    valid = _observation(now)
    original = tmdb_observation_cache._discard_invalid

    async def replaced_before_discard(key: str, raw: str | bytes) -> None:
        assert await tmdb_observation_cache.write_observation(key, valid, retention_seconds=60)
        await original(key, raw)

    monkeypatch.setattr(tmdb_observation_cache, "_discard_invalid", replaced_before_discard)
    try:
        await cache.set(key, "broken", ex=60)
        assert await tmdb_observation_cache.read_observation(key, Availability, now=now) is None
        assert await tmdb_observation_cache.read_observation(key, Availability, now=now) == valid
    finally:
        await cache.delete(key)


async def test_expiry_is_the_observation_deadline_even_while_redis_retains_it(cache: Redis) -> None:
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:proof:{uuid4()}"
    now = datetime.now(UTC)
    item = _observation(now - timedelta(seconds=MEDIA_TMDB_LIST_TTL_SECONDS - 1))
    try:
        await tmdb_observation_cache.write_observation(key, item, retention_seconds=60)
        assert await tmdb_observation_cache.read_observation(key, Availability, now=now) == item
        assert (
            await tmdb_observation_cache.read_observation(key, Availability, now=item.expires_at)
            is None
        )
        assert await cache.exists(key)
        assert (
            await tmdb_observation_cache.read_observation(
                key, Availability, now=item.expires_at, allow_stale=True
            )
            == item
        )
    finally:
        await cache.delete(key)


async def test_two_writers_converge_to_the_newest_source_instant(cache: Redis) -> None:
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:proof:{uuid4()}"
    now = datetime.now(UTC)
    versions = [_observation(now - timedelta(microseconds=i), 8 + i) for i in range(32)]
    try:
        await asyncio.gather(
            *(
                tmdb_observation_cache.write_observation(key, item, retention_seconds=60)
                for item in reversed(versions)
            )
        )
        assert (
            await tmdb_observation_cache.read_observation(key, Availability, now=now) == versions[0]
        )
    finally:
        await cache.delete(key)


@pytest.mark.parametrize("corruption", ["stamp", "future", "shape"])
async def test_a_corrupt_entry_cannot_prevent_its_valid_replacement(
    cache: Redis, corruption: str
) -> None:
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:proof:{uuid4()}"
    now = datetime.now(UTC)
    item = _observation(now)
    invalid = _observation(now + timedelta(days=1)) if corruption == "future" else item
    stamp = invalid.observed_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    poisoned = {
        "stamp": "z" * 27 if corruption == "stamp" else stamp,
        "value": "{}" if corruption == "shape" else invalid.model_dump_json(),
    }
    try:
        await cache.set(key, json.dumps(poisoned), ex=60)
        assert await tmdb_observation_cache.read_observation(key, Availability, now=now) is None
        assert await tmdb_observation_cache.write_observation(key, item, retention_seconds=60)
        assert await tmdb_observation_cache.read_observation(key, Availability, now=now) == item
    finally:
        await cache.delete(key)
