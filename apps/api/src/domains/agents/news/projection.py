"""Bounded external metadata, never a repeated whole article in conversation context."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.domains.agents.data_registry.models import RegistryItem, RegistryItemMeta, RegistryItemType
from src.domains.agents.news.references import NEWS_REFERENCE_PATTERN, encode_ref
from src.domains.news.categories import NewsCategory
from src.domains.news.contracts import NewsContentKind
from src.domains.news.read_schemas import NewsArticleView, NewsItem
from src.domains.news.translation.evidence import listed_doubts
from src.domains.news.translation.schemas import (
    NewsListedPart,
    NewsReadContext,
    TranslationPart,
    TranslationState,
)


class NewsArticleItem(BaseModel):
    """Only admitted localized words and enough immutable identity to revalidate them."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str = Field(
        pattern=f"^{NEWS_REFERENCE_PATTERN}$", description="Immutable article reference"
    )
    owner_id: UUID = Field(description="Owner of this context, never a transferable grant")
    language: str = Field(description="Canonical account language at reading")
    title: str | None = Field(description="Prepared localized title, otherwise absent")
    preview: str | None = Field(description="Prepared localized preview, otherwise absent")
    source_label: str = Field(description="Publication attribution, not an article title")
    published_at: datetime | None = Field(description="Declared publication instant, if supplied")
    source_language: str | None = Field(description="Declared source language, if supplied")
    translation: Literal["ready", "pending", "unavailable"] = Field(
        description="Metadata readiness"
    )
    content_kind: NewsContentKind = Field(description="Available source scope")
    subscription_id: UUID | None = Field(description="Source selector from the owned selection")
    # These three default: a reference checkpointed before they existed still validates.
    categories: tuple[NewsCategory, ...] = Field(
        default=(), description="What the article is filed under; empty while not judged"
    )
    commercial: bool | None = Field(
        default=None, description="Judged advertising or sponsored; null while not judged"
    )
    # Absent when empty: the usual article costs a discussion nothing more.
    figures_to_check: tuple[NewsListedPart, ...] = Field(
        default=(),
        exclude_if=lambda parts: not parts,
        description="The parts above holding a figure their translation could not vouch for",
    )


def page_item(item: NewsItem, context: NewsReadContext) -> NewsArticleItem:
    """Preserve all admitted preview words without exposing unprepared source text."""
    return NewsArticleItem(
        id=encode_ref(item.ref),
        owner_id=context.owner,
        language=context.language,
        title=item.title,
        preview=item.preview,
        source_label=item.source_label,
        published_at=item.published_at,
        source_language=item.source_language,
        translation=item.translation,
        content_kind=item.content_kind,
        subscription_id=item.subscription_id,
        categories=item.categories,
        commercial=item.commercial,
        figures_to_check=item.figures_to_check,
    )


def detail_item(view: NewsArticleView, context: NewsReadContext) -> NewsArticleItem:
    """Keep the detail's body out of the persistent reference context."""
    metadata = view.metadata
    waiting = view.preparations[TranslationPart.METADATA].state == TranslationState.WAITING
    return NewsArticleItem(
        id=encode_ref(view.ref),
        owner_id=context.owner,
        language=context.language,
        title=metadata.title if metadata else None,
        preview=metadata.preview if metadata else None,
        source_label=view.source_label,
        published_at=view.published_at,
        source_language=view.source_language,
        content_kind=view.content_kind,
        translation="ready" if metadata else "pending" if waiting else "unavailable",
        subscription_id=None,
        categories=view.categories,
        commercial=view.commercial,
        figures_to_check=tuple(listed_doubts(metadata)) if metadata else (),
    )


def registry_items(items: tuple[NewsArticleItem, ...], tool: str) -> dict[str, RegistryItem]:
    """Native registry IDs match payload IDs, so reference binding works in either engine."""
    return {
        item.id: RegistryItem(
            id=item.id,
            type=RegistryItemType.NEWS_ARTICLE,
            payload=item.model_dump(mode="json"),
            meta=RegistryItemMeta(source="news_articles", domain="news_articles", tool_name=tool),
        )
        for item in items
    }
