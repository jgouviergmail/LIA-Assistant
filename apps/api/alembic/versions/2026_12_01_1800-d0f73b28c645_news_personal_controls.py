"""Preserve legacy defaults while allowing each account to own its News policy.

Revision ID: d0f73b28c645
Revises: c9e62a17b534
"""

from alembic import op
import sqlalchemy as sa

revision: str = "d0f73b28c645"
down_revision: str | None = "c9e62a17b534"
branch_labels: str | None = None
depends_on: str | None = None

_COUNTS = ("topics_max", "retention_days", "tombstone_days", "sweep_seconds")


def upgrade() -> None:
    """NULL inherits deployment defaults; no existing account choice is overwritten."""
    op.add_column(
        "news_preferences", sa.Column("last_sweep_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index("ix_news_preferences_last_sweep_at", "news_preferences", ["last_sweep_at"])
    for name in _COUNTS:
        op.add_column("news_preferences", sa.Column(name, sa.Integer(), nullable=True))
        op.create_check_constraint(
            f"ck_news_preferences_{name}", "news_preferences", f"{name} IS NULL OR {name} > 0"
        )
    op.add_column(
        "news_preferences", sa.Column("account_daily_eur", sa.Numeric(20, 10), nullable=True)
    )
    op.create_check_constraint(
        "ck_news_preferences_account_daily_eur",
        "news_preferences",
        "account_daily_eur IS NULL OR account_daily_eur >= 0",
    )


def downgrade() -> None:
    """Remove only these overrides; the former global defaults become authoritative again."""
    op.drop_index("ix_news_preferences_last_sweep_at", table_name="news_preferences")
    op.drop_column("news_preferences", "last_sweep_at")
    for name in (*_COUNTS, "account_daily_eur"):
        op.drop_constraint(f"ck_news_preferences_{name}", "news_preferences", type_="check")
        op.drop_column("news_preferences", name)
