"""The airing alert of a kept film: the person's opt-in (Media, lot I).

Revision ID: e7a5c2d94b18
Revises: d4b82e6f1a37
Create Date: 2026-11-27 12:00:00.000000

``media_preferences.airing_alerts``: off for everyone, read by the scheduler leader's sweep and
changed in the person's settings. ``media_watchlist.alerted_airing_at``, the start of the last
airing announced, already exists (lot G reserved it). The downgrade drops the column: the former
code reads none.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e7a5c2d94b18"
down_revision: str | None = "d4b82e6f1a37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the opt-in, off for everyone."""
    op.add_column(
        "media_preferences",
        sa.Column("airing_alerts", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    """Drop the opt-in."""
    op.drop_column("media_preferences", "airing_alerts")
