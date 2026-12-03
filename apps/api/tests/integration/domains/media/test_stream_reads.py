"""Real caches plus a scripted TMDB transport exercise the complete read boundaries."""

import json
import os
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from redis.asyncio import Redis

from src.core.constants import MEDIA_TMDB_CACHE_PREFIX
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media import (
    cinema_service,
    stream_details,
    stream_offers,
    stream_search,
    tmdb_cache,
    tmdb_observation_cache,
)
from src.domains.media.cinema_service import CinemaUnavailable, read_work_genres
from src.domains.media.stream_details import read_work_detail
from src.domains.media.stream_models import Availability, StreamQuery
from src.domains.media.stream_offers import read_availability
from src.domains.media.stream_search import search_stream_titles
from src.domains.media.works import WorkKind, WorkRef
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


@dataclass
class Source:
    identifier: int = field(default_factory=lambda: uuid4().int % (2**30) + 1)
    responses: dict[str, Callable[[httpx.Request], httpx.Response]] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)
    clients: list[TmdbClient] = field(default_factory=list)
    disabled: bool = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.removeprefix("/3")
        response = self.responses.get(path)
        return response(request) if response else httpx.Response(404)

    def client(self) -> TmdbClient:
        client = TmdbClient("public-fixture-key", transport=httpx.MockTransport(self.handle))
        self.clients.append(client)
        return client

    def answer(self, path: str, payload: dict[str, object], status: int = 200) -> None:
        self.responses[path] = lambda request: httpx.Response(status, json=payload)


@pytest.fixture
async def source(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Source]:
    source = Source()

    async def availability() -> str | None:
        return "disabled_by_admin" if source.disabled else None

    async def shape() -> None:
        return None

    monkeypatch.setattr(cinema_service, "tmdb_unavailable_reason", availability)
    monkeypatch.setattr(TmdbClient, "_shape", staticmethod(shape))
    for module in (cinema_service, stream_details, stream_offers, stream_search):
        monkeypatch.setattr(module, "TmdbClient", source.client)
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None, "A disposable TEST_REDIS_URL on /15 is required"
    async with Redis.from_url(url, decode_responses=True) as cache:

        async def clear_references() -> None:
            # Public references have no per-work UUID. Retained Redis data from an earlier
            # run must not stand in for THIS scripted source (integration runs sequentially).
            for family in ("genres", "providers"):
                async for key in cache.scan_iter(match=f"{MEDIA_TMDB_CACHE_PREFIX}:{family}:*"):
                    await cache.delete(key)

        async def current() -> Redis:
            return cache

        monkeypatch.setattr(tmdb_cache, "get_redis_cache", current)
        monkeypatch.setattr(tmdb_observation_cache, "get_redis_cache", current)
        await clear_references()
        try:
            yield source
        finally:
            await clear_references()
    assert all(client._http.is_closed for client in source.clients)


async def test_empty_offers_are_cached_per_kind_and_country_and_connector_gates_hits(
    source: Source,
) -> None:
    ref = WorkRef(kind="tv", tmdb_id=source.identifier)
    source.answer(f"/tv/{ref.tmdb_id}/watch/providers", {"id": ref.tmdb_id, "results": {}})
    first = await read_availability(ref, country="FR")
    assert await read_availability(ref, country="FR") == first
    assert len(source.requests) == 1
    assert first.offers == ()
    await read_availability(ref, country="GB")
    assert len(source.requests) == 2
    source.disabled = True
    with pytest.raises(CinemaUnavailable):
        await read_availability(ref, country="FR")
    assert len(source.requests) == 2


@pytest.mark.parametrize("kind,identifier", [("movie", 28), ("tv", 10765)])
async def test_genre_references_keep_the_provider_namespace(
    source: Source,
    kind: WorkKind,
    identifier: int,
) -> None:
    source.answer(f"/genre/{kind}/list", {"genres": [{"id": identifier, "name": "Genre"}]})
    result = await read_work_genres(kind, "de")
    assert [genre.id for genre in result] == [identifier]
    assert await read_work_genres(kind, "de") == result
    assert len(source.requests) == 1


async def test_unreadable_genre_reference_is_failure_not_invalid_user_choices(
    source: Source,
) -> None:
    source.answer("/genre/tv/list", {"genres": [{"id": 10765}]})
    with pytest.raises(TmdbError):
        await read_work_genres("tv", "zh-CN")


async def test_wrong_identity_offer_cache_is_repaired_once(source: Source) -> None:
    ref = WorkRef(kind="tv", tmdb_id=source.identifier)
    now = datetime.now(UTC)
    wrong = Availability(
        ref=WorkRef(kind="movie", tmdb_id=ref.tmdb_id),
        country="FR",
        observed_at=now,
        expires_at=now + timedelta(hours=1),
    )
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:stream:offers:{ref.key}:FR"
    await tmdb_observation_cache.write_observation(key, wrong, retention_seconds=60)
    assert (
        await tmdb_observation_cache.read_observation(
            key, Availability, now=now, matches=lambda item: item.ref == ref
        )
        is None
    )
    source.answer(f"/tv/{ref.tmdb_id}/watch/providers", {"results": {}})
    await read_availability(ref, country="FR")
    hit = await tmdb_observation_cache.read_observation(key, Availability, now=datetime.now(UTC))
    assert hit is not None and hit.ref == ref


async def test_detail_metadata_survives_offer_outage_and_stays_separate_from_offer_cache(
    source: Source,
) -> None:
    ref = WorkRef(kind="tv", tmdb_id=source.identifier)
    source.answer(f"/tv/{ref.tmdb_id}", {"id": ref.tmdb_id, "name": "A", "episode_run_time": []})
    source.answer(f"/tv/{ref.tmdb_id}/watch/providers", {}, status=401)
    first = await read_work_detail(ref, country="FR", language="fr")
    assert first is not None and first.work.title == "A" and first.availability_unavailable
    source.answer(
        f"/tv/{ref.tmdb_id}/watch/providers",
        {"id": ref.tmdb_id, "results": {"FR": {"flatrate": [{"provider_id": 8}]}}},
    )
    second = await read_work_detail(ref, country="FR", language="fr")
    assert second is not None and not second.availability_unavailable
    assert second.work.availability is not None and second.work.availability.offers
    assert sum(request.url.path == f"/3/tv/{ref.tmdb_id}" for request in source.requests) == 1
    assert (
        source.requests[0].url.params["append_to_response"]
        == "credits,videos,content_ratings,translations"
    )


async def test_a_404_is_distinct_from_a_malformed_success_or_other_series(source: Source) -> None:
    ref = WorkRef(kind="tv", tmdb_id=source.identifier)
    assert await read_work_detail(ref, country="FR", language="fr") is None
    source.answer(f"/tv/{ref.tmdb_id+1}", {"id": ref.tmdb_id, "name": "Wrong series"})
    with pytest.raises(TmdbError) as error:
        await read_work_detail(
            WorkRef(kind="tv", tmdb_id=ref.tmdb_id + 1), country="FR", language="fr"
        )
    assert error.value.reason == "unreadable"


async def test_explicit_title_search_keeps_types_and_exposes_a_cut_and_unverified_offers(
    source: Source,
) -> None:
    identifier = source.identifier
    source.answer(
        "/search/movie", {"results": [{"id": identifier, "title": "Movie"}], "total_results": 50}
    )
    source.answer(
        "/search/tv", {"results": [{"id": identifier, "name": "Series"}], "total_results": 1}
    )
    source.answer(f"/movie/{identifier}/watch/providers", {"results": {}})
    source.answer(f"/tv/{identifier}/watch/providers", {}, status=401)
    async with source.client() as client:
        result = await search_stream_titles(
            "A title", query=StreamQuery(country="FR", language="zh-CN"), limit=10, client=client
        )
    assert {work.ref.kind for work in result.works} == {"movie", "tv"}
    assert result.truncated and result.examined == 2
    assert result.offer_failures == (WorkRef(kind="tv", tmdb_id=identifier),)
    assert result.provider_totals == {"movie": 50, "tv": 1}
    assert len(source.requests) == 4
    assert source.requests[0].url.params["language"] == "zh-CN"


async def test_cached_metadata_cannot_borrow_another_series_identity(source: Source) -> None:
    identifier = source.identifier
    key = f"{MEDIA_TMDB_CACHE_PREFIX}:stream:detail:tv:{identifier}:FR:fr"
    cache = await tmdb_cache.get_redis_cache()
    await cache.set(
        key,
        json.dumps(
            {
                "detail": {
                    "work": {
                        "ref": {"kind": "tv", "tmdb_id": identifier + 1},
                        "title": "Wrong series",
                    }
                }
            }
        ),
        ex=60,
    )
    source.answer(f"/tv/{identifier}", {"id": identifier, "name": "Right series"})
    source.answer(f"/tv/{identifier}/watch/providers", {"results": {}})
    detail = await read_work_detail(
        WorkRef(kind="tv", tmdb_id=identifier), country="FR", language="fr"
    )
    assert detail is not None and detail.work.ref.tmdb_id == identifier
    assert detail.work.title == "Right series"
