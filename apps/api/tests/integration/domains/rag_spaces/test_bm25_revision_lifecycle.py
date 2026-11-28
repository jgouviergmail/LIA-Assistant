"""Cold lexical work owns no SQL transaction and survives a disconnected waiter."""

import asyncio
from threading import Event
from uuid import UUID

import pytest
from rank_bm25 import BM25Okapi
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.rag_spaces import retrieval
from src.domains.rag_spaces.corpus_revision import RAGCorpusRevision
from src.domains.rag_spaces.models import RAGChunk, RAGSpace
from src.infrastructure.store.bm25_index import get_bm25_manager
from src.infrastructure.utils.single_flight import in_flight_count
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.rag_spaces.test_bm25_revision_cache import (
    _corpus,
)
from tests.integration.domains.rag_spaces.test_bm25_revision_cache import (
    corpus_reads as corpus_reads,
)
from tests.integration.domains.rag_spaces.test_bm25_revision_cache import (
    isolated_bm25_cache as isolated_bm25_cache,
)
from tests.integration.domains.rag_spaces.test_bm25_revision_cache import (
    synthetic_embeddings as synthetic_embeddings,
)

pytestmark = pytest.mark.integration


async def test_cancelled_cold_reader_leaves_shared_build_and_sql_connections_usable(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    corpus_reads: list[str],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _corpus(async_engine, owner)
    started = asyncio.Event()
    release = Event()
    loop = asyncio.get_running_loop()
    manager = get_bm25_manager()
    original = manager.get_or_build_index

    def blocked_build(
        key: str, documents: list[str], identities: list[str], *, corpus_revision: str | None = None
    ) -> tuple[BM25Okapi, list[str]]:
        loop.call_soon_threadsafe(started.set)
        assert release.wait(10), "The test must always release the CPU worker"
        return original(key, documents, identities, corpus_revision=corpus_revision)

    monkeypatch.setattr(manager, "get_or_build_index", blocked_build)
    first = asyncio.create_task(retrieval.retrieve_rag_context(owner, "alpha", min_score=0.2))
    second = asyncio.create_task(retrieval.retrieve_rag_context(owner, "beta", min_score=0.2))
    try:
        async with asyncio.timeout(5):
            await started.wait()
        async with AsyncSession(async_engine) as observer:
            held = list(await observer.execute(text("""
                        SELECT pid, state FROM pg_stat_activity
                        WHERE datname = current_database() AND pid <> pg_backend_pid()
                          AND xact_start IS NOT NULL
                    """)))
        assert held == [], "CPU work must hold no transaction or pooled SQL connection"
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert not second.done()
        release.set()
        async with asyncio.timeout(5):
            result = await second
        assert result is not None and len(result.chunks) == 3
        assert len(corpus_reads) == 1
        assert in_flight_count() == 0
        assert await retrieval.retrieve_rag_context(owner, "gamma", min_score=0.2) is not None
        assert len(corpus_reads) == 1
    finally:
        release.set()
        await asyncio.gather(first, second, return_exceptions=True)


async def test_space_deletion_waits_for_chunk_writer_without_reversing_lock_order(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    space, chunks = await _corpus(async_engine, owner)
    async with AsyncSession(async_engine) as writer, AsyncSession(async_engine) as remover:
        await writer.execute(
            update(RAGChunk).where(RAGChunk.id == chunks[0]).values(content="Concurrent edit")
        )
        remover_pid = await remover.scalar(text("SELECT pg_backend_pid()"))

        async def remove() -> None:
            await remover.execute(delete(RAGSpace).where(RAGSpace.id == space))
            await remover.commit()

        pending = asyncio.create_task(remove())
        try:
            async with asyncio.timeout(5):
                async with AsyncSession(async_engine) as observer:
                    while not await observer.scalar(
                        text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"),
                        {"pid": remover_pid},
                    ):
                        assert not pending.done(), "Deletion must meet the actual writer lock"
                        await observer.rollback()
                        await asyncio.sleep(0.01)
            await writer.commit()
            async with asyncio.timeout(5):
                await pending
        finally:
            await writer.rollback()
            if not pending.done():
                pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
    async with AsyncSession(async_engine) as observer:
        assert await observer.get(RAGSpace, space) is None
        assert await observer.get(RAGCorpusRevision, space) is None
        assert await observer.scalar(select(RAGChunk.id).where(RAGChunk.space_id == space)) is None
