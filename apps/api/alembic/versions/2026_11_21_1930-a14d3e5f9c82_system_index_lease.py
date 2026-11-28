"""Give the system index owner a dedicated renewable deadline.

Revision ID: a14d3e5f9c82
Revises: f03c2d4e8b71
Create Date: 2026-11-21
"""

from alembic import op
import sqlalchemy as sa

revision = "a14d3e5f9c82"
down_revision = "f03c2d4e8b71"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add nullable metadata without changing any corpus or serving generation."""
    op.add_column(
        "rag_spaces",
        sa.Column(
            "system_index_lease_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="System index owner's renewable deadline; owner token is embedding_rebuild.id",
        ),
    )


def downgrade() -> None:
    """Refuse to discard ownership while an indexing attempt remains recorded."""
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM rag_spaces WHERE system_index_lease_expires_at IS NOT NULL)"
        )
    ):
        raise RuntimeError("Stop indexing workers and release their claims before downgrade")
    op.drop_column("rag_spaces", "system_index_lease_expires_at")
