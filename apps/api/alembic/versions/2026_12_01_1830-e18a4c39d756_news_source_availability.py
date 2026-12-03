"""Index source availability without exposing encrypted article addresses in list queries.

Revision ID: e18a4c39d756
Revises: d0f73b28c645
"""

from uuid import UUID

from alembic import op
from pydantic import BaseModel, Field
import sqlalchemy as sa
from sqlalchemy.engine import Connection

from src.core.security.utils import decrypt_data
from src.domains.news.sources.normalization import article_destination

revision: str = "e18a4c39d756"
down_revision: str | None = "d0f73b28c645"
branch_labels: str | None = None
depends_on: str | None = None
_TABLES = ("news_article_revisions", "news_saved_articles")
_BATCH = 16


class _SourceEvidence(BaseModel):
    """Only the original address is read; the evidence's other fields stay untouched."""

    url: str | None = Field(description="Declared original address")


def _backfill(connection: Connection, name: str) -> None:
    """Bound decrypted memory with keyset batches; corruption aborts the atomic migration."""
    table = sa.table(
        name,
        sa.column("id", sa.UUID()),
        sa.column("content_encrypted", sa.Text()),
        sa.column("has_source", sa.Boolean()),
    )
    after = UUID(int=0)
    while True:
        rows = connection.execute(
            sa.select(table.c.id, table.c.content_encrypted)
            .where(table.c.id > after)
            .order_by(table.c.id)
            .limit(_BATCH)
        ).all()
        if not rows:
            return
        for row in rows:
            evidence = _SourceEvidence.model_validate_json(decrypt_data(row.content_encrypted))
            connection.execute(
                table.update()
                .where(table.c.id == row.id)
                .values(has_source=article_destination(evidence.url) is not None)
            )
        after = rows[-1].id


def upgrade() -> None:
    """Preserve every old copy and revision, filling availability from its own evidence."""
    connection = op.get_bind()
    for name in _TABLES:
        op.add_column(
            name, sa.Column("has_source", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        _backfill(connection, name)


def downgrade() -> None:
    """Remove only the derived index; original words and addresses remain encrypted."""
    for name in reversed(_TABLES):
        op.drop_column(name, "has_source")
