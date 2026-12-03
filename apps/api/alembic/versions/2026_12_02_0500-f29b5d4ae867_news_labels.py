"""An account's articles are filed under categories, and advertising can be set aside.

Revision ID: f29b5d4ae867
Revises: e18a4c39d756
Create Date: 2026-12-02 05:00:00.000000

``news_labels`` holds one judgement per account and article revision: the categories the
article is filed under and whether it is advertising or sponsored content. A row with no
categories is a judgement that was billed and answered nothing usable; it counts its
attempts. ``news_preferences`` gains the account's three choices: categories on (the
default), curation off (the default), and its favourite categories.

The new decision usage (``JEV_NEWS_CATEGORIES_*``) needs no row: a missing switch reads as
off, missing thresholds as their declared margins, a missing slot as its default.

The downgrade removes what the former code cannot read: the usage's rows
(``Enum(native_enum=False)`` raises ``LookupError`` on an undeclared member on every
unfiltered read of ``system_settings``) and its slot's configuration. The labels are derived
from public articles and are judged again after a new upgrade.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f29b5d4ae867"
down_revision: str | None = "e18a4c39d756"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CATEGORY = sa.String(length=16)
_FORGET_THE_USAGE = sa.text(
    "DELETE FROM system_settings "
    "WHERE key IN ('JEV_NEWS_CATEGORIES_ENABLED', 'JEV_NEWS_CATEGORIES_THRESHOLDS')"
)
_FORGET_THE_SLOT = sa.text(
    "DELETE FROM llm_config_overrides WHERE llm_type = 'jev_news_categories'"
)


def upgrade() -> None:
    """Add the account's three choices and the table of judgements."""
    op.add_column(
        "news_preferences",
        sa.Column("categories_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "news_preferences",
        sa.Column("curation_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "news_preferences",
        sa.Column(
            "favourite_categories",
            postgresql.ARRAY(_CATEGORY),
            nullable=False,
            server_default="{}",
        ),
    )
    op.create_table(
        "news_labels",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "revision_id",
            sa.UUID(),
            sa.ForeignKey("news_article_revisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("policy", sa.String(length=64), nullable=False),
        sa.Column("categories", postgresql.ARRAY(_CATEGORY), nullable=True),
        sa.Column("commercial", sa.Boolean(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "revision_id", name="uq_news_label_revision"),
        sa.CheckConstraint(
            "(categories IS NULL) = (commercial IS NULL)", name="ck_news_label_judged_whole"
        ),
        sa.CheckConstraint(
            "categories IS NULL OR cardinality(categories) > 0", name="ck_news_label_categories"
        ),
        sa.CheckConstraint("attempts > 0", name="ck_news_label_attempts"),
    )
    op.create_index("ix_news_labels_revision_id", "news_labels", ["revision_id"])
    op.create_index("ix_news_label_owner_day", "news_labels", ["user_id", "updated_at"])


def downgrade() -> None:
    """Remove what the former code cannot read, the judgements and the three choices."""
    op.execute(_FORGET_THE_USAGE)
    op.execute(_FORGET_THE_SLOT)
    op.drop_index("ix_news_label_owner_day", table_name="news_labels")
    op.drop_index("ix_news_labels_revision_id", table_name="news_labels")
    op.drop_table("news_labels")
    op.drop_column("news_preferences", "favourite_categories")
    op.drop_column("news_preferences", "curation_enabled")
    op.drop_column("news_preferences", "categories_enabled")
