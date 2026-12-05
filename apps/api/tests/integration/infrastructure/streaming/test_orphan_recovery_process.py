"""A worker killed outright frees its account at the next admission (ADR-378 amendment 2026-12-04).

A real process holds its liveness lock and an attested graph, then is killed with no
warning — SIGKILL on Linux, ``TerminateProcess`` on Windows, the way Docker, the
out-of-memory killer or a segfault ends a worker. Alive, its account is really busy;
killed, PostgreSQL ends its session, and the next admission frees the account.
"""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.conversation_execution import ExecutionPhase, RunAdmission, RunBusy, RunEnd
from src.domains.conversations.execution_models import ConversationExecution
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.infrastructure.database.worker_liveness import boot_holds_its_lock
from src.infrastructure.streaming import run_admission
from tests.fixtures.persisted_runtimes import persist_runtime_targets
from tests.fixtures.worker_liveness import attester as attester

# This process attests other boots' deaths, as every running worker does.
pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("attester")]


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


async def _boot_alive(engine: AsyncEngine, boot: UUID) -> bool:
    async with AsyncSession(engine) as db:
        alive = await boot_holds_its_lock(db, boot)
        await db.rollback()
    return alive


async def test_a_worker_killed_outright_frees_its_account_at_the_next_admission(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    log = tmp_path / "liveness-worker.log"
    with log.open("wb") as destination:
        process = await asyncio.to_thread(
            subprocess.Popen,
            [sys.executable, "-m", "tests.fixtures.liveness_worker", str(target.id)],
            env={
                **os.environ,
                "TEST_RECOVERY_DATABASE_URL": async_engine.url.render_as_string(
                    hide_password=False
                ),
            },
            stdout=destination,
            stderr=subprocess.STDOUT,
        )
    try:
        async with asyncio.timeout(90):
            while True:
                output = await asyncio.to_thread(log.read_bytes)
                if b"READY:" in output:
                    break
                assert process.poll() is None, output.decode(errors="replace")
                await asyncio.sleep(0.05)
        line = next(line for line in output.splitlines() if line.startswith(b"READY:"))
        _, raw_activity, raw_boot = line.decode().strip().split(":")
        activity, boot = UUID(raw_activity), UUID(raw_boot)

        # Alive, the account is really busy: nothing is taken from a living worker.
        busy = await run_admission.reserve_execution(
            target, run_id=str(uuid4()), stream_id=str(uuid4()), relayed=False
        )
        assert isinstance(busy, RunBusy)
        assert await _state(async_engine, activity) == (ExecutionPhase.RUNNING, None)

        process.kill()
        await asyncio.to_thread(process.wait)
        # The server ends the dead process's session; nothing here waits on a delay.
        async with asyncio.timeout(30):
            while await _boot_alive(async_engine, boot):
                await asyncio.sleep(0.02)

        successor = await run_admission.reserve_execution(
            target, run_id=str(uuid4()), stream_id=str(uuid4()), relayed=False
        )
        assert isinstance(successor, RunAdmission)
        assert await _state(async_engine, activity) == (
            ExecutionPhase.CLOSED,
            RunEnd.INTERRUPTED,
        )
        async with AsyncSession(async_engine) as db:
            await ConversationExecutionRepository(db).close_owned(successor, end=RunEnd.NORMAL)
            await db.commit()
    finally:
        if process.poll() is None:
            process.kill()
        await asyncio.to_thread(process.wait)
