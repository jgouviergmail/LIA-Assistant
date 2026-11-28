"""Retain RAG file candidates and removals across unknown commits and worker death.

Revision ID: d81f0a2796e3
Revises: c70e9e1688d4
"""

import sqlalchemy as sa
from alembic import op

revision: str = "d81f0a2796e3"
down_revision: str | None = "c70e9e1688d4"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """The journal deliberately outlives parent deletion and never expires an owner."""
    op.create_table(
        "rag_file_intents",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("worker_id", sa.Uuid(), nullable=True),
        sa.Column("owner_token", sa.Uuid(), nullable=True),
        sa.Column("identity_digest", sa.String(), nullable=True),
        sa.Column("allow_unobserved", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("user_id", "space_id", "filename", name="uq_rag_file_intent_path"),
        sa.CheckConstraint(
            "status IN ('writing', 'retired', 'removing')", name="ck_rag_file_status"
        ),
        sa.CheckConstraint(
            "(kind = 'file' AND filename <> '') OR "
            "(kind = 'space' AND filename = '' AND status <> 'writing')",
            name="ck_rag_file_kind",
        ),
        sa.CheckConstraint(
            "(status = 'retired' AND worker_id IS NULL AND owner_token IS NULL) OR "
            "(status <> 'retired' AND worker_id IS NOT NULL AND owner_token IS NOT NULL)",
            name="ck_rag_file_owner",
        ),
    )
    op.create_index("ix_rag_file_intents_worker", "rag_file_intents", ["worker_id"])
    op.create_index(
        "ix_rag_file_intents_pending", "rag_file_intents", ["status", "created_at", "id"]
    )


def downgrade() -> None:
    """A rollback must not erase the only coordinates of unfinished physical effects."""
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM rag_file_intents)")):
        raise RuntimeError("Resolve RAG file intents before downgrade")
    op.drop_table("rag_file_intents")
