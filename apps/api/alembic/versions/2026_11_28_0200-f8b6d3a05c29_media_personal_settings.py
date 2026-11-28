"""A person's own Media settings: the alert's lead and hours, the reminder's lead, their genres.

Revision ID: f8b6d3a05c29
Revises: e7a5c2d94b18
Create Date: 2026-11-28 02:00:00.000000

The airing alert's lead and hours and the reminder's lead were the instance's alone; a person
now sets their own (owner, 2026-11-27). Each is NULL until they do: the instance's value then
applies, so nothing changes for anyone at the upgrade. Their preferred TV genres (the guide's
vocabulary) and cinema genres (TMDB ids) are lists, empty for everyone. The downgrade drops the
columns: the former code reads none.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f8b6d3a05c29"
down_revision: str | None = "e7a5c2d94b18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NULLABLE = (
    "airing_alert_lead_hours",
    "airing_alert_start_hour",
    "airing_alert_end_hour",
    "reminder_lead_minutes",
)
_LISTS = ("favorite_tv_genres", "favorite_cinema_genres")


def upgrade() -> None:
    """Add the person's own values, unset, and their genres, empty."""
    for name in _NULLABLE:
        op.add_column("media_preferences", sa.Column(name, sa.SmallInteger(), nullable=True))
    for name in _LISTS:
        op.add_column(
            "media_preferences",
            sa.Column(
                name,
                postgresql.JSONB(),
                server_default=sa.text("'[]'::jsonb"),
                nullable=False,
            ),
        )


def downgrade() -> None:
    """Drop the person's own values and their genres."""
    for name in (*_LISTS, *_NULLABLE):
        op.drop_column("media_preferences", name)
