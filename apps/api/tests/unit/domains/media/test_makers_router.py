"""« Films of the director » on the wire (ADR-401 amendment 2026-12-17): the makers of a work and
their works as the page reads them — posters through the section's proxy, dates as dates —, the
deployment's ceiling handed down, and every refusal the section's own: an unknown work, an
unserved country, a TMDB not set up here, a TMDB that did not answer, an impossible identity.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date

import pytest
from fastapi.testclient import TestClient

from src.core.config import settings
from src.core.constants import SERVICE_NOT_SET_UP_ERROR_CODE
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media import router as router_module
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.makers import Maker, MakerWork, WorkMakers
from src.domains.media.works import WorkRef
from tests.unit.domains.media.test_router import app_for

ANSWER = WorkMakers(
    makers=(
        Maker(
            tmdb_id=1,
            name="Jane Doe",
            role="director",
            profile_path="/jane.jpg",
            status="used",
            works=(
                MakerWork(
                    kind="movie",
                    tmdb_id=10,
                    title="The film",
                    release=date(2021, 9, 15),
                    poster_path="/film.jpg",
                    genres=("Science-fiction",),
                    role="director",
                    current=True,
                ),
            ),
            total=1,
            truncated=False,
        ),
        Maker(
            tmdb_id=2,
            name="Max Roe",
            role="director",
            profile_path=None,
            status="unavailable",
            works=(),
            total=None,
            truncated=False,
        ),
    )
)


@dataclass
class Read:
    """What the route asked of the service, and what the service answers."""

    answer: WorkMakers | Exception | None = ANSWER
    asked: list[tuple[WorkRef, str, str, int]] = field(default_factory=list)


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch) -> Read:
    state = Read()

    @asynccontextmanager
    async def get_db_context() -> AsyncIterator[None]:
        yield None

    async def load_preferences(_db: object, _user_id: object) -> None:
        return None

    async def read_work_makers(
        ref: WorkRef, *, country: str, language: str, limit: int
    ) -> WorkMakers | None:
        state.asked.append((ref, country, language, limit))
        if isinstance(state.answer, Exception):
            raise state.answer
        return state.answer

    monkeypatch.setattr(router_module, "get_db_context", get_db_context)
    monkeypatch.setattr(router_module, "load_preferences", load_preferences)
    monkeypatch.setattr(router_module, "read_work_makers", read_work_makers)
    return state


@pytest.fixture
def client(read: Read) -> TestClient:
    return TestClient(app_for(guarded=False))


class TestTheAnswer:
    def test_the_makers_and_their_works_as_the_page_reads_them(
        self, client: TestClient, read: Read
    ) -> None:
        response = client.get("/media/works/movie/10/makers?country=FR")

        assert response.status_code == 200
        first, second = response.json()["makers"]
        assert first["photo_url"] == "/api/v1/media/images/tmdb-w185-jane.jpg"
        assert first["works"] == [
            {
                "kind": "movie",
                "tmdb_id": 10,
                "title": "The film",
                "release_date": "2021-09-15",
                "genres": ["Science-fiction"],
                "poster_url": "/api/v1/media/images/tmdb-w342-film.jpg",
                "role": "director",
                "current": True,
            }
        ]
        assert (second["status"], second["total"], second["works"]) == ("unavailable", None, [])
        # The deployment's ceiling, the reader's language, the country asked.
        assert read.asked == [
            (WorkRef(kind="movie", tmdb_id=10), "FR", "fr", settings.media_maker_works_max)
        ]

    def test_a_series_is_asked_as_a_series(self, client: TestClient, read: Read) -> None:
        client.get("/media/works/tv/20/makers?country=FR")

        assert read.asked[0][0] == WorkRef(kind="tv", tmdb_id=20)


class TestTheRefusals:
    def test_a_work_tmdb_does_not_know_is_404(self, client: TestClient, read: Read) -> None:
        read.answer = None
        assert client.get("/media/works/movie/10/makers?country=FR").status_code == 404

    def test_an_unserved_country_is_404_and_reads_nothing(
        self, client: TestClient, read: Read
    ) -> None:
        assert client.get("/media/works/movie/10/makers?country=ZZ").status_code == 404
        assert read.asked == []

    def test_tmdb_not_answering_is_an_error_never_no_maker(
        self, client: TestClient, read: Read
    ) -> None:
        read.answer = TmdbError("unavailable", 503)
        assert client.get("/media/works/movie/10/makers?country=FR").status_code == 503

    def test_a_cinema_not_set_up_here_says_so_by_its_code(
        self, client: TestClient, read: Read
    ) -> None:
        read.answer = CinemaUnavailable("disabled_by_admin")
        response = client.get("/media/works/movie/10/makers?country=FR")
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == SERVICE_NOT_SET_UP_ERROR_CODE

    @pytest.mark.parametrize(
        "path", ["/media/works/person/10/makers", "/media/works/movie/0/makers"]
    )
    def test_an_impossible_work_is_refused_before_any_read(
        self, client: TestClient, read: Read, path: str
    ) -> None:
        assert client.get(path).status_code == 422
        assert read.asked == []
