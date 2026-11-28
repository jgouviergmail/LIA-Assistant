"""Private Focus intervals, kept copies and content-free command receipts.

Revision ID: c8e52a7d901f
Revises: a7d43e9b6c12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c8e52a7d901f"
down_revision: str | None = "a7d43e9b6c12"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create owner-isolated records; no cascade ever targets a peer's interval."""
    op.create_table(
        "focus_intervals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("generation", sa.BigInteger(), nullable=False),
        sa.Column("phase", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(32)),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("resume_seconds", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("deadline_at", sa.DateTime(timezone=True)),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column(
            "ticket_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workboard_tickets.id", ondelete="SET NULL"),
        ),
        sa.Column("content_encrypted", sa.Text()),
        sa.Column("edits", sa.Integer(), nullable=False),
        sa.CheckConstraint("revision > 0 AND generation > 0", name="ck_focus_interval_revision"),
        sa.CheckConstraint("duration_seconds > 0 AND resume_seconds > 0", name="ck_focus_duration"),
        sa.CheckConstraint(
            "phase IN ('prepared','active','ended','stopped','discarded')", name="ck_focus_phase"
        ),
    )
    op.create_index("ix_focus_intervals_user_id", "focus_intervals", ["user_id"])
    op.create_index("ix_focus_intervals_expires_at", "focus_intervals", ["expires_at"])
    op.create_index(
        "uq_focus_unfinished_owner",
        "focus_intervals",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("phase IN ('prepared','active')"),
    )
    op.create_table(
        "focus_outcomes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "interval_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("focus_intervals.id", ondelete="SET NULL"),
            unique=True,
        ),
        sa.Column(
            "ticket_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workboard_tickets.id", ondelete="SET NULL"),
        ),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("content_encrypted", sa.Text(), nullable=False),
    )
    op.create_index("ix_focus_outcomes_user_id", "focus_outcomes", ["user_id"])
    op.create_table(
        "focus_command_receipts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("command_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation", sa.String(32), nullable=False),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("result_revision", sa.BigInteger(), nullable=False),
        sa.Column("result_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("grant_nonce", postgresql.UUID(as_uuid=True), unique=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_focus_command_receipts_user_id", "focus_command_receipts", ["user_id"])
    op.create_index(
        "ix_focus_command_receipts_expires_at", "focus_command_receipts", ["expires_at"]
    )
    op.create_index(
        "uq_focus_command_owner", "focus_command_receipts", ["user_id", "command_id"], unique=True
    )


def downgrade() -> None:
    """Remove only the private Focus records introduced by this revision."""
    op.drop_table("focus_command_receipts")
    op.drop_table("focus_outcomes")
    op.drop_table("focus_intervals")
