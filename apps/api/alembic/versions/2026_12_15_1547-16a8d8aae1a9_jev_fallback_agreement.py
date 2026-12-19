"""JEV's fourth daily counter: an unapplied answer beside the existing decision (ADR-374).

The judgement statistics say how many answers a threshold would let through. They cannot
say whether those answers would have been right. Where an existing processing decides once
JEV hands a decision back (a gate refused the answer, or another answer or another gate of
the same call held the whole call back), that decision is now filed beside the answer JEV
gave, in the bucket of the gate's own judgement: an administrator reads, at a threshold,
how many of the answers it would let through the existing processing confirmed.

One instance-wide table, one row per natural key and UTC day, written only by the sorted
UPSERT of ``JevStatisticsRepository.upsert``; no account, no content. It starts empty:
nothing was compared before this revision. The downgrade drops it — the counts are lost,
and so is nothing else.

Revision ID: 16a8d8aae1a9
Revises: 379b36849bad
Create Date: 2026-12-15 15:47:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "16a8d8aae1a9"
down_revision: str | None = "379b36849bad"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Mirrored EXACTLY by the model's ``comment=`` (the replay check compares them).
_DAY = "The UTC day the counted events happened on."
_USAGE = "The JEV usage (JevUsage value) the row counts for."
_GATE = "The gate key within its usage (jev_gates.py)."
_BUCKET = (
    "jev_gates.judgement_bucket: floor(score x 100) for a confidence, "
    "ceil(min(p, 1 - p) x 100) for a margin."
)
_AGREED = "Whether the existing processing decided what the unapplied answer would have applied."
_COUNT = "How many events this key counted that day, summed across workers."


def upgrade() -> None:
    """Create the counter, empty."""
    op.create_table(
        "jev_fallback_agreement_daily",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day", sa.Date(), nullable=False, comment=_DAY),
        sa.Column("usage", sa.String(length=50), nullable=False, comment=_USAGE),
        sa.Column("gate_key", sa.String(length=40), nullable=False, comment=_GATE),
        sa.Column("bucket", sa.SmallInteger(), nullable=False, comment=_BUCKET),
        sa.Column("agreed", sa.Boolean(), nullable=False, comment=_AGREED),
        sa.Column("count", sa.Integer(), nullable=False, comment=_COUNT),
        sa.CheckConstraint(
            "bucket BETWEEN 0 AND 100", name="ck_jev_fallback_agreement_daily_bucket"
        ),
        sa.CheckConstraint("count > 0", name="ck_jev_fallback_agreement_daily_count"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "day",
            "usage",
            "gate_key",
            "bucket",
            "agreed",
            name="uq_jev_fallback_agreement_daily_key",
        ),
    )


def downgrade() -> None:
    """Drop the counter."""
    op.drop_table("jev_fallback_agreement_daily")
