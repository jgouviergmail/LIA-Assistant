"""A cancelled extraction joins its disk worker before its file can be retired."""

import asyncio
from contextlib import suppress
from pathlib import Path
from threading import Event
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.rag_spaces import document_reading, processing, source_worker_runtime
from src.domains.rag_spaces.models import RAGDocument
from src.domains.rag_spaces.repository import RAGChunkRepository
from src.domains.rag_spaces.source_worker_lease import SourceLeaseLost

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("interruption", ["cancel", "lease_lost"])
async def test_extraction_stays_owned_until_its_disk_thread_finishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interruption: str
) -> None:
    """Actual thread work survives cancellation; the async owner must wait for it."""
    path = tmp_path / "original.txt"
    path.write_text("original", encoding="utf-8")
    entered = asyncio.Event()
    renewal_lost = asyncio.Event()
    release = Event()
    finished = Event()
    loop = asyncio.get_running_loop()

    def extract(file_path: Path, content_type: str, *, max_inflated_mb: int) -> str:
        assert file_path == path
        assert content_type == "text/plain"
        assert max_inflated_mb > 0
        loop.call_soon_threadsafe(entered.set)
        try:
            assert release.wait(5), "test did not release its owned thread"
            return file_path.read_text(encoding="utf-8")
        finally:
            finished.set()

    async def renew() -> None:
        if entered.is_set():
            renewal_lost.set()
            raise SourceLeaseLost("controlled lost claim")

    monkeypatch.setattr(document_reading, "extract_text", extract)
    monkeypatch.setattr(source_worker_runtime, "_heartbeat_interval", lambda: 0.001)
    document = RAGDocument(id=uuid4())
    chunks = AsyncMock(spec=RAGChunkRepository)
    task = asyncio.create_task(
        processing._passages_to_embed(
            document,
            chunks,
            file_path=path,
            content_type="text/plain",
            renewal=renew if interruption == "lease_lost" else None,
        )
    )
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        if interruption == "cancel":
            task.cancel()
        else:
            await asyncio.wait_for(renewal_lost.wait(), timeout=2)
        done, _ = await asyncio.wait({task}, timeout=0.05)
        assert not done, "extraction returned while its disk worker still held the file"
        if interruption == "cancel":
            task.cancel()
            done, _ = await asyncio.wait({task}, timeout=0.05)
            assert not done, "a second cancellation detached the disk worker"
        release.set()
        with pytest.raises(asyncio.CancelledError if interruption == "cancel" else SourceLeaseLost):
            await task
        assert finished.is_set()
        chunks.passages_of.assert_not_awaited()
    finally:
        release.set()
        with suppress(asyncio.CancelledError, SourceLeaseLost):
            await task
