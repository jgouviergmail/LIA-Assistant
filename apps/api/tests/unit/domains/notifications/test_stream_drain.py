"""A notification stream ends when its worker starts to stop.

The stream never ends on its own. On 2026-12-26 two of them held two production workers
for uvicorn's whole graceful bound (20 s), then were cancelled at ERROR, while the
lifespan shutdown — the scheduler's pause included — waited behind them. The page
reconnects by itself, to whichever worker serves next (ADR-117 amendment 2026-12-26).
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.responses import StreamingResponse

from src.domains.notifications.router import stream_notifications
from src.domains.users.models import User
from src.infrastructure.startup import draining

pytestmark = pytest.mark.unit


class _QuietPubSub:
    """A subscription on which nothing arrives: a read waits its whole timeout."""

    def __init__(self) -> None:
        self.unsubscribed: list[str] = []
        self.closed = False
        self.reads = 0

    async def subscribe(self, channel: str) -> None:
        self.channel = channel

    async def get_message(self, *, ignore_subscribe_messages: bool, timeout: float) -> None:
        self.reads += 1
        await asyncio.sleep(timeout)

    async def unsubscribe(self, channel: str) -> None:
        self.unsubscribed.append(channel)

    async def aclose(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def _fresh_door(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(draining, "_draining", False)
    monkeypatch.setattr(draining, "_announced", False)
    monkeypatch.setattr(draining, "_reason", None)
    monkeypatch.setattr(draining, "_loop", None)
    monkeypatch.setattr(draining, "_event", None)
    monkeypatch.setattr(draining, "_event_loop", None)
    monkeypatch.setattr(draining, "_callbacks", [])


@pytest.fixture
def pubsub(monkeypatch: pytest.MonkeyPatch) -> _QuietPubSub:
    from src.core.config import settings
    from src.infrastructure.cache import redis as redis_module

    subscription = _QuietPubSub()
    redis = AsyncMock()
    redis.pubsub = lambda: subscription
    redis.zscore = AsyncMock(return_value=1.0)
    redis.zcard = AsyncMock(return_value=1)

    async def fake_get_redis_cache() -> AsyncMock:
        return redis

    monkeypatch.setattr(redis_module, "get_redis_cache", fake_get_redis_cache)
    monkeypatch.setattr(settings, "http_timeout_sse_polling", 30)
    return subscription


async def _chunks_until_end(response: StreamingResponse, *, seconds: float) -> list[str]:
    """Every chunk the stream sends until it ends by itself, within a bound."""
    chunks: list[str] = []
    async with asyncio.timeout(seconds):
        async for chunk in response.body_iterator:
            chunks.append(str(chunk))
    return chunks


async def test_a_stream_ends_and_frees_its_subscription_when_its_worker_stops(
    pubsub: _QuietPubSub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(draining, "_loop", asyncio.get_running_loop())
    response = await stream_notifications(
        current_user=User(id=uuid4(), is_active=True), lia_session=None
    )
    collecting = asyncio.create_task(_chunks_until_end(response, seconds=5.0))
    while pubsub.reads == 0:
        await asyncio.sleep(0.01)

    draining.begin_draining("sigterm")
    chunks = await asyncio.wait_for(collecting, timeout=2.0)

    assert chunks[0].startswith("event: connected")
    assert not any(chunk.startswith(": keepalive") for chunk in chunks)
    assert pubsub.closed and pubsub.unsubscribed


async def test_a_stream_opened_while_its_worker_stops_ends_at_once(
    pubsub: _QuietPubSub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(draining, "_loop", asyncio.get_running_loop())
    draining.begin_draining("sigterm")

    response = await stream_notifications(
        current_user=User(id=uuid4(), is_active=True), lia_session=None
    )
    chunks = await _chunks_until_end(response, seconds=2.0)

    assert [chunk.split("\n")[0] for chunk in chunks] == ["event: connected"]
    assert pubsub.reads == 0
