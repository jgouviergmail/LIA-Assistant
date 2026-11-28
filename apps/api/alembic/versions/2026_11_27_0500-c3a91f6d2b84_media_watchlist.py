"""The Media section's watch list: the films a person keeps to watch.

Revision ID: c3a91f6d2b84
Revises: b5e1d93c7a20
Create Date: 2026-11-27 05:00:00.000000

Owner request 2026-11-26 (design docs/superpowers/specs/2026-11-26-media-section-design.md,
lot G): one row per person and film (``tmdb_id``), unique; the film's snapshot read from
TMDB when it is kept, so the list shows without TMDB; ``alerted_airing_at`` is reserved for
the proactive lot's airing alert (nothing writes or reads it before that alert ships). The row is the
person's own: ``ON DELETE CASCADE``, and the account deletion purges it explicitly (the
users row is scrubbed, never deleted).

The downgrade drops the table and the films it held.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3a91f6d2b84"
down_revision: str | None = "b5e1d93c7a20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEXT_MAX = 300
_IMAGE_PATH_MAX = 80


def upgrade() -> None:
    """Create the watch list table."""
    op.create_table(
        "media_watchlist",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=_TEXT_MAX), nullable=False),
        sa.Column("original_title", sa.String(length=_TEXT_MAX), nullable=True),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.Column("poster_path", sa.String(length=_IMAGE_PATH_MAX), nullable=True),
        sa.Column("alerted_airing_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "tmdb_id", name="uq_media_watchlist_film"),
    )


def downgrade() -> None:
    """Drop the watch list table."""
    op.drop_table("media_watchlist")
