"""Freeze Cinema's observed gems result before sharing the rule with Stream."""

from datetime import date

import pytest

from src.domains.media.cinema import CinemaLists, Film, select_view
from src.domains.media.views import CinemaView

pytestmark = pytest.mark.unit


def test_gems_keep_the_existing_pre_extraction_result() -> None:
    today = date(2026, 12, 1)
    films = [
        Film(
            tmdb_id=identifier,
            title=str(identifier),
            release_date=today,
            popularity=popularity,
            vote_average=rating,
            vote_count=votes,
        )
        for identifier, popularity, rating, votes in [
            (1, 1, 8, 20),
            (2, 2, 8, 20),
            (3, 3, 9, 20),
            (4, 100, 10, 1000),
            (5, 0, 9, 19),
        ]
    ]
    selected = select_view(CinemaView.GEMS, CinemaLists(films, (), today, 2))
    assert [film.tmdb_id for film in selected] == [1]
