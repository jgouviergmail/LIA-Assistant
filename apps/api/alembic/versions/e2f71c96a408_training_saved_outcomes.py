"""Retain only explicitly selected rehearsal outcomes independently of transient words."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "e2f71c96a408"
down_revision: str | None = "d9a64c17e830"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Create an owner-scoped encrypted independent copy, with no transcript column."""
    op.create_table(
        "training_saved_outcomes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("feature", sa.String(32), nullable=False),
        sa.Column("exercise_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("origin_attempt_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("origin_attempt_ref", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("origin_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("origin_modality", sa.String(16), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("content_encrypted", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["origin_attempt_id"], ["training_attempts.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "origin_attempt_ref", name="uq_training_saved_origin"),
        sa.CheckConstraint("revision > 0", name="ck_training_saved_revision"),
        sa.CheckConstraint(
            "origin_modality IN ('written','live')", name="ck_training_saved_modality"
        ),
    )
    op.create_index("ix_training_saved_outcomes_user_id", "training_saved_outcomes", ["user_id"])
    op.create_index(
        "ix_training_saved_history",
        "training_saved_outcomes",
        ["user_id", "origin_created_at", "id"],
    )


def downgrade() -> None:
    """Refuse to discard retained personal selections when returning to an older schema."""
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM training_saved_outcomes")):
        raise RuntimeError("Retained rehearsal outcomes require this schema")
    op.drop_table("training_saved_outcomes")
