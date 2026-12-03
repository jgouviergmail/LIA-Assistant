"""Bounded discovery is evidence for candidates; only exact offers admit catalogue membership."""

from collections.abc import Callable
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import httpx
import pytest

from src.core.config import settings
from src.domains.connectors.clients.tmdb_client import TmdbClient
from src.domains.media import stream_discovery, stream_offers, stream_regions
from src.domains.media.stream_build import build_stream_snapshot

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def uncached(monkeypatch: pytest.MonkeyPatch) -> None:
    for module in (stream_discovery, stream_offers, stream_regions):
        monkeypatch.setattr(module, "read_observation", AsyncMock(return_value=None))
        monkeypatch.setattr(module, "write_observation", AsyncMock(return_value=True))
    monkeypatch.setattr(TmdbClient, "_shape", AsyncMock())


async def test_all_cohorts_are_bounded_and_each_typed_work_is_verified_once() -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/watch/providers/regions"):
            return httpx.Response(200, json={"results": [{"iso_3166_1": "FR"}]})
        if "/discover/" in request.url.path:
            kind = request.url.path.rsplit("/", 1)[1]
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"id": i + 1, "title" if kind == "movie" else "name": str(i)}
                        for i in range(20)
                    ],
                    "total_results": 100,
                },
            )
        return httpx.Response(
            200,
            json={
                "results": {
                    "FR": {
                        "flatrate": [
                            {"provider_id": 8},
                            {"provider_id": 119},
                            {"provider_id": 2100},
                        ]
                    }
                }
            },
        )

    async with TmdbClient("fixture", transport=httpx.MockTransport(handle)) as client:
        result = await build_stream_snapshot(
            country="FR", language="fr", now=datetime.now(UTC), generation="epoch:1", client=client
        )
    discovery = [r for r in requests if "/discover/" in r.url.path]
    assert len(discovery) == 32
    assert all(r.url.params["page"] == "1" for r in discovery)
    assert len(result.works) == 2 * settings.media_stream_candidates
    assert len(requests) == 33 + len(result.works)
    assert len({work.ref for work in result.works}) == len(result.works)
    assert not result.failed_sources


@pytest.mark.parametrize("failed", [False, True])
async def test_fallback_requires_two_verified_empty_cohorts_and_never_uses_discovery_as_an_offer(
    failed: bool,
) -> None:
    fallbacks: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/watch/providers/regions"):
            return httpx.Response(200, json={"results": [{"iso_3166_1": "FR"}]})
        if "/discover/" in request.url.path:
            params = request.url.params
            if params["with_watch_providers"] == "236":
                if "vote_count.gte" in params or any(key.endswith(".gte") for key in params):
                    return httpx.Response(401 if failed else 200, json={"results": []})
                fallbacks.append(request.url.path)
                kind = request.url.path.rsplit("/", 1)[1]
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {"id": 99288, "title" if kind == "movie" else "name": "Archive"}
                        ]
                    },
                )
            kind = request.url.path.rsplit("/", 1)[1]
            return httpx.Response(
                200, json={"results": [{"id": 1, "title" if kind == "movie" else "name": "A"}]}
            )
        # Discovery's France.tv flatrate is not admitted; the exact offers say ads.
        provider, mode = (236, "ads") if "/99288/" in request.url.path else (8, "flatrate")
        return httpx.Response(200, json={"results": {"FR": {mode: [{"provider_id": provider}]}}})

    async with TmdbClient("fixture", transport=httpx.MockTransport(handle)) as client:
        result = await build_stream_snapshot(
            country="FR", language="fr", now=datetime.now(UTC), generation="epoch:1", client=client
        )
    assert len(fallbacks) == (0 if failed else 2)
    assert bool(result.failed_sources) == failed
    assert sum(work.supplemental for work in result.works) == (0 if failed else 2)


async def test_total_provider_failure_never_publishes_a_successful_empty_catalogue() -> None:
    async with TmdbClient(
        "fixture", transport=httpx.MockTransport(lambda request: httpx.Response(401))
    ) as client:
        result = await build_stream_snapshot(
            country="FR", language="fr", now=datetime.now(UTC), generation="epoch:1", client=client
        )
    assert result.works == () and result.dependencies == ()
    assert result.failed_sources == ("coverage",)
    assert result.fresh_until is None


async def test_an_uncovered_country_never_borrows_another_regions_catalogue() -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/watch/providers/regions"):
            return httpx.Response(200, json={"results": [{"iso_3166_1": "GB"}]})
        return httpx.Response(401)

    async with TmdbClient("fixture", transport=httpx.MockTransport(handle)) as client:
        result = await build_stream_snapshot(
            country="CN",
            language="zh-CN",
            now=datetime.now(UTC),
            generation="epoch:1",
            client=client,
        )
    assert len(requests) == 1
    assert result.coverage == "unsupported" and not result.works


async def test_readable_coverage_alone_does_not_make_a_catalogue_success() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/watch/providers/regions"):
            return httpx.Response(200, json={"results": [{"iso_3166_1": "FR"}]})
        return httpx.Response(401)

    async with TmdbClient("fixture", transport=httpx.MockTransport(handle)) as client:
        result = await build_stream_snapshot(
            country="FR", language="fr", now=datetime.now(UTC), generation="epoch:1", client=client
        )
    assert not result.observations() and len(result.failed_sources) == 32


async def test_total_offer_outage_cannot_replace_the_last_catalogue_with_fresh_empty() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/watch/providers/regions"):
            return httpx.Response(200, json={"results": [{"iso_3166_1": "FR"}]})
        if "/discover/" in request.url.path:
            kind = request.url.path.rsplit("/", 1)[1]
            return httpx.Response(
                200, json={"results": [{"id": 1, "title" if kind == "movie" else "name": "A"}]}
            )
        return httpx.Response(401)

    async with TmdbClient("fixture", transport=httpx.MockTransport(handle)) as client:
        result = await build_stream_snapshot(
            country="FR", language="fr", now=datetime.now(UTC), generation="epoch:1", client=client
        )
    assert not result.observations()
    assert set(result.failed_sources) == {"offers:movie:1", "offers:tv:1"}


async def test_no_deduplication_still_bounds_the_full_cold_catalogue(
    record_property: Callable[[str, object], None],
) -> None:
    discoveries = 0
    requests = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal discoveries, requests
        requests += 1
        if request.url.path.endswith("/watch/providers/regions"):
            return httpx.Response(200, json={"results": [{"iso_3166_1": "FR"}]})
        if "/discover/" in request.url.path:
            discoveries += 1
            kind = request.url.path.rsplit("/", 1)[1]
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": discoveries * 100 + i + 1,
                            "title" if kind == "movie" else "name": "A",
                        }
                        for i in range(20)
                    ]
                },
            )
        return httpx.Response(200, json={"results": {"FR": {"flatrate": [{"provider_id": 8}]}}})

    async with TmdbClient("fixture", transport=httpx.MockTransport(handle)) as client:
        result = await build_stream_snapshot(
            country="FR", language="fr", now=datetime.now(UTC), generation="epoch:1", client=client
        )
    assert discoveries == 32
    assert len(result.works) == discoveries * settings.media_stream_candidates
    assert requests == 1 + discoveries + len(result.works)
    record_property("cold_requests", requests)
    record_property("serialized_bytes", len(result.model_dump_json().encode()))
