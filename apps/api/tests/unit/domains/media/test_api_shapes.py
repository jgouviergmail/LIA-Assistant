"""What the API makes of the domain: a synopsis cut for a list, the cinema paged and imaged."""

from __future__ import annotations

from collections import OrderedDict
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.core.constants import MEDIA_TV_EVENING_MEMO_MAX, MEDIA_TV_LIST_SYNOPSIS_CHARS
from src.domains.media import cinema_api, tv_guide
from src.domains.media.cinema import Film, FilmDetail, Person, Trailer
from src.domains.media.cinema_api import detail_response, read_cinema_page
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.cinema_service import CinemaListing, CinemaUnavailable
from src.domains.media.schemas import CinemaState
from src.domains.media.tv_guide import _synopsis
from src.domains.media.views import CinemaView, TvView

pytestmark = pytest.mark.unit


class TestSynopsis:
    def test_a_short_text_is_whole(self) -> None:
        assert _synopsis("Court.") == ("Court.", False)
        assert _synopsis(None) == (None, False)

    def test_a_long_text_is_cut_at_a_word_and_says_so(self) -> None:
        text = "Une histoire " + "longue " * 80
        cut, was_cut = _synopsis(text)
        assert was_cut and cut is not None
        assert cut.endswith("…") and not cut.endswith(" …")
        assert len(cut) <= MEDIA_TV_LIST_SYNOPSIS_CHARS + 1
        assert text.startswith(cut[:-1])
        assert cut[:-1].split()[-1] == "longue", "never half a word"

    def test_a_text_with_no_space_is_cut_where_it_must(self) -> None:
        cut, was_cut = _synopsis("x" * (MEDIA_TV_LIST_SYNOPSIS_CHARS + 50))
        assert was_cut and cut == "x" * MEDIA_TV_LIST_SYNOPSIS_CHARS + "…"


def _film(tmdb_id: int) -> Film:
    return Film(tmdb_id=tmdb_id, title=f"Film {tmdb_id}", poster_path="/p1.jpg")


@pytest.fixture
def listing(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    asked: list[Any] = []

    async def read_cinema_view(view: CinemaView, **kwargs: Any) -> CinemaListing:
        asked.append((view, kwargs))
        return CinemaListing(
            view=view,
            country="FR",
            today=date(2026, 11, 26),
            week_start=date(2026, 11, 25),
            week_end=date(2026, 12, 1),
            films=tuple(_film(i) for i in range(1, 8)),
            complete=False,
            # Two films nobody could place, whenever an origin is asked.
            origin_unread=2 if kwargs.get("origin") else 0,
        )

    monkeypatch.setattr(cinema_api, "read_cinema_view", read_cinema_view)
    return asked


class TestCinemaPage:
    async def test_a_page_of_the_view_with_its_exact_total_and_its_cut(
        self, listing: list[Any]
    ) -> None:
        page = await read_cinema_page(
            CinemaView.ALL,
            country_code="FR",
            language="fr",
            genre_ids=frozenset({18}),
            offset=5,
            limit=4,
        )
        assert [film.tmdb_id for film in page.items] == [6, 7]
        assert (page.total, page.offset, page.limit, page.complete) == (7, 5, 4, False)
        assert (page.week_start, page.week_end) == (date(2026, 11, 25), date(2026, 12, 1))
        assert page.items[0].poster_url == "/api/v1/media/images/tmdb-w342-p1.jpg"
        assert listing[0][1]["genre_ids"] == frozenset({18})
        # No origin asked: none said, nothing left out.
        assert (page.origin, page.origin_unread) == (None, 0)

    async def test_a_page_narrowed_to_an_origin_says_it_and_what_it_could_not_place(
        self, listing: list[Any]
    ) -> None:
        page = await read_cinema_page(
            CinemaView.ALL,
            country_code="FR",
            language="fr",
            genre_ids=frozenset(),
            origin=CinemaOrigin.KR,
            offset=0,
            limit=4,
        )
        assert listing[0][1]["origin"] is CinemaOrigin.KR
        # The total is the cut's own; the films left out for want of an origin are said beside it.
        assert (page.origin, page.total, page.origin_unread) == (CinemaOrigin.KR, 7, 2)

    async def test_an_unavailable_cinema_is_stated_with_its_reason(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def unavailable(view: CinemaView, **kwargs: Any) -> CinemaListing:
            raise CinemaUnavailable("platform_key_missing")

        monkeypatch.setattr(cinema_api, "read_cinema_view", unavailable)
        page = await read_cinema_page(
            CinemaView.GEMS,
            country_code="FR",
            language="fr",
            genre_ids=frozenset(),
            offset=0,
            limit=10,
        )
        assert (page.state, page.unavailable_reason, page.items, page.total) == (
            CinemaState.UNAVAILABLE,
            "platform_key_missing",
            [],
            0,
        )


def test_a_detail_shows_its_people_and_trailer_through_the_proxy_and_youtube() -> None:
    detail = FilmDetail(
        film=_film(9),
        runtime_minutes=120,
        directors=(Person(name="Jane Doe", profile_path="/d1.jpg"),),
        producers=(Person(name="Ann Poe", profile_path="/p1.jpg"),),
        origin_countries=("FR", "BE"),
        cast=(Person(name="John Roe", role="Hero", profile_path=None),),
        trailer=Trailer(key="dQw4w9WgXcQ", kind="Trailer", official=True),
    )
    shown = detail_response(detail)
    assert shown.directors[0].photo_url == "/api/v1/media/images/tmdb-w185-d1.jpg"
    assert [(person.name, person.photo_url) for person in shown.producers] == [
        ("Ann Poe", "/api/v1/media/images/tmdb-w185-p1.jpg")
    ]
    assert shown.origin_countries == ["FR", "BE"]
    assert (shown.cast[0].role, shown.cast[0].photo_url) == ("Hero", None)
    assert shown.trailer is not None
    assert shown.trailer.url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert shown.film.backdrop_url is None


def test_the_evening_memo_is_bounded_and_keeps_what_was_read_last(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    memo: OrderedDict[tv_guide._EveningKey, tuple[UUID, ...]] = OrderedDict()
    monkeypatch.setattr(tv_guide, "_EVENINGS", memo)
    keys = [(uuid4(), TvView.PRIME, date(2026, 11, 26), frozenset[str]()) for _ in range(40)]
    for key in keys[:MEDIA_TV_EVENING_MEMO_MAX]:
        tv_guide._remember(key, (uuid4(),))
    # Reading the oldest makes it the most recent: the next entry evicts the second oldest.
    assert tv_guide._remembered(keys[0]) is not None
    tv_guide._remember(keys[MEDIA_TV_EVENING_MEMO_MAX], (uuid4(),))
    assert len(memo) == MEDIA_TV_EVENING_MEMO_MAX
    assert keys[0] in memo and keys[1] not in memo
    assert tv_guide._remembered(keys[1]) is None
