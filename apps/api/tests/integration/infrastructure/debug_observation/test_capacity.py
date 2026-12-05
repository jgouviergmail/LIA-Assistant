"""Measure bounded allocation and churn using the real admission and publication doors."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

from src.core.constants import (
    DEBUG_OBSERVATION_BUFFER_BYTES,
    DEBUG_OBSERVATION_CREATE_GLOBAL,
    DEBUG_OBSERVATION_EVENT_BYTES,
    DEBUG_OBSERVATION_LEASE_MS_DEFAULT,
    DEBUG_OBSERVATION_MAX_VIEWERS_DEFAULT,
    DEBUG_OBSERVATION_RENEW_MS_DEFAULT,
)
from src.infrastructure.debug_observation.presence import Lease, PresenceStore

pytestmark = pytest.mark.integration


@asynccontextmanager
async def _visible(store: PresenceStore, viewers: list[Lease]) -> AsyncIterator[None]:
    """Keep the simulated panels visible even on a busy runner; expiry is tested separately."""
    stopped = asyncio.Event()

    async def renew() -> None:
        sequence = 1
        while not stopped.is_set():
            try:
                await asyncio.wait_for(
                    stopped.wait(), timeout=DEBUG_OBSERVATION_RENEW_MS_DEFAULT / 1000
                )
            except TimeoutError:
                sequence += 1
                for viewer in viewers:
                    assert await store.change(viewer, "renew", sequence=sequence) == "active"

    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(renew())
        try:
            yield
        finally:
            stopped.set()


async def _allocated(store: PresenceStore, viewers: list[Lease]) -> int:
    """Read Redis' allocation, including stream structure and watermark overhead."""
    total = 0
    for viewer in viewers:
        for key in (
            store.feed_key(viewer.member),
            store.size_key(viewer.member),
            f"{store.prefix}:seen:{viewer.member}",
        ):
            total += int(await store.client.memory_usage(key) or 0)
    return total


async def test_all_viewers_full_then_churn_stays_bounded_and_close_releases_content(
    store: PresenceStore, record_property: Callable[[str, object], None]
) -> None:
    """Full buffers do not grow with history or leave stream tombstones after close."""
    store.lease_ms = DEBUG_OBSERVATION_LEASE_MS_DEFAULT
    viewers = [
        Lease(str(uuid4()), str(uuid4()), str(uuid4()), "chat:capacity:1")
        for _ in range(DEBUG_OBSERVATION_MAX_VIEWERS_DEFAULT)
    ]
    for index, viewer in enumerate(viewers):
        if index and index % DEBUG_OBSERVATION_CREATE_GLOBAL == 0:
            await asyncio.sleep(1.02)  # Exercise the real published creation rate.
        assert await store.change(viewer, "reserve") == "reserved"
        assert await store.change(viewer, "activate") == "active"
    extra = Lease(str(uuid4()), str(uuid4()), str(uuid4()), "chat:capacity:1")
    assert await store.change(extra, "reserve") == "capacity"
    large = '"' + "x" * (DEBUG_OBSERVATION_EVENT_BYTES - 2) + '"'
    count = DEBUG_OBSERVATION_BUFFER_BYTES // len(large)
    async with _visible(store, viewers):
        for sequence in range(1, count + 1):
            await asyncio.gather(*(store.emit(v, "p", sequence, large) for v in viewers))
        full_bytes = await _allocated(store, viewers)
        # Redis metadata is measured separately from the exact retained payload budget.
        assert 0 < full_bytes < len(viewers) * DEBUG_OBSERVATION_BUFFER_BYTES * 1.5
        for sequence in range(count + 1, count * 5 + 1):
            body = large if sequence % 2 else "{}"
            await asyncio.gather(*(store.emit(v, "p", sequence, body) for v in viewers))
        churn_bytes = await _allocated(store, viewers)
        assert churn_bytes < full_bytes * 1.2
    for viewer in viewers:
        sizes = await store.client.hgetall(store.size_key(viewer.member))
        assert 0 < int(sizes["bytes"]) <= DEBUG_OBSERVATION_BUFFER_BYTES
        assert int(sizes["published"]) > await store.client.xlen(store.feed_key(viewer.member))
        assert int(sizes.get("dropped", 0)) == 0
        assert await store.client.pttl(store.feed_key(viewer.member)) > 0
        assert await store.change(viewer, "close") == "closed"
    assert await _allocated(store, viewers) == 0
    remaining = [key async for key in store.client.scan_iter(match=f"{store.prefix}:*")]
    assert all([await store.client.pttl(key) > 0 for key in remaining])
    record_property("full_allocated_bytes", full_bytes)
    record_property("after_churn_allocated_bytes", churn_bytes)
    record_property("viewers", len(viewers))
