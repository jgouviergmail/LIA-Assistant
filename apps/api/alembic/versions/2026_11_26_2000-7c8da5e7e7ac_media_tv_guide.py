"""The Media section's TV guide: sources, generations, channels, broadcasts, title matches.

Revision ID: 7c8da5e7e7ac
Revises: 81f9af4b94d7
Create Date: 2026-11-26 20:00:00.000000

Owner request 2026-11-26 (design docs/superpowers/specs/2026-11-26-media-section-design.md):
a TV guide per country, read from a declared XMLTV source and stored by GENERATION. A refresh
writes a ``building`` generation, then switches it ``active`` in one transaction, deleting the
previous one with its channels and broadcasts (``ON DELETE CASCADE``); at most one generation
of a source is active (partial unique index). A film's broadcast carries the key its TMDB match
is filed under, and ``media_title_matches`` keeps each decision per language, across
generations. The tables hold public data only.

The downgrade drops the five tables: they hold nothing that cannot be read again from the
sources and TMDB.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c8da5e7e7ac"
down_revision: str | None = "81f9af4b94d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GENRES = (
    "movie",
    "tv_movie",
    "series",
    "documentary",
    "news",
    "sport",
    "kids",
    "entertainment",
    "magazine",
    "music",
    "reality",
    "culture",
    "adult",
    "other",
)


def _timestamps() -> list[sa.Column[datetime]]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    """Create the five tables: the guide's four and the title matches."""
    op.create_table(
        "media_tv_sources",
        sa.Column("key", sa.String(length=2), primary_key=True),
        sa.Column("etag", sa.String(length=256), nullable=True),
        sa.Column("last_modified", sa.String(length=64), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("succeeded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_outcome", sa.String(length=32), nullable=True),
        sa.Column("last_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claim_token", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
    )
    op.create_table(
        "media_tv_generations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "source_key",
            sa.String(length=2),
            sa.ForeignKey("media_tv_sources.key", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "state",
            sa.Enum(
                "building",
                "active",
                name="media_tv_generation_state",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("claim_token", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel_count", sa.Integer(), nullable=False),
        sa.Column("broadcast_count", sa.Integer(), nullable=False),
        sa.Column("categorized_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("coverage_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("coverage_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_media_tv_generations_source_key", "media_tv_generations", ["source_key"])
    op.create_index(
        "uq_media_tv_generations_one_active",
        "media_tv_generations",
        ["source_key"],
        unique=True,
        postgresql_where=sa.text("state = 'active'"),
    )
    op.create_table(
        "media_tv_channels",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "generation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("media_tv_generations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_id", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("logo_url", sa.String(length=2048), nullable=True),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.UniqueConstraint("generation_id", "source_id", name="uq_media_tv_channels_source_id"),
    )
    op.create_table(
        "media_tv_broadcasts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "generation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("media_tv_generations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "channel_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("media_tv_channels.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stop_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("subtitle", sa.String(length=300), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "categories",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "genre",
            sa.Enum(
                *_GENRES,
                name="media_tv_genre",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("image_url", sa.String(length=2048), nullable=True),
        sa.Column("rating_system", sa.String(length=24), nullable=True),
        sa.Column("rating_value", sa.String(length=24), nullable=True),
        sa.Column("age_rating", sa.SmallInteger(), nullable=True),
        sa.Column("star_rating", sa.String(length=24), nullable=True),
        sa.Column("season", sa.Integer(), nullable=True),
        sa.Column("episode", sa.Integer(), nullable=True),
        sa.Column("year", sa.SmallInteger(), nullable=True),
        sa.Column(
            "countries",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "credits",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_new", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_rerun", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("has_subtitles", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("audio_described", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("title_folded", sa.String(length=300), nullable=False),
        sa.Column("search_folded", sa.Text(), nullable=False),
        sa.Column("match_key", sa.String(length=308), nullable=True),
    )
    op.create_index(
        "ix_media_tv_broadcasts_generation_start",
        "media_tv_broadcasts",
        ["generation_id", "start_at"],
    )
    op.create_index(
        "ix_media_tv_broadcasts_channel_start",
        "media_tv_broadcasts",
        ["channel_id", "start_at"],
    )
    op.create_index(
        "ix_media_tv_broadcasts_generation_match",
        "media_tv_broadcasts",
        ["generation_id", "match_key"],
        postgresql_where=sa.text("match_key IS NOT NULL"),
    )
    op.create_table(
        "media_title_matches",
        sa.Column("language", sa.String(length=8), primary_key=True),
        sa.Column("match_key", sa.String(length=308), primary_key=True),
        sa.Column("tmdb_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=True),
        sa.Column("release_year", sa.SmallInteger(), nullable=True),
        sa.Column("vote_average", sa.Float(), nullable=True),
        sa.Column("vote_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("poster_path", sa.String(length=80), nullable=True),
        sa.Column("backdrop_path", sa.String(length=80), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
    )


def downgrade() -> None:
    """Drop the five tables (their content is read again from the sources and TMDB)."""
    op.drop_table("media_title_matches")
    op.drop_index("ix_media_tv_broadcasts_generation_match", table_name="media_tv_broadcasts")
    op.drop_index("ix_media_tv_broadcasts_channel_start", table_name="media_tv_broadcasts")
    op.drop_index("ix_media_tv_broadcasts_generation_start", table_name="media_tv_broadcasts")
    op.drop_table("media_tv_broadcasts")
    op.drop_table("media_tv_channels")
    op.drop_index("uq_media_tv_generations_one_active", table_name="media_tv_generations")
    op.drop_index("ix_media_tv_generations_source_key", table_name="media_tv_generations")
    op.drop_table("media_tv_generations")
    op.drop_table("media_tv_sources")
