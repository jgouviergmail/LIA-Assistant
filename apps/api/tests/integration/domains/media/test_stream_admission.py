"""The actual Redis authority is exercised by independent workers and late owners."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from uuid import uuid4

import httpx
import pytest
from redis.asyncio import Redis

from src.core.config import settings
from src.domains.connectors.clients.tmdb_client import TmdbClient
from src.domains.media.stream_admission import AdmissionAuthority, StreamJobKey
from src.domains.media.stream_jobs import GrantedAttempt, StreamOwner
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


@pytest.fixture
async def authority() -> AsyncIterator[AdmissionAuthority]:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None, "A disposable Redis /15 is mandatory"
    async with Redis.from_url(url, decode_responses=True) as cache:
        value = AdmissionAuthority(cache, namespace=f"media:tmdb:proof:{uuid4()}")
        yield value
        keys = [key async for key in cache.scan_iter(match=f"{value.namespace}:*")]
        if keys:
            await cache.delete(*keys)


def job(index: int) -> StreamJobKey:
    return StreamJobKey(kind="catalogue", country="FR", language="fr", source=str(index))


async def finish_quarantine(authority: AdmissionAuthority) -> None:
    raw = await authority.redis.get(authority.state_key)
    assert raw is not None
    state = json.loads(raw)
    state["ready_after"] = 0
    await authority.redis.set(authority.state_key, json.dumps(state), ex=60)


async def test_reading_attempt_state_never_enqueues_or_renews_a_job(
    authority: AdmissionAuthority,
) -> None:
    candidate = job(500)
    assert await authority.state(candidate) is None
    raw = json.loads(await authority.redis.get(authority.state_key))
    # Lua cjson represents an empty table as {}; the invariant is no queued job.
    assert len(raw["queue"]) == 0
    queued = await authority.enqueue(candidate)
    before = json.loads(await authority.redis.get(authority.state_key))["queue"]
    assert await authority.state(candidate) == queued
    assert json.loads(await authority.redis.get(authority.state_key))["queue"] == before


async def test_cold_authority_quarantines_even_its_first_caller(
    authority: AdmissionAuthority,
) -> None:
    waiting = await authority.enqueue(job(1))
    assert waiting.status == "queued"
    assert await authority.take() is None
    raw = json.loads(await authority.redis.get(authority.state_key))
    assert raw["ready_after"] > raw["created"]


async def test_fifo_deduplicates_thousands_of_readers_and_bounds_owners(
    authority: AdmissionAuthority,
) -> None:
    for i in range(36):
        assert (await authority.enqueue(job(i))).status == "queued"
    await finish_quarantine(authority)
    readers = [AdmissionAuthority(authority.redis, namespace=authority.namespace) for _ in range(4)]
    states = await asyncio.gather(*(readers[i % 4].enqueue(job(i % 36)) for i in range(1000)))
    assert all(state.status == "queued" for state in states)
    owners = await asyncio.gather(*(reader.take() for reader in readers))
    active = [owner for owner in owners if owner is not None]
    assert len(active) == settings.media_stream_builders_max
    assert {owner.job.source for owner in active} == {"0", "1"}
    assert await authority.take() is None


async def test_queue_full_is_terminal_until_an_explicit_gesture(
    authority: AdmissionAuthority,
) -> None:
    for i in range(settings.media_stream_queue_max):
        await authority.enqueue(job(i))
    refused = job(settings.media_stream_queue_max)
    assert (await authority.enqueue(refused)).reason == "queue_full"
    await finish_quarantine(authority)
    assert await authority.take() is not None
    assert (await authority.enqueue(refused)).reason == "queue_full"
    assert (await authority.enqueue(refused, explicit=True)).status == "queued"


async def test_expired_queue_entry_is_never_rearmed_by_polling(
    authority: AdmissionAuthority,
) -> None:
    await authority.enqueue(job(1))
    raw = json.loads(await authority.redis.get(authority.state_key))
    raw["queue"][0]["enqueued"] -= settings.media_stream_queue_ttl_seconds + 1
    await authority.redis.set(authority.state_key, json.dumps(raw), ex=60)
    assert (await authority.enqueue(job(1))).reason == "queue_expired"
    assert (await authority.enqueue(job(1))).reason == "queue_expired"
    assert (await authority.enqueue(job(1), explicit=True)).status == "queued"


async def test_epoch_loss_rejects_old_owner_and_preserves_a_new_claim(
    authority: AdmissionAuthority,
) -> None:
    await authority.enqueue(job(1))
    await finish_quarantine(authority)
    old = await authority.take()
    assert old is not None
    await authority.redis.delete(authority.state_key)
    assert await authority.grant(old) is None
    replacement = json.loads(await authority.redis.get(authority.state_key))
    assert replacement["epoch"] != old.epoch
    assert await authority.take() is None
    await finish_quarantine(authority)
    await authority.enqueue(job(1), explicit=True)
    new = await authority.take()
    assert new is not None and new.epoch != old.epoch
    assert not await authority.settle(old, "failed")
    assert await authority.redis.get(new.claim_key) == new.token


async def test_lost_owner_cannot_publish_or_clear_successor(authority: AdmissionAuthority) -> None:
    await authority.enqueue(job(1))
    await finish_quarantine(authority)
    old = await authority.take()
    assert old is not None
    await authority.redis.delete(old.claim_key)
    assert (await authority.enqueue(job(1))).reason == "owner_lost"
    await authority.enqueue(job(1), explicit=True)
    new = await authority.take()
    assert new is not None and new.fence > old.fence
    target = f"{authority.namespace}:output"
    assert await authority.publish(new, {target: "new"})
    assert not await authority.publish(old, {target: "old"})
    assert await authority.redis.get(target) == "new"


async def test_global_places_are_shared_and_retries_need_new_paced_grants(
    authority: AdmissionAuthority,
) -> None:
    await authority.enqueue(job(1))
    await authority.enqueue(job(2))
    await finish_quarantine(authority)
    a, b = await authority.take(), await authority.take()
    assert a is not None and b is not None
    share = settings.media_stream_http_inflight_max // settings.media_stream_builders_max
    permits = []
    for owner in (a, b):
        for _ in range(share):
            permit = await authority.wait_for_grant(owner)
            permits.append(permit)
        assert await authority.grant(owner) is None
    assert len(permits) == settings.media_stream_http_inflight_max
    starts = [permit.granted_at for permit in permits]
    assert all(
        y - x >= 1 / settings.media_stream_http_admissions_per_second - 0.002
        for x, y in zip(starts, starts[1:], strict=False)
    )
    await authority.release(a, permits[0])
    assert await authority.wait_for_grant(a)


@pytest.mark.parametrize("corruption", ["garbage", "wrong_server", "shape"])
async def test_corruption_and_redis_restart_create_a_new_quarantined_epoch(
    authority: AdmissionAuthority, corruption: str
) -> None:
    await authority.enqueue(job(1))
    old = json.loads(await authority.redis.get(authority.state_key))
    new = (
        {**old, "server": "another-redis-process"}
        if corruption == "wrong_server"
        else ({"epoch": old["epoch"]} if corruption == "shape" else None)
    )
    await authority.redis.set(
        authority.state_key, json.dumps(new) if new is not None else "invalid", ex=60
    )
    assert await authority.take() is None
    now = json.loads(await authority.redis.get(authority.state_key))
    assert now["epoch"] != old["epoch"] and now["ready_after"] > now["created"]


async def test_missing_job_record_does_not_duplicate_a_live_owner(
    authority: AdmissionAuthority,
) -> None:
    requested = job(1)
    await authority.enqueue(requested)
    await finish_quarantine(authority)
    owner = await authority.take()
    assert owner is not None
    await authority.redis.delete(f"{authority.namespace}:job:{requested.digest}")
    state = await authority.enqueue(requested)
    assert state.status == "running" and state.attempt == owner.token
    raw = json.loads(await authority.redis.get(authority.state_key))
    assert not raw["queue"]


async def test_expired_actual_lease_refuses_late_publication(authority: AdmissionAuthority) -> None:
    requested = job(1)
    await authority.enqueue(requested)
    await finish_quarantine(authority)
    owner = await authority.take()
    assert owner is not None
    await authority.redis.pexpire(owner.claim_key, 10)
    await asyncio.sleep(0.02)
    assert not await authority.publish(owner, {f"{authority.namespace}:out": "late"})
    assert await authority.redis.get(f"{authority.namespace}:out") is None


async def test_cancellation_during_permit_release_stays_a_cancellation(
    authority: AdmissionAuthority, monkeypatch: pytest.MonkeyPatch
) -> None:
    await authority.enqueue(job(1))
    await finish_quarantine(authority)
    owner = await authority.take()
    assert owner is not None
    entered, finished = asyncio.Event(), asyncio.Event()
    original = authority.release

    async def delayed(owner: StreamOwner, permit: GrantedAttempt) -> None:
        entered.set()
        await finished.wait()
        await original(owner, permit)

    async def shape() -> None:
        return None

    monkeypatch.setattr(authority, "release", delayed)
    monkeypatch.setattr(TmdbClient, "_shape", staticmethod(shape))
    async with TmdbClient(
        "fixture",
        admission=lambda: authority.attempt(owner),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
    ) as client:
        task = asyncio.create_task(client.get("/tv/1", {}))
        waiting = asyncio.create_task(entered.wait())
        done, _ = await asyncio.wait(
            (task, waiting), timeout=10, return_when=asyncio.FIRST_COMPLETED
        )
        if task in done:
            waiting.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiting
            await task
            pytest.fail("HTTP finished before its release")
        assert waiting in done
        task.cancel()
        finished.set()
        with pytest.raises(asyncio.CancelledError):
            await task
