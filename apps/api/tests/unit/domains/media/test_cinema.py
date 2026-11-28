"""The cinema's pure layer: TMDB's answers read defensively, views over regional lists.

The calendar is the one measured on 2026-11-26 (a Thursday): French films come out on
Wednesday, so « this week » started on 25 November.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

import pytest

from src.core.constants import (
    MEDIA_CINEMA_BEST_RATED_MIN_VOTES,
    MEDIA_CINEMA_CAST_MAX,
    MEDIA_CINEMA_DIRECTORS_MAX,
    MEDIA_CINEMA_PRODUCERS_MAX,
    TMDB_PAGE_MAX,
)
from src.domains.media.cinema import (
    CinemaLists,
    Film,
    FilmDetail,
    choose_trailer,
    film_detail_from,
    film_from,
    films_from,
    image_path,
    release_week,
    select_view,
    total_pages,
    with_genres,
)
from src.domains.media.views import CinemaView

pytestmark = pytest.mark.unit

TODAY = date(2026, 11, 26)
WEDNESDAY = 2
THURSDAY = 3


def _film(
    tmdb_id: int,
    day: date | None,
    *,
    popularity: float = 1.0,
    rating: float | None = None,
    votes: int = 0,
    genres: tuple[int, ...] = (),
) -> Film:
    return Film(
        tmdb_id=tmdb_id,
        title=f"Film {tmdb_id}",
        release_date=day,
        popularity=popularity,
        vote_average=rating,
        vote_count=votes,
        genre_ids=genres,
    )


def _ids(films: list[Film]) -> list[int]:
    return [film.tmdb_id for film in films]


class TestReadingAListEntry:
    def test_a_regular_entry(self) -> None:
        film = film_from(
            {
                "id": 1084242,
                "title": "Zootopie 2",
                "original_title": "Zootopia 2",
                "original_language": "en",
                "release_date": "2026-11-26",
                "overview": "Judy et Nick reprennent l'enquête.",
                "poster_path": "/oJ7g2CifqpStmoYQyaLQgEU32qO.jpg",
                "backdrop_path": "/x5ux6AbJhnwfD8Q6whR4MqI8h9F.jpg",
                "genre_ids": [16, 12, 35],
                "vote_average": 7.6,
                "vote_count": 412,
                "popularity": 233.5,
            }
        )
        assert film is not None
        assert film.title == "Zootopie 2"
        assert film.release_date == date(2026, 11, 26)
        assert film.genre_ids == (16, 12, 35)
        assert film.vote_average == 7.6

    @pytest.mark.parametrize(
        "entry",
        [
            {"title": "No id"},
            {"id": True, "title": "A boolean is not an id"},
            {"id": -3, "title": "Negative"},
            {"id": 0, "title": "Zero"},
            {"id": 12},
            {"id": 12, "title": "   "},
            {"id": "12", "title": "A string id"},
            {"id": 2**31, "title": "An id past an INTEGER column"},
        ],
    )
    def test_what_is_not_a_film(self, entry: dict[str, Any]) -> None:
        assert film_from(entry) is None

    def test_a_count_past_an_integer_column_is_held_to_it(self) -> None:
        film = film_from({"id": 2**31 - 1, "title": "x", "vote_count": 10**12})
        assert film is not None
        assert (film.tmdb_id, film.vote_count) == (2**31 - 1, 2**31 - 1)

    def test_no_vote_is_no_rating_not_a_zero(self) -> None:
        film = film_from({"id": 5, "title": "New", "vote_average": 0.0, "vote_count": 0})
        assert film is not None
        assert film.vote_average is None

    def test_numbers_that_do_not_sort_are_dropped(self) -> None:
        film = film_from(
            {
                "id": 5,
                "title": "x",
                "popularity": math.nan,
                "vote_average": math.inf,
                "vote_count": 3,
            }
        )
        assert film is not None
        assert film.popularity == 0.0
        assert film.vote_average is None

    def test_hostile_fields_are_dropped_one_by_one(self) -> None:
        film = film_from(
            {
                "id": 5,
                "title": "<b>Bold</b> title",
                "original_language": "fra",
                "release_date": "2026-13-45",
                "poster_path": "https://evil.example/x.jpg",
                "backdrop_path": "/../../etc/passwd.jpg",
                "genre_ids": [18, "x", None, True, 27],
                "vote_count": -4,
            }
        )
        assert film is not None
        assert film.title == "Bold title"
        assert film.original_language is None
        assert film.release_date is None
        assert film.poster_path is None
        assert film.backdrop_path is None
        # A boolean is an int to Python; a genre id is not a boolean.
        assert film.genre_ids == (18, 27)
        assert film.vote_count == 0

    def test_a_page_keeps_what_it_can_read(self) -> None:
        page = {"results": [{"id": 1, "title": "A"}, "junk", {"id": 2}, {"id": 3, "title": "C"}]}
        assert _ids(films_from(page)) == [1, 3]
        assert films_from({"results": "not a list"}) == []

    @pytest.mark.parametrize(
        ("raw", "pages"), [(None, 1), (0, 1), (-2, 1), (7, 7), (TMDB_PAGE_MAX + 40, TMDB_PAGE_MAX)]
    )
    def test_total_pages_stays_within_what_tmdb_serves(self, raw: object, pages: int) -> None:
        assert total_pages({"total_pages": raw}) == pages


class TestImagePaths:
    @pytest.mark.parametrize("raw", ["/kqjL17yufvn9OVLyXYpvtyrFfak.jpg", "/a1.png"])
    def test_a_cdn_file(self, raw: str) -> None:
        assert image_path(raw) == raw

    @pytest.mark.parametrize(
        "raw",
        [
            "/logo.svg",
            "/a/b.jpg",
            "kqjL.jpg",
            "/x.jpg?size=w9999",
            "//evil.example/a.jpg",
            "/%2e%2e.jpg",
            None,
            42,
        ],
    )
    def test_anything_else(self, raw: object) -> None:
        assert image_path(raw) is None


class TestReleaseWeek:
    def test_the_week_started_on_the_last_release_day(self) -> None:
        assert release_week(TODAY, WEDNESDAY) == (date(2026, 11, 25), date(2026, 12, 1))
        assert release_week(TODAY, THURSDAY) == (date(2026, 11, 26), date(2026, 12, 2))

    def test_the_day_before_the_next_release_is_still_this_week(self) -> None:
        assert release_week(date(2026, 12, 1), WEDNESDAY)[0] == date(2026, 11, 25)
        assert release_week(date(2026, 12, 2), WEDNESDAY)[0] == date(2026, 12, 2)


def _lists(now_playing: list[Film], upcoming: list[Film] | None = None) -> CinemaLists:
    return CinemaLists(
        now_playing=now_playing, upcoming=upcoming or [], today=TODAY, release_weekday=WEDNESDAY
    )


class TestViews:
    @pytest.fixture
    def lists(self) -> CinemaLists:
        out_this_week = _film(1, date(2026, 11, 25), popularity=50, rating=6.4, votes=120)
        out_today = _film(2, TODAY, popularity=10, rating=7.9, votes=25)
        out_earlier = _film(3, date(2026, 11, 18), popularity=80, rating=8.1, votes=900)
        out_long_ago = _film(4, date(2026, 10, 1), popularity=4, rating=7.5, votes=60)
        listed_not_out = _film(5, date(2026, 12, 2), popularity=30)
        undated = _film(6, None, popularity=99)
        upcoming = _film(7, date(2026, 12, 9), popularity=12)
        return _lists(
            [
                out_this_week,
                out_today,
                out_earlier,
                out_long_ago,
                listed_not_out,
                undated,
                out_this_week,
            ],
            [upcoming, listed_not_out],
        )

    def test_all_is_what_is_out_today_by_popularity(self, lists: CinemaLists) -> None:
        assert _ids(select_view(CinemaView.ALL, lists)) == [3, 1, 2, 4]

    def test_this_week_and_still_showing_split_all(self, lists: CinemaLists) -> None:
        this_week = _ids(select_view(CinemaView.THIS_WEEK, lists))
        still = _ids(select_view(CinemaView.STILL_SHOWING, lists))
        assert this_week == [1, 2]
        assert still == [3, 4]
        assert sorted(this_week + still) == sorted(_ids(select_view(CinemaView.ALL, lists)))

    def test_upcoming_is_after_today_by_date_from_both_lists(self, lists: CinemaLists) -> None:
        # « Now playing » lists a film coming out next Wednesday: it is upcoming.
        assert _ids(select_view(CinemaView.UPCOMING, lists)) == [5, 7]

    def test_best_rated_needs_its_floor_of_votes(self, lists: CinemaLists) -> None:
        best = select_view(CinemaView.BEST_RATED, lists)
        assert _ids(best) == [3, 4, 1]
        assert all(film.vote_count >= MEDIA_CINEMA_BEST_RATED_MIN_VOTES for film in best)

    def test_gems_are_well_rated_and_less_popular_than_half(self, lists: CinemaLists) -> None:
        # Median popularity of what is out: (10 + 50) / 2 = 30. Film 2 (7.9, 25 votes,
        # 10) and film 4 (7.5, 60 votes, 4) qualify; film 3 is too popular, film 1 rated low.
        assert _ids(select_view(CinemaView.GEMS, lists)) == [2, 4]

    def test_a_gem_rated_by_a_handful_is_not_one(self) -> None:
        lists = _lists(
            [
                _film(1, TODAY, popularity=90),
                _film(2, TODAY, popularity=1, rating=10.0, votes=3),
                _film(3, TODAY, popularity=50),
            ]
        )
        assert select_view(CinemaView.GEMS, lists) == []

    @pytest.mark.parametrize("view", list(CinemaView))
    def test_every_view_lists_a_film_once_and_ends_on_the_id(self, view: CinemaView) -> None:
        twins = [
            _film(9, TODAY, popularity=5, rating=8.0, votes=400),
            _film(8, TODAY, popularity=5, rating=8.0, votes=400),
        ]
        coming = _film(10, date(2026, 12, 9))
        ids = _ids(select_view(view, _lists([*twins, *twins], [coming, coming])))
        assert len(ids) == len(set(ids))
        if {8, 9} <= set(ids):
            # Equal on every key but the id: the id decides, whatever TMDB's order.
            assert ids.index(8) < ids.index(9)

    def test_nothing_listed_is_nothing_shown(self) -> None:
        for view in CinemaView:
            assert select_view(view, _lists([])) == []

    def test_genres_filter_on_any_of_them(self) -> None:
        films = [
            _film(1, TODAY, genres=(18,)),
            _film(2, TODAY, genres=(35, 10749)),
            _film(3, TODAY),
        ]
        assert _ids(with_genres(films, frozenset())) == [1, 2, 3]
        assert _ids(with_genres(films, frozenset({35, 27}))) == [2]


def _video(**fields: object) -> dict[str, object]:
    return {"site": "YouTube", "type": "Trailer", "key": "abcdefgh123", "official": True, **fields}


class TestTrailer:
    def test_a_trailer_before_a_teaser_in_the_persons_language(self) -> None:
        chosen = choose_trailer(
            [
                _video(type="Teaser", key="teaserFR01", iso_639_1="fr"),
                _video(key="trailerEN1", iso_639_1="en"),
            ],
            "fr",
        )
        assert chosen is not None and chosen.key == "trailerEN1"

    def test_official_first_then_the_language(self) -> None:
        chosen = choose_trailer(
            [
                _video(key="fanmadeFR1", iso_639_1="fr", official=False),
                _video(key="officialDE", iso_639_1="de"),
            ],
            "fr",
        )
        assert chosen is not None and chosen.key == "officialDE"

    def test_the_persons_language_then_english_then_any(self) -> None:
        videos = [
            _video(key="italian001", iso_639_1="it"),
            _video(key="english001", iso_639_1="en"),
        ]
        english = choose_trailer(videos, "fr")
        french = choose_trailer([*videos, _video(key="french0001", iso_639_1="fr")], "fr")
        any_one = choose_trailer(videos[:1], "fr")
        assert english is not None and english.key == "english001"
        assert french is not None and french.key == "french0001"
        assert any_one is not None and any_one.key == "italian001"

    def test_tmdb_order_breaks_a_tie(self) -> None:
        chosen = choose_trailer([_video(key="first00001"), _video(key="second0001")], "fr")
        assert chosen is not None and chosen.key == "first00001"

    @pytest.mark.parametrize(
        "video",
        [
            _video(site="Vimeo"),
            _video(type="Featurette"),
            _video(key="javascript:alert(1)"),
            _video(key="short"),
            _video(key=None),
            "not a video",
        ],
    )
    def test_what_is_not_offered(self, video: object) -> None:
        assert choose_trailer([video], "fr") is None

    def test_it_plays_on_youtube(self) -> None:
        chosen = choose_trailer([_video(key="dQw4w9WgXcQ")], "en")
        assert chosen is not None
        assert chosen.url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def _detail_payload(**overrides: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": 872585,
        "title": "Oppenheimer",
        "original_title": "Oppenheimer",
        "original_language": "en",
        "release_date": "2023-07-19",
        "overview": "Le physicien J. Robert Oppenheimer dirige le projet Manhattan.",
        "tagline": "Le monde change à jamais.",
        "runtime": 181,
        "poster_path": "/boAUuJBeID7VNp4L7LNMQs8mfQS.jpg",
        "genres": [{"id": 18, "name": "Drame"}, {"id": 36, "name": "Histoire"}, {"name": "x"}],
        "vote_average": 8.1,
        "vote_count": 9800,
        "popularity": 61.2,
        "credits": {
            "cast": [{"name": f"Actor {i}", "character": f"Role {i}"} for i in range(12)],
            "crew": [
                {"name": "Hoyte van Hoytema", "job": "Director of Photography"},
                {"name": "Christopher Nolan", "job": "Director", "profile_path": "/n.jpg"},
                {"name": "Christopher Nolan", "job": "Writer"},
                {"name": "Emma Thomas", "job": "Producer", "profile_path": "/e.jpg"},
                {"name": "Thomas Hayslip", "job": "Executive Producer"},
            ],
        },
        "origin_country": ["US"],
        "production_countries": [{"iso_3166_1": "US"}, {"iso_3166_1": "GB"}],
        "videos": {"results": [_video(key="uYPbbksJxIg", iso_639_1="fr")]},
        "release_dates": {
            "results": [
                {"iso_3166_1": "US", "release_dates": [{"type": 3, "release_date": "2023-07-21"}]},
                {
                    "iso_3166_1": "FR",
                    "release_dates": [
                        {"type": 1, "release_date": "2023-07-11T00:00:00.000Z"},
                        {"type": 4, "release_date": "2023-11-20", "certification": "12"},
                        {
                            "type": 3,
                            "release_date": "2023-07-19T00:00:00.000Z",
                            "certification": "TP",
                        },
                    ],
                },
            ]
        },
        "translations": {
            "translations": [
                {"iso_639_1": "en", "data": {"overview": "The story of J. Robert Oppenheimer."}},
                {"iso_639_1": "de", "data": {"overview": ""}},
            ]
        },
    }
    payload.update(overrides)
    return payload


class TestFilmDetail:
    def test_a_regular_detail(self) -> None:
        detail = film_detail_from(_detail_payload(), region="FR", language="fr")
        assert detail is not None
        assert detail.film.title == "Oppenheimer"
        assert detail.film.genre_ids == (18, 36)
        assert detail.genres == ("Drame", "Histoire")
        assert detail.runtime_minutes == 181
        assert detail.overview_language == "fr"
        # The festival premiere is no release; the digital one carries another rating.
        assert detail.regional_release == date(2023, 7, 19)
        assert detail.regional_release_kind == "theatrical"
        assert detail.certification == "TP"
        assert [person.name for person in detail.directors] == ["Christopher Nolan"]
        assert detail.directors[0].role is None
        # Who produced it, by that job alone: an executive producer is another credit.
        assert [person.name for person in detail.producers] == ["Emma Thomas"]
        assert detail.producers[0].profile_path == "/e.jpg"
        # Where it comes from is the record's origin, not everyone who financed it.
        assert detail.origin_countries == ("US",)
        assert len(detail.cast) == MEDIA_CINEMA_CAST_MAX
        assert detail.cast[0].role == "Role 0"
        assert detail.trailer is not None and detail.trailer.key == "uYPbbksJxIg"

    def test_the_overview_falls_back_to_english_and_says_so(self) -> None:
        detail = film_detail_from(_detail_payload(overview=""), region="FR", language="fr")
        assert detail is not None
        assert detail.film.overview == "The story of J. Robert Oppenheimer."
        assert detail.overview_language == "en"

    def test_then_to_the_original_language(self) -> None:
        payload = _detail_payload(
            overview=None,
            original_language="ko",
            translations={
                "translations": [{"iso_639_1": "ko", "data": {"overview": "한국어 줄거리"}}]
            },
        )
        detail = film_detail_from(payload, region="FR", language="fr")
        assert detail is not None
        assert (detail.film.overview, detail.overview_language) == ("한국어 줄거리", "ko")

    def test_another_country_s_translation_in_the_reader_s_language_comes_before_english(
        self,
    ) -> None:
        # Asked es-ES, TMDB has no Spanish synopsis for Spain, but the Mexican film's own does.
        payload = _detail_payload(
            overview="",
            original_language="es",
            translations={
                "translations": [
                    {"iso_639_1": "en", "data": {"overview": "An English synopsis."}},
                    {"iso_639_1": "es", "iso_3166_1": "MX", "data": {"overview": "Sinopsis."}},
                ]
            },
        )
        detail = film_detail_from(payload, region="ES", language="es")
        assert detail is not None
        assert (detail.film.overview, detail.overview_language) == ("Sinopsis.", "es")

    def test_tmdb_s_cantonese_is_named_by_its_iso_code(self) -> None:
        # TMDB writes Cantonese « cn », which no ISO 639 code is: read here as « yue ».
        payload = _detail_payload(
            overview=None,
            original_language="cn",
            translations={
                "translations": [{"iso_639_1": "cn", "data": {"overview": "粵語劇情簡介"}}]
            },
        )
        detail = film_detail_from(payload, region="FR", language="fr")
        assert detail is not None
        assert (detail.film.overview, detail.overview_language) == ("粵語劇情簡介", "yue")

    def test_no_overview_anywhere_is_none(self) -> None:
        detail = film_detail_from(
            _detail_payload(overview="", translations={}), region="FR", language="fr"
        )
        assert detail is not None
        assert (detail.film.overview, detail.overview_language) == (None, None)

    def test_a_region_tmdb_does_not_list_has_no_regional_fact(self) -> None:
        detail = film_detail_from(_detail_payload(), region="IT", language="it")
        assert detail is not None
        assert (detail.regional_release, detail.regional_release_kind, detail.certification) == (
            None,
            None,
            None,
        )

    def test_several_directors_are_bounded(self) -> None:
        crew = [{"name": f"Director {i}", "job": "Director"} for i in range(6)]
        detail = film_detail_from(
            _detail_payload(credits={"crew": crew}), region="FR", language="fr"
        )
        assert detail is not None
        assert len(detail.directors) == MEDIA_CINEMA_DIRECTORS_MAX
        assert detail.cast == ()

    def test_several_producers_are_bounded(self) -> None:
        crew = [{"name": f"Producer {i}", "job": "Producer"} for i in range(6)]
        detail = film_detail_from(
            _detail_payload(credits={"crew": crew}), region="FR", language="fr"
        )
        assert detail is not None
        assert len(detail.producers) == MEDIA_CINEMA_PRODUCERS_MAX
        assert detail.directors == ()

    def test_a_record_naming_no_origin_says_who_produced_it(self) -> None:
        detail = film_detail_from(_detail_payload(origin_country=[]), region="FR", language="fr")
        assert detail is not None
        assert detail.origin_countries == ("US", "GB")

    @pytest.mark.parametrize("runtime", [0, -5, 4000, "181", None])
    def test_an_impossible_runtime_is_none(self, runtime: object) -> None:
        detail = film_detail_from(_detail_payload(runtime=runtime), region="FR", language="fr")
        assert detail is not None
        assert detail.runtime_minutes is None

    def test_an_answer_that_is_not_a_film(self) -> None:
        assert film_detail_from({"status_code": 34}, region="FR", language="fr") is None

    def test_hostile_appended_blocks_are_ignored(self) -> None:
        payload = _detail_payload(
            credits="x", videos=[1, 2], release_dates={"results": "x"}, translations=None
        )
        detail = film_detail_from(payload, region="FR", language="fr")
        assert detail is not None
        assert (detail.cast, detail.directors, detail.trailer, detail.regional_release) == (
            (),
            (),
            None,
            None,
        )
        assert detail.producers == ()

    def test_the_cached_form_reads_back_equal(self) -> None:
        """The cache and the API carry this JSON: every field survives the round trip."""
        detail = film_detail_from(_detail_payload(), region="FR", language="fr")
        assert detail is not None
        assert FilmDetail.model_validate_json(detail.model_dump_json()) == detail
