"""A drainer refuses lost ownership and delegates passage replacement to its producer.

Native Redis tests in test_generation_rebuild_journey.py prove renewal during
a provider wait, takeover cancellation and protection of successor progress.
"""

from __future__ import annotations

import contextlib
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.rag_spaces import reindex
from src.domains.rag_spaces.schemas import RAGReindexStatusResponse
from src.infrastructure.locks.redis_claim import ClaimLost


@contextlib.asynccontextmanager
async def _fake_db_context():
    db = AsyncMock()
    db.commit = AsyncMock()
    yield db


def _make_docs(n: int) -> list[MagicMock]:
    docs = []
    for _ in range(n):
        d = MagicMock()
        d.id = uuid4()
        d.space_id = uuid4()
        d.user_id = uuid4()
        d.filename = "stored.bin"
        d.original_filename = "orig.bin"
        d.content_type = "text/plain"
        d.status = "ready"
        docs.append(d)
    return docs


async def test_progress_refuses_lost_ownership() -> None:
    """A refused atomic write stops work, rather than being mistaken for success."""
    redis = AsyncMock(eval=AsyncMock(return_value=0))
    with pytest.raises(ClaimLost):
        await reindex._write_progress(
            redis, "old-owner", RAGReindexStatusResponse(in_progress=True)
        )
    redis.set.assert_not_awaited()
    redis.expire.assert_not_awaited()
    redis.delete.assert_not_awaited()


async def test_reindex_never_deletes_chunks_before_reembedding():
    """The destructive pre-delete is gone (audit F001).

    The pre-durable flow deleted a document's chunks and marked it REINDEXING
    *before* re-embedding: a crash mid-embed left a chunkless document. The
    chunk swap now happens atomically inside process_document, so a plain drain
    never touches chunks itself. (AC-001 post-flip cleanup deletes old-generation
    chunks in a SEPARATE phase that validates the complete persisted attempt.)
    """
    docs = _make_docs(1)
    process = AsyncMock(return_value=True)
    with (
        patch.object(reindex, "_get_redis", AsyncMock(return_value=None)),
        patch.object(reindex, "process_document", process),
        patch.object(reindex, "get_db_context", _fake_db_context),
        patch.object(reindex, "flip_pinned_spaces_if_ready", AsyncMock()),
        patch.object(
            reindex,
            "RAGGenerationRepository",
            return_value=AsyncMock(has_unfinished_rebuilds=AsyncMock(return_value=False)),
        ),
        patch.object(reindex, "RAGChunkRepository") as chunk_repo_cls,
    ):
        assert await reindex._reindex_all_documents(
            docs,
            None,
            "owned-token",
            RAGReindexStatusResponse(in_progress=True, total_documents=len(docs)),
        )

    process.assert_awaited_once()
    kwargs = process.await_args.kwargs
    assert kwargs["document_id"] == docs[0].id
    # A plain drain delegates ALL chunk mutation to process_document's atomic
    # swap and never constructs a chunk repository of its own.
    chunk_repo_cls.assert_not_called()


async def test_reindex_lock_ttl_is_bounded_and_not_six_hours():
    """The default lock TTL is short (renewed), not the old fixed 6h wait."""
    assert settings.rag_reindex_lock_ttl_seconds <= 3600
    assert not hasattr(reindex, "REINDEX_TTL_SECONDS")  # the fixed constant is gone


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))
