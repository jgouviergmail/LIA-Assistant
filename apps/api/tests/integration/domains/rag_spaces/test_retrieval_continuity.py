"""Real readers keep serving during generation changes, without a transaction over embedding."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import reindex, retrieval
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus, RAGSpace
from tests.helpers.committed_users import commit_owner
from tests.helpers.interleaved_sql_read import interleaved_read

pytestmark = pytest.mark.integration

_OLD = "retrieval-old-generation"
_NEW = "retrieval-new-generation"


async def _generations(
    engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> tuple[UUID, list[float]]:
    """Commit both generations; only the old one is serving until the native flip."""
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    monkeypatch.setattr(settings, "rag_spaces_retrieval_min_score", 0.2)
    async with AsyncSession(engine) as db:
        dimensions = settings.rag_spaces_embedding_dimensions
        vector = [1.0] + [0.0] * (dimensions - 1)
        space_id = uuid4()
        space = RAGSpace(
            id=space_id, user_id=owner, name="Synthetic continuity", serving_embedding_model=_OLD
        )
        db.add(space)
        await db.flush()
        document = RAGDocument(
            user_id=owner,
            space_id=space.id,
            filename="continuity.txt",
            original_filename="continuity.txt",
            file_size=10,
            content_type="text/plain",
            status=RAGDocumentStatus.READY,
            chunk_count=1,
            embedding_model=_NEW,
        )
        db.add(document)
        await db.flush()
        for model in (_OLD, _NEW):
            db.add(
                RAGChunk(
                    document_id=document.id,
                    user_id=owner,
                    space_id=space.id,
                    chunk_index=0,
                    content=f"A complete fact from {model}",
                    embedding=vector,
                    embedding_model=model,
                )
            )
        await db.commit()
    return space_id, vector


async def test_embedding_wait_holds_no_idle_sql_transaction(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Observe PostgreSQL while the provider boundary is waiting, not from code shape."""
    owner = await commit_owner(async_engine, committed_user_ids)
    _, vector = await _generations(async_engine, owner, monkeypatch)
    observations: list[int] = []

    async def embed(
        query: str, *, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        async with AsyncSession(async_engine) as observer:
            held: int = (
                await observer.execute(
                    text(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE datname = current_database() AND pid <> pg_backend_pid() "
                        "AND state = 'idle in transaction' AND query ILIKE '%rag_spaces%'"
                    )
                )
            ).scalar_one()
        observations.append(held)
        return vector

    monkeypatch.setattr(retrieval, "embed_rag_query_cached", embed)
    result = await retrieval.retrieve_rag_context(owner, "complete fact")

    assert result is not None and result.chunks
    assert observations and not any(observations)


async def test_a_flip_during_embedding_does_not_erase_the_readers_result(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An independently committed native flip must leave the request with a full result."""
    owner = await commit_owner(async_engine, committed_user_ids)
    space, vector = await _generations(async_engine, owner, monkeypatch)
    requested: list[str | None] = []

    async def embed(
        query: str, *, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        requested.append(model)
        if len(requested) == 1:
            async with AsyncSession(async_engine) as writer:
                assert await reindex._flip_one_space_if_ready(writer, space, _OLD, _NEW)
        return vector

    monkeypatch.setattr(retrieval, "embed_rag_query_cached", embed)
    result = await retrieval.retrieve_rag_context(owner, "complete fact")

    assert result is not None
    assert [chunk.content for chunk in result.chunks] == [f"A complete fact from {_NEW}"]
    assert len(requested) <= 2


async def test_a_flip_after_the_sql_snapshot_keeps_its_complete_old_result(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An atomic writer cannot split the reader's metadata and chunk snapshots."""
    owner = await commit_owner(async_engine, committed_user_ids)
    space, vector = await _generations(async_engine, owner, monkeypatch)

    async def embed(
        query: str, *, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        return vector

    async def flip() -> None:
        async with AsyncSession(async_engine) as writer:
            assert await reindex._flip_one_space_if_ready(writer, space, _OLD, _NEW)

    monkeypatch.setattr(retrieval, "embed_rag_query_cached", embed)
    # The first scope read closes before embedding; the second starts the
    # metadata/chunk snapshot. Commit the independent flip after that read.
    async with interleaved_read("rag_spaces", flip, skip=1):
        result = await retrieval.retrieve_rag_context(owner, "complete fact")

    assert result is not None
    assert [chunk.content for chunk in result.chunks] == [f"A complete fact from {_OLD}"]
    current = await retrieval.retrieve_rag_context(owner, "complete fact")
    assert current is not None
    assert [chunk.content for chunk in current.chunks] == [f"A complete fact from {_NEW}"]


async def test_a_space_paused_during_embedding_contributes_no_words(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Revalidation honors the current scope before it reads or returns any passages."""
    owner = await commit_owner(async_engine, committed_user_ids)
    space, vector = await _generations(async_engine, owner, monkeypatch)
    calls = 0

    async def embed(
        query: str, *, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        nonlocal calls
        calls += 1
        async with AsyncSession(async_engine) as writer:
            await writer.execute(
                update(RAGSpace).where(RAGSpace.id == space).values(is_active=False)
            )
            await writer.commit()
        return vector

    monkeypatch.setattr(retrieval, "embed_rag_query_cached", embed)
    result = await retrieval.retrieve_rag_context(owner, "complete fact")

    assert result is not None and not result.chunks and result.spaces_searched == 0
    assert calls == 1
