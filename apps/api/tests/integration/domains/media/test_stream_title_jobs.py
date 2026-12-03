"""Private title-search requests join once and cannot overwrite a gesture's original inputs."""

import os
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from src.domains.media import stream_title_jobs
from src.domains.media.stream_admission import AdmissionAuthority
from src.domains.media.stream_models import StreamQuery
from src.domains.media.stream_title_jobs import request_title_search
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


async def test_search_request_is_owner_scoped_encrypted_and_input_stable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    async with Redis.from_url(url, decode_responses=True) as cache:
        authority = AdmissionAuthority(cache, namespace=f"media:tmdb:proof:{uuid4()}")

        async def current() -> AdmissionAuthority:
            return authority

        async def available() -> None:
            return None

        monkeypatch.setattr(stream_title_jobs, "stream_authority", current)
        monkeypatch.setattr(stream_title_jobs, "ensure_stream_available", available)
        user, request_id = uuid4(), uuid4()
        query = StreamQuery(country="FR", language="fr")
        first = await request_title_search(
            user, request_id, text="A private title", query=query, limit=5
        )
        second = await request_title_search(
            user, request_id, text="A private title", query=query, limit=5
        )
        assert first.state.attempt == second.state.attempt
        assert first.result is None
        with pytest.raises(ValueError):
            await request_title_search(
                user, request_id, text="A different title", query=query, limit=5
            )
        other = await request_title_search(
            uuid4(), request_id, text="A private title", query=query, limit=5
        )
        assert other.state.attempt != first.state.attempt
        keys = [key async for key in cache.scan_iter(match=f"media:stream:search:{user}:*")]
        assert keys
        for key in keys:
            assert "private title" not in await cache.get(key)
