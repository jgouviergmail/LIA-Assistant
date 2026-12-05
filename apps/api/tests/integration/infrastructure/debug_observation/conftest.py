"""Each observation integration owns a unique disposable Redis namespace."""

import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from src.infrastructure.debug_observation.presence import PresenceStore
from tests.redis_test_url import validated_test_redis_url


@pytest.fixture
async def store() -> AsyncIterator[PresenceStore]:
    """Use only DB 15 and release only this test's keys."""
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None, "A disposable Redis on /15 is required"
    async with Redis.from_url(url, decode_responses=True) as client:
        instance = PresenceStore(client, prefix=f"debug-test:{uuid4()}", lease_ms=1000)
        try:
            yield instance
        finally:
            keys = [key async for key in client.scan_iter(match=f"{instance.prefix}:*")]
            if keys:
                await client.delete(*keys)
