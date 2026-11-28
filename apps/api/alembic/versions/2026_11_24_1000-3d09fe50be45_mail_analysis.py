"""The inbox analysis: a person's switch, one row per mail of the inbox, their sender rules.

Revision ID: 3d09fe50be45
Revises: 0db2f7946a8e
Create Date: 2026-11-24 10:00:00.000000

Three tables, all owned by the person (``ON DELETE CASCADE``): the preferences (one row, created
at the first change: the switch, the first day covered, whether a document's text is read with its
mail, the state of the mailbox read and its claim), the rows (one per mail of ONE mailbox — its
provider and the account that read it — unique on that identity, so two sweeps never analyse a
mail twice; a claim is whole or absent; a row shown holds its header, a row removed or set aside
holds no words; a row whose mail is no longer found is marked left, not deleted), and the rules (one per sender, by a keyed digest of the address). Words rest
encrypted; the classification and its dates are plain. Enums are stored by value; the provider is
the connectors' vocabulary, left unconstrained so a connector type added later needs no migration.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "3d09fe50be45"
down_revision: str | None = "0db2f7946a8e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CATEGORIES = ("urgent", "action", "important", "information", "billing", "noise")


def _enum(name: str, values: Sequence[str]) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=16)


def _timestamps() -> list[sa.Column[object]]:
    """``TimestampMixin``: written by the application, no server default."""
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "mail_analysis_preferences",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("since_on", sa.Date(), nullable=True),
        sa.Column("whole_inbox", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "attachment_text_enabled", sa.Boolean(), server_default=sa.true(), nullable=False
        ),
        sa.Column("sync_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sync_claim_token", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("sync_claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sync_failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("sync_error_code", sa.String(length=64), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("sync_failures >= 0", name="ck_mail_analysis_preferences_failures"),
        sa.CheckConstraint(
            "(sync_claim_token IS NULL) = (sync_claimed_at IS NULL)",
            name="ck_mail_analysis_preferences_claim",
        ),
        sa.CheckConstraint(
            "NOT enabled OR since_on IS NOT NULL", name="ck_mail_analysis_preferences_start"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "mail_analysis_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("source_binding", sa.String(length=64), nullable=False),
        sa.Column("message_id", sa.Text(), nullable=False),
        sa.Column("thread_id", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sender_digest", sa.String(length=64), nullable=False),
        sa.Column("header_encrypted", sa.Text(), nullable=True),
        sa.Column(
            "status",
            _enum(
                "mail_analysis_item_status",
                ("pending", "sorted", "ready", "failed", "dismissed", "set_aside"),
            ),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("claim_token", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "nature",
            _enum("mail_analysis_item_nature", ("action", "billing", "information", "noise")),
            nullable=True,
        ),
        sa.Column(
            "priority",
            _enum("mail_analysis_item_priority", ("urgent", "important", "normal")),
            nullable=True,
        ),
        sa.Column("deadline_on", sa.Date(), nullable=True),
        sa.Column("event_on", sa.Date(), nullable=True),
        sa.Column("event_was_on", sa.Date(), nullable=True),
        sa.Column(
            "person_category",
            _enum("mail_analysis_item_person_category", _CATEGORIES),
            nullable=True,
        ),
        sa.Column("analysis_encrypted", sa.Text(), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("attempts >= 0", name="ck_mail_analysis_items_attempts"),
        sa.CheckConstraint(
            "(claim_token IS NULL) = (claimed_at IS NULL)", name="ck_mail_analysis_items_claim"
        ),
        sa.CheckConstraint(
            "(status IN ('dismissed', 'set_aside')) = (header_encrypted IS NULL)",
            name="ck_mail_analysis_items_header",
        ),
        sa.CheckConstraint(
            "status NOT IN ('dismissed', 'set_aside') OR analysis_encrypted IS NULL",
            name="ck_mail_analysis_items_wordless",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "provider",
            "source_binding",
            "message_id",
            name="uq_mail_analysis_items_message",
        ),
    )
    op.create_table(
        "mail_analysis_sender_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sender_digest", sa.String(length=64), nullable=False),
        sa.Column("sender_encrypted", sa.Text(), nullable=False),
        sa.Column(
            "category",
            _enum("mail_analysis_sender_rule_category", _CATEGORIES),
            nullable=False,
        ),
        *_timestamps(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "sender_digest", name="uq_mail_analysis_sender_rules_sender"
        ),
    )


def downgrade() -> None:
    op.drop_table("mail_analysis_sender_rules")
    op.drop_table("mail_analysis_items")
    op.drop_table("mail_analysis_preferences")
