"""Keep an interrupted Focus interval unfinished with its exact remaining time.

Revision ID: 0b6a17f2c4d8
Revises: f14db9ea8c62
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0b6a17f2c4d8"
down_revision: str = "f14db9ea8c62"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add pause timing and preserve one unfinished interval per account."""
    op.add_column("focus_intervals", sa.Column("paused_at", sa.DateTime(timezone=True)))
    op.drop_constraint("ck_focus_phase", "focus_intervals", type_="check")
    op.create_check_constraint(
        "ck_focus_phase",
        "focus_intervals",
        "phase IN ('prepared','active','paused','ended','stopped','discarded')",
    )
    op.create_check_constraint(
        "ck_focus_pause",
        "focus_intervals",
        "(phase = 'paused' AND paused_at IS NOT NULL AND deadline_at IS NOT NULL "
        "AND deadline_at > paused_at AND started_at IS NOT NULL AND ended_at IS NULL) OR "
        "(phase <> 'paused' AND paused_at IS NULL)",
    )
    op.drop_index("uq_focus_unfinished_owner", table_name="focus_intervals")
    op.create_index(
        "uq_focus_unfinished_owner",
        "focus_intervals",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("phase IN ('prepared','active','paused')"),
    )


def downgrade() -> None:
    """Refuse to discard paused work; the operator must settle it before rollback."""
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM focus_intervals WHERE phase = 'paused')")
    ):
        raise RuntimeError("focus_paused_intervals_require_settlement_before_downgrade")
    op.drop_index("uq_focus_unfinished_owner", table_name="focus_intervals")
    op.create_index(
        "uq_focus_unfinished_owner",
        "focus_intervals",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("phase IN ('prepared','active')"),
    )
    op.drop_constraint("ck_focus_pause", "focus_intervals", type_="check")
    op.drop_constraint("ck_focus_phase", "focus_intervals", type_="check")
    op.create_check_constraint(
        "ck_focus_phase",
        "focus_intervals",
        "phase IN ('prepared','active','ended','stopped','discarded')",
    )
    op.drop_column("focus_intervals", "paused_at")
