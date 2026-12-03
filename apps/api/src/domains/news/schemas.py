"""Typed private News preferences and encrypted source evidence."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from src.core.config import settings
from src.core.constants import (
    NEWS_ACCOUNT_DAILY_EUR_MAX,
    NEWS_FAVOURITE_CATEGORIES_MAX,
    NEWS_LABEL_MAX_CHARS,
    NEWS_REFRESH_MINUTES_MAX,
    NEWS_REFRESH_MINUTES_MIN,
    NEWS_RETENTION_DAYS_MAX,
    NEWS_SWEEP_SECONDS_MAX,
    NEWS_SWEEP_SECONDS_MIN,
    NEWS_TOPIC_TERMS_MAX,
    NEWS_TOPICS_MAX_BOUND,
)
from src.domains.news.categories import NewsCategory, in_reading_order
from src.domains.news.contracts import NewsContentKind
from src.domains.news.search import news_search_text
from src.infrastructure.web_content.html import ImageCandidate, NewsBlock


def _frequency(value: int | None, info: ValidationInfo) -> int | None:
    if value is not None and not NEWS_REFRESH_MINUTES_MIN <= value <= NEWS_REFRESH_MINUTES_MAX:
        raise ValueError(f"{info.field_name} is outside the published range")
    return value


class NewsPreferencesPatch(BaseModel):
    """Only explicitly supplied fields change; null frequency requests manual refresh."""

    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(default=False, description="Whether this account requests collection.")
    frequency_minutes: int | None = Field(
        default=None, description="Requested interval, or manual."
    )
    digest_enabled: bool = Field(default=False, description="Opt in to automatic feed digests.")
    topics_enabled: bool = Field(default=False, description="Opt in to AI topic classification.")
    grouping_enabled: bool = Field(default=False, description="Opt in to AI event grouping.")
    categories_enabled: bool = Field(
        default=True,
        description="File this account's articles under categories, where the instance offers it.",
    )
    curation_enabled: bool = Field(
        default=False,
        description="Set advertising and sponsored articles aside from every reading of the feed.",
    )
    favourite_categories: tuple[NewsCategory, ...] = Field(
        default=(),
        max_length=NEWS_FAVOURITE_CATEGORIES_MAX,
        description="The categories « my categories » selects, any of them.",
    )
    topics_max: int = Field(
        default_factory=lambda: settings.news_topics_max,
        strict=True,
        ge=1,
        le=NEWS_TOPICS_MAX_BOUND,
        description="Personal maximum number of topic rules.",
    )
    retention_days: int = Field(
        default_factory=lambda: settings.news_retention_days,
        strict=True,
        ge=1,
        le=NEWS_RETENTION_DAYS_MAX,
        description="Keep live articles for this many days.",
    )
    tombstone_days: int = Field(
        default_factory=lambda: settings.news_tombstone_days,
        strict=True,
        ge=1,
        le=NEWS_RETENTION_DAYS_MAX,
        description="Remember wordless publisher identities after expiry to avoid rediscovery.",
    )
    sweep_seconds: int = Field(
        default_factory=lambda: settings.news_sweep_seconds,
        strict=True,
        ge=NEWS_SWEEP_SECONDS_MIN,
        le=NEWS_SWEEP_SECONDS_MAX,
        description="Minimum time between this account's automatic work checks.",
    )
    account_daily_eur: Decimal = Field(
        default_factory=lambda: settings.news_account_daily_eur,
        ge=0,
        le=Decimal(NEWS_ACCOUNT_DAILY_EUR_MAX),
        max_digits=20,
        decimal_places=10,
        description="Personal News allowance per UTC day, including outstanding reservations.",
    )

    @field_validator("frequency_minutes")
    @classmethod
    def bounded_frequency(cls, value: int | None, info: ValidationInfo) -> int | None:
        """Reject an interval outside the published range; null is an explicit manual choice."""
        return _frequency(value, info)

    @field_validator("favourite_categories")
    @classmethod
    def canonical_favourites(
        cls, values: tuple[NewsCategory, ...], info: ValidationInfo
    ) -> tuple[NewsCategory, ...]:
        """Order and repetition do not change which categories are favourites."""
        return in_reading_order(values)


class NewsReadPatch(BaseModel):
    """An explicit reading or hiding command, never an effect of rendering a preview."""

    model_config = ConfigDict(extra="forbid")
    read: bool = Field(default=False, description="Mark the exact shown revision read or unread.")
    hidden: bool = Field(default=False, description="Hide this article from the regular feed.")


class NewsSubscriptionPatch(BaseModel):
    """Edit only supplied source choices; a null interval inherits the account's frequency."""

    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(
        default=None, max_length=NEWS_LABEL_MAX_CHARS, description="Optional personal source name."
    )
    paused: bool = Field(
        default=False, description="Pause this subscription without removing saved content."
    )
    frequency_minutes: int | None = Field(
        default=None, description="Interval override, or inherit the account preference."
    )

    @field_validator("frequency_minutes")
    @classmethod
    def bounded_frequency(cls, value: int | None, info: ValidationInfo) -> int | None:
        """Use exactly the interval contract published for account preferences."""
        return _frequency(value, info)

    @field_validator("label")
    @classmethod
    def readable_label(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Reject invalid Unicode before encryption; empty labels mean no personal name."""
        if value is None:
            return None
        value.encode("utf-8")
        return value.strip() or None


class NewsTopicRules(BaseModel):
    """Bounded explicit terms; no instruction is executed or learned as a memory."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    enabled: bool = Field(
        default=True, description="Use this topic without deleting its stored terms."
    )
    label: str = Field(
        min_length=1, max_length=NEWS_LABEL_MAX_CHARS, description="Personal topic name."
    )
    include: tuple[str, ...] = Field(
        default=(),
        max_length=NEWS_TOPIC_TERMS_MAX,
        description="Any matching inclusion term admits an article.",
    )
    exclude: tuple[str, ...] = Field(
        default=(),
        max_length=NEWS_TOPIC_TERMS_MAX,
        description="Any matching exclusion term rejects an article.",
    )
    subscription_ids: tuple[UUID, ...] = Field(
        default=(), description="Optional owned source selection; missing sources never broaden it."
    )

    @field_validator("label")
    @classmethod
    def readable_label(cls, value: str, info: ValidationInfo) -> str:
        """Require nonempty valid Unicode, without modifying topic meaning."""
        value = value.strip()
        value.encode("utf-8")
        if not value:
            raise ValueError(f"{info.field_name} cannot be blank")
        return value

    @field_validator("include", "exclude")
    @classmethod
    def bounded_terms(cls, values: tuple[str, ...], info: ValidationInfo) -> tuple[str, ...]:
        """Bound individual terms as well as their count; preserve their order."""
        terms = tuple(dict.fromkeys(value.strip() for value in values))
        for term in terms:
            term.encode("utf-8")
            if not news_search_text(term) or len(term) > NEWS_LABEL_MAX_CHARS:
                raise ValueError(f"{info.field_name} contains an invalid term")
        return terms

    @field_validator("subscription_ids")
    @classmethod
    def bounded_sources(cls, values: tuple[UUID, ...], info: ValidationInfo) -> tuple[UUID, ...]:
        """A topic can only name a bounded selection, checked for ownership by the service."""
        if len(values) > settings.news_sources_max:
            raise ValueError(f"{info.field_name} exceeds the source limit")
        return tuple(dict.fromkeys(values))


class NewsPreferencesView(NewsPreferencesPatch):
    """The version guards every subsequent edit, including the first one."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")
    version: int = Field(ge=0, description="Compare-and-set version; zero before the first write.")


class NewsStoredContent(BaseModel):
    """Source words only; this record is never exposed as a translated locale view."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    title: str | None = Field(description="Declared title, or unknown.")
    authors: tuple[str, ...] = Field(
        default=(), description="Publisher-declared author names only."
    )
    summary: str = Field(
        description="Entire source summary, independent of display preview limits."
    )
    blocks: tuple[NewsBlock, ...] = Field(description="Ordered plain source evidence.")
    url: str | None = Field(description="Validated publisher reference, if present.")
    source_language: str | None = Field(
        description="Source declaration; never a target-language fallback."
    )
    content_kind: NewsContentKind = Field(description="Source body completeness.")
    published_at: datetime | None = Field(
        description="Publisher instant, unknown when absent or naive."
    )
    modified_at: datetime | None = Field(description="Publisher correction instant, if declared.")
    published_raw: str | None = Field(description="Unmodified publisher date spelling.")
    modified_raw: str | None = Field(description="Unmodified publisher correction date spelling.")
    images: tuple[ImageCandidate, ...] = Field(
        default=(), description="Unfetched illustration references."
    )
