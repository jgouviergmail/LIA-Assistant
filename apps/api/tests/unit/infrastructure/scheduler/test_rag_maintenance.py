"""One tick for the RAG durable-job recovery AND the kept-answers backfill.

The reconciliation of bookmark projections rides the reaper's tick (one
leader-elected, jittered job) rather than a second one. Composed in
``infrastructure`` because ``bookmarks`` imports ``rag_spaces`` and the reverse
edge would close a cycle the coupling ratchet refuses.

What this pins: retired bytes are cleaned and the words of passages stored
before the lexical column are written even with RAG disabled (stored data, not
new work); enabled work then re-drives stranded documents before adding new
ones. Every step is independently best-effort and the backfill reads the
configured reaper bounds.
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import AsyncMock

import pytest

from src.core.config import settings
from src.core.constants import RAG_LEXICAL_FILL_BATCH_SIZE, RAG_LEXICAL_FILL_BUDGET_SECONDS
from src.infrastructure.scheduler import rag_maintenance

pytestmark = pytest.mark.unit


@dataclass
class MaintenanceTick:
    """Owned async boundaries and their observed invocation order."""

    cleanup: AsyncMock
    fill: AsyncMock
    reaper: AsyncMock
    reconcile: AsyncMock
    order: list[str]


@pytest.fixture
def tick(monkeypatch: pytest.MonkeyPatch) -> MaintenanceTick:
    order: list[str] = []
    cleanup = AsyncMock(side_effect=lambda: order.append("cleanup"))
    reaper = AsyncMock(side_effect=lambda: order.append("reaper"))

    def fill_words(*, batch_size: int, budget_seconds: float) -> int:
        order.append("fill")
        return 0

    def reconcile_page(*, limit: int, concurrency: int, grace_seconds: int) -> dict[str, int]:
        order.append("reconcile")
        return {"selected": 0, "indexed": 0, "not_indexed": 0}

    fill = AsyncMock(side_effect=fill_words)
    reconcile = AsyncMock(side_effect=reconcile_page)
    monkeypatch.setattr(rag_maintenance, "cleanup_retired_files", cleanup)
    monkeypatch.setattr(rag_maintenance, "fill_pending_lexemes", fill)
    monkeypatch.setattr(rag_maintenance, "rag_job_reaper", reaper)
    monkeypatch.setattr(rag_maintenance, "reconcile_bookmark_index", reconcile)
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    return MaintenanceTick(cleanup, fill, reaper, reconcile, order)


async def test_the_words_are_filled_then_the_reaper_runs_then_the_backfill(
    tick: MaintenanceTick,
) -> None:
    await rag_maintenance.rag_maintenance_tick()
    assert tick.order == ["cleanup", "fill", "reaper", "reconcile"]
    tick.fill.assert_awaited_once_with(
        batch_size=RAG_LEXICAL_FILL_BATCH_SIZE, budget_seconds=RAG_LEXICAL_FILL_BUDGET_SECONDS
    )
    tick.reconcile.assert_awaited_once_with(
        limit=settings.rag_job_reaper_batch_size,
        concurrency=settings.rag_job_reaper_concurrency,
        grace_seconds=settings.rag_job_reaper_grace_seconds,
    )


async def test_a_failing_fill_never_costs_the_recovery_nor_raises(
    tick: MaintenanceTick,
) -> None:
    tick.fill.side_effect = RuntimeError("db down")

    await rag_maintenance.rag_maintenance_tick()

    tick.reaper.assert_awaited_once()
    tick.reconcile.assert_awaited_once()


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

    tick.fill.assert_awaited_once()
    tick.reaper.assert_awaited_once()
    tick.reconcile.assert_awaited_once()


async def test_disabling_rag_preserves_cleanup_and_words_without_starting_new_work(
    tick: MaintenanceTick, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_enabled", False)

    await rag_maintenance.rag_maintenance_tick()

    tick.cleanup.assert_awaited_once()
    tick.fill.assert_awaited_once()
    tick.reaper.assert_not_awaited()
    tick.reconcile.assert_not_awaited()
