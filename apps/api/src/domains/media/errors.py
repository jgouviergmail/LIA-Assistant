"""How a Media change can be refused, on the central taxonomy (rule #18).

Kept in the domain like the bookmarks' raisers, so ``core/exceptions.py`` (size-frozen)
does not grow by a family it has no reason to know.
"""

from __future__ import annotations

from typing import NoReturn

from fastapi import status

from src.core.exceptions import BaseAPIException
from src.core.i18n import normalize_language
from src.core.i18n_api_messages import APIMessages

__all__ = ["WatchlistFullError", "raise_watchlist_full"]


class WatchlistFullError(BaseAPIException):
    """The person keeps as many films to watch as they may — 409.

    A class of its own so a reader tells « the ceiling » from any other conflict without
    parsing a sentence: the sentence is translated, the class is not.
    """

    def __init__(self, watchlist_max: int, detail: str) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
            log_level="info",
            log_event="media_watchlist_full",
            watchlist_max=watchlist_max,
        )


def raise_watchlist_full(watchlist_max: int, language: str | None) -> NoReturn:
    """Raise 409 when the person's watch list holds its ceiling.

    Args:
        watchlist_max: The published ceiling (ADR-184).
        language: The person's language, for the translated sentence.

    Raises:
        WatchlistFullError: 409 Conflict.
    """
    raise WatchlistFullError(
        watchlist_max=watchlist_max,
        detail=APIMessages.media_watchlist_full(watchlist_max, normalize_language(language)),
    )
