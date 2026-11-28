"""The matching pass on real PostgreSQL: the guide's films, TMDB's answers, filed decisions.

The guides are built by the real refresh; TMDB is a scripted ``httpx.MockTransport``
behind the real client. Every read and write is real SQL on committed sessions.
"""

from __future__ import annotations

import gzip
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from prometheus_client import REGISTRY
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import (
    MEDIA_TV_MATCH_FRESH_SECONDS,
    MEDIA_TV_MATCH_SEARCH_PAGES_MAX,
    MEDIA_TV_REQUESTED_WINDOW_DAYS,
)
from src.domains.connectors.clients.tmdb_client import TmdbClient
from src.domains.media import title_match_pass
from src.domains.media.models import MediaTitleMatch, MediaTvBroadcast, MediaTvSource
from src.domains.media.title_match_pass import run_title_matching
from src.domains.media.tv_ingestion import (
    GuideDownload,
    RefreshOutcome,
    note_guide_read,
    refresh_tv_source,
)

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
Fetch = Callable[[str, Mapping[str, str], int], Awaitable[GuideDownload]]


def _programme(
    start: datetime, minutes: int, title: str, *, label: str, year: int | None = None
) -> str:
    stop = start + timedelta(minutes=minutes)
    dated = f"<date>{year}</date>" if year else ""
    return (
        f'<programme start="{start:%Y%m%d%H%M%S} +0000" stop="{stop:%Y%m%d%H%M%S} +0000" '
        f'channel="Films.tv"><title>{title}</title><category>{label}</category>{dated}</programme>'
    )


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=UTC)


FRENCH_FILMS = (
    _programme(_at(26, 20), 190, "Oppenheimer", label="Film", year=2023),
    _programme(_at(27, 20), 165, "Dune", label="Film"),
    _programme(_at(28, 21), 100, "Un film inconnu", label="Film", year=2001),
    _programme(_at(29, 21), 120, "Mission : Impossible", label="Film", year=1996),
    # Already over at noon: not worth a request.
    _programme(_at(26, 8), 120, "Vieux film", label="Film", year=1950),
    # A rerun shares its film's key: searched once.
    _programme(_at(30, 21), 190, "Oppenheimer", label="Film", year=2023),
)


def _guide(films: Sequence[str], *, series: str = "Série") -> bytes:
    filler = [
        _programme(_at(26, 6) + timedelta(minutes=30 * i), 30, f"{series} {i}", label=series)
        for i in range(60)
    ]
    xml = (
        '<?xml version="1.0"?><tv>'
        '<channel id="Films.tv"><display-name>Films</display-name></channel>'
        f"{''.join(filler + list(films))}</tv>"
    )
    return gzip.compress(xml.encode("utf-8"))


def _fetcher(body: bytes) -> Fetch:
    async def fetch(url: str, headers: Mapping[str, str], max_bytes: int) -> GuideDownload:
        return GuideDownload(200, body, '"v1"', None)

    return fetch


def _result(tmdb_id: int, title: str, released: str, **more: object) -> dict[str, Any]:
    return {"id": tmdb_id, "title": title, "release_date": released, **more}


class Tmdb:
    """TMDB's search pages per query and its runtimes; every request it was sent."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.failing: Callable[[httpx.Request], bool] = lambda _request: False
        self.searches: dict[str, list[list[dict[str, Any]]]] = {
            "Oppenheimer": [
                [
                    _result(
                        872585,
                        "Oppenheimer",
                        "2023-07-19",
                        poster_path="/opp.jpg",
                        vote_average=8.1,
                        vote_count=9800,
                    )
                ]
            ],
            "Dune": [
                [
                    _result(693134, "Dune : Deuxième partie", "2024-02-27"),
                    _result(438631, "Dune", "2021-09-15", vote_average=7.8, vote_count=12000),
                    _result(841, "Dune", "1984-12-14"),
                ]
            ],
            "Un film inconnu": [[]],
            "Mission : Impossible": [[_result(954, "Mission: Impossible", "1996-05-22")]],
        }
        self.runtimes: dict[int, int] = {438631: 155, 841: 137}

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.failing(request):
            return httpx.Response(503)
        path = request.url.path.removeprefix("/3")
        if path == "/search/movie":
            pages = self.searches.get(request.url.params["query"], [[]])
            page = int(request.url.params["page"])
            results = pages[page - 1] if page <= len(pages) else []
            return httpx.Response(200, json={"results": results, "total_pages": len(pages)})
        tmdb_id = int(path.rsplit("/", 1)[1])
        return httpx.Response(200, json={"id": tmdb_id, "runtime": self.runtimes.get(tmdb_id)})

    def queries(self) -> list[str]:
        return [
            r.url.params["query"] for r in self.requests if r.url.path.endswith("/search/movie")
        ]

    def details(self) -> list[str]:
        return [r.url.path.rsplit("/", 1)[1] for r in self.requests if "/movie/" in r.url.path]


@pytest.fixture
def tmdb(monkeypatch: pytest.MonkeyPatch) -> Tmdb:
    scripted = Tmdb()
    monkeypatch.setattr(
        title_match_pass,
        "TmdbClient",
        lambda: TmdbClient("k", transport=httpx.MockTransport(scripted.handle)),
    )
    monkeypatch.setattr(TmdbClient, "_shape", staticmethod(AsyncMock(return_value=None)))
    monkeypatch.setattr(title_match_pass, "tmdb_unavailable_reason", AsyncMock(return_value=None))
    return scripted


async def _serve(country: str, body: bytes) -> None:
    """Build the country's guide with the real refresh, and read it once."""
    outcome = await refresh_tv_source(country, fetch=_fetcher(body), clock=lambda: NOW)
    assert outcome is RefreshOutcome.UPDATED
    # Read once: the guide counts as read lately (and serves: nothing to start).
    assert await note_guide_read(country, clock=lambda: NOW) is False


@pytest.fixture
async def guide(sessions: AsyncEngine) -> AsyncEngine:
    await _serve("FR", _guide(FRENCH_FILMS))
    return sessions


async def _matches(engine: AsyncEngine) -> dict[str, int | None]:
    async with AsyncSession(engine) as db:
        rows = await db.execute(select(MediaTitleMatch.match_key, MediaTitleMatch.tmdb_id))
        return dict(rows.tuples().all())


def _count(outcome: str) -> float:
    return REGISTRY.get_sample_value("media_tv_title_matches_total", {"outcome": outcome}) or 0.0


async def test_the_films_are_matched_each_key_once_the_soonest_first(
    guide: AsyncEngine, tmdb: Tmdb
) -> None:
    matched, unmatched = _count("matched"), _count("unmatched")

    assert await run_title_matching(clock=lambda: NOW) == 4

    assert tmdb.queries() == ["Oppenheimer", "Dune", "Un film inconnu", "Mission : Impossible"]
    assert await _matches(guide) == {
        "2023|oppenheimer": 872585,
        # No year: the slot (165 min) fits the 2021 film (155), not the 1984 one (137).
        "-|dune": 438631,
        "2001|un film inconnu": None,
        "1996|mission impossible": 954,
    }
    async with AsyncSession(guide) as db:
        oppenheimer = await db.get(MediaTitleMatch, ("fr", "2023|oppenheimer"))
        keyed = await db.execute(
            select(MediaTvBroadcast.match_key).where(MediaTvBroadcast.match_key.is_not(None))
        )
        # The query reads keyed rows only; the comprehension tells the type checker so.
        keys = [key for key in keyed.scalars() if key is not None]
    assert oppenheimer is not None
    assert (oppenheimer.poster_path, oppenheimer.vote_average, oppenheimer.release_year) == (
        "/opp.jpg",
        8.1,
        2023,
    )
    # The series carry no key; every film does, the one already over included.
    assert sorted(keys) == sorted(
        [
            "2023|oppenheimer",
            "2023|oppenheimer",
            "-|dune",
            "2001|un film inconnu",
            "1996|mission impossible",
            "1950|vieux film",
        ]
    )
    assert (_count("matched") - matched, _count("unmatched") - unmatched) == (3, 1)


async def test_a_decision_holds_until_it_is_stale(guide: AsyncEngine, tmdb: Tmdb) -> None:
    await run_title_matching(clock=lambda: NOW)
    tmdb.requests.clear()

    assert await run_title_matching(clock=lambda: NOW + timedelta(hours=1)) == 0
    assert tmdb.requests == []

    async with AsyncSession(guide) as db:
        await db.execute(
            update(MediaTitleMatch)
            .where(MediaTitleMatch.match_key == "1996|mission impossible")
            .values(checked_at=NOW - timedelta(seconds=MEDIA_TV_MATCH_FRESH_SECONDS + 60))
        )
        await db.commit()
    assert await run_title_matching(clock=lambda: NOW + timedelta(hours=1)) == 1
    assert tmdb.queries() == ["Mission : Impossible"]


async def test_the_budget_takes_the_soonest_and_the_next_tick_the_rest(
    guide: AsyncEngine, tmdb: Tmdb
) -> None:
    assert await run_title_matching(clock=lambda: NOW, budget=2) == 2
    assert set(await _matches(guide)) == {"2023|oppenheimer", "-|dune"}
    assert await run_title_matching(clock=lambda: NOW, budget=2) == 2
    assert len(await _matches(guide)) == 4


async def test_the_soonest_film_of_every_guide_goes_first(guide: AsyncEngine, tmdb: Tmdb) -> None:
    """« DE » sorts before « FR »: the order is still the airing, across guides."""
    german = (_programme(_at(28, 19, 15), 175, "Der Pate", label="Spielfilm", year=1972),)
    await _serve("DE", _guide(german, series="Serie"))
    tmdb.searches["Der Pate"] = [[_result(238, "Der Pate", "1972-03-14")]]

    assert await run_title_matching(clock=lambda: NOW, budget=3) == 3

    # Tonight's French film, tomorrow's, then the German one of the 28th at 19:15.
    assert tmdb.queries() == ["Oppenheimer", "Dune", "Der Pate"]
    async with AsyncSession(guide) as db:
        german_match = await db.get(MediaTitleMatch, ("de", "1972|der pate"))
    assert german_match is not None and german_match.tmdb_id == 238
    searched_in = [r.url.params["language"] for r in tmdb.requests if "Pate" in str(r.url)]
    assert searched_in == ["de-DE"]


async def test_a_homonym_on_a_later_page_takes_part_in_the_decision(
    sessions: AsyncEngine, tmdb: Tmdb
) -> None:
    await _serve("FR", _guide((_programme(_at(26, 21), 115, "Seul", label="Film"),)))
    fillers = [_result(5000 + i, f"Seul au monde {i}", "2000-01-01") for i in range(19)]
    tmdb.searches["Seul"] = [
        [_result(1001, "Seul", "2017-06-01"), *fillers],
        [_result(1002, "Seul", "2009-03-04")],
    ]
    tmdb.runtimes.update({1001: 110, 1002: 105})

    assert await run_title_matching(clock=lambda: NOW) == 1

    # Both films fill a 115-minute slot: with all the evidence, there is no decision.
    assert await _matches(sessions) == {"-|seul": None}
    assert sorted(tmdb.details()) == ["1001", "1002"]


async def test_a_search_longer_than_its_pages_decides_only_with_a_year(
    sessions: AsyncEngine, tmdb: Tmdb
) -> None:
    films = (
        _programme(_at(26, 21), 125, "Alien", label="Film"),
        _programme(_at(27, 21), 125, "Alien", label="Film", year=1979),
    )
    await _serve("FR", _guide(films))
    tmdb.searches["Alien"] = [[_result(348, "Alien", "1979-05-25")]] + [
        [_result(9000 + page, f"Alien {page}", "2010-01-01")] for page in range(1, 6)
    ]

    assert await run_title_matching(clock=lambda: NOW) == 2

    assert await _matches(sessions) == {"-|alien": None, "1979|alien": 348}
    assert tmdb.queries() == ["Alien"] * (2 * MEDIA_TV_MATCH_SEARCH_PAGES_MAX)
    # No year and a cut search: no runtime was even asked.
    assert tmdb.details() == []


async def test_a_tmdb_failure_stops_the_pass_and_files_no_false_miss(
    guide: AsyncEngine, tmdb: Tmdb
) -> None:
    failed = _count("failed")
    tmdb.failing = lambda request: request.url.params.get("query") == "Un film inconnu"

    assert await run_title_matching(clock=lambda: NOW) == 2

    assert set(await _matches(guide)) == {"2023|oppenheimer", "-|dune"}
    assert _count("failed") == failed + 1
    # Never searched past the failure: « Mission : Impossible » waits for the next tick.
    assert "Mission : Impossible" not in tmdb.queries()

    tmdb.failing = lambda _request: False
    assert await run_title_matching(clock=lambda: NOW) == 2
    assert (await _matches(guide))["2001|un film inconnu"] is None


async def test_an_unavailable_connector_searches_nothing(
    guide: AsyncEngine, tmdb: Tmdb, monkeypatch: pytest.MonkeyPatch
) -> None:
    skipped = _count("skipped")
    monkeypatch.setattr(
        title_match_pass, "tmdb_unavailable_reason", AsyncMock(return_value="platform_key_missing")
    )

    assert await run_title_matching(clock=lambda: NOW) == 0

    assert tmdb.requests == []
    assert await _matches(guide) == {}
    assert _count("skipped") == skipped + 1


async def test_a_guide_nobody_read_lately_is_left_alone(guide: AsyncEngine, tmdb: Tmdb) -> None:
    # Its films still air: only the last read decides.
    async with AsyncSession(guide) as db:
        await db.execute(
            update(MediaTvSource).values(
                last_requested_at=NOW - timedelta(days=MEDIA_TV_REQUESTED_WINDOW_DAYS, minutes=1)
            )
        )
        await db.commit()

    assert await run_title_matching(clock=lambda: NOW) == 0
    assert tmdb.requests == []
