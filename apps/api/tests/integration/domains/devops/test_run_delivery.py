"""A closed run's outcome is told once, where it was asked (ADR-408).

On real PostgreSQL. The notification door itself is proven elsewhere; what is
proven here is what this side owes it and does with its verdict: a run is
recorded as told only AFTER its message was durably delivered, a run nobody
could be told about stays to be told, and a self-test is told to nobody.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import DEVOPS_RUN_TASK_TYPE
from src.core.conversation_target import ConversationOrigin
from src.domains.agents.devops.delivery import tell_settled_runs
from src.domains.conversations.models import Conversation
from src.domains.devops.models import DevOpsRun, DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.repository import DevOpsRunRepository, RunSettlement
from src.domains.users.models import User
from src.infrastructure.llm.message_view import MODEL_VIEW_KEY
from src.infrastructure.proactive.notification import (
    NotificationNotDelivered,
    NotificationResult,
)
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration


class _Door:
    """A stand-in for the notification door: what it was handed, and its verdict."""

    def __init__(self, *verdicts: Any) -> None:
        self.handed: list[dict[str, Any]] = []
        self._verdicts = list(verdicts)

    async def dispatch(self, **handed: Any) -> NotificationResult:
        self.handed.append(handed)
        verdict = self._verdicts.pop(0) if self._verdicts else None
        if isinstance(verdict, Exception):
            raise verdict
        return NotificationResult(archived=True)


def _sessions(db: AsyncSession) -> Any:
    @asynccontextmanager
    async def sessions() -> AsyncIterator[AsyncSession]:
        yield db

    return sessions


async def _user(db: AsyncSession) -> User:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    return user


async def _closed_run(
    db: AsyncSession,
    user: User,
    *,
    kind: DevOpsRunKind = DevOpsRunKind.ACT,
    origin: ConversationOrigin | None = None,
) -> UUID:
    run_id = uuid4()
    repository = DevOpsRunRepository(db)
    token = await repository.record(
        run_id=run_id,
        user_id=user.id,
        origin=origin,
        server="prod",
        kind=kind,
        task="Restart the API.",
        session_id=None,
    )
    await repository.settle(
        run_id,
        token,
        RunSettlement(
            status=DevOpsRunStatus.SUCCEEDED,
            error_code=None,
            result={"report": "Restarted; everything is back.", "commands": [], "denied": []},
        ),
    )
    return run_id


async def _delivered(db: AsyncSession, run_id: UUID) -> bool:
    db.expire_all()
    row = (await db.execute(select(DevOpsRun).where(DevOpsRun.id == run_id))).scalar_one()
    return row.delivered_at is not None


async def _tell(db: AsyncSession, door: _Door) -> int:
    return await tell_settled_runs(sessions=_sessions(db), dispatcher=door)  # type: ignore[arg-type]


class TestTellingAClosedRun:
    async def test_its_outcome_is_handed_to_the_door_once(
        self, async_session: AsyncSession
    ) -> None:
        user = await _user(async_session)
        run_id = await _closed_run(async_session, user)
        door = _Door()

        assert await _tell(async_session, door) == 1
        assert await _tell(async_session, door) == 0, "it was told: it is not told again"

        (handed,) = door.handed
        assert handed["user"].id == user.id and handed["db"] is async_session
        assert handed["task_type"] == DEVOPS_RUN_TASK_TYPE
        assert handed["target_id"] == str(run_id) and handed["require_durable"] is True
        assert "Restarted; everything is back." in handed["content"]
        assert "Restarted; everything is back." in handed["metadata"][MODEL_VIEW_KEY]["content"]
        assert handed["metadata"]["run_id"] == str(run_id) and handed["origin"] is None
        assert await _delivered(async_session, run_id)

    async def test_it_returns_to_the_discussion_it_was_asked_from(
        self, async_session: AsyncSession
    ) -> None:
        user = await _user(async_session)
        conversation = Conversation(user_id=user.id)
        async_session.add(conversation)
        await async_session.flush()
        origin = ConversationOrigin(conversation.id, 3)
        await _closed_run(async_session, user, origin=origin)
        door = _Door()

        await _tell(async_session, door)

        assert door.handed[0]["origin"] == origin

    async def test_a_message_that_reached_nothing_durable_leaves_the_run_to_be_told(
        self, async_session: AsyncSession
    ) -> None:
        """An SSE event alone is not a delivery: the next pass tells it."""
        user = await _user(async_session)
        run_id = await _closed_run(async_session, user)
        door = _Door(NotificationNotDelivered(NotificationResult()))

        assert await _tell(async_session, door) == 0
        assert not await _delivered(async_session, run_id)
        assert await _tell(async_session, door) == 1
        assert await _delivered(async_session, run_id)

    async def test_one_runs_broken_delivery_does_not_starve_the_next(
        self, async_session: AsyncSession
    ) -> None:
        user = await _user(async_session)
        first = await _closed_run(async_session, user)
        second = await _closed_run(async_session, user)
        door = _Door(RuntimeError("the door failed"))

        assert await _tell(async_session, door) == 1

        assert not await _delivered(async_session, first)
        assert await _delivered(async_session, second)

    async def test_a_self_test_is_told_to_nobody(self, async_session: AsyncSession) -> None:
        """Its result is read on the administration screen."""
        user = await _user(async_session)
        run_id = await _closed_run(async_session, user, kind=DevOpsRunKind.SELFTEST)
        door = _Door()

        assert await _tell(async_session, door) == 0

        assert door.handed == [] and await _delivered(async_session, run_id)

    async def test_a_run_still_going_is_not_told(self, async_session: AsyncSession) -> None:
        user = await _user(async_session)
        await DevOpsRunRepository(async_session).record(
            run_id=uuid4(),
            user_id=user.id,
            origin=None,
            server="prod",
            kind=DevOpsRunKind.ACT,
            task="Restart the API.",
            session_id=None,
        )
        door = _Door()

        assert await _tell(async_session, door) == 0 and door.handed == []
