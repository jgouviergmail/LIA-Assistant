"""Add administrator overrides for the Writing input budget and framing margin.

Revision ID: 0db2f7946a8e
Revises: 7e5c21abe904
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0db2f7946a8e"
down_revision = "7e5c21abe904"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Existing rows inherit both deployment defaults."""
    op.add_column("llm_config_overrides", sa.Column("writing_input_tokens", sa.Integer()))
    op.add_column("llm_config_overrides", sa.Column("writing_framing_tokens", sa.Integer()))


def downgrade() -> None:
    """Remove the two new overrides."""
    op.drop_column("llm_config_overrides", "writing_framing_tokens")
    op.drop_column("llm_config_overrides", "writing_input_tokens")
