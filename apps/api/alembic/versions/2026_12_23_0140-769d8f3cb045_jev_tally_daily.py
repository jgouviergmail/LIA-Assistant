"""What a JEV usage counts of its own work, a day at a time (ADR-374 amendment 2026-12-23).

Revision ID: 769d8f3cb045
Revises: 74b41eebf34f
Create Date: 2026-12-23 01:40:00.000000

A fifth instance-wide counter beside the four of ``c2b92b47d7f5`` and ``16a8d8aae1a9``:
``jev_tally_daily`` keeps, per UTC day, the sums a usage's registry entry declares
(``JevUsageSpec.tallies``) — for the memory selection, the facts it added to a turn, the
passing facts whose fading it put off, and the turns where its additions alone fired the
emotional safety directive. The outcomes say how an operation ended; these say what the
operations did, which until now lived only in a log line kept for days.

Decided by the owner on 2026-12-23: a usage is switched on directly and analysed after the
fact, instead of observed beforehand — so what the analysis needs is kept durably from the
first operation. The table starts empty and is written only by the sorted UPSERT of
``JevStatisticsRepository.upsert``. It holds a usage, a declared name and a sum: never user
content, never a user id.

The downgrade drops the table: the sums are lost, and nothing else.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "769d8f3cb045"
down_revision: str | None = "74b41eebf34f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Mirrored EXACTLY by the model's ``comment=`` (the replay check compares them).
_USAGE = "The JEV usage (JevUsage value) the row counts for."
_DAY = "The UTC day the counted events happened on."
_TALLY = "What the usage counts of its own work: a name its registry entry declares."
_COUNT = "The sum of what was counted under this name that day, across workers."


def upgrade() -> None:
    """Create the counter, empty."""
    op.create_table(
        "jev_tally_daily",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day", sa.Date(), nullable=False, comment=_DAY),
        sa.Column("usage", sa.String(length=50), nullable=False, comment=_USAGE),
        sa.Column("tally", sa.String(length=40), nullable=False, comment=_TALLY),
        sa.Column("count", sa.Integer(), nullable=False, comment=_COUNT),
        sa.CheckConstraint("count > 0", name="ck_jev_tally_daily_count"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("day", "usage", "tally", name="uq_jev_tally_daily_key"),
    )


def downgrade() -> None:
    """Drop the counter."""
    op.drop_table("jev_tally_daily")
