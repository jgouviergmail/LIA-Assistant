"""A paused Focus session no longer blocks a new one: one open clock per account.

The owner rule of 2026-11-19: a session left paused stays paused and resumable,
and a new one may be prepared beside it. What stays unique is the OPEN clock: at
most one prepared or running session per account. Resuming a paused session
needs that clock free (`FocusService._require_free_clock`).

Revision ID: c5a8e2f71d34
Revises: b8f2d6c41e73
"""

import sqlalchemy as sa
from alembic import op

revision: str = "c5a8e2f71d34"
down_revision: str = "b8f2d6c41e73"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Keep one prepared or running interval per account; paused ones wait beside it."""
    op.drop_index("uq_focus_unfinished_owner", table_name="focus_intervals")
    op.create_index(
        "uq_focus_open_clock_owner",
        "focus_intervals",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("phase IN ('prepared','active')"),
    )


def downgrade() -> None:
    """Refuse to discard waiting work: an account holding two unfinished sessions settles one first."""
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM focus_intervals "
            "WHERE phase IN ('prepared','active','paused') "
            "GROUP BY user_id HAVING count(*) > 1)"
        )
    ):
        raise RuntimeError("focus_waiting_intervals_require_settlement_before_downgrade")
    op.drop_index("uq_focus_open_clock_owner", table_name="focus_intervals")
    op.create_index(
        "uq_focus_unfinished_owner",
        "focus_intervals",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("phase IN ('prepared','active','paused')"),
    )
