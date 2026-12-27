"""The ledger of LIA's own mailbox (spec 2026-12-23).

Revision ID: 4ad8d080417d
Revises: 53508c84d3c1
Create Date: 2026-12-23 17:30:00.000000

A person connects a Gmail account they created for LIA. They write to it and LIA answers;
LIA writes to them from it; everything else that arrives is moved to its trash. Two
tables keep what happened, and neither holds a word of an e-mail — no address, no
subject, no body:

- ``lia_mailbox_messages``: one row per e-mail that arrived, and what became of it. An
  e-mail of the person's is claimed by ONE worker before its turn runs (an owner token,
  the worker's boot, whether the server attested that boot alive) and settled by that
  claim alone; anything else is set aside as it is recorded, with the reason.
- ``lia_mailbox_sent``: one row per e-mail LIA sent, written BEFORE it leaves and closed
  from the provider's explicit result. The identifier it left under is what a reply
  names; a question says when it was answered.

Both leave with the account (``ON DELETE CASCADE``). ``answers_sent_id`` is unbound by
``SET NULL`` and no constraint names it: a foreign-key action and a ``CHECK`` on the same
row would refuse each other (ADR-276).

The downgrade drops both tables: the record of what was exchanged is lost, the e-mails
themselves stay in the mailbox.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "4ad8d080417d"
down_revision: str | None = "53508c84d3c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, values: Sequence[str]) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=16)


def upgrade() -> None:
    """Create the two tables, empty."""
    op.create_table(
        "lia_mailbox_sent",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "kind",
            _enum(
                "lia_mailbox_sent_kind", ("answer", "question", "notification", "tool", "notice")
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            _enum("lia_mailbox_sent_status", ("claimed", "sent", "failed", "unknown")),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=64), nullable=True),
        sa.Column("rfc_message_id", sa.Text(), nullable=False),
        sa.Column("gmail_message_id", sa.String(length=64), nullable=True),
        sa.Column("gmail_thread_id", sa.String(length=64), nullable=True),
        sa.Column("run_id", sa.String(length=255), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("question_settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'sent') = (sent_at IS NOT NULL)", name="ck_lia_mailbox_sent_at"
        ),
        sa.CheckConstraint(
            "question_settled_at IS NULL OR kind = 'question'",
            name="ck_lia_mailbox_sent_question",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_lia_mailbox_sent_named", "lia_mailbox_sent", ["user_id", "rfc_message_id"])
    op.create_index("ix_lia_mailbox_sent_recent", "lia_mailbox_sent", ["user_id", "created_at"])

    op.create_table(
        "lia_mailbox_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("gmail_message_id", sa.String(length=64), nullable=False),
        sa.Column("gmail_thread_id", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            _enum(
                "lia_mailbox_message_status",
                ("pending", "running", "answered", "asked", "refused", "failed", "discarded"),
            ),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=64), nullable=True),
        sa.Column("run_id", sa.String(length=255), nullable=True),
        sa.Column("claim_token", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("worker_boot_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("liveness_attested", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trashed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("answers_sent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'running') = (claim_token IS NOT NULL)",
            name="ck_lia_mailbox_messages_running",
        ),
        sa.CheckConstraint(
            "(claim_token IS NULL) = (claimed_at IS NULL)"
            " AND (claim_token IS NULL) = (worker_boot_id IS NULL)"
            " AND (claim_token IS NOT NULL OR NOT liveness_attested)",
            name="ck_lia_mailbox_messages_claim",
        ),
        sa.CheckConstraint(
            "(status IN ('pending', 'running')) = (settled_at IS NULL)",
            name="ck_lia_mailbox_messages_settled",
        ),
        sa.CheckConstraint(
            "trashed_at IS NULL OR status = 'discarded'", name="ck_lia_mailbox_messages_trashed"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["answers_sent_id"], ["lia_mailbox_sent.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "gmail_message_id", name="uq_lia_mailbox_messages_message"),
    )
    op.create_index(
        "ix_lia_mailbox_messages_pending",
        "lia_mailbox_messages",
        ["user_id", "received_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "ix_lia_mailbox_messages_running",
        "lia_mailbox_messages",
        ["worker_boot_id"],
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_index(
        "ix_lia_mailbox_messages_untrashed",
        "lia_mailbox_messages",
        ["user_id"],
        postgresql_where=sa.text("status = 'discarded' AND trashed_at IS NULL"),
    )
    op.create_index(
        "ix_lia_mailbox_messages_answers_sent_id", "lia_mailbox_messages", ["answers_sent_id"]
    )


def downgrade() -> None:
    """Drop the two tables, the one that names the other first."""
    op.drop_index("ix_lia_mailbox_messages_answers_sent_id", table_name="lia_mailbox_messages")
    op.drop_index("ix_lia_mailbox_messages_untrashed", table_name="lia_mailbox_messages")
    op.drop_index("ix_lia_mailbox_messages_running", table_name="lia_mailbox_messages")
    op.drop_index("ix_lia_mailbox_messages_pending", table_name="lia_mailbox_messages")
    op.drop_table("lia_mailbox_messages")
    op.drop_index("ix_lia_mailbox_sent_recent", table_name="lia_mailbox_sent")
    op.drop_index("ix_lia_mailbox_sent_named", table_name="lia_mailbox_sent")
    op.drop_table("lia_mailbox_sent")
