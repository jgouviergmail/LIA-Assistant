"""Every turn of a lived-in account knows a model holds it, whoever started it (spec 2026-12-22).

A routine the resident created, a ticket's run or a message come from a channel belong to no
session of its holder, and what they send leaves the same account. They all enter through ONE
door, ``AgentService.stream_chat_response``: the real one here, over a stubbed graph.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.agents.api import resident_scope
from src.domains.agents.api.resident_scope import a_model_speaks, current_resident_session
from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.agents.api.service import AgentService
from src.domains.resident.models import Resident
from tests.helpers.resident_turns import commit_holder, door_over

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _turn(account: UUID) -> None:
    """One turn no session of the holder started, as a routine's runner drives it."""
    async for _ in AgentService().stream_chat_response("A question", account, "a-routine"):
        pass


@pytest.mark.parametrize(
    ("enabled", "a_model"), [(True, True), (False, False), (None, False)], ids=str
)
async def test_a_turn_knows_who_holds_its_account(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    enabled: bool | None,
    a_model: bool,
) -> None:
    account = await commit_holder(async_engine, committed_user_ids)
    if enabled is not None:
        async with AsyncSession(async_engine) as db:
            db.add(Resident(user_id=account, enabled=enabled, last_read_at=datetime.now(UTC)))
            await db.commit()
    seen: list[tuple[bool, UUID | None]] = []

    async def body(*_: object, **__: object) -> AsyncGenerator[ChatStreamChunk]:
        seen.append((a_model_speaks(), current_resident_session()))
        yield ChatStreamChunk(type="done", content="")

    door_over(body, engine=async_engine, monkeypatch=monkeypatch)
    await _turn(account)

    assert seen == [(a_model, None)]
    assert a_model_speaks() is False, "what one turn knew never reaches the next"


async def test_a_turn_that_cannot_know_is_not_played(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unknown is not « a person »: nothing leaves an account nobody could tell the holder of."""
    account = await commit_holder(async_engine, committed_user_ids)
    played: list[bool] = []

    async def body(*_: object, **__: object) -> AsyncGenerator[ChatStreamChunk]:
        played.append(True)
        yield ChatStreamChunk(type="done", content="")

    async def unanswered(_: UUID) -> bool:
        raise ConnectionError("no answer")

    door_over(body, engine=async_engine, monkeypatch=monkeypatch)
    with monkeypatch.context() as broken:
        broken.setattr(resident_scope, "account_is_lived_in", unanswered)
        with pytest.raises(ConnectionError):
            await _turn(account)
    assert not played

    # The turn it refused left the account free: the next one is admitted and played.
    await _turn(account)
    assert played == [True]
