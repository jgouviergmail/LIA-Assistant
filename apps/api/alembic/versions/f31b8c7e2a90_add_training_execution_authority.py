"""Retain content-free training producer ownership independently of private words.

Revision ID: f31b8c7e2a90
Revises: e5c71a9d2046
Create Date: 2026-11-17
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f31b8c7e2a90"
down_revision: str | None = "e5c71a9d2046"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Create durable authority without account or attempt foreign-key deletion."""
    op.add_column(
        "training_command_receipts", sa.Column("result_id", postgresql.UUID(as_uuid=True))
    )
    op.create_table(
        "training_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attempt_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", sa.String(64), nullable=False),
        sa.Column("owner_token", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("worker_boot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("capability_revision", sa.BigInteger(), nullable=False),
        sa.Column("feature", sa.String(32), nullable=False),
        sa.Column("source_revision", sa.BigInteger()),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("phase", sa.String(16), nullable=False),
        sa.Column("outcome", sa.String(16)),
        sa.Column("failure_code", sa.String(48)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("dispatched_at", sa.DateTime(timezone=True)),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("usage_state", sa.String(16), nullable=False),
        sa.Column("decision_available", sa.Boolean(), nullable=False),
        sa.Column("operator_closed", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id"),
        sa.CheckConstraint("revision > 0", name="ck_training_execution_revision"),
        sa.CheckConstraint("purpose IN ('actor','feedback')", name="ck_training_execution_purpose"),
        sa.CheckConstraint(
            "phase IN ('reserved','running','closed')", name="ck_training_execution_phase"
        ),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('answered','revoked','cancelled','failed','not_sent','unknown')",
            name="ck_training_execution_outcome",
        ),
        sa.CheckConstraint(
            "usage_state IN ('pending','available','unavailable','not_sent')",
            name="ck_training_execution_usage",
        ),
        sa.CheckConstraint(
            "(phase = 'closed') = (closed_at IS NOT NULL)", name="ck_training_execution_closed"
        ),
    )
    for column in ("user_id", "attempt_id", "worker_boot_id", "closed_at"):
        op.create_index("ix_training_executions_" + column, "training_executions", [column])
    op.create_index(
        "uq_training_open_producer",
        "training_executions",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )


def downgrade() -> None:
    """Remove this authority table only as an explicitly reviewed schema rollback."""
    op.drop_table("training_executions")
    op.drop_column("training_command_receipts", "result_id")
