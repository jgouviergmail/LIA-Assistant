"""Index stored generation identities without rewriting or copying vectors.

Revision ID: f03c2d4e8b71
Revises: e92b1c3d7a60
Create Date: 2026-11-21
"""

from alembic import op
import sqlalchemy as sa

revision = "f03c2d4e8b71"
down_revision = "e92b1c3d7a60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Build the compact lookup index in the deployment's stopped-writer window."""
    op.execute("SET LOCAL max_parallel_maintenance_workers = 0")
    op.create_index(
        "ix_rag_chunks_generation",
        "rag_chunks",
        ["space_id", "embedding_model", sa.text("vector_dims(embedding)")],
    )


def downgrade() -> None:
    """Remove only the acceleration structure; stored generations remain intact."""
    op.drop_index("ix_rag_chunks_generation", table_name="rag_chunks")
