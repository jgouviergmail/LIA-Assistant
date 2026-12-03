"""News sources, owned subscriptions and immutable publication evidence.

Source addresses and words rest encrypted. Only curated sources may have a public URL and
no owner. A kept copy has no foreign key to the source/article it outlives. Revisions are
append-only through the repository; the head's composite foreign key refuses another
article's revision, including through raw SQL. Financial work is introduced by its own lot.
"""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import (
    NEWS_CATEGORY_MAX_CHARS,
    NEWS_DIGEST_LENGTH,
    NEWS_LANGUAGE_TAG_MAX_CHARS,
    NEWS_URL_MAX_BYTES,
    PUBLIC_FETCH_ETAG_MAX_CHARS,
    PUBLIC_FETCH_LAST_MODIFIED_MAX_CHARS,
)
from src.domains.news.contracts import NewsContentKind, NewsSourceKind, NewsSourceState
from src.infrastructure.database.models import Base, BaseModel, TimestampMixin


def _enum(kind: type[Enum], name: str) -> SAEnum:
    """Store the declared API values with a database CHECK, not Python enum member names."""
    return SAEnum(
        kind,
        name=name,
        native_enum=False,
        create_constraint=True,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class NewsPreferences(TimestampMixin, Base):
    """One versioned set of choices per account; absent means disabled."""

    __tablename__ = "news_preferences"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(default=False, server_default=false())
    frequency_minutes: Mapped[int | None] = mapped_column(Integer)
    digest_enabled: Mapped[bool] = mapped_column(default=False, server_default=false())
    topics_enabled: Mapped[bool] = mapped_column(default=False, server_default=false())
    grouping_enabled: Mapped[bool] = mapped_column(default=False, server_default=false())
    # What the articles are filed under, and what is set aside (owner, 2026-12-02). A favourite
    # is a `NewsCategory` value; the reader drops one the vocabulary no longer holds.
    categories_enabled: Mapped[bool] = mapped_column(default=True, server_default=true())
    curation_enabled: Mapped[bool] = mapped_column(default=False, server_default=false())
    favourite_categories: Mapped[list[str]] = mapped_column(
        ARRAY(String(NEWS_CATEGORY_MAX_CHARS)), default=list, server_default="{}"
    )
    topics_max: Mapped[int | None] = mapped_column(Integer)
    retention_days: Mapped[int | None] = mapped_column(Integer)
    tombstone_days: Mapped[int | None] = mapped_column(Integer)
    sweep_seconds: Mapped[int | None] = mapped_column(Integer)
    account_daily_eur: Mapped[Decimal | None] = mapped_column(Numeric(20, 10))
    last_sweep_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_translation_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Where the metadata pass stands in the account's unprepared articles, newest first: the
    # last article it examined. None restarts at the newest.
    translation_scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    translation_scan_id: Mapped[UUID | None] = mapped_column()
    last_digest_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_topics_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_grouping_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    __table_args__ = (
        CheckConstraint(
            "topics_max IS NULL OR topics_max > 0", name="ck_news_preferences_topics_max"
        ),
        CheckConstraint(
            "retention_days IS NULL OR retention_days > 0",
            name="ck_news_preferences_retention_days",
        ),
        CheckConstraint(
            "tombstone_days IS NULL OR tombstone_days > 0",
            name="ck_news_preferences_tombstone_days",
        ),
        CheckConstraint(
            "sweep_seconds IS NULL OR sweep_seconds > 0", name="ck_news_preferences_sweep_seconds"
        ),
        CheckConstraint(
            "account_daily_eur IS NULL OR account_daily_eur >= 0",
            name="ck_news_preferences_account_daily_eur",
        ),
        CheckConstraint("version >= 0", name="ck_news_preferences_version"),
        CheckConstraint(
            "frequency_minutes IS NULL OR frequency_minutes > 0",
            name="ck_news_preferences_frequency",
        ),
        CheckConstraint(
            "(translation_scan_at IS NULL) = (translation_scan_id IS NULL)",
            name="ck_news_preferences_translation_scan",
        ),
    )


class NewsSource(BaseModel):
    """One technical source, whose claim owns the publication of validators and evidence."""

    __tablename__ = "news_sources"
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    public_url: Mapped[str | None] = mapped_column(String(NEWS_URL_MAX_BYTES), unique=True)
    url_encrypted: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[NewsSourceKind] = mapped_column(_enum(NewsSourceKind, "news_source_kind"))
    state: Mapped[NewsSourceState] = mapped_column(
        _enum(NewsSourceState, "news_source_state"), default=NewsSourceState.UNREAD
    )
    generation: Mapped[int] = mapped_column(BigInteger, default=1, server_default="1")
    claim_token: Mapped[UUID | None] = mapped_column()
    claim_fence: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    etag: Mapped[str | None] = mapped_column(String(PUBLIC_FETCH_ETAG_MAX_CHARS))
    last_modified: Mapped[str | None] = mapped_column(String(PUBLIC_FETCH_LAST_MODIFIED_MAX_CHARS))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manual_requested_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_news_source_manual_owner")
    )
    manual_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    __table_args__ = (
        CheckConstraint(
            "(user_id IS NULL AND public_url IS NOT NULL AND url_encrypted IS NULL) OR (user_id IS NOT NULL AND public_url IS NULL AND url_encrypted IS NOT NULL)",
            name="ck_news_source_scope",
        ),
        CheckConstraint(
            "generation > 0 AND claim_fence >= 0 AND failures >= 0", name="ck_news_source_counters"
        ),
        CheckConstraint(
            "(claim_token IS NULL) = (claimed_at IS NULL)", name="ck_news_source_claim"
        ),
    )


class NewsSubscription(BaseModel):
    """The person's selection and pause, distinct from the shared source's authority."""

    __tablename__ = "news_subscriptions"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[UUID] = mapped_column(
        ForeignKey("news_sources.id", ondelete="CASCADE"), index=True
    )
    label_encrypted: Mapped[str | None] = mapped_column(Text)
    paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    frequency_minutes: Mapped[int | None] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(BigInteger, default=1, server_default="1")
    __table_args__ = (
        UniqueConstraint("user_id", "source_id", name="uq_news_subscription_source"),
        CheckConstraint("version > 0", name="ck_news_subscription_version"),
        CheckConstraint(
            "frequency_minutes IS NULL OR frequency_minutes > 0",
            name="ck_news_subscription_frequency",
        ),
    )


class NewsSourceCommand(BaseModel):
    """Every creation command binds its payload, including one joining an existing source.

    This is a manual idempotency receipt, not a financial reservation or an AI register entry.
    Removing a subscription retains the receipt until its published replay horizon.
    """

    __tablename__ = "news_source_commands"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    command_id: Mapped[UUID] = mapped_column()
    fingerprint: Mapped[str] = mapped_column(String(NEWS_DIGEST_LENGTH))
    subscription_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("news_subscriptions.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    __table_args__ = (UniqueConstraint("user_id", "command_id", name="uq_news_source_command"),)


class NewsTopic(BaseModel):
    """Explicit private selection rules; no learned interests or memory writes."""

    __tablename__ = "news_topics"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    content_encrypted: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(BigInteger, default=1, server_default="1")
    __table_args__ = (CheckConstraint("version > 0", name="ck_news_topic_version"),)


class NewsArticle(BaseModel):
    """Stable publisher identity; expiry retains a wordless tombstone instead of resurfacing."""

    __tablename__ = "news_articles"
    source_id: Mapped[UUID] = mapped_column(ForeignKey("news_sources.id", ondelete="CASCADE"))
    identity_hash: Mapped[str] = mapped_column(String(NEWS_DIGEST_LENGTH))
    current_revision_id: Mapped[UUID | None] = mapped_column()
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("source_id", "identity_hash", name="uq_news_article_identity"),
        ForeignKeyConstraint(
            ["id", "current_revision_id"],
            ["news_article_revisions.article_id", "news_article_revisions.id"],
            name="fk_news_article_current_revision",
            use_alter=True,
            deferrable=True,
            initially="DEFERRED",
        ),
        Index("ix_news_article_source_seen", "source_id", "first_seen_at", "id"),
        Index("ix_news_article_expiry", "expired_at", "first_seen_at", "id"),
    )


class NewsArticleRevision(BaseModel):
    """A source correction appends evidence and never rewrites an earlier reference."""

    __tablename__ = "news_article_revisions"
    article_id: Mapped[UUID] = mapped_column(ForeignKey("news_articles.id", ondelete="CASCADE"))
    content_hash: Mapped[str] = mapped_column(String(NEWS_DIGEST_LENGTH))
    content_encrypted: Mapped[str] = mapped_column(Text)
    has_source: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    has_image: Mapped[bool | None] = mapped_column(Boolean, default=False, server_default=false())
    source_language: Mapped[str | None] = mapped_column(String(NEWS_LANGUAGE_TAG_MAX_CHARS))
    content_kind: Mapped[NewsContentKind] = mapped_column(
        _enum(NewsContentKind, "news_content_kind")
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("article_id", "content_hash", name="uq_news_revision_content"),
        UniqueConstraint("article_id", "id", name="uq_news_revision_reference"),
    )


class NewsArticleState(BaseModel):
    """An explicit reading choice; a preview never changes it."""

    __tablename__ = "news_article_states"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    article_id: Mapped[UUID] = mapped_column(ForeignKey("news_articles.id", ondelete="CASCADE"))
    read_revision_id: Mapped[UUID | None] = mapped_column()
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    version: Mapped[int] = mapped_column(BigInteger, default=1, server_default="1")
    __table_args__ = (
        UniqueConstraint("user_id", "article_id", name="uq_news_article_state"),
        CheckConstraint("version > 0", name="ck_news_article_state_version"),
    )


class NewsSavedArticle(BaseModel):
    """A person's independent copy; origin identifiers are provenance, never foreign keys."""

    __tablename__ = "news_saved_articles"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    origin_article_id: Mapped[UUID] = mapped_column()
    origin_revision_id: Mapped[UUID] = mapped_column()
    origin_subscription_id: Mapped[UUID | None] = mapped_column()
    source_label_encrypted: Mapped[str | None] = mapped_column(Text)
    source_language: Mapped[str | None] = mapped_column(String(NEWS_LANGUAGE_TAG_MAX_CHARS))
    content_kind: Mapped[NewsContentKind | None] = mapped_column(
        _enum(NewsContentKind, "news_saved_content_kind")
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    content_encrypted: Mapped[str] = mapped_column(Text)
    has_image: Mapped[bool | None] = mapped_column(Boolean, default=False, server_default=false())
    stored_bytes: Mapped[int] = mapped_column(BigInteger)
    has_source: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    __table_args__ = (
        UniqueConstraint("user_id", "origin_article_id", name="uq_news_saved_origin"),
        CheckConstraint("stored_bytes > 0", name="ck_news_saved_bytes"),
        Index("ix_news_saved_owner_created", "user_id", "created_at", "id"),
    )
