"""Private, content-free refusals using the application's central exception door."""

from enum import StrEnum
from typing import Literal, NoReturn

from src.core.exceptions import raise_private_refusal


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


def refuse(
    code: NewsError, status: int, *, log_level: Literal["info", "warning"] = "warning"
) -> NoReturn:
    """Reject without logging source URLs, topics, questions or article words.

    Args:
        code: The closed code the browser translates.
        status: The HTTP status.
        log_level: ``info`` when the answer states an ordinary fact rather than a refusal.
    """
    raise_private_refusal(code.value, status, log_event="news_request_refused", log_level=log_level)
