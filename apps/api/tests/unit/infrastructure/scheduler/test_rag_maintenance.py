"""One tick for the RAG durable-job recovery AND the kept-answers backfill.

The reconciliation of bookmark projections rides the reaper's tick (one
leader-elected, jittered job) rather than a second one. Composed in
``infrastructure`` because ``bookmarks`` imports ``rag_spaces`` and the reverse
edge would close a cycle the coupling ratchet refuses.

What this pins: retired bytes are cleaned even with RAG disabled; enabled work
then re-drives stranded documents before adding new ones. Every step is
independently best-effort and the backfill reads the configured reaper bounds.
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import AsyncMock

import pytest

from src.core.config import settings
from src.infrastructure.scheduler import rag_maintenance

pytestmark = pytest.mark.unit


@dataclass
class MaintenanceTick:
    """Owned async boundaries and their observed invocation order."""

    cleanup: AsyncMock
    reaper: AsyncMock
    reconcile: AsyncMock
    order: list[str]


@pytest.fixture
def tick(monkeypatch: pytest.MonkeyPatch) -> MaintenanceTick:
    order: list[str] = []
    cleanup = AsyncMock(side_effect=lambda: order.append("cleanup"))
    reaper = AsyncMock(side_effect=lambda: order.append("reaper"))

    def reconcile_page(*, limit: int, concurrency: int, grace_seconds: int) -> dict[str, int]:
        order.append("reconcile")
        return {"selected": 0, "indexed": 0, "not_indexed": 0}

    reconcile = AsyncMock(side_effect=reconcile_page)
    monkeypatch.setattr(rag_maintenance, "cleanup_retired_files", cleanup)
    monkeypatch.setattr(rag_maintenance, "rag_job_reaper", reaper)
    monkeypatch.setattr(rag_maintenance, "reconcile_bookmark_index", reconcile)
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    return MaintenanceTick(cleanup, reaper, reconcile, order)


async def test_the_reaper_runs_first_then_the_backfill_with_the_reapers_bounds(
    tick: MaintenanceTick,
) -> None:
    await rag_maintenance.rag_maintenance_tick()
    assert tick.order == ["cleanup", "reaper", "reconcile"]
    tick.reconcile.assert_awaited_once_with(
        limit=settings.rag_job_reaper_batch_size,
        concurrency=settings.rag_job_reaper_concurrency,
        grace_seconds=settings.rag_job_reaper_grace_seconds,
    )


async def test_a_failing_backfill_never_costs_the_recovery_nor_raises(
    tick: MaintenanceTick,
) -> None:
    tick.reconcile.side_effect = RuntimeError("redis down")
    await rag_maintenance.rag_maintenance_tick()
    tick.cleanup.assert_awaited_once()
    tick.reaper.assert_awaited_once()


async def test_a_failing_recovery_still_runs_the_backfill(tick: MaintenanceTick) -> None:
    tick.reaper.side_effect = RuntimeError("db down")
    await rag_maintenance.rag_maintenance_tick()
    tick.reconcile.assert_awaited_once()


async def test_a_failing_cleanup_does_not_block_document_recovery(tick: MaintenanceTick) -> None:
    tick.cleanup.side_effect = OSError("Storage unavailable")

    await rag_maintenance.rag_maintenance_tick()

    tick.reaper.assert_awaited_once()
    tick.reconcile.assert_awaited_once()


async def test_disabling_rag_preserves_cleanup_without_starting_new_work(
    tick: MaintenanceTick, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_enabled", False)

    await rag_maintenance.rag_maintenance_tick()

    tick.cleanup.assert_awaited_once()
    tick.reaper.assert_not_awaited()
    tick.reconcile.assert_not_awaited()
