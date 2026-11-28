"""The Media section's preferences: a person's country, default views and favourite channels.

Revision ID: b5e1d93c7a20
Revises: 7c8da5e7e7ac
Create Date: 2026-11-26 21:00:00.000000

Owner request 2026-11-26 (design docs/superpowers/specs/2026-11-26-media-section-design.md,
lot C): one row per person, created at their first change. ``country`` NULL follows the
person's language; the favourite channels are the guides' SOURCE ids (stable across
generations). The row is the person's own: ``ON DELETE CASCADE``, and the account deletion
purges it explicitly (the users row is scrubbed, never deleted).

The downgrade drops the table and the choices it held.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b5e1d93c7a20"
down_revision: str | None = "7c8da5e7e7ac"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TV_VIEWS = ("live", "day", "prime", "late", "tomorrow", "grid")
_CINEMA_VIEWS = ("all", "this_week", "still_showing", "upcoming", "best_rated", "gems")


def upgrade() -> None:
    """Create the preferences table."""
    op.create_table(
        "media_preferences",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column(
            "tv_view",
            sa.Enum(
                *_TV_VIEWS,
                name="media_tv_view",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
            server_default="prime",
        ),
        sa.Column(
            "cinema_view",
            sa.Enum(
                *_CINEMA_VIEWS,
                name="media_cinema_view",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
            server_default="all",
        ),
        sa.Column(
            "favorite_channels",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    """Drop the preferences table."""
    op.drop_table("media_preferences")
