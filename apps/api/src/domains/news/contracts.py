"""Closed News vocabularies and immutable repository references."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal
from uuid import UUID

#: The search services a News act may read the public web through (ADR-382): the person's
#: own key, else the instance's search.
NewsSearchProvider = Literal["brave", "searxng"]


class NewsSourceKind(StrEnum):
    """Only formats with a bounded reader are accepted."""

    RSS = "rss"
    ATOM = "atom"
    JSON_FEED = "json_feed"
    HTML_LISTING = "html_listing"


class NewsSourceState(StrEnum):
    """Collection evidence, never confused with a person's subscription pause."""

    UNREAD = "unread"
    HEALTHY = "healthy"
    EMPTY = "empty"
    DEGRADED = "degraded"
    BLOCKED = "blocked"
    UNSUPPORTED = "unsupported"
    EXPIRED = "expired"


class NewsContentKind(StrEnum):
    """What the publisher actually made available."""

    FULL = "full"
    EXCERPT = "excerpt"
    UNAVAILABLE = "unavailable"


def feed_evidence(kind: NewsContentKind) -> NewsContentKind:
    """What a feed's record may claim of its article: never the whole of it.

    Only the publisher's page, read when the article is opened, establishes a whole text
    (`translation/body.py`): a record a feed declared « full » before 2026-12-13 reads as the
    excerpt it is.
    """
    return NewsContentKind.EXCERPT if kind == NewsContentKind.FULL else kind


@dataclass(frozen=True, slots=True)
class NewsArticleRef:
    """An immutable revision is always resolved with its article and an authorized reader."""

    article_id: UUID
    revision_id: UUID


@dataclass(frozen=True, slots=True)
class SourceClaim:
    """Authority captured before network work, checked again before publication."""

    source_id: UUID
    generation: int
    token: UUID
    fence: int


@dataclass(frozen=True, slots=True)
class IngestionReceipt:
    """Counts describe committed-intent changes in the caller's short transaction."""

    accepted: bool
    created: int = 0
    changed: int = 0
    revisions: tuple[NewsArticleRef, ...] = ()
