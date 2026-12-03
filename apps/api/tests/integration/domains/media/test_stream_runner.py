"""Read through the real Redis authority, owned drain and admitted scripted HTTP transport."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import uuid4

import httpx
import pytest
from redis.asyncio import Redis

from src.domains.connectors.clients.tmdb_admission import AttemptAdmission
from src.domains.connectors.clients.tmdb_client import TmdbClient
from src.domains.media import (
    stream_runner,
    stream_service,
    stream_title_jobs,
    tmdb_observation_cache,
)
from src.domains.media.stream_admission import AdmissionAuthority
from src.domains.media.stream_catalogue import CATALOGUE_GENERATION
from src.domains.media.stream_jobs import StreamJobKey
from src.domains.media.stream_models import StreamQuery
from src.domains.media.stream_platforms import PlatformKey
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


@dataclass
class RunningSource:
    authority: AdmissionAuthority
    requests: list[httpx.Request] = field(default_factory=list)
    clients: list[TmdbClient] = field(default_factory=list)
    started: asyncio.Event = field(default_factory=asyncio.Event)
    release: asyncio.Event = field(default_factory=asyncio.Event)

    async def transport(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.started.set()
        await self.release.wait()
        if request.url.path.endswith("/watch/providers/regions"):
            return httpx.Response(200, json={"results": [{"iso_3166_1": "FR"}]})
        if "/discover/" in request.url.path or "/search/" in request.url.path:
            kind = request.url.path.rsplit("/", 1)[1]
            return httpx.Response(
                200, json={"results": [{"id": 42, "title" if kind == "movie" else "name": "A"}]}
            )
        return httpx.Response(200, json={"results": {"FR": {"flatrate": [{"provider_id": 8}]}}})

    def client(self, *, admission: AttemptAdmission) -> TmdbClient:
        result = TmdbClient(
            "public-fixture", transport=httpx.MockTransport(self.transport), admission=admission
        )
        self.clients.append(result)
        return result


@pytest.fixture
async def running(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[RunningSource]:
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    async with Redis.from_url(url, decode_responses=True) as cache:
        keys = [key async for key in cache.scan_iter(match="media:tmdb:stream:*")]
        if keys:
            await cache.delete(*keys)
        authority = AdmissionAuthority(cache)
        source = RunningSource(authority)

        async def current() -> AdmissionAuthority:
            return authority

        async def cached() -> Redis:
            return cache

        async def available() -> None:
            return None

        monkeypatch.setattr(TmdbClient, "_shape", staticmethod(available))
        for module in (stream_runner, stream_service, stream_title_jobs):
            monkeypatch.setattr(module, "stream_authority", current)
            monkeypatch.setattr(module, "ensure_stream_available", available)
        monkeypatch.setattr(stream_runner, "TmdbClient", source.client)
        monkeypatch.setattr(tmdb_observation_cache, "get_redis_cache", cached)
        await authority.enqueue(StreamJobKey(kind="catalogue", country="FR", language="fr"))
        state = json.loads(await cache.get(authority.state_key))
        state["ready_after"] = 0
        await cache.set(authority.state_key, json.dumps(state), ex=60)
        try:
            yield source
        finally:
            drain = stream_runner._drain_task
            if drain is not None and not drain.done():
                drain.cancel()
                try:
                    await drain
                except asyncio.CancelledError:
                    assert drain.cancelled()
            assert all(client._http.is_closed for client in source.clients)


async def test_twenty_readers_return_before_http_and_one_drain_publishes_both_kinds(
    running: RunningSource,
) -> None:
    query = StreamQuery(country="FR", language="fr")
    async with asyncio.timeout(3):
        reads = await asyncio.gather(
            *(
                stream_service.read_stream(query, generation=None, offset=0, limit=1)
                for _ in range(20)
            )
        )
    assert all(value.status == "preparing" for value in reads)
    await running.started.wait()
    assert len(running.clients) == 1
    running.release.set()
    assert stream_runner._drain_task is not None
    async with asyncio.timeout(20):
        await stream_runner._drain_task
    first = await stream_service.read_stream(query, generation=None, offset=0, limit=1)
    assert first.status == "ready" and first.page is not None and first.page.total == 2
    second = await stream_service.read_stream(
        query, generation=first.page.generation, offset=1, limit=1
    )
    assert second.page is not None and first.page.items[0].work.ref != second.page.items[0].work.ref
    assert len(running.requests) == 35
    await stream_service.read_stream(query, generation=None, offset=0, limit=20)
    assert len(running.requests) == 35


async def test_shutdown_cancels_the_owner_and_polling_does_not_restart_it(
    running: RunningSource,
) -> None:
    query = StreamQuery(country="FR", language="fr")
    await stream_service.read_stream(query, generation=None, offset=0, limit=1)
    await running.started.wait()
    drain = stream_runner._drain_task
    assert drain is not None
    drain.cancel()
    with pytest.raises(asyncio.CancelledError):
        await drain
    assert all(client._http.is_closed for client in running.clients)
    result = await stream_service.read_stream(query, generation=None, offset=0, limit=1)
    assert result.status == "deferred"
    assert len(running.requests) == 1


async def test_a_failed_heartbeat_closes_http_and_never_publishes(running: RunningSource) -> None:
    query = StreamQuery(country="FR", language="fr")
    await stream_service.read_stream(query, generation=None, offset=0, limit=1)
    await running.started.wait()
    state = json.loads(await running.authority.redis.get(running.authority.state_key))
    owner = next(iter(state["owners"].values()))
    await running.authority.redis.delete(owner["claim_key"])
    drain = stream_runner._drain_task
    assert drain is not None
    async with asyncio.timeout(12):
        await drain
    assert all(client._http.is_closed for client in running.clients)
    result = await stream_service.read_stream(query, generation=None, offset=0, limit=1)
    assert result.status == "deferred" and result.page is None


async def test_title_search_is_executed_by_the_same_admitted_drain(running: RunningSource) -> None:
    user, request_id = uuid4(), uuid4()
    query = StreamQuery(country="FR", language="fr")
    first = await stream_service.read_title_search(
        user, request_id, text="A title", query=query, limit=5
    )
    assert first.state.status == "queued" and first.result is None
    await running.started.wait()
    running.release.set()
    drain = stream_runner._drain_task
    assert drain is not None
    async with asyncio.timeout(20):
        await drain
    result = await stream_service.read_title_search(
        user, request_id, text="A title", query=query, limit=5
    )
    assert result.state.status == "succeeded" and result.result is not None
    assert {work.ref.kind for work in result.result.works} == {"movie", "tv"}
    assert len([r for r in running.requests if "/search/" in r.url.path]) == 2


async def test_a_chosen_platform_s_page_is_read_by_the_same_admitted_drain(
    running: RunningSource,
) -> None:
    query = StreamQuery(country="FR", language="fr", platform=PlatformKey.NETFLIX)
    first = await stream_service.read_stream(query, generation=None, offset=0, limit=20)
    # The request returns before any source reading, naming the window a job will read.
    assert first.status == "preparing" and first.page is None
    assert first.platform_window is not None
    await running.started.wait()
    running.release.set()
    drain = stream_runner._drain_task
    assert drain is not None
    async with asyncio.timeout(20):
        await drain

    read = await stream_service.read_stream(query, generation=None, offset=0, limit=20)
    assert read.status == "ready" and read.page is not None
    page = read.page
    # The source's own listing of the platform: one film and one series, both confirmed there.
    assert page.catalogue_exhaustive and page.generation == CATALOGUE_GENERATION
    assert (page.total, page.set_aside, page.failed_sources) == (2, 0, ())
    assert [item.work.ref.kind for item in page.items] == ["movie", "tv"]
    assert all(
        offer.platform == PlatformKey.NETFLIX for item in page.items for offer in item.platforms
    )
    assert read.platform_window == first.platform_window
    # The listing's pages are asked of the source by the platform's own providers and modes.
    listed = [
        request
        for request in running.requests
        if "/discover/" in request.url.path
        and request.url.params.get("sort_by") == "popularity.desc"
        and "with_watch_monetization_types" in request.url.params
        and not any(key.endswith(".gte") for key in request.url.params)
    ]
    assert {request.url.path.rsplit("/", 1)[1] for request in listed} >= {"movie", "tv"}

    # Read again, the page is the kept observation: nothing more is asked of the source.
    asked = len(running.requests)
    again = await stream_service.read_stream(query, generation=page.generation, offset=0, limit=20)
    assert again.status == "ready" and len(running.requests) == asked

    # An explicit gesture names a window: one nobody keeps is refused, this one is admitted.
    with pytest.raises(ValueError, match="kept window"):
        await stream_service.request_stream_refresh(country="FR", language="fr", window="0" * 64)
    state = await stream_service.request_stream_refresh(
        country="FR", language="fr", window=first.platform_window
    )
    assert state.status in ("queued", "running", "succeeded", "deferred")
    rearmed = stream_runner._drain_task
    if rearmed is not None and not rearmed.done():
        async with asyncio.timeout(20):
            await rearmed
