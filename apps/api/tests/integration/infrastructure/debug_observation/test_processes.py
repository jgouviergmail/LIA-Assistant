"""Two OS workers share no local mirror; killing one never owns the other's work."""

import asyncio
import multiprocessing
import os
from multiprocessing.connection import Connection
from uuid import uuid4

import pytest

from src.infrastructure.debug_observation.presence import Lease, PresenceStore
from tests.helpers.observation_process import WorkerStatus, observation_worker
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


async def _reply(pipe: Connection) -> WorkerStatus:
    assert await asyncio.to_thread(pipe.poll, 20), "worker did not acknowledge"
    reply = pipe.recv()
    assert isinstance(reply, WorkerStatus)
    return reply


async def _ask(pipe: Connection, action: str, viewer: Lease) -> WorkerStatus:
    pipe.send((action, viewer.owner, viewer.scope))
    return await _reply(pipe)


async def test_worker_death_lost_control_expiry_and_reopen_use_only_owned_resources(
    store: PresenceStore,
) -> None:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    context = multiprocessing.get_context("spawn")
    connections = [context.Pipe() for _ in range(2)]
    names = [f"debug-process-{uuid4()}" for _ in connections]
    processes = [
        context.Process(target=observation_worker, args=(child, url, store.prefix, name))
        for (_, child), name in zip(connections, names, strict=True)
    ]
    store.lease_ms = 5000
    viewer = Lease(str(uuid4()), str(uuid4()), str(uuid4()), "chat:process:1")
    try:
        for process in processes:
            process.start()
        for parent, child in connections:
            child.close()
            assert not (await _reply(parent)).running
        assert not [r for r in await store.client.client_list() if r["name"] in names]
        await store.change(viewer, "reserve")
        await store.change(viewer, "activate")
        for parent, _ in connections:
            assert (await _ask(parent, "wake", viewer)).active
            assert (await _ask(parent, "capture", viewer)).factories == 1
        async with asyncio.timeout(3):
            while await store.client.xlen(store.feed_key(viewer.member)) != 2:
                await asyncio.sleep(0.005)
        assert len({p.pid for p in processes}) == 2
        processes[0].terminate()  # Kill this test-owned worker, never the API worker.
        await asyncio.to_thread(processes[0].join, 5)
        assert not processes[0].is_alive()
        survivor = connections[1][0]
        assert (await _ask(survivor, "capture", viewer)).factories == 2
        async with asyncio.timeout(3):
            while await store.client.xlen(store.feed_key(viewer.member)) != 3:
                await asyncio.sleep(0.005)
        await _ask(survivor, "lose_control", viewer)
        await store.change(viewer, "close")
        # A lost close is fenced immediately by Redis, then by the local deadline.
        assert await store.emit(viewer, "late", 1, "{}") == "closed"
        expired = await _ask(survivor, "settled", viewer)
        assert not expired.active and not expired.running and expired.queued == 0
        assert (await _ask(survivor, "capture", viewer)).factories == 2
        assert not [r for r in await store.client.client_list() if r["name"] in names]
        reopened = Lease(str(uuid4()), viewer.owner, str(uuid4()), viewer.scope)
        await store.change(reopened, "reserve")
        await store.change(reopened, "activate")
        assert (await _ask(survivor, "wake", reopened)).active
        assert (await _ask(survivor, "capture", reopened)).factories == 3
        assert not (await _ask(survivor, "settled", reopened)).running
        assert await store.read(reopened.member) is None
        assert not [r for r in await store.client.client_list() if r["name"] in names]
    finally:
        for (parent, child), process in zip(connections, processes, strict=True):
            if process.is_alive():
                parent.send(("stop", "", ""))
                await asyncio.to_thread(process.join, 5)
                if process.is_alive():
                    process.terminate()
                    await asyncio.to_thread(process.join, 5)
            parent.close()
            child.close()
            process.close()
