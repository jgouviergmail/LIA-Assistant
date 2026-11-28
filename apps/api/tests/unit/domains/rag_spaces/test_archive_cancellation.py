"""A cancelled archive request joins its actual disk worker and removes its private output."""

import asyncio
from pathlib import Path
from threading import Event
from unittest.mock import AsyncMock, create_autospec
from uuid import uuid4

import pytest

from src.domains.rag_spaces import document_ops
from src.domains.rag_spaces.models import RAGSpace
from src.domains.rag_spaces.service import RAGSpaceService

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("cancellations", [1, 2])
async def test_cancellation_joins_archive_write_and_removes_its_unclaimed_file(
    monkeypatch: pytest.MonkeyPatch, cancellations: int
) -> None:
    owner, identity = uuid4(), uuid4()
    space = RAGSpace(id=identity, user_id=owner, name="Private archive")
    service = create_autospec(RAGSpaceService, instance=True)
    service.get_space = AsyncMock(return_value=space)
    started, release, finished = Event(), Event(), Event()
    paths: list[Path] = []
    actual_write = document_ops._write_archive

    def write(members: list[tuple[str, Path]], missing: list[str]) -> str:
        try:
            path = actual_write(members, missing)
            paths.append(Path(path))
            started.set()
            assert release.wait(5)
            return path
        finally:
            finished.set()

    monkeypatch.setattr(document_ops, "_write_archive", write)
    operation = asyncio.create_task(document_ops.build_archive(service, identity, owner, []))
    try:
        assert await asyncio.to_thread(started.wait, 5)
        for _ in range(cancellations):
            operation.cancel()
            await asyncio.sleep(0.02)
            assert not operation.done(), "Cancellation detached an active archive writer"
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await operation
        assert finished.is_set()
        assert paths and not any(path.exists() for path in paths)
    finally:
        release.set()
        await asyncio.gather(operation, return_exceptions=True)
        assert await asyncio.to_thread(finished.wait, 5)
        for path in paths:
            path.unlink(missing_ok=True)
