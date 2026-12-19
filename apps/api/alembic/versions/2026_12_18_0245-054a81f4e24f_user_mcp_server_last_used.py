"""A personal MCP server records when LIA last used it (owner request 2026-12-18).

The list of servers sorts by « last used »: when LIA last called one of the server's tools and
the server answered. Nothing recorded it: ``last_connected_at`` is the last READ of the server's
catalogue (a connection test, a discovery), never a call. ``last_used_at`` is nullable — a
server not used since the column exists says so, and sorts last. It is stamped after the call,
in a transaction of its own (``domains/user_mcp/use_stamp.py``).

The downgrade drops the column: nothing but the list reads it.

Revision ID: 054a81f4e24f
Revises: 5c1d8e3a7b29
Create Date: 2026-12-18 02:45:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "054a81f4e24f"
down_revision: str | None = "5c1d8e3a7b29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "user_mcp_servers"


def upgrade() -> None:
    """Add the instant LIA last called one of the server's tools."""
    op.add_column(_TABLE, sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Drop it: the list falls back to its other orders."""
    op.drop_column(_TABLE, "last_used_at")
