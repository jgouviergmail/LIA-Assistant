"""The feed: when each card was added, whether it was removed, and how the person wants it.

The feed (« Fil », ADR-422) draws every card from its source at each display and stores no
content. What it must remember is what no source knows: the instant an update first met a card
(the time the card shows) and the instant the person removed it. One row per occurrence key, per
account, purged with the account (CASCADE) and by the updates past the retention. The person's
interval, depth, hidden kinds and last card seen live in ``users.feed_preferences`` (one nullable
JSONB column per feature; NULL = the owner's defaults).

Revision ID: 379b36849bad
Revises: b81e4c7d2f95
Create Date: 2026-12-14 16:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "379b36849bad"
down_revision: str | None = "b81e4c7d2f95"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the feed's entries and the person's feed preferences."""
    op.create_table(
        "feed_entries",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "user_id",
            sa.UUID(),
            nullable=False,
            comment="The account whose feed met this card.",
        ),
        sa.Column(
            "kind", sa.String(length=32), nullable=False, comment="The card's FeedKind value."
        ),
        sa.Column(
            "item_key",
            sa.String(length=512),
            nullable=False,
            comment="The occurrence the card tells (identifiers only, never content).",
        ),
        sa.Column(
            "added_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="When an update first met the card (UTC): the instant the card shows.",
        ),
        sa.Column(
            "dismissed_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When the person removed the card from the feed (UTC); NULL while shown.",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "kind", "item_key", name="uq_feed_entries_item"),
    )
    op.create_index(
        "ix_feed_entries_owner_added", "feed_entries", ["user_id", "added_at", "id"], unique=False
    )
    op.add_column(
        "users",
        sa.Column(
            "feed_preferences",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment=(
                "Feed preferences (ADR-422): refresh interval, history depth, hidden kinds, the "
                "last card seen; NULL = defaults."
            ),
        ),
    )


def downgrade() -> None:
    """Drop the feed's preferences and entries."""
    op.drop_column("users", "feed_preferences")
    op.drop_index("ix_feed_entries_owner_added", table_name="feed_entries")
    op.drop_table("feed_entries")
