"""The tools a person switched off on their MCP servers.

Revision ID: c5bddc9e69db
Revises: b8f3c61d2e47
Create Date: 2026-12-09 03:00:00.000000

One row per (server, tool name): its presence means LIA must not use the tool. The table
starts empty: every tool stays usable, exactly as before. Rows leave with their server
(FK cascade). The downgrade drops the table — the switched-off tools come back on, and
nothing else is lost.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c5bddc9e69db"
down_revision: str | None = "b8f3c61d2e47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Mirrored EXACTLY by the model's ``comment=`` (the replay check compares them).
_SERVER_COMMENT = "The server whose tool is switched off; the row leaves with it."
_TOOL_COMMENT = "The tool's raw name, as the server lists it."


def upgrade() -> None:
    """Create the switched-off tools; no tool is switched off yet."""
    op.create_table(
        "user_mcp_tool_disables",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "server_id", postgresql.UUID(as_uuid=True), nullable=False, comment=_SERVER_COMMENT
        ),
        sa.Column("tool_name", sa.String(length=255), nullable=False, comment=_TOOL_COMMENT),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["server_id"], ["user_mcp_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "server_id", "tool_name", name="uq_user_mcp_tool_disables_server_tool"
        ),
    )


def downgrade() -> None:
    """Drop the switched-off tools: every tool comes back on."""
    op.drop_table("user_mcp_tool_disables")
