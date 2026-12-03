"""Shared, injected selection policy for credible but less-popular works."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from itertools import zip_longest
from statistics import median
from typing import Protocol


class RatedWork(Protocol):
    """The three facts required by the gems rule, independent of a provider model."""

    @property
    def popularity(self) -> float | None:
        """Popularity within a comparable population."""
        ...

    @property
    def vote_average(self) -> float | None:
        """Rating, absent when there is no rating."""
        ...

    @property
    def vote_count(self) -> int | None:
        """Number of independent ratings supplied by the source."""
        ...


def select_gems[T: RatedWork](
    works: Sequence[T],
    *,
    min_rating: float,
    min_votes: int,
    identity: Callable[[T], tuple[str, int]],
) -> list[T]:
    """Rank credible ratings below the population's median popularity.

    Args:
        works: One comparable population; callers separate movie and TV populations.
        min_rating: Inclusive rating floor.
        min_votes: Inclusive credibility floor.
        identity: Stable final tie-break for the caller's identity vocabulary.

    Returns:
        Qualifying works ordered by descending rating, then their stable identity.
    """
    known = [(work, popularity) for work in works if (popularity := work.popularity) is not None]
    if not known:
        return []
    cut = median(popularity for _, popularity in known)
    eligible = [
        work
        for work, popularity in known
        if (work.vote_average or 0.0) >= min_rating
        and (work.vote_count or 0) >= min_votes
        and popularity < cut
    ]
    return sorted(eligible, key=lambda work: (-(work.vote_average or 0.0), identity(work)))


def alternate[T](first: Sequence[T], second: Sequence[T]) -> list[T]:
    """Merge two independent rankings without comparing their incompatible scores."""
    return [item for pair in zip_longest(first, second) for item in pair if item is not None]
