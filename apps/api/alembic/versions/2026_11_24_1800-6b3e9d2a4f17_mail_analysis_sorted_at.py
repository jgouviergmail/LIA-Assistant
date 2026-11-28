"""The inbox analysis: when each mail was analysed.

Revision ID: 6b3e9d2a4f17
Revises: efdbb59bbe2b
Create Date: 2026-11-24 18:00:00.000000

One column, ``mail_analysis_items.sorted_at``: the instant a mail's sort was written, once (a later
brief keeps it). The panel says how many mails the person's analysis analysed since their day
began, beside what it cost them — a count read on the rows, exact, where counting the billed
calls would count a retried sort twice. Nullable, no default: no row is rewritten, and a row
analysed before the column existed is simply not counted in a day it was not analysed in. A
downgrade drops the column.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6b3e9d2a4f17"
down_revision: str | None = "efdbb59bbe2b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mail_analysis_items",
        sa.Column("sorted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("mail_analysis_items", "sorted_at")
