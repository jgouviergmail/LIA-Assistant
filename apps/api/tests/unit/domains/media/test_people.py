"""Who made a work, and what else they made (Media's one door, `media/people.py`): a film's
directors and a series' creators named by TMDB id; a person's works directed or created, once
each, never an adult one, with what a list shows; a page kept in an older shape read again.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from src.domains.media.cinema import Film, FilmDetail, Person
from src.domains.media.people import _CachedPerson, film_makers, page_from, work_makers, works_of
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import Availability, StreamWork
from src.domains.media.works import WorkKind, WorkRef

NOW = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)


def _credit(work_id: int, **more: Any) -> dict[str, Any]:
    kind = more.pop("media_type", "movie")
    title = {"title": f"Film {work_id}"} if kind == "movie" else {"name": f"Series {work_id}"}
    return {"id": work_id, "media_type": kind, "job": "Director", **title, **more}


class TestWorks:
    def test_what_a_list_shows_once_each_and_never_an_adult_work(self) -> None:
        works = works_of(
            {
                "crew": [
                    _credit(
                        1,
                        release_date="1999-10-15",
                        poster_path="/p1.jpg",
                        genre_ids=[18, "x", 53],
                    ),
                    _credit(1, job="Creator"),
                    _credit(2, adult=True, release_date="2001-01-01"),
                    _credit(3, media_type="tv", job="Creator", first_air_date="2017-10-13"),
                    _credit(4, release_date="not-a-date"),
                    _credit(5, job="Producer"),
                ]
            }
        )

        assert [(work.kind, work.tmdb_id, work.role) for work in works] == [
            ("movie", 1, "director"),
            ("tv", 3, "creator"),
            ("movie", 4, "director"),
        ]
        first = works[0]
        assert (first.release, first.poster_path, first.genre_ids) == (
            date(1999, 10, 15),
            "/p1.jpg",
            (18, 53),
        )
        # A date TMDB wrote unreadably is no date, never a failed page.
        assert works[2].release is None

    def test_a_page_names_its_person_and_portrait(self) -> None:
        page = page_from({"name": "Jane Doe", "profile_path": "/jane.jpg", "biography": " "})

        assert page is not None
        assert (page.name, page.profile_path, page.biography, page.works) == (
            "Jane Doe",
            "/jane.jpg",
            "",
            (),
        )
        assert page_from({"name": "  "}) is None

    def test_a_page_kept_in_an_older_shape_is_read_again(self) -> None:
        older = {
            "person": {
                "name": "Jane Doe",
                "biography": "",
                "born": None,
                "birthplace": None,
                "works": [
                    {
                        "kind": "movie",
                        "tmdb_id": 1,
                        "title": "Film 1",
                        "year": 1999,
                        "rating": None,
                        "votes": None,
                        "role": "director",
                    }
                ],
            }
        }

        # The cache's door reads a validation failure as a miss (`tmdb_cache.read_cached`).
        with pytest.raises(ValidationError):
            _CachedPerson.model_validate(older)


def _series(
    kind: WorkKind, *, directors: tuple[Person, ...], creators: tuple[Person, ...]
) -> WorkDetail:
    ref = WorkRef(kind=kind, tmdb_id=20)
    return WorkDetail(
        work=StreamWork(
            ref=ref,
            title="A work",
            availability=Availability(
                ref=ref, country="FR", observed_at=NOW, expires_at=NOW + timedelta(seconds=30)
            ),
        ),
        directors=directors,
        creators=creators,
    )


class TestWhoMadeIt:
    def test_a_films_directors_named_by_id(self) -> None:
        detail = FilmDetail(
            film=Film(tmdb_id=10, title="A film"),
            directors=(Person(name="Jane Doe", tmdb_id=1), Person(name="Unknown")),
        )

        assert [(p.tmdb_id, p.role) for p in film_makers(detail)] == [(1, "director")]

    def test_a_series_creators_a_typed_films_directors(self) -> None:
        jane, max_ = Person(name="Jane", tmdb_id=1), Person(name="Max", tmdb_id=2)

        series = _series("tv", directors=(jane,), creators=(max_,))
        film = _series("movie", directors=(jane,), creators=(max_,))

        assert [(p.tmdb_id, p.role) for p in work_makers(series)] == [(2, "creator")]
        assert [(p.tmdb_id, p.role) for p in work_makers(film)] == [(1, "director")]
