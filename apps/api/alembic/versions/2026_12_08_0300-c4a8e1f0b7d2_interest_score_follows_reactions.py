"""An interest's score follows the person's reactions (ADR-407).

Revision ID: c4a8e1f0b7d2
Revises: d720f0ec4fd3
Create Date: 2026-12-08 03:00:00.000000

Two things kept the score from meaning what a person reads in it (production,
2026-12-07):

- it decayed from the last mention in conversation alone, so an interest whose every
  notification got a thumbs-up still faded and was put to sleep (five in one week on
  one account). ``last_thumbs_up_at`` is the other sign of interest: the decay and the
  dormancy now read the later of the two. It is backfilled from the verdicts the audit
  trail kept — ``feedback_at``, or the notification's own date for a verdict older
  than that column (2026-09-03): the thumbs-up came at or after it;
- its two counts grew without bound, so a thumbs-down moved an interest liked sixty
  times from 99 % to 98 %. They are now a bounded memory. Rows above the bound are
  brought back under it here, in proportion, rather than at their next verdict — where
  a thumbs-up would have been seen to LOWER a score.

The bound is frozen at the value the code shipped with at this revision (20). An
instance that configures another one sees its rows follow at their next sign.

The downgrade drops the column and keeps the counts: a proportion does not say which
whole numbers it came from.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4a8e1f0b7d2"
down_revision: str | None = "d720f0ec4fd3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the ORM column carries the same comment.
_COMMENT = "Last thumbs-up on a notification about it; NULL when never liked."
#: ``INTEREST_EVIDENCE_CAP_DEFAULT`` at this revision, frozen (a migration is history).
_EVIDENCE_CAP = 20


def upgrade() -> None:
    """Add the second sign of interest, backfill it, and bound the counts."""
    op.add_column(
        "user_interests",
        sa.Column("last_thumbs_up_at", sa.DateTime(timezone=True), nullable=True, comment=_COMMENT),
    )
    op.execute(
        sa.text(
            "UPDATE user_interests AS i SET last_thumbs_up_at = liked.at "
            "FROM (SELECT interest_id, max(COALESCE(feedback_at, created_at)) AS at "
            "      FROM interest_notifications "
            "      WHERE user_feedback = 'thumbs_up' AND interest_id IS NOT NULL "
            "      GROUP BY interest_id) AS liked "
            "WHERE liked.interest_id = i.id"
        )
    )
    # The same rounding as ``feedback_policy.bounded_evidence`` (half up on the
    # positive side, the negative side takes the rest): both sides read the OLD row.
    # The bound is this module's own integer, written into the statement: one name
    # bound in an expression and in a comparison is two types to asyncpg (ADR-305).
    # Computed in bigint: a count typed by hand had no upper bound, and one absurd
    # row must not stop an instance's upgrade on an integer overflow.
    cap = int(_EVIDENCE_CAP)
    positive, negative = "positive_signals::bigint", "negative_signals::bigint"
    kept_positive = (
        f"LEAST({cap}, (2 * {positive} * {cap} + {positive} + {negative}) "
        f"/ (2 * ({positive} + {negative})))::integer"
    )
    op.execute(
        sa.text(
            f"UPDATE user_interests SET positive_signals = {kept_positive}, "
            f"negative_signals = {cap} - {kept_positive} "
            f"WHERE {positive} + {negative} > {cap}"
        )
    )


def downgrade() -> None:
    """Drop the second sign of interest and keep the counts (see the module docstring)."""
    op.drop_column("user_interests", "last_thumbs_up_at")
