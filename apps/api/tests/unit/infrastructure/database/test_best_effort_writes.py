"""A write that must never fail its caller catches every failure on the way to the database.

Measured 2026-12-18 (SQLAlchemy 2.0.54, asyncpg 0.31.0): SQLAlchemy's asyncpg dialect
translates what a STATEMENT raises, never what OPENING a connection raises. An unreachable
server surfaces as a raw ``ConnectionRefusedError``, a refusing one as asyncpg's own
``InvalidPasswordError`` — neither a ``SQLAlchemyError``. The two « last used » stamps caught
``SQLAlchemyError`` alone, so an informational stamp failed the act it followed: an MCP call
its server had answered, a credential read already done.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from asyncpg.exceptions import (
    CannotConnectNowError,
    InterfaceError,
    InvalidPasswordError,
    TooManyConnectionsError,
)
from sqlalchemy.exc import OperationalError

from src.domains.connectors.api_key_use import stamp_api_key_use
from src.domains.user_mcp.use_stamp import stamp_mcp_server_use

pytestmark = pytest.mark.unit

STAMPS: list[tuple[str, Callable[[Any], Awaitable[None]]]] = [
    ("src.domains.user_mcp.use_stamp", stamp_mcp_server_use),
    ("src.domains.connectors.api_key_use", stamp_api_key_use),
]

FAILURES = [
    pytest.param(ConnectionRefusedError(111, "Connect call failed"), id="unreachable"),
    pytest.param(TimeoutError(), id="connect-timeout"),
    pytest.param(InvalidPasswordError("password authentication failed"), id="refused"),
    pytest.param(TooManyConnectionsError("too many clients"), id="too-many-clients"),
    pytest.param(CannotConnectNowError("the database system is starting up"), id="starting"),
    pytest.param(InterfaceError("connection is closed"), id="client-side"),
    pytest.param(OperationalError("SELECT 1", {}, Exception("lost")), id="statement"),
]


def _database_failing_with(failure: BaseException) -> Callable[[], Any]:
    """``get_db_context`` whose first statement meets ``failure``, as a lazy connect does."""

    @asynccontextmanager
    async def context() -> AsyncIterator[MagicMock]:
        session = MagicMock()
        session.execute = AsyncMock(side_effect=failure)
        session.rollback = AsyncMock()
        yield session

    return context


@pytest.mark.parametrize(("module", "stamp"), STAMPS, ids=["mcp-server", "api-key"])
@pytest.mark.parametrize("failure", FAILURES)
async def test_a_stamp_never_fails_its_caller(
    module: str, stamp: Callable[[Any], Awaitable[None]], failure: BaseException
) -> None:
    with patch(f"{module}.get_db_context", _database_failing_with(failure)):
        await stamp(uuid4())  # returns: the act it follows is not failed by its stamp


@pytest.mark.parametrize(("module", "stamp"), STAMPS, ids=["mcp-server", "api-key"])
async def test_a_cancellation_still_reaches_the_caller(
    module: str, stamp: Callable[[Any], Awaitable[None]]
) -> None:
    with (
        patch(f"{module}.get_db_context", _database_failing_with(asyncio.CancelledError())),
        pytest.raises(asyncio.CancelledError),
    ):
        await stamp(uuid4())
