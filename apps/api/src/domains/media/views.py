"""What a Media read asks for: the guide's and the cinema's views (design 2026-11-26).

The vocabulary alone, shared by the computations (``tv_windows``, ``cinema``), the
preferences that remember a person's default view (``models``) and the API.
"""

from __future__ import annotations

from enum import StrEnum


class TvView(StrEnum):
    """What a guide read asks for."""

    LIVE = "live"
    DAY = "day"
    PRIME = "prime"
    LATE = "late"
    TOMORROW = "tomorrow"
    GRID = "grid"


class CinemaView(StrEnum):
    """What a cinema read asks for."""

    ALL = "all"
    THIS_WEEK = "this_week"
    STILL_SHOWING = "still_showing"
    UPCOMING = "upcoming"
    BEST_RATED = "best_rated"
    GEMS = "gems"
