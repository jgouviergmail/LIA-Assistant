"""Preserve immutable rehearsal prefix dependencies across deletion.

Revision ID: a6f90c31d852
Revises: f31b8c7e2a90
Create Date: 2026-11-17
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a6f90c31d852"
down_revision: str | None = "f31b8c7e2a90"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Keep ancestor identifiers independent of the informational nullable parent FK."""
    op.add_column(
        "training_attempts",
        sa.Column("feature", sa.String(32), nullable=False, server_default="theatre"),
    )
    op.alter_column("training_attempts", "feature", server_default=None)
    op.add_column(
        "training_attempts", sa.Column("parent_attempt_id", postgresql.UUID(as_uuid=True))
    )
    op.create_foreign_key(
        "fk_training_parent",
        "training_attempts",
        "training_attempts",
        ["parent_attempt_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_table(
        "training_lineage",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("descendant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ancestor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["descendant_id", "user_id"],
            ["training_attempts.id", "training_attempts.user_id"],
            name="fk_training_lineage_owner",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("descendant_id", "ancestor_id", name="uq_training_lineage"),
        sa.CheckConstraint("descendant_id <> ancestor_id", name="ck_training_lineage_no_self"),
    )
    op.create_index("ix_training_lineage_user_id", "training_lineage", ["user_id"])
    op.create_index("ix_training_lineage_ancestor_id", "training_lineage", ["ancestor_id"])
    op.create_table(
        "training_checkpoints",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attempt_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("watermark", sa.BigInteger(), nullable=False),
        sa.Column("evidence_ids", postgresql.JSONB(), nullable=False),
        sa.Column("prefix_digest", sa.String(64), nullable=False),
        sa.Column("policy_version", sa.String(64), nullable=False),
        sa.Column("resistance", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["attempt_id", "user_id"],
            ["training_attempts.id", "training_attempts.user_id"],
            name="fk_training_checkpoint_owner",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "watermark >= 0 AND revision > 0", name="ck_training_checkpoint_boundary"
        ),
    )
    op.create_index("ix_training_checkpoints_user_id", "training_checkpoints", ["user_id"])
    op.create_index("ix_training_checkpoints_attempt_id", "training_checkpoints", ["attempt_id"])


def downgrade() -> None:
    """Remove checkpoint and dependency metadata before its parent reference."""
    op.drop_table("training_checkpoints")
    op.drop_table("training_lineage")
    op.drop_constraint("fk_training_parent", "training_attempts", type_="foreignkey")
    op.drop_column("training_attempts", "parent_attempt_id")
    op.drop_column("training_attempts", "feature")
