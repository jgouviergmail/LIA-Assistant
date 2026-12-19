"""When LIA last used a personal MCP server, stamped on a real PostgreSQL (owner request 2026-12-18).

What only the database proves: the stamp is ONE atomic statement in a transaction of its own,
never moved backwards by a late writer (``GREATEST``), leaving the row's ``updated_at`` alone (a
use is no change of configuration), and skipped, never waited for, when the row stays busy past
its bound. Every row here is REALLY committed (a lock is only visible across two connections),
and removed with its account at the end.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.constants import MCP_SERVER_USE_STAMP_LOCK_TIMEOUT_MS
from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.use_stamp import stamp_mcp_server_use
from src.domains.users.models import User

pytestmark = pytest.mark.integration

Maker = async_sessionmaker[AsyncSession]


@pytest_asyncio.fixture
async def committed(async_engine: Any, test_database_url: str) -> AsyncIterator[tuple[Maker, str]]:
    """A sessionmaker whose writes really commit, and the account's clean-up."""
    engine = create_async_engine(test_database_url, echo=False)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    marker = f"mcp_use_stamp_{uuid4().hex}@example.com"
    yield maker, marker
    async with maker() as session:
        await session.execute(delete(User).where(User.email == marker))
        await session.commit()
    await engine.dispose()


async def _seed(maker: Maker, email: str) -> UUID:
    """An account with one personal MCP server, never used."""
    async with maker() as session:
        user = User(email=email, hashed_password="x", is_active=True, is_verified=True)
        session.add(user)
        await session.flush()
        server = UserMCPServer(
            user_id=user.id,
            name="Notes",
            url="https://notes.example/mcp",
            auth_type="none",
        )
        session.add(server)
        await session.commit()
        return UUID(str(server.id))


async def _row(maker: Maker, server_id: UUID) -> tuple[datetime | None, datetime]:
    async with maker() as session:
        row = await session.execute(
            select(UserMCPServer.last_used_at, UserMCPServer.updated_at).where(
                UserMCPServer.id == server_id
            )
        )
        used, updated = row.one()
        return used, updated


async def test_the_stamp_records_the_use_and_leaves_the_configuration_alone(
    committed: tuple[Maker, str],
) -> None:
    maker, marker = committed
    server_id = await _seed(maker, marker)
    _, updated_before = await _row(maker, server_id)
    used_at = datetime.now(UTC)

    await stamp_mcp_server_use(server_id, at=used_at)

    used, updated = await _row(maker, server_id)
    assert used == used_at
    # A use is no change of configuration: the row's own clock does not move.
    assert updated == updated_before


async def test_a_late_stamp_never_moves_the_use_backwards(committed: tuple[Maker, str]) -> None:
    maker, marker = committed
    server_id = await _seed(maker, marker)
    later = datetime.now(UTC)

    await stamp_mcp_server_use(server_id, at=later)
    await stamp_mcp_server_use(server_id, at=later - timedelta(seconds=30))

    used, _ = await _row(maker, server_id)
    assert used == later


async def test_a_busy_row_skips_the_stamp_within_its_bound(committed: tuple[Maker, str]) -> None:
    maker, marker = committed
    server_id = await _seed(maker, marker)

    async with maker() as holder:
        locked = await holder.execute(
            select(UserMCPServer.id).where(UserMCPServer.id == server_id).with_for_update()
        )
        assert locked.scalar_one() == server_id
        started = time.monotonic()
        await stamp_mcp_server_use(server_id)  # must neither raise nor hang
        waited = time.monotonic() - started
        await holder.rollback()

    assert waited < MCP_SERVER_USE_STAMP_LOCK_TIMEOUT_MS / 1000 + 2.0
    used, _ = await _row(maker, server_id)
    assert used is None
