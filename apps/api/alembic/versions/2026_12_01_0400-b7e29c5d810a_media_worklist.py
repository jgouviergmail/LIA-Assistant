"""Typed Media worklist and Stream preferences, preserving every legacy record.

Revision ID: b7e29c5d810a
Revises: a4c89e2d670f
Create Date: 2026-12-01

Existing films retain UUIDs, timestamps, snapshots and alert claims. A downgrade
refuses any series or explicit Stream preference rather than deleting personal data.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b7e29c5d810a"
down_revision: str | None = "a4c89e2d670f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LISTS = (
    "favorite_stream_platforms",
    "favorite_stream_movie_genres",
    "favorite_stream_tv_genres",
)


def upgrade() -> None:
    """Add the namespace and choices without rewriting historical values."""
    op.add_column(
        "media_watchlist", sa.Column("kind", sa.String(5), server_default="movie", nullable=False)
    )
    op.drop_constraint("uq_media_watchlist_film", "media_watchlist", type_="unique")
    op.create_unique_constraint(
        "uq_media_watchlist_work", "media_watchlist", ["user_id", "kind", "tmdb_id"]
    )
    op.create_check_constraint(
        "ck_media_watchlist_kind", "media_watchlist", "kind IN ('movie', 'tv')"
    )
    op.create_index(
        "ix_media_watchlist_owner_kind_order",
        "media_watchlist",
        ["user_id", "kind", "created_at", "id"],
    )
    op.create_index(
        "ix_media_watchlist_owner_order", "media_watchlist", ["user_id", "created_at", "id"]
    )
    op.add_column(
        "media_preferences",
        sa.Column("stream_view", sa.String(16), server_default="all", nullable=False),
    )
    op.add_column("media_preferences", sa.Column("stream_kind", sa.String(5), nullable=True))
    for name in _LISTS:
        op.add_column(
            "media_preferences",
            sa.Column(
                name, postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
            ),
        )
    op.create_check_constraint(
        "ck_media_preferences_stream_view",
        "media_preferences",
        "stream_view IN ('all', 'recent', 'best_rated', 'gems')",
    )
    op.create_check_constraint(
        "ck_media_preferences_stream_kind",
        "media_preferences",
        "stream_kind IS NULL OR stream_kind IN ('movie', 'tv')",
    )


def downgrade() -> None:
    """Refuse data loss before reverting the additive schema.

    Raises:
        RuntimeError: Series or explicit Stream choices cannot be represented by the old schema.
    """
    connection = op.get_bind()
    connection.execute(
        sa.text("LOCK TABLE media_watchlist, media_preferences IN ACCESS EXCLUSIVE MODE")
    )
    if connection.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM media_watchlist WHERE kind <> 'movie')")
    ):
        raise RuntimeError("Cannot downgrade Media while saved series exist")
    if connection.scalar(sa.text("""
        SELECT EXISTS (SELECT 1 FROM media_preferences
        WHERE stream_view <> 'all' OR stream_kind IS NOT NULL
          OR favorite_stream_platforms <> '[]'::jsonb
          OR favorite_stream_movie_genres <> '[]'::jsonb
          OR favorite_stream_tv_genres <> '[]'::jsonb)
    """)):
        raise RuntimeError("Cannot downgrade Media while Stream preferences exist")
    op.drop_constraint("ck_media_preferences_stream_kind", "media_preferences", type_="check")
    op.drop_constraint("ck_media_preferences_stream_view", "media_preferences", type_="check")
    for name in (*_LISTS, "stream_kind", "stream_view"):
        op.drop_column("media_preferences", name)
    op.drop_index("ix_media_watchlist_owner_order", table_name="media_watchlist")
    op.drop_index("ix_media_watchlist_owner_kind_order", table_name="media_watchlist")
    op.drop_constraint("ck_media_watchlist_kind", "media_watchlist", type_="check")
    op.drop_constraint("uq_media_watchlist_work", "media_watchlist", type_="unique")
    op.create_unique_constraint(
        "uq_media_watchlist_film", "media_watchlist", ["user_id", "tmdb_id"]
    )
    op.drop_column("media_watchlist", "kind")
