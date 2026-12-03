"""One judgement per account and article revision: its categories, and whether it is advertising."""

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import NEWS_CATEGORY_MAX_CHARS
from src.infrastructure.database.models import BaseModel


class NewsLabel(BaseModel):
    """What the words an account reads say an article is, under one set of conditions.

    Per account, as every paid News projection is: the judgement reads the title and the
    lead in the reader's language, and the account that reads is the account that pays. A
    row with no categories is a judgement that was billed and answered nothing usable: it
    counts its attempts, so one article is never paid for without end.

    The categories are `NewsCategory` values, « misc » included when no condition held; they
    are never empty once judged. A correction of the article is a new revision, judged anew;
    an expired revision takes its label with it.
    """

    __tablename__ = "news_labels"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    revision_id: Mapped[UUID] = mapped_column(
        ForeignKey("news_article_revisions.id", ondelete="CASCADE"), index=True
    )
    policy: Mapped[str] = mapped_column(String(64))
    categories: Mapped[list[str] | None] = mapped_column(ARRAY(String(NEWS_CATEGORY_MAX_CHARS)))
    commercial: Mapped[bool | None] = mapped_column()
    attempts: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __table_args__ = (
        UniqueConstraint("user_id", "revision_id", name="uq_news_label_revision"),
        CheckConstraint(
            "(categories IS NULL) = (commercial IS NULL)", name="ck_news_label_judged_whole"
        ),
        CheckConstraint(
            "categories IS NULL OR cardinality(categories) > 0", name="ck_news_label_categories"
        ),
        CheckConstraint("attempts > 0", name="ck_news_label_attempts"),
        # The day's count of an account's judgements reads this index alone.
        Index("ix_news_label_owner_day", "user_id", "updated_at"),
    )
