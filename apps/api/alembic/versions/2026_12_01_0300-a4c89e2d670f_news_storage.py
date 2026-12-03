"""Owned News sources, immutable revisions and independent saved copies.

Revision ID: a4c89e2d670f
Revises: f8b6d3a05c29
Create Date: 2026-12-01

Financial jobs and locale publications are added with their producers in later lots.
The article head's composite foreign key is installed after both tables exist.
Downgrade deletes News records and is for disposable replay or reviewed recovery only.
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "a4c89e2d670f"
down_revision: str | None = "f8b6d3a05c29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the source and ownership boundary without enabling collection."""
    op.create_table(
        "news_preferences",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("frequency_minutes", sa.Integer(), nullable=True),
        sa.Column("digest_enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("topics_enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("grouping_enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("version", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "frequency_minutes IS NULL OR frequency_minutes > 0",
            name="ck_news_preferences_frequency",
        ),
        sa.CheckConstraint("version >= 0", name="ck_news_preferences_version"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "news_sources",
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("public_url", sa.String(length=4096), nullable=True),
        sa.Column("url_encrypted", sa.Text(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "rss",
                "atom",
                "json_feed",
                "html_listing",
                name="news_source_kind",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "state",
            sa.Enum(
                "unread",
                "healthy",
                "empty",
                "degraded",
                "blocked",
                "unsupported",
                "paused",
                "expired",
                name="news_source_state",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("generation", sa.BigInteger(), server_default="1", nullable=False),
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        sa.Column("claim_fence", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("etag", sa.String(length=512), nullable=True),
        sa.Column("last_modified", sa.String(length=128), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(claim_token IS NULL) = (claimed_at IS NULL)", name="ck_news_source_claim"
        ),
        sa.CheckConstraint(
            "(user_id IS NULL AND public_url IS NOT NULL AND url_encrypted IS NULL) OR (user_id IS NOT NULL AND public_url IS NULL AND url_encrypted IS NOT NULL)",
            name="ck_news_source_scope",
        ),
        sa.CheckConstraint(
            "generation > 0 AND claim_fence >= 0 AND failures >= 0", name="ck_news_source_counters"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_url"),
    )
    op.create_index(
        op.f("ix_news_sources_next_attempt_at"), "news_sources", ["next_attempt_at"], unique=False
    )
    op.create_index(op.f("ix_news_sources_user_id"), "news_sources", ["user_id"], unique=False)
    op.create_table(
        "news_subscriptions",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=False),
        sa.Column("label_encrypted", sa.Text(), nullable=True),
        sa.Column("paused", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("frequency_minutes", sa.Integer(), nullable=True),
        sa.Column("version", sa.BigInteger(), server_default="1", nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "frequency_minutes IS NULL OR frequency_minutes > 0",
            name="ck_news_subscription_frequency",
        ),
        sa.CheckConstraint("version > 0", name="ck_news_subscription_version"),
        sa.ForeignKeyConstraint(["source_id"], ["news_sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "source_id", name="uq_news_subscription_source"),
    )
    op.create_index(
        op.f("ix_news_subscriptions_source_id"), "news_subscriptions", ["source_id"], unique=False
    )
    op.create_index(
        op.f("ix_news_subscriptions_user_id"), "news_subscriptions", ["user_id"], unique=False
    )
    op.create_table(
        "news_source_commands",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("command_id", sa.Uuid(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("subscription_id", sa.UUID(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["subscription_id"], ["news_subscriptions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "command_id", name="uq_news_source_command"),
    )
    op.create_index(
        op.f("ix_news_source_commands_expires_at"),
        "news_source_commands",
        ["expires_at"],
        unique=False,
    )
    op.create_table(
        "news_topics",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("content_encrypted", sa.Text(), nullable=False),
        sa.Column("version", sa.BigInteger(), server_default="1", nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version > 0", name="ck_news_topic_version"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_news_topics_user_id"), "news_topics", ["user_id"], unique=False)
    op.create_table(
        "news_articles",
        sa.Column("source_id", sa.UUID(), nullable=False),
        sa.Column("identity_hash", sa.String(length=64), nullable=False),
        sa.Column("current_revision_id", sa.Uuid(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["source_id"], ["news_sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "identity_hash", name="uq_news_article_identity"),
    )
    op.create_index(
        "ix_news_article_expiry",
        "news_articles",
        ["expired_at", "first_seen_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_news_article_source_seen",
        "news_articles",
        ["source_id", "first_seen_at", "id"],
        unique=False,
    )
    op.create_table(
        "news_article_revisions",
        sa.Column("article_id", sa.UUID(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("content_encrypted", sa.Text(), nullable=False),
        sa.Column("source_language", sa.String(length=63), nullable=True),
        sa.Column(
            "content_kind",
            sa.Enum(
                "full",
                "excerpt",
                "unavailable",
                name="news_content_kind",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["article_id"], ["news_articles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("article_id", "content_hash", name="uq_news_revision_content"),
        sa.UniqueConstraint("article_id", "id", name="uq_news_revision_reference"),
    )
    op.create_table(
        "news_article_states",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("article_id", sa.UUID(), nullable=False),
        sa.Column("read_revision_id", sa.Uuid(), nullable=True),
        sa.Column("hidden", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("version", sa.BigInteger(), server_default="1", nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version > 0", name="ck_news_article_state_version"),
        sa.ForeignKeyConstraint(["article_id"], ["news_articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "article_id", name="uq_news_article_state"),
    )
    op.create_table(
        "news_saved_articles",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("origin_article_id", sa.Uuid(), nullable=False),
        sa.Column("origin_revision_id", sa.Uuid(), nullable=False),
        sa.Column("content_encrypted", sa.Text(), nullable=False),
        sa.Column("stored_bytes", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("stored_bytes > 0", name="ck_news_saved_bytes"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "origin_article_id", name="uq_news_saved_origin"),
    )
    op.create_index(
        "ix_news_saved_owner_created",
        "news_saved_articles",
        ["user_id", "created_at", "id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_news_article_current_revision",
        "news_articles",
        "news_article_revisions",
        ["id", "current_revision_id"],
        ["article_id", "id"],
        initially="DEFERRED",
        deferrable=True,
        use_alter=True,
    )


def downgrade() -> None:
    """Remove the composite head first, then the owned tables in dependency order."""
    op.drop_constraint("fk_news_article_current_revision", "news_articles", type_="foreignkey")
    op.drop_table("news_saved_articles")
    op.drop_table("news_article_states")
    op.drop_table("news_article_revisions")
    op.drop_table("news_articles")
    op.drop_table("news_topics")
    op.drop_table("news_source_commands")
    op.drop_table("news_subscriptions")
    op.drop_table("news_sources")
    op.drop_table("news_preferences")
