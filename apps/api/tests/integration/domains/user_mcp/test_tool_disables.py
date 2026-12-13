"""Per-tool enablement on real PostgreSQL.

A disabled tool is one row per (server, tool): disabling twice keeps one row, enabling a
tool that was never disabled changes nothing, and the rows leave with their server (FK
cascade). Proven on the statements themselves: a mocked session never executes the
conflict clause or the cascade.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.tool_disable_repository import UserMCPToolDisableRepository
from src.domains.user_mcp.tool_disables import UserMCPToolDisable
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration


async def _server(db: AsyncSession, name: str = "Notes") -> UUID:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    server = UserMCPServer(user_id=user.id, name=name, url="https://mcp.example.test/mcp")
    db.add(server)
    await db.flush()
    return server.id


async def test_disabling_twice_keeps_one_row_and_enabling_restores(
    async_session: AsyncSession,
) -> None:
    server_id = await _server(async_session)
    repo = UserMCPToolDisableRepository(async_session)

    await repo.disable(server_id, "delete_note")
    await repo.disable(server_id, "delete_note")
    await repo.disable(server_id, "send_note")
    rows = await async_session.scalar(
        select(func.count())
        .select_from(UserMCPToolDisable)
        .where(UserMCPToolDisable.server_id == server_id)
    )
    assert rows == 2

    await repo.enable(server_id, "send_note")
    await repo.enable(server_id, "never_disabled")

    assert await repo.disabled_for([server_id]) == {server_id: frozenset({"delete_note"})}


async def test_disabled_tools_are_read_per_server_and_leave_with_their_server(
    async_session: AsyncSession,
) -> None:
    kept, deleted = await _server(async_session, "Kept"), await _server(async_session, "Gone")
    repo = UserMCPToolDisableRepository(async_session)
    await repo.disable(kept, "a")
    await repo.disable(deleted, "a")

    await async_session.execute(
        text("DELETE FROM user_mcp_servers WHERE id = :id"), {"id": deleted}
    )

    assert await repo.disabled_for([kept, deleted]) == {kept: frozenset({"a"})}
    assert await repo.disabled_for([]) == {}
