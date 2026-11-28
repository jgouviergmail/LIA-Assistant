"""The LLM response cache obeys ``LLM_CACHE_TTL_SECONDS`` and ``LLM_CACHE_ENABLED`` (2026-11-25).

Both settings were documented (``.env.example``, the router guide, the cost-budget
runbook's « raise the cache TTL » remedy) and read by nobody: the one cached call, the
semantic pivot, carried its own ``ttl_seconds=300`` and no switch could turn it off.
They are read when the call runs, so an override reaches a running worker.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.core.config import settings
from src.infrastructure.cache.llm_cache import cache_llm_response

pytestmark = pytest.mark.unit

_REDIS = "src.infrastructure.cache.llm_cache.get_redis_cache"


def _miss() -> AsyncMock:
    redis = AsyncMock()
    redis.get.return_value = None
    return redis


async def test_an_entry_lives_as_long_as_the_setting() -> None:
    @cache_llm_response()
    async def producer(text: str) -> dict[str, str]:
        return {"answer": text}

    redis = _miss()
    with (
        patch(_REDIS, new=AsyncMock(return_value=redis)),
        patch.object(settings, "llm_cache_ttl_seconds", 123),
    ):
        await producer("q-ttl")

    assert redis.set.await_args.kwargs["ex"] == 123


async def test_the_switch_turns_the_cache_off() -> None:
    calls = 0

    @cache_llm_response()
    async def producer(text: str) -> dict[str, str]:
        nonlocal calls
        calls += 1
        return {"answer": text}

    redis = _miss()
    with (
        patch(_REDIS, new=AsyncMock(return_value=redis)),
        patch.object(settings, "llm_cache_enabled", False),
    ):
        await producer("q-off")
        await producer("q-off")

    assert calls == 2
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()


async def test_an_explicit_lifetime_still_wins() -> None:
    @cache_llm_response(ttl_seconds=45)
    async def producer(text: str) -> dict[str, str]:
        return {"answer": text}

    redis = _miss()
    with (
        patch(_REDIS, new=AsyncMock(return_value=redis)),
        patch.object(settings, "llm_cache_ttl_seconds", 123),
    ):
        await producer("q-explicit")

    assert redis.set.await_args.kwargs["ex"] == 45
