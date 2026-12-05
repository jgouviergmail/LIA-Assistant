"""Whoever asks to free a dead worker's graph meets no surprise (ADR-378 amendment 2026-12-04).

Switched off, nothing is read. A step that fails leaves the account as the caller found
it — occupied — which is what it met before asking, and is told once, by the recovery
door every kind of work shares (``worker_liveness.recover_or_leave``). A caller that stops
waiting lets the started recovery finish its bounded steps. And a reset asks before it
reads the account. The transitions themselves are proved on PostgreSQL
(``test_orphan_recovery.py``).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from structlog.testing import capture_logs

from src.core.config import settings
from src.infrastructure import conversation_cleanup_runtime
from src.infrastructure.conversation_cleanup_runtime import NativeRuntimeCleanup
from src.infrastructure.database import worker_liveness
from src.infrastructure.streaming import orphan_recovery
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_module_logger() -> Iterator[None]:
    """Keep ``capture_logs`` reliable under xdist — see ``tests/support``."""
    yield from fresh_module_logger(orphan_recovery)


@pytest.fixture(autouse=True)
def _fresh_door_logger() -> Iterator[None]:
    """The recovery door tells a failure; its logger is read too."""
    yield from fresh_module_logger(worker_liveness)


@pytest.fixture
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)


async def test_switched_off_nothing_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "orphan_work_recovery_enabled", False)
    recover = AsyncMock()
    monkeypatch.setattr(orphan_recovery, "_recover", recover)

    assert await orphan_recovery.recover_orphaned_execution(uuid4()) is False
    recover.assert_not_awaited()


@pytest.mark.usefixtures("switched_on")
async def test_a_step_that_fails_leaves_the_account_as_it_was_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(orphan_recovery, "_recover", AsyncMock(side_effect=ConnectionError("x")))

    with capture_logs() as logs:
        assert await orphan_recovery.recover_orphaned_execution(uuid4()) is False

    failures = [entry for entry in logs if entry["event"].endswith("_failed")]
    assert [(e["event"], e["work"], e["error_type"]) for e in failures] == [
        ("orphan_work_recovery_failed", "conversation_graph", "ConnectionError")
    ]


@pytest.mark.usefixtures("switched_on")
async def test_a_caller_that_stops_waiting_lets_the_started_recovery_finish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = asyncio.Event(), asyncio.Event()
    finished: list[UUID] = []

    async def recover(owner_id: UUID) -> int:
        started.set()
        await release.wait()
        finished.append(owner_id)
        return 1

    monkeypatch.setattr(orphan_recovery, "_recover", recover)
    owner = uuid4()
    caller = asyncio.create_task(orphan_recovery.recover_orphaned_execution(owner))
    await asyncio.wait_for(started.wait(), 5)
    caller.cancel()
    await asyncio.sleep(0)
    release.set()

    with pytest.raises(asyncio.CancelledError):
        await caller
    assert finished == [owner]


async def test_a_reset_frees_a_dead_workers_graph_before_it_reads_the_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[tuple[str, UUID]] = []

    async def live(owner: UUID) -> None:
        order.append(("live", owner))

    async def graph(owner: UUID) -> bool:
        order.append(("graph", owner))
        return False

    monkeypatch.setattr(conversation_cleanup_runtime, "prepare_live_retirement", live)
    monkeypatch.setattr(conversation_cleanup_runtime, "recover_orphaned_execution", graph)
    owner = uuid4()

    await NativeRuntimeCleanup().prepare_owner(owner)

    assert order == [("live", owner), ("graph", owner)]
