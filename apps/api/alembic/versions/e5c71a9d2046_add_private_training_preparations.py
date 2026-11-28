"""Add isolated private preparation payloads and content-free command receipts.

Revision ID: e5c71a9d2046
Revises: c7d29e4a6b81
Create Date: 2026-11-17
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e5c71a9d2046"
down_revision: str | None = "c7d29e4a6b81"
branch_labels: str | None = None
depends_on: str | None = None


def _identity_columns() -> list[sa.Column[object]]:
    """Use the same identity and UTC timestamps as the native BaseModel."""
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    """Create preparations only; no provider, ordinary conversation or learning rows."""
    op.create_table(
        "training_attempts",
        *_identity_columns(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exercise_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("phase", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(16), nullable=True),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("source_ticket_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_digest", sa.String(64), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_ticket_id"], ["workboard_tickets.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint("id", "user_id", name="uq_training_attempt_owner"),
        sa.CheckConstraint("revision > 0", name="ck_training_revision"),
        sa.CheckConstraint(
            "source_kind IN ('none','volunteered','workboard_ticket')",
            name="ck_training_source_kind",
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_training_lifetime"),
        sa.CheckConstraint(
            "phase IN ('preparing','practising','paused','review','closed')",
            name="ck_training_phase",
        ),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('stopped','expired')", name="ck_training_outcome"
        ),
        sa.CheckConstraint(
            "phase NOT IN ('practising','paused','review') OR started_at IS NOT NULL",
            name="ck_training_started",
        ),
    )
    op.create_index("ix_training_attempts_user_id", "training_attempts", ["user_id"])
    op.create_index(
        "ix_training_attempts_source_ticket_id", "training_attempts", ["source_ticket_id"]
    )
    op.create_index("ix_training_attempts_expires_at", "training_attempts", ["expires_at"])
    op.create_index(
        "uq_training_practising_owner",
        "training_attempts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("phase IN ('practising','paused')"),
    )
    op.create_table(
        "training_payloads",
        *_identity_columns(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_encrypted", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["id", "user_id"],
            ["training_attempts.id", "training_attempts.user_id"],
            ondelete="CASCADE",
            name="fk_training_payload_owner",
        ),
    )
    op.create_index("ix_training_payloads_user_id", "training_payloads", ["user_id"])
    op.create_table(
        "training_command_receipts",
        *_identity_columns(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("command_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation", sa.String(16), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("result_revision", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "command_id", name="uq_training_command_owner"),
        sa.CheckConstraint("result_revision > 0", name="ck_training_receipt_revision"),
    )
    op.create_index(
        "ix_training_command_receipts_user_id", "training_command_receipts", ["user_id"]
    )
    op.create_index(
        "ix_training_command_receipts_expires_at", "training_command_receipts", ["expires_at"]
    )
    op.create_index(
        "uq_training_creation_resource",
        "training_command_receipts",
        ["resource_id"],
        unique=True,
        postgresql_where=sa.text("operation = 'create'"),
    )


def downgrade() -> None:
    """Remove only this domain's preparations and receipts, child table first."""
    op.drop_table("training_payloads")
    op.drop_table("training_command_receipts")
    op.drop_table("training_attempts")
