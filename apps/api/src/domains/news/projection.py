"""Translate typed SQL rows into safe display items without opening source evidence."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from src.domains.news.categories import stored_categories
from src.domains.news.contracts import NewsContentKind
from src.domains.news.read_schemas import NewsItem
from src.domains.news.source_labels import source_label
from src.domains.news.translation.schemas import NewsContentRef, NewsListedPart


class NewsProjectionRow(BaseModel):
    """SQL boundary validation; aggregate columns are intentionally handled by their own schema."""

    id: UUID = Field(description="Surface identity")
    article_id: UUID = Field(description="Original article identity")
    revision_id: UUID = Field(description="Exact source revision")
    saved_id: UUID | None = Field(description="Independent copy, if any")
    subscription_id: UUID | None = Field(description="Subscription provenance")
    label_encrypted: str | None = Field(description="Private source name")
    url_encrypted: str | None = Field(description="Private source address")
    public_url: str | None = Field(description="Curated public address")
    first_seen_at: datetime = Field(description="Observation instant")
    published_at: datetime | None = Field(description="Declared publication instant")
    order_at: datetime = Field(description="Total-order instant")
    source_language: str | None = Field(description="Source declaration")
    content_kind: NewsContentKind | None = Field(description="Available source scope")
    is_read: bool = Field(description="Explicit reading choice")
    state_version: int = Field(description="Compare-and-set version")
    updated_since_read: bool = Field(description="Correction since reading")
    title: str | None = Field(description="Admitted translated title")
    has_source: bool = Field(description="The original evidence declares a safe source link")
    has_image: bool | None = Field(
        description="Declared illustration; null when not indexed (an older record, or a whole "
        "text read from the publisher's page): the image door decides"
    )
    preview: str | None = Field(description="Admitted translated preview")
    figures_to_check: list[NewsListedPart] | None = Field(
        description="Parts above holding a figure in doubt; null while nothing is prepared"
    )
    translation: Literal["ready", "pending", "unavailable"] = Field(
        description="Locale availability"
    )
    categories: list[str] | None = Field(description="Filed categories; null while not judged")
    commercial: bool | None = Field(description="Judged advertising; null while not judged")


def project_item(row: NewsProjectionRow, *, saved: bool, categories: bool) -> NewsItem:
    """A refused/pending translation cannot leak foreign or obsolete title fields.

    Args:
        row: The validated SQL row.
        saved: Whether the row is a kept copy.
        categories: Whether the account's readings say what an article is filed under.

    Returns:
        The display item.
    """
    reference = (
        NewsContentRef(saved_id=row.id)
        if saved
        else NewsContentRef(article_id=row.article_id, revision_id=row.revision_id)
    )
    ready = row.translation == "ready"
    return NewsItem(
        id=row.id,
        ref=reference,
        subscription_id=row.subscription_id,
        source_label=source_label(row.label_encrypted, row.url_encrypted, row.public_url),
        title=row.title if ready else None,
        has_image=row.has_image,
        has_source=row.has_source,
        preview=row.preview if ready else None,
        figures_to_check=tuple(row.figures_to_check or ()) if ready else (),
        translation=row.translation,
        published_at=row.published_at,
        first_seen_at=row.first_seen_at,
        content_kind=row.content_kind or NewsContentKind.UNAVAILABLE,
        source_language=row.source_language,
        is_read=row.is_read,
        updated_since_read=row.updated_since_read,
        state_version=row.state_version,
        saved_id=row.saved_id,
        categories=stored_categories(row.categories) if categories else (),
        commercial=row.commercial,
        order_at=row.order_at,
    )
