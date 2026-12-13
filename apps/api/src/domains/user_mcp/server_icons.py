"""A personal MCP server's product icon, apart from the server's own row.

One row per server. Apart because the chat's confirmations sign every column of the
server's row (``personal_state``): an icon found between a proposal and its confirmation
must not read as « the server changed ». The row names the address it was looked up for
by a digest — never the address itself, which may carry a key in its path or query — so
an address change makes it stale without touching the server's update path. ``icon`` is a
WebP the server re-encoded, as a data URI, held to that shape by a CHECK; NULL: nothing
found (looked up again after ``MCP_SERVER_ICON_RETRY_DAYS``). Removed with its server.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import MCP_SERVER_ICON_MAX_CHARS
from src.infrastructure.database.models import BaseModel

#: Mirrored EXACTLY by the migration (the replay check compares the comments).
SERVER_COMMENT = "The server this icon is for; the row leaves with it."
ADDRESS_COMMENT = "SHA-256 of the address looked up; another address makes the row stale."
ICON_COMMENT = "The product's icon as a re-encoded WebP data URI; NULL: none found."
LOOKED_UP_COMMENT = "When the lookup was claimed: one lookup per address and per retry delay."
#: The CHECK the migration creates, character for character.
ICON_SHAPE = (
    "icon IS NULL OR (icon LIKE 'data:image/webp;base64,%' "
    f"AND char_length(icon) <= {MCP_SERVER_ICON_MAX_CHARS})"
)


class UserMCPServerIcon(BaseModel):
    """The icon found for one personal MCP server at one address."""

    __tablename__ = "user_mcp_server_icons"

    server_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_mcp_servers.id", ondelete="CASCADE"),
        nullable=False,
        comment=SERVER_COMMENT,
    )
    address_digest: Mapped[str] = mapped_column(String(64), nullable=False, comment=ADDRESS_COMMENT)
    icon: Mapped[str | None] = mapped_column(Text, nullable=True, comment=ICON_COMMENT)
    looked_up_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, comment=LOOKED_UP_COMMENT
    )

    __table_args__ = (
        UniqueConstraint("server_id", name="uq_user_mcp_server_icons_server"),
        CheckConstraint(ICON_SHAPE, name="ck_user_mcp_server_icons_shape"),
    )
