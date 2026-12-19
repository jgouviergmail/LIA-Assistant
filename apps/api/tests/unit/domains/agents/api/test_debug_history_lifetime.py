"""A durable read requires an attached viewer, and releases SQL before control awaits."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_target import ConversationRef
from src.core.debug_observation import jev_observation_scope
from src.core.exceptions import ResourceNotFoundError
from src.domains.agents.api import debug_router
from src.domains.agents.api.debug_history import DebugHistoryRepository, HistorySection, RunHistory
from src.domains.users.models import User
from src.domains.users.repository import UserRepository
from src.infrastructure.debug_observation.presence import Lease, PresenceStore

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("phase", ["pending", "closed_during_read", "active", "jev"])
async def test_durable_read_lifetime(phase: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime

    user = User(id=uuid4(), is_active=True, is_superuser=True)
    target = Mock(spec=ConversationRef)
    scope = jev_observation_scope(uuid4(), 1) if phase == "jev" else "chat"
    lease = Lease(str(uuid4()), str(user.id), "nonce", scope, True)
    store = Mock(spec=PresenceStore)
    inside = False
    reads = 0

    async def presence(_member: str) -> object | None:
        nonlocal reads
        assert not inside, "A Redis wait holds the SQL session"
        reads += 1
        return (
            None if phase == "pending" or phase == "closed_during_read" and reads == 2 else object()
        )

    @asynccontextmanager
    async def database() -> AsyncIterator[AsyncSession]:
        nonlocal inside
        inside = True
        try:
            yield Mock(spec=AsyncSession)
        finally:
            inside = False

    @asynccontextmanager
    async def control() -> AsyncIterator[PresenceStore]:
        yield store

    section = HistorySection(total=0, rows=[], truncated=False)
    history = RunHistory(
        run_id="run",
        read_at=datetime.now(UTC),
        billing=None,
        invocations=section,
        calls=section,
        decisions=section,
        actions=section,
        consultations=section,
    )
    read_run = AsyncMock(return_value=history)
    store.read = presence
    monkeypatch.setattr(debug_router, "_store", control)
    monkeypatch.setattr(debug_router, "get_db_context", database)
    monkeypatch.setattr(debug_router, "_authorized", AsyncMock(return_value=lease))
    # A JEV lease watches its discussion too: it is refused by its view, not by a
    # missing discussion.
    monkeypatch.setattr(debug_router, "_require_current_scope", AsyncMock(return_value=target))
    monkeypatch.setattr(DebugHistoryRepository, "read_run", read_run)
    monkeypatch.setattr(UserRepository, "get_by_id", AsyncMock(return_value=user))
    if phase == "active":
        result = await debug_router.observation_run(uuid4(), "run", "nonce", Response(), user)
        assert result is history
    else:
        with pytest.raises(ResourceNotFoundError):
            await debug_router.observation_run(uuid4(), "run", "nonce", Response(), user)
    assert read_run.await_count == (1 if phase in {"active", "closed_during_read"} else 0)
    assert not inside
