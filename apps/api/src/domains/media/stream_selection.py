"""Deterministic Stream views over a bounded, typed and region-verified snapshot."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Sequence
from datetime import date
from typing import assert_never

from src.core.config import settings
from src.core.constants import (
    MEDIA_CINEMA_GEMS_MIN_RATING,
    MEDIA_CINEMA_GEMS_MIN_VOTES,
    MEDIA_STREAM_RECENT_MONTHS_MAX,
)
from src.domains.media.cinema_origins import comes_from
from src.domains.media.ranked_works import alternate, select_gems
from src.domains.media.stream_models import StreamQuery, StreamSelection, StreamSnapshot, StreamWork
from src.domains.media.stream_platforms import admitted_platforms


def recent_start(today: date, months: int) -> date:
    """Subtract whole calendar months, clamping the day to the destination month.

    Args:
        today: Regional calendar date, supplied by the caller.
        months: Positive number of calendar months within the published setting bound.

    Returns:
        Inclusive first date of the recent selection window.

    Raises:
        ValueError: The month count or resulting calendar date cannot be represented.
    """
    if not 1 <= months <= MEDIA_STREAM_RECENT_MONTHS_MAX:
        raise ValueError("Recent month count is outside its published bounds")
    year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
    month += 1
    return date(year, month, min(today.day, monthrange(year, month)[1]))


def _belongs(work: StreamWork, query: StreamQuery) -> bool:
    """Apply identity, exact regional offers and typed genres before ranking."""
    if query.kind is not None and work.ref.kind != query.kind:
        return False
    availability = work.availability
    if availability is None or availability.country != query.country:
        return False
    platforms = admitted_platforms(work.ref, availability)
    if (
        not platforms
        or query.platform is not None
        and all(offer.platform != query.platform for offer in platforms)
    ):
        return False
    return not query.genres or any(
        genre.kind == work.ref.kind and genre.tmdb_id in work.genre_ids for genre in query.genres
    )


def _origins(works: Sequence[StreamWork], query: StreamQuery) -> tuple[list[StreamWork], int]:
    """Count unknown origin facts explicitly instead of treating language as origin."""
    if query.origin is None:
        return list(works), 0
    included: list[StreamWork] = []
    unread = 0
    for work in works:
        if not work.origin_countries:
            unread += 1
        elif comes_from(query.origin, work.origin_countries, work.original_language):
            included.append(work)
    return included, unread


def _popular(works: Sequence[StreamWork]) -> list[StreamWork]:
    """Alternate per-kind ranks without comparing movie and TV popularity scales."""
    ranked = [
        sorted(
            (work for work in works if work.ref.kind == kind),
            key=lambda work: (
                work.popularity is None,
                -(work.popularity or 0),
                -(work.vote_count or 0),
                work.ref.tmdb_id,
            ),
        )
        for kind in ("movie", "tv")
    ]
    return alternate(ranked[0], ranked[1])


def has_credible_rating(work: StreamWork) -> bool:
    """The same evidence floor for ranked views and automatic suggestions."""
    return (
        work.vote_average is not None and (work.vote_count or 0) >= settings.media_stream_min_votes
    )


def _best_rated(works: Sequence[StreamWork]) -> list[StreamWork]:
    """Require sufficient votes before ranking across kinds by rating."""
    return sorted(
        (work for work in works if has_credible_rating(work)),
        key=lambda work: (
            -(work.vote_average or 0),
            -(work.vote_count or 0),
            work.ref.kind,
            work.ref.tmdb_id,
        ),
    )


def _gems(works: Sequence[StreamWork]) -> list[StreamWork]:
    """Measure rarity within each kind before merging the credible selections."""
    gems = [
        work
        for kind in ("movie", "tv")
        for work in select_gems(
            [item for item in works if item.ref.kind == kind],
            min_rating=MEDIA_CINEMA_GEMS_MIN_RATING,
            min_votes=MEDIA_CINEMA_GEMS_MIN_VOTES,
            identity=lambda item: (item.ref.kind, item.ref.tmdb_id),
        )
    ]
    return sorted(
        gems, key=lambda work: (-(work.vote_average or 0), work.ref.kind, work.ref.tmdb_id)
    )


def _ranked(works: Sequence[StreamWork], query: StreamQuery, today: date) -> list[StreamWork]:
    """Apply a view's real fact thresholds and stable ordering."""
    if query.view == "recent":
        start = recent_start(today, settings.media_stream_recent_months)
        return _popular(
            [
                work
                for work in works
                if work.release_date is not None and start <= work.release_date <= today
            ]
        )
    if query.view == "best_rated":
        return _best_rated(works)
    if query.view == "gems":
        return _gems(works)
    if query.view == "all":
        return _popular(works)
    assert_never(query.view)


def select_stream(query: StreamQuery, snapshot: StreamSnapshot, *, today: date) -> StreamSelection:
    """Filter a complete snapshot before pagination; the total is exact for this subset.

    Args:
        query: Explicit regional and display filters.
        snapshot: One immutable generation in the requested region and language.
        today: Regional calendar date; never the host's local date.

    Returns:
        Selected works and the exact number whose requested origin was unverifiable.

    Raises:
        ValueError: The generation belongs to another region or language.
    """
    if query.country != snapshot.country or query.language != snapshot.language:
        raise ValueError("Snapshot region or language does not match the query")
    eligible = [work for work in snapshot.works if _belongs(work, query)]
    included, unread = _origins(eligible, query)
    return StreamSelection(works=tuple(_ranked(included, query, today)), origin_unread=unread)
