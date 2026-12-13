"""A personal MCP server's product icon, in a table of its own.

Revision ID: 947074d97c85
Revises: c5bddc9e69db
Create Date: 2026-12-09 04:00:00.000000

Apart from ``user_mcp_servers`` because the chat's confirmations sign every column of a
server's row: an icon arriving between a proposal and its confirmation must not read as
« the server changed ». One row per server, naming the address it was looked up for by a
digest (never the address, which may carry a key); ``icon`` is a WebP data URI the server
re-encoded, held to that shape and size by a CHECK. No server has a row yet: the page
asks once per server. The downgrade drops the table — the icons go, nothing else.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "947074d97c85"
down_revision: str | None = "c5bddc9e69db"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Mirrored EXACTLY by ``src/domains/user_mcp/server_icons.py`` (the replay check compares).
_SERVER_COMMENT = "The server this icon is for; the row leaves with it."
_ADDRESS_COMMENT = "SHA-256 of the address looked up; another address makes the row stale."
_ICON_COMMENT = "The product's icon as a re-encoded WebP data URI; NULL: none found."
_LOOKED_UP_COMMENT = "When the lookup was claimed: one lookup per address and per retry delay."
_ICON_SHAPE = (
    "icon IS NULL OR (icon LIKE 'data:image/webp;base64,%' AND char_length(icon) <= 32768)"
)


def upgrade() -> None:
    """Create the icons table; no server has an icon yet."""
    op.create_table(
        "user_mcp_server_icons",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "server_id", postgresql.UUID(as_uuid=True), nullable=False, comment=_SERVER_COMMENT
        ),
        sa.Column(
            "address_digest", sa.String(length=64), nullable=False, comment=_ADDRESS_COMMENT
        ),
        sa.Column("icon", sa.Text(), nullable=True, comment=_ICON_COMMENT),
        sa.Column(
            "looked_up_at", sa.DateTime(timezone=True), nullable=False, comment=_LOOKED_UP_COMMENT
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["server_id"], ["user_mcp_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("server_id", name="uq_user_mcp_server_icons_server"),
        sa.CheckConstraint(_ICON_SHAPE, name="ck_user_mcp_server_icons_shape"),
    )


def downgrade() -> None:
    """Drop the icons table: every server draws its default icon again."""
    op.drop_table("user_mcp_server_icons")
