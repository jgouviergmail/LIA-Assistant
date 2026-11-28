"""The instance-wide weather cache: best-effort, shape-checked, always with a TTL."""

from __future__ import annotations

from typing import Any, TypedDict
from unittest.mock import AsyncMock

import pytest
from pydantic import TypeAdapter

from src.domains.connectors.clients import google_weather_cache
from src.domains.connectors.clients.google_weather_cache import point_key, read_point, write_point
from src.infrastructure.cache.key_families import KeyScope, scope_of

pytestmark = pytest.mark.unit


class _Shape(TypedDict):
    days: list[int]


_SHAPE = TypeAdapter(_Shape)


class _FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expiries: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def set(self, key: str, value: str, ex: int) -> None:
        self.values[key] = value
        self.expiries[key] = ex


@pytest.fixture
def redis(monkeypatch: pytest.MonkeyPatch) -> _FakeRedis:
    fake = _FakeRedis()
    monkeypatch.setattr(google_weather_cache, "get_redis_cache", AsyncMock(return_value=fake))
    return fake


def test_the_key_names_a_point_and_a_language_never_an_account() -> None:
    key = point_key("weather:days", 48.85661, 2.35222, "zh-CN")

    assert key == "weather:days:48.857:2.352:zh-CN"
    assert scope_of(key) is KeyScope.GLOBAL
    assert scope_of(point_key("weather:alerts", 1, 2, "fr")) is KeyScope.GLOBAL
    assert scope_of(point_key("weather:environment", 1, 2, "fr")) is KeyScope.GLOBAL


async def test_a_written_value_reads_back_with_its_ttl(redis: _FakeRedis) -> None:
    await write_point("weather:days:1.000:2.000:fr", {"days": [1, 2]}, 600)

    assert await read_point("weather:days:1.000:2.000:fr", _SHAPE) == {"days": [1, 2]}
    assert redis.expiries == {"weather:days:1.000:2.000:fr": 600}


async def test_a_miss_is_none(redis: _FakeRedis) -> None:
    assert await read_point("weather:days:1.000:2.000:fr", _SHAPE) is None


async def test_a_value_of_another_shape_is_a_miss(redis: _FakeRedis) -> None:
    redis.values["weather:days:1.000:2.000:fr"] = '{"days": "not a list"}'

    assert await read_point("weather:days:1.000:2.000:fr", _SHAPE) is None


@pytest.mark.parametrize("failure", [ConnectionError("down"), TimeoutError()])
async def test_a_redis_failure_is_a_miss_and_a_skipped_write(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    broken: Any = AsyncMock()
    broken.get.side_effect = failure
    broken.set.side_effect = failure
    monkeypatch.setattr(google_weather_cache, "get_redis_cache", AsyncMock(return_value=broken))

    assert await read_point("weather:days:1.000:2.000:fr", _SHAPE) is None
    await write_point("weather:days:1.000:2.000:fr", {"days": []}, 600)
