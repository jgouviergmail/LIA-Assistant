"""The cinema service: the connector asked first, the projection cached, a failure raised.

The real TMDB client runs on a scripted ``httpx.MockTransport``; Redis is an in-memory
double that keeps what a real one would (strings, with their TTL); the cross-worker
claim falls back to building, its floor (``run_shared_flight`` is proved on its own).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from src.core.constants import (
    MEDIA_TMDB_CACHE_PREFIX,
    MEDIA_TMDB_DETAIL_TTL_SECONDS,
    MEDIA_TMDB_FAILURE_TTL_SECONDS,
    MEDIA_TMDB_LIST_TTL_SECONDS,
    MEDIA_TMDB_NOT_FOUND_TTL_SECONDS,
    MEDIA_TMDB_ORIGIN_TTL_SECONDS,
    MEDIA_TMDB_REFERENCE_TTL_SECONDS,
    TMDB_NOW_PLAYING_PAGES_MAX,
)
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.connectors.keyless import REASON_DISABLED_BY_ADMIN
from src.domains.connectors.models import ConnectorType
from src.domains.media import cinema_service, tmdb_cache
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.cinema_service import (
    CinemaListing,
    CinemaUnavailable,
    read_cinema_view,
    read_film_detail,
    read_genres,
    read_work_genres,
    search_films,
)
from src.domains.media.views import CinemaView
from src.infrastructure.utils import shared_flight

pytestmark = pytest.mark.unit

# Thursday 26 November 2026, 20:00 in Paris: French films came out on Wednesday the 25th.
NOW = datetime(2026, 11, 26, 19, 0, tzinfo=UTC)


class FakeRedis:
    """What the service asks of Redis: strings, written with a TTL."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.down = False
        #: How many times several keys were read at once.
        self.round_trips = 0

    async def get(self, key: str) -> str | None:
        if self.down:
            raise RedisConnectionError("down")
        return self.values.get(key)

    async def set(self, key: str, value: str, *, ex: int) -> None:
        if self.down:
            raise RedisConnectionError("down")
        self.values[key] = value
        self.ttls[key] = ex

    async def delete(self, key: str) -> int:
        if self.down:
            raise RedisConnectionError("down")
        self.ttls.pop(key, None)
        return 1 if self.values.pop(key, None) is not None else 0

    async def mget(self, keys: list[str]) -> list[str | None]:
        if self.down:
            raise RedisConnectionError("down")
        self.round_trips += 1
        return [self.values.get(key) for key in keys]


class Tmdb:
    """TMDB's answers by path, and every request the service sent."""

    def __init__(self) -> None:
        self.answers: dict[str, Callable[[httpx.Request], httpx.Response]] = {}
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        route = self.answers.get(request.url.path.removeprefix("/3"))
        return route(request) if route else httpx.Response(404, json={"status_code": 34})

    def paths(self) -> list[str]:
        return [
            f"{r.url.path.removeprefix('/3')}?page={r.url.params.get('page')}"
            for r in self.requests
        ]


def _entry(tmdb_id: int, day: str, popularity: float) -> dict[str, Any]:
    return {
        "id": tmdb_id,
        "title": f"Film {tmdb_id}",
        "release_date": day,
        "popularity": popularity,
    }


def _paged(
    pages: dict[int, list[dict[str, Any]]], total: int
) -> Callable[[httpx.Request], httpx.Response]:
    def answer(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        return httpx.Response(
            200, json={"page": page, "results": pages.get(page, []), "total_pages": total}
        )

    return answer


@pytest.fixture
def redis(monkeypatch: pytest.MonkeyPatch) -> FakeRedis:
    fake = FakeRedis()

    async def get_redis_cache() -> FakeRedis:
        return fake

    async def no_claim() -> None:
        return None

    monkeypatch.setattr(cinema_service, "get_redis_cache", get_redis_cache)
    monkeypatch.setattr(tmdb_cache, "get_redis_cache", get_redis_cache)
    monkeypatch.setattr(shared_flight, "_redis_or_none", no_claim)
    return fake


@pytest.fixture
def unavailable(monkeypatch: pytest.MonkeyPatch) -> list[str | None]:
    """The keyless verdict the instance gives (``[None]``: TMDB serves)."""
    verdict: list[str | None] = [None]

    @asynccontextmanager
    async def get_db_context() -> AsyncIterator[None]:
        yield None

    async def keyless_unavailable_reason(_repository: object, connector_type: object) -> str | None:
        assert connector_type is ConnectorType.TMDB
        return verdict[0]

    monkeypatch.setattr(cinema_service, "get_db_context", get_db_context)
    monkeypatch.setattr(cinema_service, "ConnectorRepository", lambda _db: None)
    monkeypatch.setattr(cinema_service, "keyless_unavailable_reason", keyless_unavailable_reason)
    return verdict


@pytest.fixture
def tmdb(monkeypatch: pytest.MonkeyPatch, redis: FakeRedis, unavailable: list[str | None]) -> Tmdb:
    scripted = Tmdb()
    monkeypatch.setattr(
        cinema_service,
        "TmdbClient",
        lambda: TmdbClient("k", transport=httpx.MockTransport(scripted.handle)),
    )

    async def no_shaping() -> None:
        return None

    monkeypatch.setattr(TmdbClient, "_shape", staticmethod(no_shaping))
    return scripted


class TestViews:
    async def test_a_view_reads_the_list_whole_once_then_from_the_cache(
        self, tmdb: Tmdb, redis: FakeRedis
    ) -> None:
        tmdb.answers["/movie/now_playing"] = _paged(
            {
                1: [_entry(1, "2026-11-25", 50), _entry(2, "2026-12-02", 99)],
                2: [_entry(3, "2026-11-18", 80), _entry(1, "2026-11-25", 50)],
            },
            total=2,
        )
        listing = await read_cinema_view(CinemaView.ALL, country_code="fr", language="fr", now=NOW)
        assert [film.tmdb_id for film in listing.films] == [3, 1]
        assert listing.complete is True
        assert (listing.country, listing.today) == ("FR", date(2026, 11, 26))
        assert (listing.week_start, listing.week_end) == (date(2026, 11, 25), date(2026, 12, 1))
        assert sorted(tmdb.paths()) == ["/movie/now_playing?page=1", "/movie/now_playing?page=2"]
        assert {r.url.params["language"] for r in tmdb.requests} == {"fr-FR"}
        assert {r.url.params["region"] for r in tmdb.requests} == {"FR"}

        this_week = await read_cinema_view(
            CinemaView.THIS_WEEK, country_code="FR", language="fr", now=NOW
        )
        assert [film.tmdb_id for film in this_week.films] == [1]
        assert len(tmdb.requests) == 2, "the second view is computed from the cached list"
        [key] = redis.values
        assert key == f"{MEDIA_TMDB_CACHE_PREFIX}:list:now_playing:fr-FR:FR"
        assert redis.ttls[key] == MEDIA_TMDB_LIST_TTL_SECONDS

    async def test_upcoming_also_reads_the_upcoming_list(self, tmdb: Tmdb) -> None:
        tmdb.answers["/movie/now_playing"] = _paged({1: [_entry(2, "2026-12-02", 99)]}, total=1)
        tmdb.answers["/movie/upcoming"] = _paged({1: [_entry(7, "2026-12-09", 3)]}, total=1)
        listing = await read_cinema_view(
            CinemaView.UPCOMING, country_code="FR", language="fr", now=NOW
        )
        assert [film.tmdb_id for film in listing.films] == [2, 7]

    async def test_a_longer_list_is_cut_and_says_so(self, tmdb: Tmdb) -> None:
        tmdb.answers["/movie/now_playing"] = _paged(
            {page: [_entry(page, "2026-11-20", page)] for page in range(1, 15)}, total=14
        )
        listing = await read_cinema_view(CinemaView.ALL, country_code="FR", language="fr", now=NOW)
        assert len(tmdb.requests) == TMDB_NOW_PLAYING_PAGES_MAX
        assert len(listing.films) == TMDB_NOW_PLAYING_PAGES_MAX
        assert listing.complete is False

    async def test_a_page_that_fails_raises_and_is_no_cached_answer(
        self, tmdb: Tmdb, redis: FakeRedis
    ) -> None:
        answers = _paged({1: [_entry(1, "2026-11-20", 1)]}, total=3)
        down = [True]

        def second_page_down(request: httpx.Request) -> httpx.Response:
            if down[0] and request.url.params["page"] == "2":
                return httpx.Response(503)
            return answers(request)

        tmdb.answers["/movie/now_playing"] = second_page_down
        with pytest.raises(TmdbError) as raised:
            await read_cinema_view(CinemaView.ALL, country_code="FR", language="fr", now=NOW)
        assert raised.value.reason == "unavailable"
        key = f"{MEDIA_TMDB_CACHE_PREFIX}:list:now_playing:fr-FR:FR"
        # No answer was published; the failure is recorded briefly, for the waiters.
        assert set(redis.values) == {f"{key}:failed"}
        assert redis.ttls[f"{key}:failed"] == MEDIA_TMDB_FAILURE_TTL_SECONDS
        assert json.loads(redis.values[f"{key}:failed"]) == {"reason": "unavailable", "status": 503}

        # A new request is no waiter: it retries, and its success withdraws the record.
        down[0] = False
        listing = await read_cinema_view(CinemaView.ALL, country_code="FR", language="fr", now=NOW)
        assert [film.tmdb_id for film in listing.films] == [1]
        assert set(redis.values) == {key}

    async def test_a_waiter_says_the_failure_its_owner_recorded_without_asking_tmdb(
        self, tmdb: Tmdb, redis: FakeRedis, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        key = f"{MEDIA_TMDB_CACHE_PREFIX}:list:now_playing:fr-FR:FR"
        redis.values[f"{key}:failed"] = json.dumps({"reason": "rate_limited", "status": 429})
        asked: dict[str, object] = {}

        async def a_waiter(
            claim_key: str,
            *,
            read_settled: Callable[[], Any],
            owner_liveness: bool,
            **_kwargs: object,
        ) -> shared_flight.SharedFlightResult[object]:
            asked.update(claim_key=claim_key, owner_liveness=owner_liveness)
            return shared_flight.SharedFlightResult(
                value=await read_settled(), claimed=False, waited=True
            )

        monkeypatch.setattr(tmdb_cache, "run_shared_flight", a_waiter)
        with pytest.raises(TmdbError) as raised:
            await read_cinema_view(CinemaView.ALL, country_code="FR", language="fr", now=NOW)
        assert (raised.value.reason, raised.value.status) == ("rate_limited", 429)
        assert tmdb.requests == []
        assert asked == {"claim_key": f"shared_flight:{key}", "owner_liveness": True}

    async def test_the_genre_filter_applies_to_the_view(self, tmdb: Tmdb) -> None:
        tmdb.answers["/movie/now_playing"] = _paged(
            {1: [{**_entry(1, "2026-11-20", 5), "genre_ids": [35]}, _entry(2, "2026-11-20", 9)]},
            total=1,
        )
        listing = await read_cinema_view(
            CinemaView.ALL, country_code="FR", language="fr", genre_ids=frozenset({35}), now=NOW
        )
        assert [film.tmdb_id for film in listing.films] == [1]


def _origin(*countries: str, status: int = 200) -> Callable[[httpx.Request], httpx.Response]:
    """A film's own record, as far as its origin goes."""

    def answer(_request: httpx.Request) -> httpx.Response:
        if status != 200:
            return httpx.Response(status, json={"status_code": 11})
        return httpx.Response(200, json={"origin_country": list(countries)})

    return answer


def _records_asked(tmdb: Tmdb) -> list[str]:
    """The films whose own record was asked of TMDB, in order."""
    return sorted(
        path
        for request in tmdb.requests
        if (path := request.url.path.removeprefix("/3")).removeprefix("/movie/").isdigit()
    )


class TestTheOrigin:
    async def test_unreadable_origin_is_neither_cached_empty_nor_known(
        self, tmdb: Tmdb, redis: FakeRedis
    ) -> None:
        tmdb.answers["/movie/1"] = lambda request: httpx.Response(200, json={})
        assert await cinema_service.read_film_origins([1]) == {}
        assert f"{MEDIA_TMDB_CACHE_PREFIX}:origin:1" not in redis.values

    """A view narrowed to where its films come from (lot O)."""

    @pytest.fixture
    def showing(self, tmdb: Tmdb) -> Tmdb:
        """Three films showing: one American, one French, one French-Belgian."""
        tmdb.answers["/movie/now_playing"] = _paged(
            {
                1: [
                    {**_entry(1, "2026-11-20", 9), "original_language": "en"},
                    {**_entry(2, "2026-11-20", 8), "original_language": "fr"},
                    {**_entry(3, "2026-11-20", 7), "original_language": "fr"},
                ]
            },
            total=1,
        )
        tmdb.answers["/movie/1"] = _origin("US")
        tmdb.answers["/movie/2"] = _origin("FR")
        tmdb.answers["/movie/3"] = _origin("FR", "BE")
        return tmdb

    async def _from(self, origin: CinemaOrigin | None, **more: Any) -> CinemaListing:
        return await read_cinema_view(
            CinemaView.ALL, country_code="FR", language="fr", origin=origin, now=NOW, **more
        )

    async def test_no_origin_asks_nothing_of_a_film(self, showing: Tmdb) -> None:
        listing = await self._from(None)
        assert [film.tmdb_id for film in listing.films] == [1, 2, 3]
        assert listing.origin_unread == 0
        assert _records_asked(showing) == []

    async def test_each_film_is_asked_once_and_its_origin_kept_a_month(
        self, showing: Tmdb, redis: FakeRedis
    ) -> None:
        french = await self._from(CinemaOrigin.FR)
        # A co-production comes from each of its countries.
        assert [film.tmdb_id for film in french.films] == [2, 3]
        assert french.origin_unread == 0
        assert _records_asked(showing) == ["/movie/1", "/movie/2", "/movie/3"]
        kept = {key: ttl for key, ttl in redis.ttls.items() if ":origin:" in key}
        assert kept == {
            f"{MEDIA_TMDB_CACHE_PREFIX}:origin:{tmdb_id}": MEDIA_TMDB_ORIGIN_TTL_SECONDS
            for tmdb_id in (1, 2, 3)
        }

        # Another origin, another part of the world: nothing more is asked of TMDB.
        american = await self._from(CinemaOrigin.US)
        european = await self._from(CinemaOrigin.EUROPE)
        assert [film.tmdb_id for film in american.films] == [1]
        assert [film.tmdb_id for film in european.films] == [2, 3]
        assert _records_asked(showing) == ["/movie/1", "/movie/2", "/movie/3"]
        # And the kept origins are read in one round trip per view, never film by film.
        assert redis.round_trips == 3

    async def test_a_film_tmdb_does_not_answer_for_is_counted_never_read_as_from_elsewhere(
        self, showing: Tmdb, redis: FakeRedis
    ) -> None:
        showing.answers["/movie/2"] = _origin(status=503)
        listing = await self._from(CinemaOrigin.FR)
        assert [film.tmdb_id for film in listing.films] == [3]
        assert listing.origin_unread == 1
        # A failure is no answer: nothing is kept for that film, and it is asked again.
        assert not any(key.endswith(":origin:2") for key in redis.values)
        showing.answers["/movie/2"] = _origin("FR")
        again = await self._from(CinemaOrigin.FR)
        assert [film.tmdb_id for film in again.films] == [2, 3]
        assert again.origin_unread == 0

    async def test_the_unread_are_counted_whatever_the_origin_asked(self, showing: Tmdb) -> None:
        """A film nobody could place is missing from EVERY cut: each one says so."""
        showing.answers["/movie/2"] = _origin(status=404)
        american = await self._from(CinemaOrigin.US)
        assert [film.tmdb_id for film in american.films] == [1]
        assert american.origin_unread == 1

    async def test_the_origin_is_read_for_the_films_the_genres_left(self, tmdb: Tmdb) -> None:
        tmdb.answers["/movie/now_playing"] = _paged(
            {
                1: [
                    {**_entry(1, "2026-11-20", 9), "genre_ids": [35]},
                    {**_entry(2, "2026-11-20", 8), "genre_ids": [18]},
                ]
            },
            total=1,
        )
        tmdb.answers["/movie/1"] = _origin("FR")
        listing = await self._from(CinemaOrigin.FR, genre_ids=frozenset({35}))
        assert [film.tmdb_id for film in listing.films] == [1]
        # The drama was never a candidate: its record is not asked.
        assert _records_asked(tmdb) == ["/movie/1"]

    async def test_quebec_is_a_canadian_film_in_french(self, tmdb: Tmdb) -> None:
        tmdb.answers["/movie/now_playing"] = _paged(
            {
                1: [
                    {**_entry(1, "2026-11-20", 9), "original_language": "fr"},
                    {**_entry(2, "2026-11-20", 8), "original_language": "en"},
                ]
            },
            total=1,
        )
        tmdb.answers["/movie/1"] = _origin("CA")
        tmdb.answers["/movie/2"] = _origin("CA")
        quebec = await self._from(CinemaOrigin.QUEBEC)
        canada = await self._from(CinemaOrigin.CA)
        assert [film.tmdb_id for film in quebec.films] == [1]
        assert [film.tmdb_id for film in canada.films] == [1, 2]

    async def test_a_read_cut_short_keeps_what_it_learned(
        self, showing: Tmdb, redis: FakeRedis
    ) -> None:
        """Each origin is kept as soon as it is read, never only once every film answered.

        A person leaving, a timeout: the read is cancelled while one film's record is still
        awaited. What the others answered is kept, so the next read asks only what is left.
        """
        release = asyncio.Event()

        async def stalls(_request: httpx.Request) -> httpx.Response:
            await release.wait()
            return httpx.Response(200, json={"origin_country": ["FR", "BE"]})

        showing.answers["/movie/3"] = stalls
        reading = asyncio.create_task(self._from(CinemaOrigin.FR))
        answered = [f"{MEDIA_TMDB_CACHE_PREFIX}:origin:{tmdb_id}" for tmdb_id in (1, 2)]
        for _ in range(1000):
            await asyncio.sleep(0)
            if all(key in redis.values for key in answered):
                break
        reading.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reading
        kept = {key for key in redis.values if ":origin:" in key}
        assert kept == set(answered)

    async def test_redis_down_costs_the_cache_only(self, showing: Tmdb, redis: FakeRedis) -> None:
        await self._from(None)
        redis.down = True
        listing = await self._from(CinemaOrigin.FR)
        assert [film.tmdb_id for film in listing.films] == [2, 3]
        assert listing.origin_unread == 0

    async def test_an_origin_another_version_kept_is_asked_again(
        self, showing: Tmdb, redis: FakeRedis
    ) -> None:
        redis.values[f"{MEDIA_TMDB_CACHE_PREFIX}:origin:1"] = '{"countries": "US"}'
        listing = await self._from(CinemaOrigin.US)
        assert [film.tmdb_id for film in listing.films] == [1]
        assert "/movie/1" in _records_asked(showing)


class TestAvailabilityAndFailures:
    async def test_a_switched_off_connector_refuses_even_over_a_warm_cache(
        self, tmdb: Tmdb, unavailable: list[str | None]
    ) -> None:
        tmdb.answers["/movie/now_playing"] = _paged({1: [_entry(1, "2026-11-20", 1)]}, total=1)
        await read_cinema_view(CinemaView.ALL, country_code="FR", language="fr", now=NOW)
        unavailable[0] = REASON_DISABLED_BY_ADMIN
        for read in (
            read_cinema_view(CinemaView.ALL, country_code="FR", language="fr", now=NOW),
            read_film_detail(1, country_code="FR", language="fr"),
            read_genres("fr"),
        ):
            with pytest.raises(CinemaUnavailable) as raised:
                await read
            assert raised.value.reason == REASON_DISABLED_BY_ADMIN
        assert len(tmdb.requests) == 1

    async def test_redis_down_costs_the_cache_only(self, tmdb: Tmdb, redis: FakeRedis) -> None:
        redis.down = True
        tmdb.answers["/movie/now_playing"] = _paged({1: [_entry(1, "2026-11-20", 1)]}, total=1)
        for _ in range(2):
            listing = await read_cinema_view(
                CinemaView.ALL, country_code="FR", language="fr", now=NOW
            )
            assert [film.tmdb_id for film in listing.films] == [1]
        assert len(tmdb.requests) == 2

    async def test_an_entry_another_version_wrote_is_rebuilt(
        self, tmdb: Tmdb, redis: FakeRedis
    ) -> None:
        key = f"{MEDIA_TMDB_CACHE_PREFIX}:list:now_playing:fr-FR:FR"
        redis.values[key] = json.dumps({"films": [{"id": 1}], "complete": "maybe"})
        tmdb.answers["/movie/now_playing"] = _paged({1: [_entry(4, "2026-11-20", 1)]}, total=1)
        listing = await read_cinema_view(CinemaView.ALL, country_code="FR", language="fr", now=NOW)
        assert [film.tmdb_id for film in listing.films] == [4]
        assert json.loads(redis.values[key])["complete"] is True

    async def test_an_undeclared_country_is_refused_before_anything(self, tmdb: Tmdb) -> None:
        with pytest.raises(ValueError):
            await read_cinema_view(CinemaView.ALL, country_code="ZZ", language="fr", now=NOW)
        assert tmdb.requests == []


def _detail(**overrides: object) -> dict[str, Any]:
    return {
        "id": 872585,
        "title": "Oppenheimer",
        "original_language": "en",
        "overview": "Le physicien dirige le projet Manhattan.",
        "runtime": 181,
        "genres": [{"id": 18, "name": "Drame"}],
        "videos": {"results": [{"site": "YouTube", "type": "Trailer", "key": "uYPbbksJxIg"}]},
        **overrides,
    }


class TestDetail:
    @pytest.mark.parametrize("payload", [{}, {"id": 6, "title": "Another film"}])
    async def test_unreadable_or_other_film_is_not_cached_as_not_found(
        self, tmdb: Tmdb, payload: dict[str, object]
    ) -> None:
        tmdb.answers["/movie/5"] = lambda _request: httpx.Response(200, json=payload)
        with pytest.raises(TmdbError) as raised:
            await read_film_detail(5, country_code="FR", language="fr")
        assert raised.value.reason == "unreadable"

    async def test_official_policy_has_its_own_cache_identity(self, tmdb: Tmdb) -> None:
        payload = _detail()
        payload["videos"] = {
            "results": [
                {"site": "YouTube", "key": "abcdefghijk", "type": "Trailer", "official": False}
            ]
        }
        tmdb.answers["/movie/872585"] = lambda _request: httpx.Response(200, json=payload)
        cinema = await read_film_detail(872585, country_code="FR", language="fr")
        stream = await read_film_detail(
            872585, country_code="FR", language="fr", official_only=True
        )
        assert cinema is not None and cinema.trailer is not None
        assert stream is not None and stream.trailer is None
        assert len(tmdb.requests) == 2

    async def test_a_detail_is_one_request_projected_and_cached(
        self, tmdb: Tmdb, redis: FakeRedis
    ) -> None:
        tmdb.answers["/movie/872585"] = lambda _request: httpx.Response(200, json=_detail())
        detail = await read_film_detail(872585, country_code="FR", language="fr")
        assert detail is not None
        assert (detail.film.title, detail.runtime_minutes, detail.genres) == (
            "Oppenheimer",
            181,
            ("Drame",),
        )
        assert detail.trailer is not None and detail.trailer.key == "uYPbbksJxIg"
        [request] = tmdb.requests
        assert (
            request.url.params["append_to_response"] == "credits,videos,release_dates,translations"
        )
        assert request.url.params["include_video_language"] == "fr,en,null"
        again = await read_film_detail(872585, country_code="FR", language="fr")
        assert again == detail
        assert len(tmdb.requests) == 1
        key = f"{MEDIA_TMDB_CACHE_PREFIX}:detail:872585:fr-FR:FR"
        assert redis.ttls[key] == MEDIA_TMDB_DETAIL_TTL_SECONDS

    async def test_english_asks_its_videos_once(self, tmdb: Tmdb) -> None:
        tmdb.answers["/movie/872585"] = lambda _request: httpx.Response(200, json=_detail())
        await read_film_detail(872585, country_code="GB", language="en")
        assert tmdb.requests[0].url.params["include_video_language"] == "en,null"
        assert tmdb.requests[0].url.params["language"] == "en-US"

    async def test_no_such_film_is_an_answer_kept_an_hour(
        self, tmdb: Tmdb, redis: FakeRedis
    ) -> None:
        for _ in range(2):
            assert await read_film_detail(1, country_code="FR", language="fr") is None
        assert len(tmdb.requests) == 1, "the second asker reads the published answer"
        key = f"{MEDIA_TMDB_CACHE_PREFIX}:detail:1:fr-FR:FR"
        assert json.loads(redis.values[key]) == {"detail": None}
        assert redis.ttls[key] == MEDIA_TMDB_NOT_FOUND_TTL_SECONDS

    async def test_a_failing_detail_raises(self, tmdb: Tmdb) -> None:
        tmdb.answers["/movie/5"] = lambda _request: httpx.Response(401)
        with pytest.raises(TmdbError) as raised:
            await read_film_detail(5, country_code="FR", language="fr")
        assert raised.value.reason == "unauthorized"


class TestGenres:
    async def test_genres_are_named_in_the_language_and_kept_a_week(
        self, tmdb: Tmdb, redis: FakeRedis
    ) -> None:
        tmdb.answers["/genre/movie/list"] = lambda _request: httpx.Response(
            200,
            json={
                "genres": [
                    {"id": 28, "name": "Action"},
                    {"id": "x", "name": "?"},
                    {"id": 35, "name": "Comédie"},
                ]
            },
        )
        genres = await read_genres("fr")
        assert [(genre.id, genre.name) for genre in genres] == [(28, "Action"), (35, "Comédie")]
        assert await read_genres("fr") == genres
        assert len(tmdb.requests) == 1
        assert (
            redis.ttls[f"{MEDIA_TMDB_CACHE_PREFIX}:genres:fr-FR"]
            == MEDIA_TMDB_REFERENCE_TTL_SECONDS
        )
        # A partial display reference is not sufficient to reject a person's saved preference.
        with pytest.raises(TmdbError):
            await read_work_genres("movie", "fr")
        assert len(tmdb.requests) == 2
        tmdb.answers["/genre/movie/list"] = lambda _request: httpx.Response(
            200, json={"genres": [{"id": 28, "name": "Action"}, {"id": 35, "name": "Comédie"}]}
        )
        assert await read_work_genres("movie", "fr") == genres
        assert len(tmdb.requests) == 3


class TestSearch:
    async def test_a_title_is_searched_once_for_its_spellings_and_its_total_kept(
        self, tmdb: Tmdb, redis: FakeRedis
    ) -> None:
        tmdb.answers["/search/movie"] = lambda _request: httpx.Response(
            200,
            json={
                "page": 1,
                "results": [_entry(7, "2021-09-15", 90.0), _entry(8, "1984-12-14", 30.0)],
                "total_results": 37,
                "total_pages": 2,
            },
        )
        found = await search_films("  DUNE ", country_code="FR", language="fr")
        assert [film.tmdb_id for film in found.films] == [7, 8]
        assert found.total == 37
        # Another spelling of the same title reads the same answer.
        assert await search_films("dune", country_code="FR", language="fr") == found
        assert len(tmdb.requests) == 1
        sent = tmdb.requests[0].url.params
        assert (sent["query"], sent["language"], sent["region"], sent["include_adult"]) == (
            "dune",
            "fr-FR",
            "FR",
            "false",
        )
        # The person's words never name a key: a digest does.
        (key,) = [key for key in redis.ttls if key.startswith(f"{MEDIA_TMDB_CACHE_PREFIX}:search:")]
        assert "dune" not in key

    async def test_a_search_with_no_total_finds_nothing_rather_than_guessing(
        self, tmdb: Tmdb
    ) -> None:
        tmdb.answers["/search/movie"] = lambda _request: httpx.Response(
            200, json={"page": 1, "results": []}
        )
        found = await search_films("nothing like it", country_code="FR", language="fr")
        assert (found.films, found.total) == ((), 0)
