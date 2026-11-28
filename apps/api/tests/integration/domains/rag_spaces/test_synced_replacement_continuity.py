"""An unindexed replacement must not retire the last searchable synced copy."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import RAG_SPACES_EMBEDDING_DIMENSIONS_DEFAULT
from src.domains.rag_spaces import (
    processing,
    source_document_lease,
    source_worker_runtime,
    synced_replacement,
)
from src.domains.rag_spaces.drive_ingest import store_synced
from src.domains.rag_spaces.file_models import RAGFileIntent, RAGFileStatus
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDriveSource, RAGSpace
from src.domains.rag_spaces.source_worker_lease import SourceWorkerLease, source_worker_scope
from src.domains.rag_spaces.storage_paths import stored_file_path
from src.domains.users.models import User
from src.infrastructure.observability.metrics_rag_spaces import rag_drive_sync_files_total
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("native", [False, True], ids=["background", "native"])
@pytest.mark.parametrize(
    "outcome",
    [
        "queued",
        "success",
        "failure",
        "cancelled",
        "takeover",
        "deleted",
        "duplicate",
        "commit_failed",
        "ack_lost",
        "expired",
        "slow",
    ],
)
async def test_an_unindexed_replacement_keeps_the_serving_copy(
    async_session: AsyncSession,
    async_engine: AsyncEngine,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    native: bool,
    outcome: str,
) -> None:
    """A crash or provider refusal after queueing leaves usable bytes and passages."""
    for flag in (
        "application_tools_enabled",
        "rag_spaces_enabled",
        "rag_spaces_drive_sync_enabled",
    ):
        monkeypatch.setattr(settings, flag, True)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = test_user.id
    space = RAGSpace(user_id=owner, name="Continuity proof")
    async_session.add(space)
    await async_session.flush()
    token = f"native-{uuid4()}"
    source = RAGDriveSource(
        user_id=owner,
        space_id=space.id,
        folder_id="root",
        folder_name="Root",
        sync_status="syncing",
        worker_id=token,
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    async_session.add(source)
    await async_session.flush()
    previous = RAGDocument(
        user_id=owner,
        space_id=space.id,
        drive_source_id=source.id,
        drive_file_id="remote",
        source_type="drive",
        filename="previous.txt",
        original_filename="document.txt",
        file_size=3,
        content_type="text/plain",
        status="ready",
        chunk_count=1,
        embedding_model=settings.rag_spaces_embedding_model,
    )
    async_session.add(previous)
    await async_session.flush()
    previous_id = previous.id
    async_session.add(
        RAGChunk(
            document_id=previous_id,
            user_id=owner,
            space_id=space.id,
            chunk_index=0,
            content="old",
            embedding=[0.1] * RAG_SPACES_EMBEDDING_DIMENSIONS_DEFAULT,
            embedding_model=settings.rag_spaces_embedding_model,
        )
    )
    await async_session.commit()
    previous_file = stored_file_path(owner, space.id, previous.filename)
    previous_file.parent.mkdir(parents=True)
    previous_file.write_bytes(b"old")
    scope = SourceWorkerLease(
        kind="drive", source_id=source.id, space_id=space.id, actor_id=owner, worker_id=token
    )
    with source_worker_scope(scope) if native else nullcontext():
        result = await store_synced(
            async_session,
            previous,
            lost_only=False,
            content=b"new version not yet validated",
            extension=".txt",
            original_name="document.txt",
            content_type="text/plain",
            source_fields={
                "source_type": "drive",
                "drive_source_id": source.id,
                "drive_file_id": "remote",
            },
            user_id=owner,
            space_id=space.id,
            counter=rag_drive_sync_files_total,
        )

    assert result.outcome == "queued"
    served = list(
        await async_session.scalars(
            select(RAGChunk.content)
            .join(RAGDocument, RAGChunk.document_id == RAGDocument.id)
            .where(RAGDocument.id == previous_id, RAGDocument.status == "ready")
        )
    )
    assert served == ["old"]
    assert previous_file.read_bytes() == b"old"
    await async_session.commit()
    if outcome == "queued":
        return
    if outcome == "slow":
        monkeypatch.setattr(settings, "rag_job_lease_ttl_seconds", 3)
        monkeypatch.setattr(settings, "rag_job_heartbeat_interval_seconds", 1)

    fault_raised = False

    class RevisionSession(AsyncSession):
        async def commit(self) -> None:
            nonlocal fault_raised
            publishing = any(
                isinstance(row, RAGDocument) and row.filename != "previous.txt"
                for row in self.identity_map.values()
            )
            refuse = publishing and not fault_raised and outcome in {"commit_failed", "ack_lost"}
            if refuse:
                fault_raised = True
                if outcome == "commit_failed":
                    raise OSError("controlled commit refusal")
            await super().commit()
            if refuse:
                raise OSError("controlled acknowledgement loss")

    @asynccontextmanager
    async def context() -> AsyncIterator[AsyncSession]:
        async with RevisionSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    for module in (processing, source_document_lease, source_worker_runtime, synced_replacement):
        monkeypatch.setattr(module, "get_db_context", context)

    class Embeddings:
        def __init__(self, generation: EmbeddingGeneration) -> None:
            self.model_name = generation.model.removeprefix("models/")
            self.output_dimensionality = generation.dimensions

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            async with context() as db:
                assert list(
                    await db.scalars(
                        select(RAGChunk.content).where(RAGChunk.document_id == previous_id)
                    )
                ) == ["old"]
                assert previous_file.read_bytes() == b"old"
                assert not await db.scalar(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE datname = current_database() AND state = 'idle in transaction')"
                    )
                )
                if outcome == "takeover":
                    await db.execute(
                        update(RAGDocument)
                        .where(RAGDocument.id == previous_id)
                        .values(worker_id="another-owner")
                    )
                elif outcome == "deleted":
                    await db.execute(delete(RAGDocument).where(RAGDocument.id == previous_id))
                elif outcome == "expired":
                    await db.execute(
                        update(RAGDocument)
                        .where(RAGDocument.id == previous_id)
                        .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
                    )
            if outcome == "failure":
                raise OSError("controlled embedding refusal")
            if outcome == "cancelled":
                raise asyncio.CancelledError()
            if outcome == "duplicate":
                assert result.process_kwargs is not None
                duplicate = asyncio.create_task(
                    processing.process_document(**result.process_kwargs)
                )
                assert await duplicate is False
            if outcome == "slow":
                await asyncio.sleep(settings.rag_job_lease_ttl_seconds + 1)
            return [[0.1] * self.output_dimensionality for _ in texts]

    monkeypatch.setattr(processing, "get_rag_embeddings", Embeddings)
    assert result.process_kwargs is not None
    with source_worker_scope(scope) if native else nullcontext():
        call = processing.process_document(**result.process_kwargs)
        if outcome == "cancelled":
            with pytest.raises(asyncio.CancelledError):
                await call
        else:
            assert await call is (outcome in {"success", "duplicate", "slow"})
    async with context() as db:
        row = await db.get(RAGDocument, previous_id)
        if outcome == "deleted":
            assert row is None
            return
        assert row is not None
        assert row.status == "ready"
        contents = list(
            await db.scalars(select(RAGChunk.content).where(RAGChunk.document_id == previous_id))
        )
        if outcome in {"success", "duplicate", "slow", "ack_lost"}:
            assert contents == ["new version not yet validated"]
            assert (
                stored_file_path(owner, space.id, row.filename).read_bytes()
                == b"new version not yet validated"
            )
            assert previous_file.exists() is (outcome == "ack_lost")
        else:
            assert contents == ["old"]
            assert previous_file.read_bytes() == b"old"
        if outcome == "takeover":
            assert row.worker_id == "another-owner"
            assert stored_file_path(
                owner, space.id, result.process_kwargs["filename"]
            ).exists(), "A stale processor removed the candidate after another owner took over"
        if outcome == "commit_failed":
            assert not await db.scalar(
                select(RAGFileIntent.id).where(
                    RAGFileIntent.user_id == owner,
                    RAGFileIntent.status == RAGFileStatus.WRITING,
                )
            ), "A joined failed publication left an owned candidate permanently writing"
            async with AsyncSession(async_engine) as retry:
                assert (
                    not await result.process_kwargs["replacement"].fresh_claim().claim(retry)
                ), "A retired candidate must not be admitted again"
