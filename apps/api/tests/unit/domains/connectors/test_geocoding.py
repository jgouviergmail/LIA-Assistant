"""The city name of a point: one Google door behind a shared Redis bucket."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.domains.connectors.geocoding import _cache_key, cached_city_name, resolve_city_name

_GOOGLE = "src.domains.connectors.geocoding.google_reverse_city"
_REDIS = "src.infrastructure.cache.redis.get_redis_cache"

pytestmark = pytest.mark.unit


def test_cache_key_uses_3_decimal_precision() -> None:
    assert _cache_key(48.85661, 2.35222) == "heartbeat:geocode:48.857:2.352"
    assert _cache_key(-33.8688, 151.2093) == "heartbeat:geocode:-33.869:151.209"


def test_cache_key_same_bucket_for_nearby_coords() -> None:
    assert _cache_key(48.8566, 2.3522) == _cache_key(48.8568, 2.3521)


async def test_a_cached_bucket_is_never_geocoded_again() -> None:
    redis = AsyncMock()
    redis.get = AsyncMock(return_value="Lyon")
    google = AsyncMock()
    with patch(_REDIS, new=AsyncMock(return_value=redis)), patch(_GOOGLE, google):
        assert await resolve_city_name(45.75, 4.85) == "Lyon"

    google.assert_not_awaited()
    redis.set.assert_not_called()


async def test_a_miss_asks_google_and_shares_the_city() -> None:
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    google = AsyncMock(return_value=("Paris", "FR"))
    with patch(_REDIS, new=AsyncMock(return_value=redis)), patch(_GOOGLE, google):
        assert await resolve_city_name(48.85, 2.35) == "Paris"

    google.assert_awaited_once_with(48.85, 2.35)
    key, city = redis.set.await_args.args
    assert (key, city) == (_cache_key(48.85, 2.35), "Paris")


async def test_an_unresolved_point_is_none_and_never_cached() -> None:
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    with (
        patch(_REDIS, new=AsyncMock(return_value=redis)),
        patch(_GOOGLE, AsyncMock(return_value=None)),
    ):
        assert await resolve_city_name(0.0, 0.0) is None

    redis.set.assert_not_called()


async def test_redis_down_still_answers_from_google() -> None:
    with (
        patch(_REDIS, new=AsyncMock(side_effect=ConnectionError("down"))),
        patch(_GOOGLE, AsyncMock(return_value=("Nice", "FR"))),
    ):
        assert await resolve_city_name(43.7, 7.26) == "Nice"


class TestTheCachedNameAlone:
    """What a screen that must not geocode reads: the shared bucket, nothing else."""

    @pytest.mark.parametrize("stored", ["Lyon", b"Lyon"])
    async def test_a_cached_bucket_gives_its_name(self, stored: object) -> None:
        redis = AsyncMock()
        redis.get = AsyncMock(return_value=stored)
        google = AsyncMock()
        with patch(_REDIS, new=AsyncMock(return_value=redis)), patch(_GOOGLE, google):
            assert await cached_city_name(45.75, 4.85) == "Lyon"

        redis.get.assert_awaited_once_with(_cache_key(45.75, 4.85))
        google.assert_not_awaited()

    async def test_a_miss_is_no_name_and_never_asks_google(self) -> None:
        redis = AsyncMock()
        redis.get = AsyncMock(return_value=None)
        google = AsyncMock(return_value=("Paris", "FR"))
        with patch(_REDIS, new=AsyncMock(return_value=redis)), patch(_GOOGLE, google):
            assert await cached_city_name(48.85, 2.35) is None

        google.assert_not_awaited()
        redis.set.assert_not_called()

    @pytest.mark.parametrize(
        "redis_door",
        [
            AsyncMock(return_value=None),
            AsyncMock(side_effect=ConnectionError("down")),
        ],
        ids=["no-redis", "redis-down"],
    )
    async def test_no_cache_is_no_name(self, redis_door: AsyncMock) -> None:
        google = AsyncMock(return_value=("Nice", "FR"))
        with patch(_REDIS, new=redis_door), patch(_GOOGLE, google):
            assert await cached_city_name(43.7, 7.26) is None

        google.assert_not_awaited()

    async def test_a_failing_read_is_no_name(self) -> None:
        redis = AsyncMock()
        redis.get = AsyncMock(side_effect=TimeoutError())
        with patch(_REDIS, new=AsyncMock(return_value=redis)), patch(_GOOGLE, AsyncMock()):
            assert await cached_city_name(43.7, 7.26) is None
