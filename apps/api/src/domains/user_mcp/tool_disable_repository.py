"""Reads and writes of the tools a person switched off on their MCP servers.

A disablement is written one tool at a time and its (server, tool) unique constraint is
its identity: disabling an already-disabled tool inserts nothing and enabling a tool that
was never disabled deletes nothing, so two tabs never race into an error. Reads serve
every server of a run, or of one listing, in one statement.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.user_mcp.tool_disables import UserMCPToolDisable


class UserMCPToolDisableRepository(BaseRepository[UserMCPToolDisable]):
    """The switched-off tools of the person's servers."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, UserMCPToolDisable)

    async def disabled_for(self, server_ids: Sequence[UUID]) -> dict[UUID, frozenset[str]]:
        """Every switched-off tool of these servers, by server.

        Args:
            server_ids: The servers of a run, or of one listing.

        Returns:
            The switched-off tool names; a server with none is absent.
        """
        if not server_ids:
            return {}
        statement = select(UserMCPToolDisable.server_id, UserMCPToolDisable.tool_name).where(
            UserMCPToolDisable.server_id.in_(server_ids)
        )
        disabled: dict[UUID, set[str]] = {}
        for server_id, tool_name in (await self.db.execute(statement)).all():
            disabled.setdefault(server_id, set()).add(tool_name)
        return {server_id: frozenset(names) for server_id, names in disabled.items()}

    async def disable(self, server_id: UUID, tool_name: str) -> None:
        """Switch one tool off; a tool already off stays off.

        Args:
            server_id: The server, already checked as the person's.
            tool_name: The tool's raw name.
        """
        await self.db.execute(
            pg_insert(UserMCPToolDisable)
            .values(server_id=server_id, tool_name=tool_name)
            .on_conflict_do_nothing(constraint="uq_user_mcp_tool_disables_server_tool")
        )

    async def enable(self, server_id: UUID, tool_name: str) -> None:
        """Switch one tool back on; a tool never switched off is left as it is.

        Args:
            server_id: The server, already checked as the person's.
            tool_name: The tool's raw name.
        """
        await self.db.execute(
            delete(UserMCPToolDisable).where(
                UserMCPToolDisable.server_id == server_id,
                UserMCPToolDisable.tool_name == tool_name,
            )
        )
