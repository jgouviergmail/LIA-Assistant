"""Reindex dimension-change is atomic with the durable requeue (audit F001, V8).

The V8 counter-audit proved a reproducible failure window in the reindex
setup: the chunk destruction + vector DDL were committed in one transaction,
and the READY/ERROR → PENDING requeue (the durable "work to do" state) in a
SECOND one. A crash between the two commits left documents READY with zero
chunks — invisible to the reaper (which only scans PROCESSING/REINDEXING/
PENDING), hence unrecoverable data loss until a manual re-run.

These real-PostgreSQL tests pin the closed window. The savepoint fixture
(F049) makes transaction boundaries faithfully observable: a ``commit()``
inside the code under test releases a savepoint (survives a subsequent
rollback), while the teardown rolls back everything including test DDL.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import reindex
from src.domains.rag_spaces.generation_repository import RAGGenerationRepository
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import (
    RAGChunk,
    RAGDocument,
    RAGDocumentStatus,
    RAGSpace,
)

pytestmark = pytest.mark.integration


async def _current_dims(db: AsyncSession, doc_id: uuid.UUID) -> int:
    value = await db.scalar(
        text("SELECT vector_dims(embedding) FROM rag_chunks WHERE document_id = :id"),
        {"id": doc_id},
    )
    assert value is not None
    return int(value)


async def _make_ready_document_with_chunk(db: AsyncSession, dims: int) -> uuid.UUID:
    """One READY document owning one real chunk (the pre-reindex state)."""
    space = RAGSpace(name="reindex-tx-space")
    db.add(space)
    await db.flush()
    doc = RAGDocument(
        space_id=space.id,
        filename="f.txt",
        original_filename="f.txt",
        file_size=10,
        content_type="text/plain",
        status=RAGDocumentStatus.READY,
        chunk_count=1,
    )
    db.add(doc)
    await db.flush()
    db.add(
        RAGChunk(
            document_id=doc.id,
            space_id=space.id,
            chunk_index=0,
            content="hello world",
            embedding=[0.0] * dims,
            embedding_model="test-model",
        )
    )
    await db.commit()
    return doc.id


async def _chunk_count(db: AsyncSession, doc_id: uuid.UUID) -> int:
    res = await db.execute(
        text("SELECT count(*) FROM rag_chunks WHERE document_id = :id"), {"id": doc_id}
    )
    return int(res.scalar_one())


async def _has_rebuild(db: AsyncSession, doc_id: uuid.UUID) -> bool:
    return bool(
        await db.scalar(
            text(
                "SELECT s.embedding_rebuild IS NOT NULL FROM rag_spaces s "
                "JOIN rag_documents d ON d.space_id = s.id WHERE d.id = :id"
            ),
            {"id": doc_id},
        )
    )


class TestReindexSetupAtomicity:
    """The immutable target and durable requeue commit together, preserving every passage."""

    async def test_crash_between_target_preparation_and_requeue_preserves_active_chunks(
        self, async_session: AsyncSession
    ) -> None:
        """A crash before commit keeps the active corpus and rolls back the target."""
        dims = settings.rag_spaces_embedding_dimensions
        new_dims = 768 if dims != 768 else 1024
        doc_id = await _make_ready_document_with_chunk(async_session, dims)

        # Prepare the real space attempt, then simulate process death before
        # the coordinator can enqueue documents and commit the whole intent.
        await RAGGenerationRepository(async_session).prepare(
            [doc_id],
            EmbeddingGeneration(model=settings.rag_spaces_embedding_model, dimensions=new_dims),
        )
        assert await _has_rebuild(async_session, doc_id)

        # --- CRASH before the requeue: the open transaction dies with the
        # process; anything already committed stays. ---
        await async_session.rollback()
        assert not await _has_rebuild(async_session, doc_id)

        chunks_left = await _chunk_count(async_session, doc_id)
        res = await async_session.execute(
            text("SELECT status FROM rag_documents WHERE id = :id"), {"id": str(doc_id)}
        )
        doc_status = res.scalar_one()
        recoverable = await RAGJobsRepository(async_session).fetch_recoverable_documents(
            grace_s=0, limit=100
        )

        state_is_intact = chunks_left == 1 and doc_status == RAGDocumentStatus.READY
        state_is_recoverable = doc_id in set(recoverable)
        assert state_is_intact or state_is_recoverable, (
            "crash window (audit F001/V8): chunks destroyed "
            f"(count={chunks_left}) while the document stayed {doc_status!r} "
            "and the reaper cannot see it — unrecoverable data loss"
        )

    async def test_successful_setup_commits_target_and_requeue_together(
        self, async_session: AsyncSession
    ) -> None:
        """Publish the target and durable work together, preserving the serving vectors."""
        dims = settings.rag_spaces_embedding_dimensions
        new_dims = 768 if dims != 768 else 1024
        doc_id = await _make_ready_document_with_chunk(async_session, dims)

        await reindex._persist_reindex_intent(async_session, [doc_id], new_dims)

        # A rollback right after must be a no-op: everything was committed.
        await async_session.rollback()

        assert await _chunk_count(async_session, doc_id) == 1
        assert await _current_dims(async_session, doc_id) == dims
        assert await _has_rebuild(async_session, doc_id)
        res = await async_session.execute(
            text("SELECT status FROM rag_documents WHERE id = :id"), {"id": str(doc_id)}
        )
        assert res.scalar_one() == RAGDocumentStatus.PENDING
        # And the reaper CAN see it once past the grace window (heartbeat is
        # stamped by the requeue, so backdate it as a crashed drain would age).
        await async_session.execute(
            text(
                "UPDATE rag_documents SET heartbeat_at = now() - interval '10 minutes' "
                "WHERE id = :id"
            ),
            {"id": str(doc_id)},
        )
        await async_session.commit()
        recoverable = await RAGJobsRepository(async_session).fetch_recoverable_documents(
            grace_s=60, limit=100
        )
        assert doc_id in set(recoverable)

    async def test_requeue_failure_rolls_back_the_target(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Failed requeue withdraws its target and keeps the active document servable."""
        dims = settings.rag_spaces_embedding_dimensions
        new_dims = 768 if dims != 768 else 1024
        doc_id = await _make_ready_document_with_chunk(async_session, dims)

        async def _boom(self: RAGJobsRepository, ids: list[uuid.UUID]) -> int:
            raise RuntimeError("requeue blew up mid-setup")

        monkeypatch.setattr(RAGJobsRepository, "requeue_documents_for_reindex", _boom)

        with pytest.raises(RuntimeError, match="requeue blew up"):
            await reindex._persist_reindex_intent(async_session, [doc_id], new_dims)
        await async_session.rollback()

        assert await _chunk_count(async_session, doc_id) == 1
        assert await _current_dims(async_session, doc_id) == dims
        assert not await _has_rebuild(async_session, doc_id)
        res = await async_session.execute(
            text("SELECT status FROM rag_documents WHERE id = :id"), {"id": str(doc_id)}
        )
        assert res.scalar_one() == RAGDocumentStatus.READY
