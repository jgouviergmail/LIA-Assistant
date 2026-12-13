"""The persisted vector envelope is deferred by every row read and read alone (ADR-283 amendments).

Real PostgreSQL: a deferred column on a row read in a session already closed
raises when touched, so the deferral and the dedicated read are proven on the
statements themselves, not on a mocked session. The column is deferred by the
MODEL (2026-12-13): the settings list used to load every envelope of the
account — 187 MB of JSON for one production account, 4.15 s on average per list.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.effects.digest import row_state_digest
from src.domains.user_mcp.models import UserMCPServer, UserMCPServerStatus
from src.domains.user_mcp.repository import UserMCPServerRepository
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

ENVELOPE: dict[str, Any] = {
    "embedding_model": "model:4",
    "tools": {"hub_search": {"description": [0.1, 0.2, 0.3, 0.4], "keywords": []}},
    "catalogue_fingerprint": "abc",
}


async def _server(db: AsyncSession, envelope: dict[str, Any] | None) -> tuple[UUID, UUID]:
    """One active server of a fresh account; returns ``(server id, user id)`` before any expiry."""
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    server = UserMCPServer(
        user_id=user.id,
        name="Hub",
        url="https://mcp.example.test/sse",
        tool_embeddings_cache=envelope,
    )
    db.add(server)
    await db.flush()
    return server.id, user.id


async def test_the_listing_does_not_load_the_envelope(async_session: AsyncSession) -> None:
    server_id, user_id = await _server(async_session, ENVELOPE)
    async_session.expire_all()  # the listing re-selects; the identity map is not the proof

    rows = await UserMCPServerRepository(async_session).get_enabled_active_for_user(user_id)

    assert [row.id for row in rows] == [server_id]
    assert "tool_embeddings_cache" in inspect(rows[0]).unloaded
    assert rows[0].name == "Hub", "every other column is loaded as before"


async def test_the_envelope_is_read_alone(async_session: AsyncSession) -> None:
    server_id, _ = await _server(async_session, ENVELOPE)
    async_session.expire_all()
    repo = UserMCPServerRepository(async_session)

    assert await repo.get_tool_embeddings_cache(server_id) == ENVELOPE


async def test_a_row_without_envelope_and_an_unknown_id_read_as_none(
    async_session: AsyncSession,
) -> None:
    server_id, _ = await _server(async_session, None)
    repo = UserMCPServerRepository(async_session)

    assert await repo.get_tool_embeddings_cache(server_id) is None
    assert await repo.get_tool_embeddings_cache(uuid4()) is None


RowRead = Callable[[UserMCPServerRepository, UUID, UUID], Awaitable[UserMCPServer | None]]


async def _first_of_page(
    repo: UserMCPServerRepository, user_id: UUID, server_id: UUID
) -> UserMCPServer | None:
    rows, _ = await repo.get_page_for_user(user_id, server_id=None, offset=0, limit=10)
    return rows[0] if rows else None


async def _first_listed(
    repo: UserMCPServerRepository, user_id: UUID, server_id: UUID
) -> UserMCPServer | None:
    rows = await repo.get_all_for_user(user_id)
    return rows[0] if rows else None


async def _by_name(
    repo: UserMCPServerRepository, user_id: UUID, server_id: UUID
) -> UserMCPServer | None:
    return await repo.get_by_name_for_user(user_id, "Hub")


async def _by_id(
    repo: UserMCPServerRepository, user_id: UUID, server_id: UUID
) -> UserMCPServer | None:
    return await repo.get_by_id(server_id)


@pytest.mark.parametrize(
    "read",
    [_first_of_page, _first_listed, _by_name, _by_id],
    ids=["settings page", "settings list", "by name", "by id"],
)
async def test_no_row_read_loads_the_envelope_and_touching_it_is_refused(
    async_session: AsyncSession, read: RowRead
) -> None:
    server_id, user_id = await _server(async_session, ENVELOPE)
    async_session.expire_all()

    row = await read(UserMCPServerRepository(async_session), user_id, server_id)

    assert row is not None and row.id == server_id
    assert "tool_embeddings_cache" in inspect(row).unloaded
    with pytest.raises(InvalidRequestError):
        _ = row.tool_embeddings_cache  # an implicit lazy load would block the loop: refused


async def test_the_reauthentication_listing_does_not_load_the_envelope(
    async_session: AsyncSession,
) -> None:
    server_id, user_id = await _server(async_session, ENVELOPE)
    row = await async_session.get(UserMCPServer, server_id)
    assert row is not None
    row.status = UserMCPServerStatus.AUTH_REQUIRED.value
    await async_session.flush()
    async_session.expire_all()

    rows = await UserMCPServerRepository(async_session).get_auth_required_for_user(user_id)

    assert [found.id for found in rows] == [server_id]
    assert "tool_embeddings_cache" in inspect(rows[0]).unloaded


async def test_an_envelope_written_on_a_listed_row_reads_back(
    async_session: AsyncSession,
) -> None:
    server_id, user_id = await _server(async_session, ENVELOPE)
    async_session.expire_all()
    repo = UserMCPServerRepository(async_session)
    row = (await repo.get_all_for_user(user_id))[0]
    refreshed = {**ENVELOPE, "catalogue_fingerprint": "def"}

    await repo.update(row, {"tool_embeddings_cache": refreshed})
    async_session.expire_all()

    assert await repo.get_tool_embeddings_cache(server_id) == refreshed


async def test_the_plugin_witness_reads_a_listed_row_without_its_envelope(
    async_session: AsyncSession,
) -> None:
    _, user_id = await _server(async_session, ENVELOPE)
    async_session.expire_all()
    repo = UserMCPServerRepository(async_session)
    row = (await repo.get_all_for_user(user_id))[0]

    before = row_state_digest(row)
    await repo.update(row, {"url": "https://mcp.example.test/other"})

    assert row_state_digest(row) != before, "a configuration change is still a changed witness"
