"""Private, content-free refusals using the application's central exception door."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from enum import StrEnum
from typing import Literal, NoReturn

from src.core.exceptions import raise_private_refusal

#: Whether the refusals raised here are a predicate's answer rather than a refused request.
_ANSWERING: ContextVar[bool] = ContextVar("news_refusals_answer", default=False)


class NewsError(StrEnum):
    """Stable codes translated at the consuming UI boundary."""

    CONFLICT = "NEWS_CONFLICT"
    STALE_CURSOR = "NEWS_STALE_CURSOR"
    NOT_FOUND = "NEWS_NOT_FOUND"
    SOURCE_INVALID = "NEWS_SOURCE_INVALID"
    SOURCES_LIMIT = "NEWS_SOURCES_LIMIT"
    TOPICS_LIMIT = "NEWS_TOPICS_LIMIT"
    SAVED_LIMIT = "NEWS_SAVED_LIMIT"
    CONTENT_UNAVAILABLE = "NEWS_CONTENT_UNAVAILABLE"
    BUDGET_LIMIT = "NEWS_BUDGET_LIMIT"
    PRICE_UNAVAILABLE = "NEWS_PRICE_UNAVAILABLE"
    DISABLED = "NEWS_DISABLED"
    BUSY = "NEWS_BUSY"
    PLAN_TOO_LARGE = "NEWS_PLAN_TOO_LARGE"


@contextmanager
def refusals_answer() -> Iterator[None]:
    """Run a check whose refusals answer a question (« is this still current? »).

    The caller catches what is raised inside and reads it as a fact — a result shown as
    stale, not refused —, so it is logged as information. Measured in production
    (2026-12-04): the home card's freshness check of the feed's brief filled the warnings
    63 times a day while every request succeeded.
    """
    token = _ANSWERING.set(True)
    try:
        yield
    finally:
        _ANSWERING.reset(token)


def refuse(
    code: NewsError, status: int, *, log_level: Literal["info", "warning"] = "warning"
) -> NoReturn:
    """Reject without logging source URLs, topics, questions or article words.

    Args:
        code: The closed code the browser translates.
        status: The HTTP status.
        log_level: ``info`` when the answer states an ordinary fact rather than a refusal;
            inside ``refusals_answer`` it always does.
    """
    raise_private_refusal(
        code.value,
        status,
        log_event="news_request_refused",
        log_level="info" if _ANSWERING.get() else log_level,
    )
