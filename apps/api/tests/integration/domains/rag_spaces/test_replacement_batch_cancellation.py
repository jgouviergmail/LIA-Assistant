"""Cancelling a source batch also closes staged revisions still waiting for a worker slot."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import drive_ingest, processing
from src.domains.rag_spaces.drive_ingest import DocumentProcessingArgs
from src.domains.rag_spaces.file_models import RAGFileIntent
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.models import RAGDocument, RAGDriveSource, RAGSpace
from src.domains.rag_spaces.source_worker_lease import SourceWorkerLease, source_worker_scope
from src.domains.rag_spaces.storage_paths import stored_file_path
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("cancellations", [1, 2])
async def test_cancelled_source_closes_started_and_queued_candidates(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    cancellations: int,
) -> None:
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_drive_sync_enabled", True)
    monkeypatch.setattr(drive_ingest, "_PROCESS_CONCURRENCY", 1)
    owner = await commit_owner(async_engine, committed_user_ids)
    queued: list[DocumentProcessingArgs] = []
    originals: list[Path] = []
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        space = RAGSpace(user_id=owner, name="Batch cancellation")
        db.add(space)
        await db.flush()
        source = RAGDriveSource(
            user_id=owner,
            space_id=space.id,
            folder_id="folder",
            folder_name="Folder",
            worker_id="batch-owner",
            sync_status="syncing",
            lease_expires_at=datetime.now(UTC)
            + timedelta(seconds=settings.rag_job_lease_ttl_seconds),
        )
        db.add(source)
        await db.commit()
        scope = SourceWorkerLease(
            "drive", source.id, space.id, owner, "batch-owner", authority="sync"
        )
        with source_worker_scope(scope):
            for number in range(2):
                previous = RAGDocument(
                    user_id=owner,
                    space_id=space.id,
                    filename=f"serving-{number}.txt",
                    original_filename="Document.txt",
                    file_size=3,
                    content_type="text/plain",
                    status="ready",
                    source_type="drive",
                    drive_source_id=source.id,
                    drive_file_id=str(number),
                )
                db.add(previous)
                await db.commit()
                path = stored_file_path(owner, space.id, previous.filename)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"old")
                originals.append(path)
                queued.append(
                    await drive_ingest.create_pending_document(
                        db,
                        user_id=owner,
                        space_id=space.id,
                        content=b"new candidate",
                        extension=".txt",
                        original_name="Document.txt",
                        content_type="text/plain",
                        source_fields={
                            "source_type": "drive",
                            "drive_source_id": source.id,
                            "drive_file_id": str(number),
                        },
                        replaces=previous,
                    )
                )

    entered = asyncio.Event()

    class Embeddings:
        def __init__(self, generation: EmbeddingGeneration) -> None:
            self.model_name = generation.model.removeprefix("models/")
            self.output_dimensionality = generation.dimensions

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            entered.set()
            await asyncio.Event().wait()
            raise AssertionError("Cancelled provider work must not publish")

    monkeypatch.setattr(processing, "get_rag_embeddings", Embeddings)
    with source_worker_scope(scope):
        task = asyncio.create_task(
            drive_ingest.process_queued(
                queued,
                source_id=source.id,
                source_table=source.__tablename__,
                processor=processing.process_document,
            )
        )
        try:
            await asyncio.wait_for(entered.wait(), timeout=10)
            for _ in range(cancellations):
                task.cancel()
                await asyncio.sleep(0)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    assert all(path.read_bytes() == b"old" for path in originals)
    async with AsyncSession(async_engine) as db:
        assert (
            list(await db.scalars(select(RAGFileIntent.id).where(RAGFileIntent.user_id == owner)))
            == []
        )
    assert sorted(path.name for path in originals[0].parent.iterdir()) == sorted(
        path.name for path in originals
    )
