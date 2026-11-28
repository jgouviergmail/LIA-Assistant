"""The inbox analysis' sweep: its reads indexed, and a read that left mails for the next.

Revision ID: efdbb59bbe2b
Revises: 4726c484585e
Create Date: 2026-11-24 15:00:00.000000

Three partial indexes, each the shape of one read of the executor: the rows of ONE mailbox whose
step is due (a sort or a brief, on a mail still in the inbox), by when they may be tried; the rows
whose mail left the inbox, by when, for the purge past the grace period; the people whose analysis
is on, for the sweep's pages. And one column, ``mail_analysis_preferences.more_to_read``: the last
read of the mailbox left new mails for the next one (its bound), so that read is due at once
rather than at the next poll — what « analyse my whole inbox » is read through. A new column
with a constant default: no row is rewritten. A downgrade drops the column and the indexes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "efdbb59bbe2b"
down_revision: str | None = "4726c484585e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mail_analysis_preferences",
        sa.Column("more_to_read", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_index(
        "ix_mail_analysis_items_due",
        "mail_analysis_items",
        ["user_id", "provider", "source_binding", "next_attempt_at"],
        postgresql_where=sa.text("status IN ('pending', 'sorted') AND left_at IS NULL"),
    )
    op.create_index(
        "ix_mail_analysis_items_left_at",
        "mail_analysis_items",
        ["left_at"],
        postgresql_where=sa.text("left_at IS NOT NULL"),
    )
    op.create_index(
        "ix_mail_analysis_preferences_enabled",
        "mail_analysis_preferences",
        ["user_id"],
        postgresql_where=sa.text("enabled"),
    )


def downgrade() -> None:
    op.drop_index("ix_mail_analysis_preferences_enabled", table_name="mail_analysis_preferences")
    op.drop_index("ix_mail_analysis_items_left_at", table_name="mail_analysis_items")
    op.drop_index("ix_mail_analysis_items_due", table_name="mail_analysis_items")
    op.drop_column("mail_analysis_preferences", "more_to_read")
