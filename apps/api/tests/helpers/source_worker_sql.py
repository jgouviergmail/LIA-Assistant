"""SQL-only doubles for orchestration tests; lease semantics use real PostgreSQL."""

from collections.abc import Awaitable, Callable
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from src.domains.rag_spaces import drive_ingest, drive_push, mail_sync, source_worker_runtime


@pytest.fixture
def source_worker_sql_stub(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep context propagation and task ownership real, substituting SQL fences."""
    monkeypatch.setattr(source_worker_runtime, "renew_source", AsyncMock())
    monkeypatch.setattr(drive_push, "require_source_worker", AsyncMock())
    monkeypatch.setattr(mail_sync, "require_source_worker", AsyncMock())


async def _batch[T](source_id: UUID, *, table: str, factory: Callable[[], Awaitable[T]]) -> T:
    """An isolated orchestrator's database boundary still awaits all of its work."""
    return await factory()


@pytest.fixture
def source_batch_sql_stub(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only for source-listing/counter tests; batch ownership has its own SQL suite."""
    monkeypatch.setattr(drive_ingest, "process_source_batch", _batch)
