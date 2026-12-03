"""Immutable parsing results keep publisher evidence separate from observation time."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from src.domains.news.contracts import NewsContentKind, NewsSourceKind
from src.infrastructure.web_content.html import ImageCandidate

SourceKind = NewsSourceKind
ParseRefusal = Literal[
    "invalid_feed", "unsafe_xml", "too_large", "too_complex", "unsupported_listing"
]


@dataclass(frozen=True, slots=True)
class ParsedItem:
    """One source occurrence; identity is stable while content revisions can change."""

    identity: str
    content_hash: str
    title: str | None
    url: str | None
    summary: str
    content: str
    language: str | None
    published_at: datetime | None
    modified_at: datetime | None
    published_raw: str | None = None
    modified_raw: str | None = None
    content_kind: NewsContentKind = NewsContentKind.EXCERPT
    authors: tuple[str, ...] = ()
    images: tuple[ImageCandidate, ...] = ()


@dataclass(frozen=True, slots=True)
class ParsedFeed:
    """Validity and emptiness are independent; a refusal never masquerades as an empty feed."""

    valid: bool
    kind: SourceKind | None = None
    title: str | None = None
    language: str | None = None
    items: tuple[ParsedItem, ...] = ()
    reason: ParseRefusal | None = None
    expired: bool = False
