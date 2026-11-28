"""Keep administrative policy transitions distinguishable after an off/on cycle.

Revision ID: a7d43e9b6c12
Revises: 6a1f3c9e2b7d
Create Date: 2026-11-16 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7d43e9b6c12"
down_revision: str | None = "6a1f3c9e2b7d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Give existing rows a baseline; missing keys remain implicit revision zero."""
    op.add_column(
        "system_settings",
        sa.Column("revision", sa.BigInteger(), server_default="1", nullable=False),
    )
    op.create_check_constraint(
        "ck_system_settings_revision_positive", "system_settings", "revision > 0"
    )


def downgrade() -> None:
    """Remove the revision contract; callers must be rolled back with this schema."""
    op.drop_constraint("ck_system_settings_revision_positive", "system_settings", type_="check")
    op.drop_column("system_settings", "revision")
