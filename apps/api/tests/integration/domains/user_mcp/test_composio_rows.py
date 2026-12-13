"""A Composio server's row, claimed before anything exists at the vendor — on PostgreSQL.

The claim serializes on the account (the creation lock every path takes): two connections
of one toolkit at once — a double click, two tabs — leave ONE row, the second told it
exists, so no second Composio session is ever created. The claim takes a free name beside
the person's own servers and holds the per-account cap.
"""

from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.connectors.clients.composio_models import ComposioToolkit
from src.domains.user_mcp.composio.rows import claim_server
from src.domains.user_mcp.models import UserMCPServer
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

GMAIL = ComposioToolkit(slug="gmail", name="Gmail", description="Mail.")


async def _count(engine: AsyncEngine, user_id: UUID) -> int:
    async with AsyncSession(engine) as db:
        return int(
            await db.scalar(
                select(func.count())
                .select_from(UserMCPServer)
                .where(UserMCPServer.user_id == user_id)
            )
            or 0
        )


async def test_two_connections_at_once_leave_one_row(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)

    async def claim() -> bool:
        async with AsyncSession(async_engine) as db:
            claimed = await claim_server(db, owner, GMAIL)
            await db.commit()
            return claimed.created

    results = await asyncio.gather(claim(), claim())

    assert sorted(results) == [False, True]
    assert await _count(async_engine, owner) == 1


async def test_the_claim_takes_a_free_name_beside_the_person_s_own(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        db.add(UserMCPServer(user_id=owner, name="Gmail", url="https://mcp.example.test/mcp"))
        await db.commit()

        claimed = await claim_server(db, owner, GMAIL)
        await db.commit()
        row = await db.get(UserMCPServer, claimed.server_id)

    assert row is not None
    assert row.name == "Gmail (Composio)"
    assert (row.auth_type, row.managed_by, row.managed_item) == ("managed", "composio", "gmail")
    assert row.status == "auth_required"
    assert row.domain_description == "Mail."


async def test_the_cap_holds(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.core.exceptions import BaseAPIException

    owner = await commit_owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "mcp_user_max_servers_per_user", 1)
    async with AsyncSession(async_engine) as db:
        db.add(UserMCPServer(user_id=owner, name="Notes", url="https://mcp.example.test/mcp"))
        await db.commit()

        with pytest.raises(BaseAPIException) as refused:
            await claim_server(db, owner, GMAIL)

    assert refused.value.detail == {"error_code": "COMPOSIO_SERVER_LIMIT"}
