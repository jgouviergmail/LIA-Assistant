"""The knowledge spaces' gauges say what the database holds, not what one worker saw.

Moved by ``inc()`` / ``dec()`` at each event, the five count gauges restarted from zero
with every worker and went below it when an older row was deleted: a count is exact or it
does not exist (ADR-185). The periodic sync is now their one writer, from an aggregate.
These tests hold the carrier to that; the reading itself is proven on PostgreSQL
(``tests/integration/domains/rag_spaces/test_space_census.py``).
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from prometheus_client import REGISTRY, Gauge
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.census import DOCUMENT_STATUSES, SpaceCensus
from src.domains.rag_spaces.models import RAGDocumentStatus
from src.infrastructure.observability import table_volume_metrics
from src.infrastructure.observability.metrics_rag_spaces import (
    rag_documents_total_count,
    rag_drive_sources_total_count,
    rag_mail_sources_total_count,
    rag_spaces_active_count,
    rag_spaces_total_count,
)

COUNT_GAUGES: tuple[Gauge, ...] = (
    rag_spaces_total_count,
    rag_spaces_active_count,
    rag_documents_total_count,
    rag_drive_sources_total_count,
    rag_mail_sources_total_count,
)


def _census(ready: int = 0, error: int = 0) -> SpaceCensus:
    documents = dict.fromkeys(DOCUMENT_STATUSES, 0)
    documents[RAGDocumentStatus.READY] = ready
    documents[RAGDocumentStatus.ERROR] = error
    return SpaceCensus(
        spaces=9,
        active_spaces=7,
        documents_by_status=documents,
        drive_sources=2,
        mail_sources=1,
    )


async def _sync(monkeypatch: pytest.MonkeyPatch, census: SpaceCensus) -> None:
    monkeypatch.setattr(table_volume_metrics, "space_census", AsyncMock(return_value=census))
    await table_volume_metrics.sync_space_census(AsyncMock(spec=AsyncSession))


def _documents(status: str) -> float | None:
    return REGISTRY.get_sample_value("rag_documents_total_count", {"status": status})


async def test_every_gauge_is_set_to_the_count_read(monkeypatch: pytest.MonkeyPatch) -> None:
    await _sync(monkeypatch, _census(ready=11, error=2))

    assert REGISTRY.get_sample_value("rag_spaces_total_count") == 9
    assert REGISTRY.get_sample_value("rag_spaces_active_count") == 7
    assert REGISTRY.get_sample_value("rag_drive_sources_total_count") == 2
    assert REGISTRY.get_sample_value("rag_mail_sources_total_count") == 1
    assert _documents(RAGDocumentStatus.READY) == 11
    assert _documents(RAGDocumentStatus.ERROR) == 2


async def test_a_status_no_document_holds_is_published_at_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _sync(monkeypatch, _census(ready=11, error=2))
    await _sync(monkeypatch, _census(ready=13, error=0))

    assert _documents(RAGDocumentStatus.ERROR) == 0
    assert {status: _documents(status) for status in DOCUMENT_STATUSES} == {
        RAGDocumentStatus.PENDING: 0,
        RAGDocumentStatus.PROCESSING: 0,
        RAGDocumentStatus.READY: 13,
        RAGDocumentStatus.ERROR: 0,
        RAGDocumentStatus.REINDEXING: 0,
    }


async def test_a_figure_a_worker_held_is_replaced_by_the_reading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What the defect left behind: a worker that saw a deletion and never the creation."""
    rag_spaces_total_count.set(-1)
    rag_documents_total_count.labels(status=RAGDocumentStatus.READY).set(-1)

    await _sync(monkeypatch, _census(ready=11))

    assert REGISTRY.get_sample_value("rag_spaces_total_count") == 9
    assert _documents(RAGDocumentStatus.READY) == 11


@pytest.mark.parametrize("gauge", COUNT_GAUGES, ids=lambda gauge: gauge._name)
def test_no_event_can_move_a_count_again(gauge: Gauge) -> None:
    """The reading is the one writer: raising or lowering a count at an event is refused.

    That is how these gauges lied (ADR-185): events summed since a worker started, under a
    name saying how many rows exist.
    """
    child = gauge.labels(status=RAGDocumentStatus.READY) if gauge._labelnames else gauge

    with pytest.raises(RuntimeError):
        child.inc()
    with pytest.raises(RuntimeError):
        child.dec()


def test_every_document_status_is_counted() -> None:
    """A status added to the vocabulary and left out here would never reach its gauge."""
    declared = {value for name, value in vars(RAGDocumentStatus).items() if name.isupper()}

    assert set(DOCUMENT_STATUSES) == declared
    assert len(DOCUMENT_STATUSES) == len(declared)


@pytest.mark.parametrize("gauge", COUNT_GAUGES, ids=lambda gauge: gauge._name)
def test_a_count_every_worker_sets_is_never_summed_across_workers(gauge: Gauge) -> None:
    """Each worker sets the same figure: the latest reading is the value, where
    ``livesum`` would multiply it by the number of workers."""
    assert gauge._multiprocess_mode == "mostrecent"
