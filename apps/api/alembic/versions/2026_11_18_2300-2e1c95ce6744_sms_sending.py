"""SMS sending: the archive holds both directions, each sent SMS has its hand-off.

A sent SMS is an ``out`` row of ``sms_messages`` without an ingestion receipt; its hand-off to
the iPhone (a self-addressed command e-mail) lives in ``sms_outgoing``; the person's explicit
activation and the code the iPhone checks live in ``sms_sending_settings``. Existing rows are
received ones (``direction = 'in'``), so nothing is backfilled beyond the column default.

Revision ID: 2e1c95ce6744
Revises: a3c7e5f91b24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "2e1c95ce6744"
down_revision = "a3c7e5f91b24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sms_messages",
        sa.Column("direction", sa.String(8), nullable=False, server_default=sa.text("'in'")),
    )
    op.alter_column("sms_messages", "receipt_id", existing_type=postgresql.UUID(), nullable=True)
    op.create_check_constraint(
        "ck_sms_messages_direction", "sms_messages", "direction IN ('in', 'out')"
    )
    op.create_check_constraint(
        "ck_sms_messages_receipt_by_direction",
        "sms_messages",
        "(direction = 'in' AND receipt_id IS NOT NULL) "
        "OR (direction = 'out' AND receipt_id IS NULL)",
    )
    op.drop_index("ix_sms_unmentioned", table_name="sms_messages")
    op.create_index(
        "ix_sms_unmentioned",
        "sms_messages",
        ["user_id", "received_at", "id"],
        postgresql_where=sa.text("proactive_mentioned_at IS NULL AND direction = 'in'"),
    )
    op.create_table(
        "sms_outgoing",
        sa.Column("user_id", postgresql.UUID(), nullable=False),
        sa.Column("message_id", postgresql.UUID(), nullable=False),
        sa.Column("submission_id", postgresql.UUID(), nullable=False),
        sa.Column("idempotency_key", postgresql.UUID(), nullable=False),
        sa.Column("author", sa.String(16), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("attempt_token", postgresql.UUID(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_code", sa.String(48), nullable=True),
        sa.Column("in_reply_to_id", postgresql.UUID(), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", postgresql.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["user_id", "message_id"],
            ["sms_messages.user_id", "sms_messages.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["in_reply_to_id"], ["sms_messages.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("message_id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_sms_outgoing_idempotency"),
        sa.CheckConstraint("author IN ('person', 'assistant')", name="ck_sms_outgoing_author"),
        sa.CheckConstraint(
            "state IN ('queued', 'sending', 'emailed', 'failed', 'unknown')",
            name="ck_sms_outgoing_state",
        ),
    )
    op.create_index("ix_sms_outgoing_owner_created", "sms_outgoing", ["user_id", "created_at"])
    op.create_table(
        "sms_sending_settings",
        sa.Column("user_id", postgresql.UUID(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("code_encrypted", sa.Text(), nullable=True),
        sa.Column("code_rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("destination_digest", sa.String(64), nullable=True),
        sa.Column("id", postgresql.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("sms_sending_settings")
    op.drop_index("ix_sms_outgoing_owner_created", table_name="sms_outgoing")
    op.drop_table("sms_outgoing")
    # Sent SMS cannot survive as received ones: they carry no receipt.
    op.execute("DELETE FROM sms_messages WHERE direction = 'out'")
    op.drop_index("ix_sms_unmentioned", table_name="sms_messages")
    op.create_index(
        "ix_sms_unmentioned",
        "sms_messages",
        ["user_id", "received_at", "id"],
        postgresql_where=sa.text("proactive_mentioned_at IS NULL"),
    )
    op.drop_constraint("ck_sms_messages_receipt_by_direction", "sms_messages", type_="check")
    op.drop_constraint("ck_sms_messages_direction", "sms_messages", type_="check")
    op.alter_column("sms_messages", "receipt_id", existing_type=postgresql.UUID(), nullable=False)
    op.drop_column("sms_messages", "direction")
