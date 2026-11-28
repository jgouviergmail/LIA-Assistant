"""Cleanup after commit refuses changed or escaping files and keeps neighboring bytes."""

import asyncio
from pathlib import Path
from threading import Event
from typing import Literal
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.rag_spaces.document_deletion_cleanup import (
    cleanup_deleted_document_file,
)
from src.infrastructure.file_transfer import LocalFileRead
from tests.support.file_clock import rewrite_later

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "obstacle", ["none", "missing", "changed", "unobserved", "escape", "unlink_failed"]
)
async def test_cleanup_removes_only_the_observed_owned_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    obstacle: Literal["none", "missing", "changed", "unobserved", "escape", "unlink_failed"],
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner, space = uuid4(), uuid4()
    scope = tmp_path / str(owner) / str(space)
    scope.mkdir(parents=True)
    path, neighbor = scope / "selected.txt", scope.parent / "kept.txt"
    path.write_bytes(b"data")
    neighbor.write_bytes(b"keep")
    reader = LocalFileRead.open(path)
    digest: str | None = reader.identity_digest
    await reader.close()
    filename = "selected.txt"
    if obstacle == "missing":
        path.unlink()
    elif obstacle == "changed":
        rewrite_later(path, b"new!")
    elif obstacle == "unobserved":
        digest = None
    elif obstacle == "escape":
        filename = "../kept.txt"
    elif obstacle == "unlink_failed":
        original = Path.unlink

        def refuse(self: Path, missing_ok: bool = False) -> None:
            if self == path:
                raise OSError("Controlled cleanup failure")
            original(self, missing_ok=missing_ok)

        monkeypatch.setattr(Path, "unlink", refuse)
    cleaned = await cleanup_deleted_document_file(owner, space, filename, digest)
    assert cleaned is (obstacle in {"none", "missing"})
    assert path.exists() is (obstacle not in {"none", "missing"})
    assert neighbor.read_bytes() == b"keep"


@pytest.mark.parametrize("cancellations", [1, 2])
async def test_cancellation_joins_the_unlink_before_returning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, cancellations: int
) -> None:
    """A shutdown cannot leave a file mutation running after its owner has ended."""
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner, space = uuid4(), uuid4()
    path = tmp_path / str(owner) / str(space) / "retired.txt"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"retired")
    reader = LocalFileRead.open(path)
    digest = reader.identity_digest
    await reader.close()
    entered, release, finished = Event(), Event(), Event()
    unlink = Path.unlink

    def controlled_unlink(self: Path, missing_ok: bool = False) -> None:
        if self == path:
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Test did not release the unlink")
        unlink(self, missing_ok=missing_ok)
        if self == path:
            finished.set()

    monkeypatch.setattr(Path, "unlink", controlled_unlink)
    cleanup = asyncio.create_task(cleanup_deleted_document_file(owner, space, path.name, digest))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        for _ in range(cancellations):
            cleanup.cancel()
            done, _ = await asyncio.wait({cleanup}, timeout=0.02)
            assert not done, "Cleanup returned while its disk mutation was still running"
        assert path.exists()
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await cleanup
        assert await asyncio.to_thread(finished.wait, 2)
    assert not path.exists()
