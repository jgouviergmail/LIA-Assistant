"""Selection oracles protect cross-kind identity, dates, ranking and honest filters."""

from datetime import UTC, date, datetime, timedelta

import pytest

from src.core.config import settings
from src.domains.media.stream_models import (
    Availability,
    GenreRef,
    StreamQuery,
    StreamSnapshot,
    StreamWork,
    WatchOffer,
)
from src.domains.media.stream_selection import recent_start, select_stream
from src.domains.media.works import WorkKind, WorkRef

pytestmark = pytest.mark.unit
TODAY = date(2026, 12, 1)
STAMP = datetime(2026, 12, 1, 10, tzinfo=UTC)


def _work(
    identifier: int,
    kind: WorkKind = "movie",
    *,
    popularity: float = 1,
    rating: float = 8,
    votes: int | None = None,
    day: date | None = TODAY,
    genres: tuple[int, ...] = (),
) -> StreamWork:
    ref = WorkRef(kind=kind, tmdb_id=identifier)
    return StreamWork(
        ref=ref,
        title=f"Work {kind} {identifier}",
        popularity=popularity,
        vote_average=rating,
        vote_count=settings.media_stream_min_votes if votes is None else votes,
        release_date=day,
        genre_ids=genres,
        availability=Availability(
            ref=ref,
            country="FR",
            observed_at=STAMP,
            expires_at=STAMP + timedelta(hours=3),
            offers=(WatchOffer(provider_id=8, monetization="flatrate"),),
        ),
    )


def _snapshot(*works: StreamWork) -> StreamSnapshot:
    return StreamSnapshot(
        generation="epoch:1", country="FR", language="fr", published_at=STAMP, works=works
    )


def _keys(query: StreamQuery, *works: StreamWork) -> list[str]:
    selected = select_stream(query, _snapshot(*works), today=TODAY)
    assert selected.total == len(selected.works)
    return [work.ref.key for work in selected.works]


@pytest.mark.parametrize(
    "today,months,want",
    [
        (date(2026, 8, 31), 18, date(2025, 2, 28)),
        (date(2025, 8, 31), 18, date(2024, 2, 29)),
        (date(2026, 3, 31), 1, date(2026, 2, 28)),
    ],
)
def test_calendar_month_subtraction_clamps_month_end(today: date, months: int, want: date) -> None:
    assert recent_start(today, months) == want


def test_all_alternates_type_ranks_instead_of_comparing_incompatible_popularity() -> None:
    query = StreamQuery(country="FR", language="fr")
    assert _keys(
        query,
        _work(1, popularity=10),
        _work(2, popularity=5),
        _work(1, "tv", popularity=1000),
        _work(2, "tv", popularity=2),
    ) == ["movie:1", "tv:1", "movie:2", "tv:2"]


def test_best_rated_checks_vote_floor_and_uses_a_stable_typed_tie_break() -> None:
    query = StreamQuery(country="FR", language="fr", view="best_rated")
    floor = settings.media_stream_min_votes
    assert _keys(
        query, _work(1, "tv"), _work(2), _work(1), _work(9, rating=9.9, votes=floor - 1)
    ) == ["movie:1", "movie:2", "tv:1"]


def test_recent_uses_first_release_and_never_treats_unknown_or_future_as_recent() -> None:
    query = StreamQuery(country="FR", language="fr", view="recent")
    start = recent_start(TODAY, settings.media_stream_recent_months)
    assert _keys(
        query,
        _work(1, day=start),
        _work(2, day=start - timedelta(days=1)),
        _work(3, day=None),
        _work(4, day=TODAY + timedelta(days=1)),
    ) == ["movie:1"]


def test_a_movie_genre_never_matches_the_same_numeric_tv_genre() -> None:
    query = StreamQuery(country="FR", language="fr", genres=(GenreRef(kind="movie", tmdb_id=18),))
    assert _keys(query, _work(1, genres=(18,)), _work(2, "tv", genres=(18,))) == ["movie:1"]


def test_platform_filter_does_not_invent_offer_or_rewrite_the_card() -> None:
    query = StreamQuery(country="FR", language="fr", platform="france")
    assert _keys(query, _work(1)) == []


def test_origin_filter_counts_unverifiable_items_instead_of_guessing_language() -> None:
    query = StreamQuery(country="FR", language="fr", origin="fr")
    selection = select_stream(query, _snapshot(_work(1)), today=TODAY)
    assert selection.works == ()
    assert selection.origin_unread == 1


def test_gems_median_is_per_type_before_merging() -> None:
    query = StreamQuery(country="FR", language="fr", view="gems")
    assert _keys(
        query,
        _work(1, popularity=1),
        _work(2, popularity=3),
        _work(1, "tv", popularity=1000),
        _work(2, "tv", popularity=3000),
    ) == ["movie:1", "tv:1"]
