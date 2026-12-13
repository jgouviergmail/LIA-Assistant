"""The person's own words that dispensed one act from its card (ADR-418, C4).

Revision ID: f3c8a1d6b9e2
Revises: e1a7c3f9b2d4
Create Date: 2026-12-11 04:30:00.000000

``act_message_waivers`` keeps, for one draft, the words of the person's own message that
dispensed it from its confirmation card, so the register shows them beside the act (its
``approval_ref`` is the draft). The words rest Fernet-encrypted; one row per (account,
draft). The account's deletion purges them.

The downgrade drops the table: the former code reads no waiver, and every card asks.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3c8a1d6b9e2"
down_revision: str | None = "e1a7c3f9b2d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the ORM columns carry the same bounds.
_DRAFT_ID_MAX_CHARS = 64
_ACT_MAX_CHARS = 32


def upgrade() -> None:
    """Create the waivers table and its one-row-per-draft index."""
    op.create_table(
        "act_message_waivers",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id",
            sa.UUID(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            comment="The account whose message it was; purged with it.",
        ),
        sa.Column(
            "draft_id",
            sa.String(_DRAFT_ID_MAX_CHARS),
            nullable=False,
            comment="The draft the words answered: the register's approval_ref for its act.",
        ),
        sa.Column(
            "act",
            sa.String(_ACT_MAX_CHARS),
            nullable=False,
            comment="The act, as authority/acts.Act names it.",
        ),
        sa.Column(
            "passage_encrypted",
            sa.Text(),
            nullable=False,
            comment="The person's words that waived the card, Fernet-encrypted.",
        ),
    )
    op.create_index(
        "uq_act_message_waivers_draft",
        "act_message_waivers",
        ["user_id", "draft_id"],
        unique=True,
    )


def downgrade() -> None:
    """Drop the table: no waiver is read, every card asks."""
    op.drop_index("uq_act_message_waivers_draft", table_name="act_message_waivers")
    op.drop_table("act_message_waivers")
