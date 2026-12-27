"""Passive News query and projection contracts shared by HTTP, dashboard and assistant."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from src.core.constants import (
    NEWS_CURSOR_MAX_CHARS,
    NEWS_PAGE_SIZE,
    NEWS_PAGE_SIZE_MAX,
    NEWS_QUERY_IDS_MAX,
    NEWS_SEARCH_MAX_CHARS,
)
from src.domains.news.categories import NewsCategory, in_reading_order
from src.domains.news.contracts import NewsContentKind
from src.domains.news.search import news_search_text
from src.domains.news.sources.normalization import source_language
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsListedPart,
    NewsLocaleView,
    TranslationPart,
    TranslationState,
)


class NewsQuery(BaseModel):
    """Sensitive search travels in a POST body; ordinary filters may be reflected in navigation."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    surface: Literal["feed", "saved"] = Field(
        default="feed", description="Current subscriptions or independent retained copies."
    )
    topics_only: bool = Field(default=False, description="Match any enabled personal topic.")
    source_ids: tuple[UUID, ...] = Field(
        default=(),
        max_length=NEWS_QUERY_IDS_MAX,
        description="Subscription identities, OR within this filter.",
    )
    topic_ids: tuple[UUID, ...] = Field(
        default=(),
        max_length=NEWS_QUERY_IDS_MAX,
        description="Owned enabled topic identities, OR within this filter.",
    )
    categories: tuple[NewsCategory, ...] = Field(
        default=(),
        max_length=len(NewsCategory),
        description="Categories an article is filed under, OR within this filter.",
    )
    my_categories: bool = Field(
        default=False,
        description="Match any of the account's favourite categories; named ones narrow it.",
    )
    set_aside: bool = Field(
        default=False,
        description="Show the articles judged advertising instead of the regular selection.",
    )
    search: str | None = Field(
        default=None,
        max_length=NEWS_SEARCH_MAX_CHARS,
        description="Literal translated title/preview substring.",
    )
    read: Literal["all", "read", "unread"] = Field(
        default="all", description="Explicit reading choice, independent of later corrections."
    )
    hidden: bool = Field(
        default=False,
        description="Show explicitly hidden articles instead of the regular selection.",
    )
    translation: Literal["all", "ready", "pending", "unavailable"] = Field(
        default="all", description="Availability in the target language."
    )
    content_kind: NewsContentKind | None = Field(
        default=None,
        description=(
            "What the stored text covers: a feed gives words of the article (excerpt) or none "
            "(unavailable), never proof of the whole; a kept copy is full when the article's "
            "page was read before it was kept."
        ),
    )
    source_language: str | None = Field(
        default=None,
        max_length=50,
        description="Case-insensitive original language tag and its subtags; never the display locale.",
    )
    since: AwareDatetime | None = Field(
        default=None, description="Inclusive publication instant; an unknown date does not match."
    )
    until: AwareDatetime | None = Field(default=None, description="Exclusive publication instant.")
    order: Literal["newest", "oldest"] = Field(
        default="newest",
        description="Publication date, or first observation when unknown, with ID tie-break.",
    )
    limit: int = Field(
        default=NEWS_PAGE_SIZE,
        ge=1,
        le=NEWS_PAGE_SIZE_MAX,
        description="Page row ceiling; totals cover the whole local selection.",
    )
    cursor: str | None = Field(
        default=None,
        max_length=NEWS_CURSOR_MAX_CHARS,
        description="Authenticated continuation for the same owner, locale and filters.",
    )

    @field_validator("search")
    @classmethod
    def normalized_search(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Index and needle share exactly one normalization door."""
        if value is None:
            return None
        value.encode("utf-8")
        normalized = news_search_text(value)
        if value.strip() and not normalized:
            raise ValueError(f"{info.field_name} has no searchable characters")
        return normalized or None

    @field_validator("source_ids", "topic_ids")
    @classmethod
    def canonical_ids(cls, values: tuple[UUID, ...], info: ValidationInfo) -> tuple[UUID, ...]:
        """Order and repeated selectors do not change filter identity."""
        return tuple(sorted(set(values)))

    @field_validator("categories")
    @classmethod
    def canonical_categories(
        cls, values: tuple[NewsCategory, ...], info: ValidationInfo
    ) -> tuple[NewsCategory, ...]:
        """Order and repeated categories do not change filter identity."""
        return in_reading_order(values)

    @field_validator("source_language")
    @classmethod
    def normalized_source_language(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Accept common ISO language selectors, never free text or SQL patterns."""
        if value is None:
            return None
        tag = source_language(value)
        if tag is None or len(tag.split("-")[0]) > 3:
            raise ValueError(f"{info.field_name} is not a language selector")
        return tag.lower()

    @model_validator(mode="after")
    def coherent_filters(self) -> Self:
        """Reject contradictory intervals and state filters a retained copy does not own."""
        if self.since is not None and self.until is not None and self.since >= self.until:
            raise ValueError("news_date_interval")
        if self.surface == "saved" and (self.read != "all" or self.hidden):
            raise ValueError("news_saved_read_state")
        # A kept copy carries no label: a filter that could only answer « nothing » is refused.
        if self.surface == "saved" and (self.categories or self.my_categories or self.set_aside):
            raise ValueError("news_saved_labels")
        return self


class NewsItem(BaseModel):
    """No source-language title, summary or body can appear on this display projection."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: UUID = Field(description="Article or independent copy identity for this surface.")
    ref: NewsContentRef = Field(description="Immutable authorized evidence identity.")
    subscription_id: UUID | None = Field(
        description="Original subscription identity, retained after unsubscribe on copies."
    )
    source_label: str = Field(
        description="Publication attribution, or hostname; never an article title."
    )
    title: str | None = Field(description="Admitted translated title, or unavailable.")
    has_source: bool = Field(description="The original evidence declares a safe source link.")
    has_image: bool | None = Field(
        description="Declared illustration; null when not indexed (an older record, or a whole "
        "text read from the publisher's page): the image door decides."
    )
    preview: str | None = Field(description="Admitted translated preview, or unavailable.")
    figures_to_check: tuple[NewsListedPart, ...] = Field(
        description="The parts above holding a figure no check could vouch for: whoever shows "
        "one says so. The article's reader gives the publisher's own words beside it."
    )
    translation: Literal["ready", "pending", "unavailable"] = Field(
        description="Availability in the requested language."
    )
    published_at: datetime | None = Field(
        description="Publisher's declared UTC instant, including a future date."
    )
    first_seen_at: datetime = Field(
        description="Actual local observation, not an invented publication date."
    )
    content_kind: NewsContentKind = Field(description="Available source scope.")
    source_language: str | None = Field(description="Declared original language, if known.")
    is_read: bool = Field(description="An explicit read choice exists.")
    updated_since_read: bool = Field(
        description="Current revision differs from the one marked read."
    )
    state_version: int = Field(ge=0, description="CAS version for reading/hiding commands.")
    saved_id: UUID | None = Field(description="Existing independent retained copy, if any.")
    categories: tuple[NewsCategory, ...] = Field(
        description="What the article is filed under; empty while it is not judged."
    )
    commercial: bool | None = Field(
        description="Judged advertising or sponsored content; null while it is not judged."
    )
    order_at: datetime = Field(description="Stable ordering instant, used only for continuation.")


class NewsPage(BaseModel):
    """Exact local counts, never estimates of the publisher's remote archive."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    language: str = Field(
        description="Canonical target language of this selection, including empty pages."
    )
    items: tuple[NewsItem, ...] = Field(
        description="Bounded rows from the same authorized selection as totals."
    )
    total: int = Field(ge=0, description="Exact matching local article count.")
    unread: int = Field(ge=0, description="Exact unread count within the matching local selection.")
    unsearchable: int = Field(
        ge=0,
        description=(
            "Candidates without words in the reader's language, excluded from textual matching, "
            "before search/topic terms: those waiting for a translation and the untranslatable."
        ),
    )
    untranslatable: int = Field(
        ge=0,
        description=(
            "Of the unsearchable, those whose translation nothing will prepare by itself: an "
            "unknown outcome or spent attempts, retried by the person from the article."
        ),
    )
    unlabelled: int = Field(
        ge=0,
        description=(
            "Readable candidates not judged yet, which no category can match, before "
            "category/search/topic terms."
        ),
    )
    set_aside: int = Field(
        ge=0,
        description=(
            "Articles the account's curation set aside as advertising from this selection; "
            "zero when curation is off or when they are the selection."
        ),
    )
    by_source: dict[str, int] = Field(
        description="Exact counts per subscription within the same filtered selection."
    )
    by_translation: dict[str, int] = Field(
        description="Exact counts per translation availability within the same filtered selection."
    )
    snapshot_at: datetime = Field(
        description="New arrivals after this instant await a fresh selection."
    )
    selection_version: str = Field(
        description="Fingerprint of the authorized snapshot cohort and selection rules."
    )
    next_cursor: str | None = Field(description="Continuation, or no remaining row.")


class NewsPreparationView(BaseModel):
    """A passive readiness observation; reading it never admits or retries work."""

    state: TranslationState | None = Field(description="Publication state, or not requested.")
    job_id: UUID | None = Field(description="Existing job to observe, never a new command.")
    has_view: bool = Field(description="A last complete localized view remains available.")


class NewsArticleView(BaseModel):
    """A reader never substitutes original words for a missing locale projection."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    ref: NewsContentRef = Field(description="Authorized exact revision or retained copy.")
    has_image: bool = Field(description="The already acquired source declares an illustration.")
    metadata: NewsLocaleView | None = Field(
        description="Ready translated title/preview, if available."
    )
    body: NewsLocaleView | None = Field(
        description="Ready complete available translated body, if available."
    )
    preparations: dict[TranslationPart, NewsPreparationView] = Field(
        description="Each part's existing preparation and retained view."
    )
    source_label: str = Field(description="Publisher attribution.")
    authors: tuple[str, ...] = Field(description="Publisher-declared proper names.")
    source_url: str | None = Field(description="Explicit external original-language destination.")
    source_language: str | None = Field(description="Publisher's declared original language.")
    published_at: datetime | None = Field(description="Declared publication instant, if known.")
    modified_at: datetime | None = Field(description="Declared correction instant, if known.")
    content_kind: NewsContentKind = Field(description="Full text, excerpt or unavailable.")
    state_version: int = Field(
        ge=0, description="CAS version, zero for an untouched article or a saved copy."
    )
    is_read: bool = Field(
        description="Explicit read choice; saved copies have no inherited reading state."
    )
    updated_since_read: bool = Field(
        description="A newer revision exists since the explicit reading choice."
    )
    saved_id: UUID | None = Field(description="Owned copy identity, if one exists.")
    categories: tuple[NewsCategory, ...] = Field(
        description="What the article is filed under; empty while not judged or on a kept copy."
    )
    commercial: bool | None = Field(
        description="Judged advertising or sponsored content; null while it is not judged."
    )
