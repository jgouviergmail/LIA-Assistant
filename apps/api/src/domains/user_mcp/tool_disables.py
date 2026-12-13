"""A tool of a person's MCP server that LIA must not use.

One row per (server, tool name): its presence means the person switched the tool off.
Unlike a « never ask » choice (``tool_choices``), a disablement is a RESTRICTION, so it is
never bound to the tool's declaration: a server that changes the tool's schema or
annotations keeps it off. A row for a tool the server no longer lists stays, inert, and
applies again if the name comes back. Never copied by an install or a share (a copy is a
new server, with no row here); removed with its server (``ondelete=CASCADE``).
"""

from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import MCP_TOOL_CHOICE_NAME_MAX_LENGTH
from src.infrastructure.database.models import BaseModel

#: Mirrored EXACTLY by the migration (the replay check compares the comments).
SERVER_COMMENT = "The server whose tool is switched off; the row leaves with it."
TOOL_COMMENT = "The tool's raw name, as the server lists it."


class UserMCPToolDisable(BaseModel):
    """One tool of one personal MCP server that the person switched off."""

    __tablename__ = "user_mcp_tool_disables"

    server_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_mcp_servers.id", ondelete="CASCADE"),
        nullable=False,
        comment=SERVER_COMMENT,
    )
    tool_name: Mapped[str] = mapped_column(
        String(MCP_TOOL_CHOICE_NAME_MAX_LENGTH),
        nullable=False,
        comment=TOOL_COMMENT,
    )

    __table_args__ = (
        UniqueConstraint("server_id", "tool_name", name="uq_user_mcp_tool_disables_server_tool"),
    )
