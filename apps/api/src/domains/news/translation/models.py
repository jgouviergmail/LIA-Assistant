"""One owner-scoped locale projection per immutable reference, independent of process caches."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from src.domains.news.models import _enum
from src.domains.news.translation.schemas import TranslationPart, TranslationState
from src.infrastructure.database.models import BaseModel


class NewsTranslation(BaseModel):
    """Prepared identity becomes readable only when the entire validated result is published.

    Public article titles/previews may be searched under the owner's SQL selection.
    The private selection, complete source snapshot and body remain encrypted. A
    source revision or a saved copy cascades its own projections, never the other.
    """

    __tablename__ = "news_translations"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    revision_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("news_article_revisions.id", ondelete="CASCADE")
    )
    saved_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("news_saved_articles.id", ondelete="CASCADE")
    )
    job_id: Mapped[UUID] = mapped_column(ForeignKey("news_jobs.id", ondelete="CASCADE"))
    language: Mapped[str] = mapped_column(String(10))
    part: Mapped[TranslationPart] = mapped_column(_enum(TranslationPart, "news_translation_part"))
    policy: Mapped[str] = mapped_column(String(64))
    state: Mapped[TranslationState] = mapped_column(
        _enum(TranslationState, "news_translation_state"),
        default=TranslationState.WAITING,
        server_default="waiting",
    )
    # What the lists show and search (`evidence.listed_words`). A title or a lead left in
    # another language is absent from the first two; one whose figure is in doubt is there,
    # named in `figures_to_check`, and every list that shows it says so.
    title_text: Mapped[str | None] = mapped_column(Text)
    preview_text: Mapped[str | None] = mapped_column(Text)
    figures_to_check: Mapped[list[str]] = mapped_column(
        ARRAY(String(7)), default=list, server_default="{}"
    )
    search_text: Mapped[str | None] = mapped_column(Text)
    view_encrypted: Mapped[str | None] = mapped_column(Text)
    # A refusal's verdict (`translation/retry_policy.py`): paid answers spent under
    # `rules_version`, and when the automatic pass may offer it again (None: never by itself).
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rules_version: Mapped[int | None] = mapped_column(SmallInteger)
    __table_args__ = (
        Index("ix_news_translation_job", "job_id"),
        CheckConstraint(
            "(revision_id IS NULL) <> (saved_id IS NULL)", name="ck_news_translation_ref"
        ),
        CheckConstraint("attempts >= 0", name="ck_news_translation_attempts"),
        CheckConstraint(
            "figures_to_check <@ ARRAY['title', 'preview']::varchar[]",
            name="ck_news_translation_figures_to_check",
        ),
        Index(
            "uq_news_translation_revision",
            "user_id",
            "revision_id",
            "language",
            "part",
            "policy",
            unique=True,
        ),
        Index(
            "uq_news_translation_saved",
            "user_id",
            "saved_id",
            "language",
            "part",
            "policy",
            unique=True,
        ),
        Index("ix_news_translation_selection", "user_id", "language", "part"),
    )
