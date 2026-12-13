"""A personal MCP server managed by a platform, on real PostgreSQL.

``managed_by``, ``managed_item`` and ``auth_type = 'managed'`` hold together (CHECKs): a
platform's server names its item and authenticates through the platform, and only a
platform's server does. One server per (account, platform, item) — a second connection of
one toolkit is refused by the database, not by a race — while unmanaged servers are
untouched by that index. Proven on the statements: a mocked session runs no CHECK.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.user_mcp.models import UserMCPAuthType, UserMCPServer
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration


async def _user(db: AsyncSession) -> UUID:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    return user.id


def _managed(user_id: UUID, item: str = "gmail", **over: object) -> UserMCPServer:
    values: dict[str, object] = {
        "user_id": user_id,
        "name": f"Composio {item}",
        "url": f"https://backend.composio.dev/tool_router/trs_{item}/mcp",
        "auth_type": UserMCPAuthType.MANAGED.value,
        "managed_by": "composio",
        "managed_item": item,
        "managed_state": {"session_id": f"trs_{item}"},
        **over,
    }
    return UserMCPServer(**values)


async def _refused(db: AsyncSession, server: UserMCPServer) -> None:
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(server)
            await db.flush()


async def test_a_platform_s_server_is_stored_whole(async_session: AsyncSession) -> None:
    user_id = await _user(async_session)
    async_session.add(_managed(user_id))
    await async_session.flush()


async def test_the_three_facts_hold_together(async_session: AsyncSession) -> None:
    user_id = await _user(async_session)

    await _refused(async_session, _managed(user_id, "a", managed_item=None))
    await _refused(async_session, _managed(user_id, "b", auth_type="api_key"))
    await _refused(async_session, _managed(user_id, "c", managed_by=None, managed_item=None))


async def test_one_server_per_account_platform_and_item(async_session: AsyncSession) -> None:
    user_id, other = await _user(async_session), await _user(async_session)
    async_session.add(_managed(user_id))
    await async_session.flush()

    await _refused(async_session, _managed(user_id, name="Composio gmail again"))
    async_session.add(_managed(other))
    await async_session.flush()


async def test_unmanaged_servers_are_untouched(async_session: AsyncSession) -> None:
    user_id = await _user(async_session)
    for index in range(2):
        async_session.add(
            UserMCPServer(
                user_id=user_id, name=f"Notes {index}", url="https://mcp.example.test/mcp"
            )
        )
    await async_session.flush()
