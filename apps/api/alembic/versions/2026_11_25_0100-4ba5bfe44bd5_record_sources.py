"""The source of a record of the Tools: the mail it was created or changed from.

Revision ID: 4ba5bfe44bd5
Revises: 8c4f1a7e2d93
Create Date: 2026-11-25 01:00:00.000000

One table, ``record_sources`` (``workbench/source_models.py``): an event, a task or a reminder
created or changed from a mail, and that mail — its provider and the account that read it, its
id there, its ``Message-ID``, when it arrived, who wrote it and its subject encrypted. The
account and a reminder take their rows with them (CASCADE). A new table: no row is rewritten; a
downgrade drops it, and the badges with it.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "4ba5bfe44bd5"
down_revision: str | None = "8c4f1a7e2d93"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, values: Sequence[str]) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=16)


def upgrade() -> None:
    op.create_table(
        "record_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "record_kind", _enum("record_source_kind", ("event", "task", "reminder")), nullable=False
        ),
        sa.Column("record_container", sa.Text(), server_default="", nullable=False),
        sa.Column("record_id", sa.Text(), nullable=False),
        sa.Column("reminder_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("act", _enum("record_source_act", ("created", "modified")), nullable=False),
        sa.Column("mail_provider", sa.String(length=50), nullable=False),
        sa.Column("mail_binding", sa.String(length=64), nullable=False),
        sa.Column("mail_message_id", sa.Text(), nullable=False),
        sa.Column("mail_rfc_id", sa.Text(), nullable=True),
        sa.Column("mail_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mail_words_encrypted", sa.Text(), nullable=True),
        # ``TimestampMixin``: written by the application, no server default.
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(record_kind = 'reminder') = (reminder_id IS NOT NULL)",
            name="ck_record_sources_reminder",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reminder_id"], ["reminders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "record_kind",
            "record_container",
            "record_id",
            "mail_provider",
            "mail_binding",
            "mail_message_id",
            name="uq_record_sources_record_mail",
        ),
    )
    op.create_index(
        "ix_record_sources_record",
        "record_sources",
        ["user_id", "record_kind", "record_container", "record_id"],
    )
    op.create_index("ix_record_sources_reminder_id", "record_sources", ["reminder_id"])


def downgrade() -> None:
    op.drop_index("ix_record_sources_reminder_id", table_name="record_sources")
    op.drop_index("ix_record_sources_record", table_name="record_sources")
    op.drop_table("record_sources")
