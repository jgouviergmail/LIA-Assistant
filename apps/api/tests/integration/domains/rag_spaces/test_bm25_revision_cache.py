"""A warm lexical search reads SQL authority without rereading an unchanged corpus."""

import asyncio
from collections.abc import Iterator
from uuid import UUID

import pytest
from sqlalchemy import Connection, event, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.sql import ClauseElement, Select

from src.domains.rag_spaces import retrieval
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGSpace
from src.infrastructure.store.bm25_index import get_bm25_manager
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_MODEL = "synthetic-bm25-revision"
_VECTOR = [1.0, 0.0, 0.0]


@pytest.fixture
def corpus_reads() -> Iterator[list[str]]:
    """Observe actual corpus SELECTs; no repository or database boundary is replaced."""
    statements: list[str] = []

    def capture(
        connection: Connection,
        clause: ClauseElement,
        multiparams: object,
        params: object,
        options: object,
    ) -> None:
        if isinstance(clause, Select) and list(clause.selected_columns.keys()) == ["id", "content"]:
            if "rag_chunks" in str(clause):
                statements.append(str(clause))

    event.listen(Engine, "before_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_execute", capture)


async def _corpus(engine: AsyncEngine, owner: UUID) -> tuple[UUID, list[UUID]]:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        space = RAGSpace(user_id=owner, name="Synthetic corpus", serving_embedding_model=_MODEL)
        db.add(space)
        await db.flush()
        document = RAGDocument(
            user_id=owner,
            space_id=space.id,
            filename="synthetic.txt",
            original_filename="synthetic.txt",
            file_size=50,
            content_type="text/plain",
            status="ready",
            embedding_model=_MODEL,
            chunk_count=3,
        )
        db.add(document)
        await db.flush()
        chunks = [
            RAGChunk(
                document_id=document.id,
                user_id=owner,
                space_id=space.id,
                chunk_index=i,
                content=words,
                embedding=list(_VECTOR),
                embedding_model=_MODEL,
            )
            for i, words in enumerate(("alpha one", "beta two", "gamma three"))
        ]
        db.add_all(chunks)
        await db.commit()
        return space.id, [chunk.id for chunk in chunks]


@pytest.fixture(autouse=True)
def synthetic_embeddings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the paid provider is replaced; scope, snapshots and ranking execute normally."""

    async def embed(
        query: str, *, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        assert model == _MODEL and dimensions == len(_VECTOR)
        return list(_VECTOR)

    monkeypatch.setattr(retrieval, "embed_rag_query_cached", embed)


async def test_warm_search_reads_no_corpus_and_a_committed_edit_invalidates_it(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    corpus_reads: list[str],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    _, chunks = await _corpus(async_engine, owner)
    first = await retrieval.retrieve_rag_context(owner, "alpha", min_score=0.2)
    assert first is not None and len(first.chunks) == 3
    assert len(corpus_reads) == 1
    corpus_reads.clear()

    second = await retrieval.retrieve_rag_context(owner, "beta", min_score=0.2)
    assert second is not None and len(second.chunks) == 3
    assert corpus_reads == [], "A warm index must not fetch the unchanged passage texts again"

    async with AsyncSession(async_engine) as writer:
        await writer.execute(
            update(RAGChunk).where(RAGChunk.id == chunks[0]).values(content="delta four")
        )
        await writer.commit()
    changed = await retrieval.retrieve_rag_context(owner, "delta", min_score=0.2)
    assert changed is not None and any(c.content == "delta four" for c in changed.chunks)
    assert len(corpus_reads) == 1


async def test_revision_and_corpus_roll_back_together(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    space, chunks = await _corpus(async_engine, owner)
    statement = text("SELECT revision FROM rag_corpus_revisions WHERE id = :space")
    async with AsyncSession(async_engine) as db:
        before = await db.scalar(statement, {"space": space})
        assert isinstance(before, int)
        await db.execute(
            update(RAGChunk).where(RAGChunk.id == chunks[0]).values(content="rolled back")
        )
        assert await db.scalar(statement, {"space": space}) > before
        await db.rollback()
        assert await db.scalar(statement, {"space": space}) == before


async def test_concurrent_cold_queries_share_one_corpus_read(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    corpus_reads: list[str],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _corpus(async_engine, owner)
    results = await asyncio.gather(
        *(
            retrieval.retrieve_rag_context(owner, query, min_score=0.2)
            for query in ("alpha", "beta", "gamma", "one", "two", "three")
        )
    )
    assert all(result is not None and len(result.chunks) == 3 for result in results)
    assert len(corpus_reads) == 1


async def test_concurrent_writers_advance_without_lost_updates(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    space, chunks = await _corpus(async_engine, owner)
    statement = text("SELECT revision FROM rag_corpus_revisions WHERE id = :space")
    async with AsyncSession(async_engine) as db:
        before = await db.scalar(statement, {"space": space})
    assert isinstance(before, int)

    async def write(identity: UUID) -> None:
        async with AsyncSession(async_engine) as db:
            await db.execute(
                update(RAGChunk).where(RAGChunk.id == identity).values(content="Committed")
            )
            await db.commit()

    await asyncio.gather(*(write(identity) for identity in chunks))
    async with AsyncSession(async_engine) as db:
        assert await db.scalar(statement, {"space": space}) == before + len(chunks)


async def test_a_warm_cache_never_bypasses_the_current_owner_or_active_scope(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    space, _ = await _corpus(async_engine, owner)
    assert await retrieval.retrieve_rag_context(owner, "alpha", min_score=0.2) is not None
    assert await retrieval.retrieve_rag_context(stranger, "alpha", min_score=0.2) is None
    async with AsyncSession(async_engine) as db:
        await db.execute(update(RAGSpace).where(RAGSpace.id == space).values(is_active=False))
        await db.commit()
    assert await retrieval.retrieve_rag_context(owner, "alpha", min_score=0.2) is None


@pytest.fixture(autouse=True)
def isolated_bm25_cache() -> Iterator[None]:
    get_bm25_manager.cache_clear()
    yield
    get_bm25_manager.cache_clear()
