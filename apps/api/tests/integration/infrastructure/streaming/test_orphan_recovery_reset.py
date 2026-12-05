"""A Main held by a dead worker resets again (ADR-378 amendment 2026-12-04), on the incident's route.

On 2026-12-04 in dev, a worker killed in the middle of a turn left the Main occupied: the
reset answered 409 ``conversation_busy`` until an operator ran the recovery runbook. The
same request now frees the account first, once PostgreSQL attests the worker's session is
gone. Switched off, the 409 of the incident comes back: the control, so the contract cannot
pass for any other reason than the recovery.
"""

import asyncio
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.conversation_execution import ExecutionPhase, RunAdmission, RunEnd
from src.core.conversation_target import ConversationRef
from src.domains.conversations.catalogue_service import conversation_ref
from src.domains.conversations.execution_models import ConversationExecution
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.domains.conversations.models import Conversation
from src.domains.users.models import User
from src.infrastructure.database.worker_liveness import WorkerLiveness
from tests.fixtures.conversation_executions import legacy_reset_runtime as legacy_reset_runtime
from tests.fixtures.worker_liveness import attester as attester
from tests.helpers.committed_account_session import async_session as async_session

# This process attests other boots' deaths, as every running worker does.
pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("attester")]


async def _left_by_a_dead_worker(engine: AsyncEngine, target: ConversationRef) -> RunAdmission:
    """An attested graph on ``target`` whose worker then died: its session ended unclosed."""
    boot = uuid4()
    holder = WorkerLiveness(
        boot, engine.url.render_as_string(hide_password=False), check_seconds=3600.0
    )
    holder.start()
    try:
        async with asyncio.timeout(10):
            while not holder.held:
                await asyncio.sleep(0.01)
        async with AsyncSession(engine) as db:
            admission = await ConversationExecutionRepository(db).admit(
                target, run_id=str(uuid4()), stream_id=str(uuid4()), worker_id=boot
            )
            await db.commit()
    finally:
        await holder.stop()
    assert isinstance(admission, RunAdmission)
    return admission


async def _state(engine: AsyncEngine, activity_id: UUID) -> tuple[ExecutionPhase, RunEnd | None]:
    async with AsyncSession(engine) as db:
        found = (
            await db.execute(
                select(ConversationExecution.phase, ConversationExecution.end_state).where(
                    ConversationExecution.id == activity_id
                )
            )
        ).one()
    return ExecutionPhase(found.phase), RunEnd(found.end_state) if found.end_state else None


@pytest.mark.usefixtures("legacy_reset_runtime")
@pytest.mark.parametrize("recovery", [True, False], ids=["recovery-on", "recovery-off"])
async def test_a_main_held_by_a_dead_worker_resets_again(
    authenticated_client: tuple[AsyncClient, User],
    async_session: AsyncSession,
    async_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    recovery: bool,
) -> None:
    client, user = authenticated_client
    main = Conversation(id=user.id, user_id=user.id, title="Held", message_count=1)
    async_session.add(main)
    await async_session.flush()
    target = conversation_ref(main)
    await async_session.commit()
    orphan = await _left_by_a_dead_worker(async_engine, target)
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", recovery)

    response = await client.post("/api/v1/conversations/me/reset")

    if recovery:
        assert response.status_code == 200, response.text
        assert await _state(async_engine, orphan.activity_id) == (
            ExecutionPhase.CLOSED,
            RunEnd.INTERRUPTED,
        )
    else:
        assert response.status_code == 409
        assert "conversation_busy" in response.text
        assert await _state(async_engine, orphan.activity_id) == (ExecutionPhase.RUNNING, None)
