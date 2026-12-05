"""Atomic observation leases on disposable Redis, independent of chat authority."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import aclosing
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from src.core.constants import (
    DEBUG_OBSERVATION_BUFFER_EVENTS,
    DEBUG_OBSERVATION_EVENT_BYTES,
    DEBUG_OBSERVATION_LEASE_MS_DEFAULT,
    DEBUG_OBSERVATION_PRODUCERS,
)
from src.core.debug_observation import ObservationEvent, observe
from src.infrastructure.debug_observation.control import ObservationController
from src.infrastructure.debug_observation.feed import events
from src.infrastructure.debug_observation.presence import Lease, PresenceStore
from tests.helpers.debug_observation import observing
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


def lease() -> Lease:
    return Lease(str(uuid4()), str(uuid4()), str(uuid4()), "chat:revision:3")


async def test_script_source_cannot_cross_a_non_admin_lease_even_with_a_stale_mirror(
    store: PresenceStore,
) -> None:
    viewer = lease()
    assert await store.change(viewer, "reserve") == "reserved"
    assert await store.change(viewer, "activate") == "active"
    assert (
        await store.emit(viewer, "producer", 1, '{"code":"private"}', admin_only=True) == "refused"
    )
    assert await store.client.xlen(store.feed_key(viewer.member)) == 0


async def test_reservation_captures_nothing_and_only_one_attach_wins(store: PresenceStore) -> None:
    viewer = lease()
    assert await store.change(viewer, "reserve") == "reserved"
    assert await store.snapshot() == {}
    results = await asyncio.gather(*(store.change(viewer, "activate") for _ in range(2)))
    assert sorted(results) == ["active", "already_attached"]
    assert len(await store.snapshot()) == 1


async def test_reserve_operation_is_idempotent_and_does_not_resurrect_closed_identity(
    store: PresenceStore,
) -> None:
    viewer = lease()
    operation = str(uuid4())
    assert await store.reserve(viewer, operation) == viewer
    alternative = replace(viewer, id=str(uuid4()), token=str(uuid4()))
    assert await store.reserve(alternative, operation) == viewer
    assert len(await store.client.zrange(f"{store.prefix}:reservations", 0, -1)) == 1
    await store.change(viewer, "close")
    assert await store.reserve(alternative, operation) is None


async def test_forged_secret_or_owner_never_reads_a_lease(store: PresenceStore) -> None:
    viewer = lease()
    await store.change(viewer, "reserve")
    assert await store.authorize(viewer.owner, viewer.id, "forged") is None
    assert await store.authorize(str(uuid4()), viewer.id, viewer.token) is None
    assert await store.authorize(viewer.owner, viewer.id, viewer.token) == viewer


async def test_local_drops_are_reported_on_the_feed(store: PresenceStore) -> None:
    viewer = lease()
    await store.change(viewer, "reserve")
    await store.change(viewer, "activate")
    assert await store.note_dropped(viewer, 3) == 3
    await store.change(viewer, "close")
    assert await store.note_dropped(viewer, 1) == 0
    assert not await store.client.exists(store.size_key(viewer.member))


async def test_transport_disconnect_closes_only_its_lease_and_client(store: PresenceStore) -> None:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    viewer = lease()
    await store.change(viewer, "reserve")
    await store.change(viewer, "activate")
    owned = PresenceStore(
        Redis.from_url(url, decode_responses=True), prefix=store.prefix, lease_ms=1000
    )
    feed = events(owned, viewer)
    assert "event: attached" in await anext(feed)
    await store.emit(viewer, "producer", 1, '{"value":42}')
    assert '"value":42' in await anext(feed)
    await feed.aclose()
    assert await store.read(viewer.member) is None
    assert not await store.client.exists(store.feed_key(viewer.member))


async def test_old_close_and_wrong_owner_cannot_close_a_new_viewer(store: PresenceStore) -> None:
    old = lease()
    new = replace(old, id=str(uuid4()), token=str(uuid4()))
    for viewer in (old, new):
        assert await store.change(viewer, "reserve") == "reserved"
        assert await store.change(viewer, "activate") == "active"
    assert await store.change(replace(new, token=old.token), "close") == "refused"
    assert await store.change(old, "close") == "closed"
    assert await store.change(old, "close") == "closed"
    assert await store.read(new.member) is not None
    assert await store.change(old, "renew", sequence=9) == "closed"


async def test_duplicate_renewal_never_extends_a_lease(store: PresenceStore) -> None:
    viewer = lease()
    await store.change(viewer, "reserve")
    await store.change(viewer, "activate")
    first = await store.read(viewer.member)
    assert first is not None
    assert await store.change(viewer, "renew", sequence=2) == "active"
    assert await store.change(viewer, "renew", sequence=2) == "duplicate"
    assert await store.change(viewer, "renew", sequence=1) == "duplicate"
    await store.client.pexpire(store.key(viewer.member), 1)
    await asyncio.sleep(0.01)
    assert await store.change(viewer, "renew", sequence=3) == "missing"
    assert await store.snapshot() == {}


async def test_pending_viewers_count_toward_capacity(store: PresenceStore) -> None:
    viewer = lease()
    results = await asyncio.gather(
        *(store.change(replace(viewer, id=str(uuid4())), "reserve", per_owner=2) for _ in range(8))
    )
    assert results.count("reserved") == 2
    assert results.count("capacity") == 6


async def test_feed_publication_is_fenced_deduplicated_bounded_and_purged(
    store: PresenceStore,
) -> None:
    viewer = lease()
    await store.change(viewer, "reserve")
    await store.change(viewer, "activate")
    for seq in range(1, 7):
        await store.emit(viewer, "producer", seq, '{"fact":true}', max_events=3)
    assert await store.emit(viewer, "producer", 2, '{"fact":true}') == "duplicate"
    assert await store.client.xlen(store.feed_key(viewer.member)) == 3
    assert int(await store.client.hget(store.size_key(viewer.member), "published") or 0) == 6
    assert int(await store.client.hget(store.size_key(viewer.member), "dropped") or 0) == 0
    await store.change(viewer, "close")
    assert await store.emit(viewer, "producer", 7, '{"fact":true}') == "closed"
    assert not await store.client.exists(store.feed_key(viewer.member))


@pytest.mark.parametrize("keep_up", [True, False])
async def test_chat_gaps_count_only_unread_ordinals_and_explicit_drops(
    store: PresenceStore, keep_up: bool
) -> None:
    limit = DEBUG_OBSERVATION_BUFFER_EVENTS if keep_up else 2
    count = limit + 3 if keep_up else 6
    store.lease_ms = DEBUG_OBSERVATION_LEASE_MS_DEFAULT
    viewer = lease()
    await store.change(viewer, "reserve")
    await store.change(viewer, "activate")
    received: list[int] = []
    losses: list[int] = []

    def collect(chunk: str) -> None:
        for frame in chunk.strip().split("\n\n"):
            for line in frame.splitlines():
                if line.startswith("data: "):
                    payload = json.loads(line.removeprefix("data: "))
                    if "n" in payload:
                        received.append(payload["n"])
                    if "dropped" in payload:
                        losses.append(payload["dropped"])

    async with aclosing(events(store, viewer)) as stream:
        assert "attached" in await anext(stream)
        for n in range(1, count + 1):
            if n % 64 == 0:
                assert await store.change(viewer, "renew", sequence=n) == "active"
            await store.emit(viewer, "worker", n, json.dumps({"n": n}), max_events=limit)
            if keep_up or n in (1, count):
                collect(await anext(stream))
        assert received == (list(range(1, count + 1)) if keep_up else [1, 5, 6])
        assert losses == ([] if keep_up else [3])
        await store.note_dropped(viewer, 2)
        await store.emit(
            viewer, "worker", count + 1, json.dumps({"n": count + 1}), max_events=limit
        )
        collect(await anext(stream))
        assert losses == ([2] if keep_up else [3, 2])
        assert received[-1] == count + 1


async def test_two_workers_receive_only_while_active_then_release_their_clients(
    store: PresenceStore,
) -> None:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None

    def make_store() -> PresenceStore:
        return PresenceStore(
            Redis.from_url(url, decode_responses=True), prefix=store.prefix, lease_ms=1000
        )

    first, second = ObservationController(make_store), ObservationController(make_store)
    viewer = lease()
    await store.change(viewer, "reserve")
    await store.change(viewer, "activate")
    first.wake()
    second.wake()
    try:
        async with asyncio.timeout(3):
            while not (
                first.active(viewer.owner, viewer.scope)
                and second.active(viewer.owner, viewer.scope)
            ):
                await asyncio.sleep(0.005)
        assert first.capture(viewer.owner, viewer.scope, lambda: ('{"value":1}', "first", 1))
        assert second.capture(viewer.owner, viewer.scope, lambda: ('{"value":2}', "second", 1))
        async with asyncio.timeout(3):
            while await store.client.xlen(store.feed_key(viewer.member)) != 2:
                await asyncio.sleep(0.005)
        await store.change(viewer, "close")
        async with asyncio.timeout(3):
            while first.task is not None or second.task is not None:
                await asyncio.sleep(0.005)
        assert not first.active(viewer.owner, viewer.scope)
        assert not second.active(viewer.owner, viewer.scope)
        assert first.queue_size == second.queue_size == 0
    finally:
        await first.stop()
        await second.stop()


async def test_real_transport_loss_closes_mirror_without_automatic_restart(
    store: PresenceStore,
) -> None:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    name = f"debug-proof-{uuid4()}"

    def make_store() -> PresenceStore:
        client = Redis.from_url(
            url, decode_responses=True, client_name=name, retry=Retry(NoBackoff(), 0)
        )
        return PresenceStore(client, prefix=store.prefix, lease_ms=1000)

    owner = ObservationController(make_store)
    viewer = lease()
    await store.change(viewer, "reserve")
    await store.change(viewer, "activate")
    owner.wake()
    try:
        async with asyncio.timeout(3):
            while not owner.active(viewer.owner, viewer.scope):
                await asyncio.sleep(0.005)
        connections = [row for row in await store.client.client_list() if row["name"] == name]
        assert connections
        for row in connections:
            await store.client.client_kill_filter(_id=row["id"])
        async with asyncio.timeout(3):
            while owner.task is not None:
                await asyncio.sleep(0.005)
        assert not owner.active(viewer.owner, viewer.scope)
        assert not [row for row in await store.client.client_list() if row["name"] == name]
        assert await store.client.ping()  # Business-side availability did not change.
    finally:
        await owner.stop()


async def test_remote_limits_publish_losses_without_counting_duplicates(
    store: PresenceStore,
) -> None:
    viewer = lease()
    await store.change(viewer, "reserve")
    await store.change(viewer, "activate")
    for index in range(DEBUG_OBSERVATION_PRODUCERS):
        await store.emit(viewer, f"producer-{index}", 1, "{}")
    assert await store.emit(viewer, "producer-0", 1, "{}") == "duplicate"
    assert await store.emit(viewer, "new-producer", 1, "{}") == "producer_capacity"
    assert (
        await store.emit(viewer, "producer-0", 2, "x" * (DEBUG_OBSERVATION_EVENT_BYTES + 1))
        == "oversize"
    )
    assert int(await store.client.hget(store.size_key(viewer.member), "dropped") or 0) == 2
    assert await store.client.pttl(store.size_key(viewer.member)) > 0


async def test_continuous_viewer_receives_72_turns_and_refuses_retired_replay(
    store: PresenceStore,
) -> None:
    viewer = lease()
    await store.change(viewer, "reserve")
    await store.change(viewer, "activate")
    captured: list[ObservationEvent] = []
    for turn in range(1, 73):
        with observing(str(turn)) as probe:
            assert observe("invocation", "started", lambda: {})
            captured.append(probe.events[0])
    for event in captured:
        reply = await store.emit(
            viewer, str(event.producer_id), event.sequence, event.model_dump_json()
        )
        assert reply[0].isdigit(), (event.run_id, reply)
    first = captured[0]
    await store.emit(viewer, str(first.producer_id), first.sequence, first.model_dump_json())
    assert await store.client.xlen(store.feed_key(viewer.member)) == 72
    late = first.model_copy(
        update={"observed_at": datetime.now(UTC), "event_id": uuid4(), "sequence": 2}
    )
    await store.emit(viewer, str(late.producer_id), late.sequence, late.model_dump_json())
    assert await store.client.xlen(store.feed_key(viewer.member)) == 73
    assert (
        await store.client.hlen(f"{store.prefix}:seen:{viewer.member}")
        <= DEBUG_OBSERVATION_PRODUCERS
    )
