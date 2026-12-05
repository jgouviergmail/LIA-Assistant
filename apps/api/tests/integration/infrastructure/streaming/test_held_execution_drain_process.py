"""A real uvicorn worker, stopped by a real signal, closes the graph it holds.

Uvicorn re-raises the stop signal once the lifespan returns (measured on 0.48):
the process then dies without running any pending task's ``finally``, and an
execution its drain did not close stays occupied (ADR-117 amendment 2026-12-04).
The ``abandon`` worker is the negative control — the same process without the
drain leaves its account occupied — so the contract cannot pass for any other
reason than the drain.
"""

import asyncio
import os
import signal
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.conversation_execution import ExecutionPhase, RunEnd
from src.domains.conversations.execution_models import ConversationExecution
from tests.fixtures.persisted_runtimes import persist_runtime_targets

pytestmark = pytest.mark.integration

_WINDOWS = sys.platform == "win32"


async def _phase_and_end(
    engine: AsyncEngine, activity_id: UUID
) -> tuple[ExecutionPhase, RunEnd | None]:
    async with AsyncSession(engine) as db:
        found = (
            await db.execute(
                select(ConversationExecution.phase, ConversationExecution.end_state).where(
                    ConversationExecution.id == activity_id
                )
            )
        ).one()
    return ExecutionPhase(found.phase), RunEnd(found.end_state) if found.end_state else None


async def _stop_a_worker_holding_a_graph(
    engine: AsyncEngine, conversation_id: UUID, mode: str, log: Path
) -> tuple[UUID, bytes]:
    """Start the worker, signal it once its server runs, and wait for its death."""
    with log.open("wb") as destination:
        process = await asyncio.to_thread(
            subprocess.Popen,
            [
                sys.executable,
                "-m",
                "tests.fixtures.execution_shutdown_worker",
                str(conversation_id),
                mode,
            ],
            env={
                **os.environ,
                "TEST_RECOVERY_DATABASE_URL": engine.url.render_as_string(hide_password=False),
            },
            stdout=destination,
            stderr=subprocess.STDOUT,
            # Windows delivers a console stop only to a process group of its own.
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if _WINDOWS else 0,
        )
    try:
        async with asyncio.timeout(90):
            while True:
                output = await asyncio.to_thread(log.read_bytes)
                if b"READY:" in output and b"Application startup complete" in output:
                    break
                assert process.poll() is None, output.decode(errors="replace")
                await asyncio.sleep(0.05)
        line = next(line for line in output.splitlines() if line.startswith(b"READY:"))
        activity_id = UUID(line.decode().strip().split(":", 1)[1])
        process.send_signal(signal.CTRL_BREAK_EVENT if _WINDOWS else signal.SIGTERM)
        async with asyncio.timeout(60):
            await asyncio.to_thread(process.wait)
        return activity_id, await asyncio.to_thread(log.read_bytes)
    finally:
        if process.poll() is None:
            process.kill()
            await asyncio.to_thread(process.wait)


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("drain", (ExecutionPhase.CLOSED, RunEnd.INTERRUPTED)),
        ("abandon", (ExecutionPhase.RUNNING, None)),
    ],
)
async def test_a_signalled_worker_closes_only_what_its_lifespan_drained(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    tmp_path: Path,
    mode: str,
    expected: tuple[ExecutionPhase, RunEnd | None],
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    activity_id, output = await _stop_a_worker_holding_a_graph(
        async_engine, target.id, mode, tmp_path / f"worker-{mode}.log"
    )
    # Both lifespans ran their shutdown: only the drain differs between them.
    assert b"STOPPED" in output, output.decode(errors="replace")
    assert await _phase_and_end(async_engine, activity_id) == expected
