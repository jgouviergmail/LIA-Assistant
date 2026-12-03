"""Searchable localized News and durable manual source refresh.

Existing public title/preview words are normalized through the same search door.
Kept evidence supplies its independent query metadata, without model/network I/O.
No capability is enabled and no raw publication date is invented.
"""

from collections.abc import Sequence
from datetime import datetime
from urllib.parse import urlsplit
from uuid import UUID

from alembic import op
from pydantic import BaseModel, Field
import sqlalchemy as sa
from sqlalchemy.engine import Connection

from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.search import translated_search_text

revision: str = "d2a68c490ef1"
down_revision: str | None = "c18e47a20bd6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
_BATCH = 500


class _SavedEvidence(BaseModel):
    """Only fields present in the L2 encrypted record are read by this migration."""

    url: str | None = Field(description="Declared article address")
    source_language: str | None = Field(description="Declared original language")
    content_kind: str = Field(description="Previously validated source completeness")
    published_at: datetime | None = Field(description="Declared aware instant")


def _backfill_views(connection: Connection) -> None:
    """Keyset batches bound memory; complete translated views retain their existing words."""
    after = UUID(int=0)
    while True:
        rows = connection.execute(
            sa.text(
                "SELECT id, title_text, preview_text FROM news_translations "
                "WHERE id > :after AND view_encrypted IS NOT NULL ORDER BY id LIMIT :limit"
            ),
            {"after": after, "limit": _BATCH},
        ).all()
        if not rows:
            return
        for row in rows:
            connection.execute(
                sa.text("UPDATE news_translations SET search_text=:words WHERE id=:id"),
                {"id": row.id, "words": translated_search_text(row.title_text, row.preview_text)},
            )
        after = rows[-1].id


def _backfill_saved(connection: Connection) -> None:
    """Missing source provenance stays unknown; a copy never needs its removed origin to survive."""
    after = UUID(int=0)
    while True:
        rows = connection.execute(
            sa.text(
                "SELECT id, content_encrypted FROM news_saved_articles WHERE id > :after ORDER BY id LIMIT :limit"
            ),
            {"after": after, "limit": _BATCH},
        ).all()
        if not rows:
            return
        for row in rows:
            source = _SavedEvidence.model_validate_json(decrypt_data(row.content_encrypted))
            label = (urlsplit(source.url).hostname or "") if source.url else ""
            connection.execute(
                sa.text(
                    "UPDATE news_saved_articles SET source_language=:language, content_kind=:kind, "
                    "published_at=:published, source_label_encrypted=:label WHERE id=:id"
                ),
                {
                    "id": row.id,
                    "language": source.source_language,
                    "kind": source.content_kind,
                    "published": source.published_at,
                    "label": encrypt_data(label),
                },
            )
        after = rows[-1].id


def upgrade() -> None:
    """Add query metadata and a source-owned refresh marker; all records remain compatible."""
    op.add_column("news_translations", sa.Column("search_text", sa.Text(), nullable=True))
    op.add_column(
        "news_sources", sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "news_sources", sa.Column("manual_requested_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("news_sources", sa.Column("manual_requested_by", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_news_source_manual_owner",
        "news_sources",
        "users",
        ["manual_requested_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "news_saved_articles", sa.Column("origin_subscription_id", sa.UUID(), nullable=True)
    )
    op.add_column(
        "news_saved_articles", sa.Column("source_label_encrypted", sa.Text(), nullable=True)
    )
    op.add_column(
        "news_saved_articles", sa.Column("source_language", sa.String(length=63), nullable=True)
    )
    op.add_column(
        "news_saved_articles", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "news_saved_articles",
        sa.Column(
            "content_kind",
            sa.Enum(
                "full",
                "excerpt",
                "unavailable",
                name="news_saved_content_kind",
                native_enum=False,
                create_constraint=False,
            ),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "news_saved_content_kind",
        "news_saved_articles",
        "content_kind IN ('full', 'excerpt', 'unavailable')",
    )
    connection = op.get_bind()
    _backfill_views(connection)
    _backfill_saved(connection)
    # Original subscription identity is recovered only where its authority still exists.
    op.execute(
        "UPDATE news_saved_articles saved SET origin_subscription_id = subscription.id, "
        "source_label_encrypted = COALESCE(subscription.label_encrypted, saved.source_label_encrypted) "
        "FROM news_articles article JOIN news_subscriptions subscription ON subscription.source_id = article.source_id "
        "WHERE saved.origin_article_id = article.id AND saved.user_id = subscription.user_id"
    )


def downgrade() -> None:
    """A reviewed disposable downgrade removes only the additive projection metadata."""
    op.drop_constraint("news_saved_content_kind", "news_saved_articles", type_="check")
    for column in (
        "content_kind",
        "published_at",
        "source_language",
        "source_label_encrypted",
        "origin_subscription_id",
    ):
        op.drop_column("news_saved_articles", column)
    op.drop_constraint("fk_news_source_manual_owner", "news_sources", type_="foreignkey")
    for column in ("manual_requested_by", "manual_requested_at", "last_attempt_at"):
        op.drop_column("news_sources", column)
    op.drop_column("news_translations", "search_text")
