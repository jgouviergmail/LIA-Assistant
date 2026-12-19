"""« Films of the director » (ADR-401 amendment 2026-12-17): who made a work — a film's directors,
a series' creators — and every work each made, the latest first, the work itself marked, named
in the reader's language; a maker TMDB could not read said, never « no work »; a cut said with
its exact total.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import pytest

from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media import makers
from src.domains.media.cinema import Film, FilmDetail, Person
from src.domains.media.people import MakerRole, PersonPage, PersonWork
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import Availability, StreamWork
from src.domains.media.works import WorkKind, WorkRef

NOW = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
GENRES: Mapping[WorkKind, Mapping[int, str]] = {
    "movie": {878: "Science-fiction", 18: "Drame"},
    "tv": {80: "Crime"},
}


def _work(
    tmdb_id: int,
    released: date | None,
    *,
    kind: WorkKind = "movie",
    genres: tuple[int, ...] = (878,),
    role: MakerRole = "director",
) -> PersonWork:
    return PersonWork(
        kind=kind,
        tmdb_id=tmdb_id,
        title=f"Work {tmdb_id}",
        release=released,
        poster_path=f"/{tmdb_id}.jpg",
        genre_ids=genres,
        rating=7.5,
        votes=100,
        role=role,
    )


def _page(name: str, *works: PersonWork) -> PersonPage:
    return PersonPage(
        name=name,
        biography="",
        born=None,
        birthplace=None,
        profile_path=f"/{name}.jpg",
        works=works,
    )


@dataclass
class Doors:
    """What TMDB answers, through the section's doors."""

    film: FilmDetail | None = None
    series: WorkDetail | None = None
    pages: dict[int, PersonPage | None | TmdbError] = field(default_factory=dict)
    genres_fail: bool = False
    asked_genres: list[WorkKind] = field(default_factory=list)


@pytest.fixture
def doors(monkeypatch: pytest.MonkeyPatch) -> Doors:
    state = Doors()

    async def film(tmdb_id: int, *, country_code: str, language: str) -> FilmDetail | None:
        return state.film

    async def series(ref: WorkRef, *, country: str, language: str) -> WorkDetail | None:
        return state.series

    async def page(person_id: int, locale: str) -> PersonPage | None:
        found = state.pages.get(person_id)
        if isinstance(found, TmdbError):
            raise found
        return found

    async def genres(kind: WorkKind, language: str) -> Mapping[int, str]:
        state.asked_genres.append(kind)
        if state.genres_fail:
            raise TmdbError("unavailable")
        return GENRES[kind]

    monkeypatch.setattr(makers, "read_film_detail", film)
    monkeypatch.setattr(makers, "read_work_detail", series)
    monkeypatch.setattr(makers, "read_person_page", page)
    monkeypatch.setattr(makers, "read_genre_names", genres)
    return state


def _film(*directors: Person) -> FilmDetail:
    return FilmDetail(film=Film(tmdb_id=10, title="The film"), directors=directors)


def _series(*creators: Person) -> WorkDetail:
    ref = WorkRef(kind="tv", tmdb_id=20)
    return WorkDetail(
        work=StreamWork(
            ref=ref,
            title="The series",
            availability=Availability(
                ref=ref, country="FR", observed_at=NOW, expires_at=NOW + timedelta(seconds=30)
            ),
        ),
        creators=creators,
    )


async def _read(ref: WorkRef, limit: int = 50) -> makers.WorkMakers | None:
    return await makers.read_work_makers(ref, country="FR", language="fr", limit=limit)


FILM = WorkRef(kind="movie", tmdb_id=10)


class TestWhoMadeIt:
    async def test_a_films_directors_their_works_the_latest_first_the_film_marked(
        self, doors: Doors
    ) -> None:
        doors.film = _film(Person(name="Jane Doe", tmdb_id=1), Person(name="Unknown"))
        doors.pages[1] = _page(
            "Jane Doe",
            _work(11, date(2016, 11, 10)),
            _work(10, date(2021, 9, 15)),
            _work(12, None),
            _work(13, date(2016, 11, 10), kind="tv", genres=(80,), role="creator"),
        )

        found = await _read(FILM)

        assert found is not None
        # A director TMDB names by no id has no page to read: one maker.
        (maker,) = found.makers
        assert (maker.tmdb_id, maker.name, maker.role, maker.status) == (
            1,
            "Jane Doe",
            "director",
            "used",
        )
        assert [(work.kind, work.tmdb_id) for work in maker.works] == [
            ("movie", 10),
            ("movie", 11),
            ("tv", 13),
            ("movie", 12),
        ]
        assert [work.current for work in maker.works] == [True, False, False, False]
        assert maker.works[2].genres == ("Crime",)
        assert maker.works[0].genres == ("Science-fiction",)
        assert (maker.total, maker.truncated) == (4, False)
        assert sorted(doors.asked_genres) == ["movie", "tv"]

    async def test_a_series_creators(self, doors: Doors) -> None:
        doors.series = _series(Person(name="Max Roe", tmdb_id=2))
        doors.pages[2] = _page("Max Roe", _work(20, date(2008, 1, 20), kind="tv", role="creator"))

        found = await _read(WorkRef(kind="tv", tmdb_id=20))

        assert found is not None
        (maker,) = found.makers
        assert (maker.role, maker.works[0].current) == ("creator", True)
        # No film among the works: the films' genres were not asked for.
        assert doors.asked_genres == ["tv"]

    async def test_a_work_tmdb_does_not_know_is_none(self, doors: Doors) -> None:
        assert await _read(FILM) is None


class TestWhatIsSaid:
    async def test_a_maker_tmdb_could_not_read_is_said_the_others_listed(
        self, doors: Doors
    ) -> None:
        doors.film = _film(Person(name="A", tmdb_id=1), Person(name="B", tmdb_id=2))
        doors.pages[1] = TmdbError("unavailable")
        doors.pages[2] = _page("B", _work(30, date(2020, 1, 1)))

        found = await _read(FILM)

        assert found is not None
        assert [(maker.name, maker.status, maker.total) for maker in found.makers] == [
            ("A", "unavailable", None),
            ("B", "used", 1),
        ]

    async def test_a_maker_with_no_work_is_empty_not_unavailable(self, doors: Doors) -> None:
        doors.film = _film(Person(name="A", tmdb_id=1))
        doors.pages[1] = _page("A")

        found = await _read(FILM)

        assert found is not None
        assert (found.makers[0].status, found.makers[0].total) == ("empty", 0)

    async def test_a_cut_keeps_the_latest_and_says_the_exact_total(self, doors: Doors) -> None:
        doors.film = _film(Person(name="A", tmdb_id=1))
        doors.pages[1] = _page(
            "A", *(_work(100 + year, date(1950 + year, 1, 1)) for year in range(9))
        )

        found = await _read(FILM, limit=3)

        assert found is not None
        maker = found.makers[0]
        assert [work.tmdb_id for work in maker.works] == [108, 107, 106]
        assert (maker.total, maker.truncated) == (9, True)

    async def test_genres_unread_leave_the_works_listed_without_them(self, doors: Doors) -> None:
        doors.film = _film(Person(name="A", tmdb_id=1))
        doors.pages[1] = _page("A", _work(30, date(2020, 1, 1)))
        doors.genres_fail = True

        found = await _read(FILM)

        assert found is not None
        assert found.makers[0].works[0].genres == ()
        assert found.makers[0].status == "used"

    async def test_no_maker_named_by_id_reads_no_page(self, doors: Doors) -> None:
        doors.film = _film(Person(name="Nobody known"))

        found = await _read(FILM)

        assert found is not None
        assert found.makers == ()
        assert doors.asked_genres == []
