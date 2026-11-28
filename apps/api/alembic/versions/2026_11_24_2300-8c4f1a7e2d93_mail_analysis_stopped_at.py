"""The inbox analysis: stopped by the person.

Revision ID: 8c4f1a7e2d93
Revises: 6b3e9d2a4f17
Create Date: 2026-11-24 23:00:00.000000

One column, ``mail_analysis_preferences.stopped_at``: when the person stopped the analysis under
way (a whole inbox, a complete re-analysis). A run then finishes the mails it holds and claims no
other until the person resumes it; the mailbox is still read, so the panel keeps following the
inbox. Nullable, no default: an analysis running is NULL, and no row is rewritten. A downgrade
drops the column — every analysis then runs.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8c4f1a7e2d93"
down_revision: str | None = "6b3e9d2a4f17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mail_analysis_preferences",
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("mail_analysis_preferences", "stopped_at")
