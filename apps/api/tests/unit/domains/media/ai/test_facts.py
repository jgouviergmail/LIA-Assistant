"""What a model is handed about a work: the page's facts, labelled, in the guide's zone.

What must hold (lot H spec): only the work's own facts — hours read where the guide's country
lives, a synopsis cut on a word, a rating only when enough people gave it, its credits and
its matched film — and a digest that names the same facts the same way every time.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.core.constants import (
    MEDIA_AI_FACTS_CAST_MAX,
    MEDIA_AI_FACTS_SYNOPSIS_CHARS,
    MEDIA_CINEMA_BEST_RATED_MIN_VOTES,
)
from src.domains.media.ai.facts import (
    broadcast_lines,
    detail_lines,
    digest,
    film_lines,
    rating_line,
    wall_time,
)
from src.domains.media.cinema import Film, FilmDetail, Person
from src.domains.media.schemas import CinemaFilmResponse, TvBroadcastResponse, TvFilmMatchResponse
from src.domains.media.tv_genres import TvGenre

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
START = datetime(2026, 11, 27, 20, 10, tzinfo=UTC)


def _broadcast(**overrides: object) -> TvBroadcastResponse:
    fields: dict[str, object] = {
        "channel_id": "arte.fr",
        "start_at": START,
        "stop_at": START + timedelta(minutes=95),
        "title": "Le Musée",
        "genre": TvGenre.DOCUMENTARY,
    }
    fields.update(overrides)
    return TvBroadcastResponse.model_validate(fields)


class TestABroadcast:
    def test_its_hours_are_the_guide_s_country_s(self) -> None:
        lines = broadcast_lines(_broadcast(), channel="Arte", zone=PARIS)

        assert lines[:4] == [
            "Title: Le Musée",
            "Channel: Arte",
            "Airs: Friday 21:10 to 22:45",
            "Genre: documentary",
        ]

    def test_what_it_holds_is_told_and_what_it_lacks_is_not(self) -> None:
        film = TvFilmMatchResponse(
            tmdb_id=1,
            title="The Museum",
            year=2001,
            vote_average=7.2,
            vote_count=MEDIA_CINEMA_BEST_RATED_MIN_VOTES,
        )
        lines = broadcast_lines(
            _broadcast(subtitle="La nuit", season=2, episode=5, is_new=True, film=film),
            channel="Arte",
            zone=PARIS,
            description="A " + "long " * 400 + "story.",
            credits={"director": ["Jeanne Doe"], "actor": [f"Actor {i}" for i in range(9)]},
        )

        assert "Episode title: La nuit" in lines
        assert "Episode: season 2, episode 5" in lines
        assert "First broadcast" in lines
        assert "Director: Jeanne Doe" in lines
        assert f"Actor: {', '.join(f'Actor {i}' for i in range(MEDIA_AI_FACTS_CAST_MAX))}" in lines
        assert "The film it is: The Museum (2001)" in lines
        [synopsis] = [line for line in lines if line.startswith("Synopsis: ")]
        assert len(synopsis) <= len("Synopsis: ") + MEDIA_AI_FACTS_SYNOPSIS_CHARS
        assert not any(line.startswith(("Year:", "Countries:", "Minimum age:")) for line in lines)

    def test_a_rating_few_people_gave_is_not_told(self) -> None:
        assert rating_line(9.9, MEDIA_CINEMA_BEST_RATED_MIN_VOTES - 1) is None
        assert rating_line(None, 10_000) is None
        assert rating_line(7.25, 1234) == "Rating: 7.2/10 by 1234 TMDB users"


class TestAFilm:
    def test_a_listed_film(self) -> None:
        film = CinemaFilmResponse(
            tmdb_id=9,
            title="Le Film",
            original_title="The Film",
            release_date=date(2026, 11, 25),
            overview="Two sisters.",
        )

        assert film_lines(film, genres=["Drame"]) == [
            "Title: Le Film",
            "Original title: The Film",
            "Released: 2026-11-25",
            "Genres: Drame",
            "Synopsis: Two sisters.",
        ]

    def test_a_film_s_page_whole(self) -> None:
        detail = FilmDetail(
            film=Film(
                tmdb_id=9,
                title="Le Film",
                original_title="Le Film",
                release_date=date(1999, 10, 15),
                vote_average=8.4,
                vote_count=30_000,
            ),
            genres=("Drame",),
            runtime_minutes=139,
            certification="16",
            directors=(Person(name="David Fincher"),),
            cast=(Person(name="Edward Norton"), Person(name="Brad Pitt")),
        )

        assert detail_lines(detail) == [
            "Title: Le Film",
            "Year: 1999",
            "Genres: Drame",
            "Runtime: 139 minutes",
            "Age certification: 16",
            "Director: David Fincher",
            "Actor: Edward Norton, Brad Pitt",
            "Rating: 8.4/10 by 30000 TMDB users",
        ]


def test_a_digest_names_the_same_facts_the_same_way() -> None:
    assert digest("a", "b") == digest("a", "b")
    assert digest("a", "b") != digest("ab")
    assert len(digest("a")) == 32


def test_a_weekday_is_named_whatever_the_process_locale() -> None:
    assert wall_time(datetime(2026, 11, 29, 9, 0, tzinfo=UTC), PARIS) == "Sunday 10:00"
