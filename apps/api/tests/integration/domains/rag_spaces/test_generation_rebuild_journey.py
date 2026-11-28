"""Native RAG journeys preserve N, freeze paid work, and atomically publish complete N+1."""

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy import event, select, text, update
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.sql import ClauseElement

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.rag_spaces import processing, reindex, retrieval
from src.domains.rag_spaces.generation_repository import RAGGenerationRepository
from src.domains.rag_spaces.generations import EmbeddingGeneration, SpaceRebuild, rebuild_of
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus, RAGSpace
from src.domains.rag_spaces.repository import RAGChunkRepository
from tests.fixtures.conversation_executions import redis_client as redis_client
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_OLD = "synthetic-serving-model"
_NEW = "synthetic-replacement-model"
_LATER = "synthetic-later-configuration"
_OLD_WORDS = "The complete last known good passage."
_NEW_WORDS = "The complete replacement from the stored document."


def _vector(dimensions: int) -> list[float]:
    return [1.0] + [0.0] * (dimensions - 1)


async def _seed(
    engine: AsyncEngine, owner: UUID, storage: Path, *, leased: bool = False
) -> RAGDocument:
    """Persist an ordinary readable document and its actual original file."""
    async with AsyncSession(engine, expire_on_commit=False) as db:
        space = RAGSpace(user_id=owner, name="Synthetic generation journey")
        db.add(space)
        await db.flush()
        document = RAGDocument(
            user_id=owner,
            space_id=space.id,
            filename="content.txt",
            original_filename="content.txt",
            content_type="text/plain",
            file_size=len(_NEW_WORDS),
            status=RAGDocumentStatus.READY,
            embedding_model=_OLD,
            chunk_count=1,
            worker_id="live-source-owner" if leased else None,
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=5) if leased else None,
        )
        db.add(document)
        await db.flush()
        db.add(
            RAGChunk(
                document_id=document.id,
                space_id=space.id,
                user_id=owner,
                chunk_index=0,
                content=_OLD_WORDS,
                embedding=_vector(settings.rag_spaces_embedding_dimensions),
                embedding_model=_OLD,
            )
        )
        await db.commit()
    directory = storage / str(owner) / str(document.space_id)
    directory.mkdir(parents=True)
    (directory / document.filename).write_text(_NEW_WORDS, encoding="utf-8")
    return document


@dataclass
class _Provider:
    """Only the provider is replaced; SQL, claims, filesystem, processing and retrieval are native."""

    fail: bool = False
    drift: bool = False
    started: asyncio.Event = field(default_factory=asyncio.Event)
    release: asyncio.Event | None = None


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> _Provider:
    control = _Provider()
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    monkeypatch.setattr(settings, "rag_spaces_retrieval_min_score", 0.2)

    class Client:
        def __init__(self, generation: EmbeddingGeneration) -> None:
            self.model_name = generation.model.removeprefix("models/")
            self.output_dimensionality = generation.dimensions

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            control.started.set()
            if control.release is not None:
                await control.release.wait()
            if control.drift:
                monkeypatch.setattr(settings, "rag_spaces_embedding_model", _LATER)
                monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 1024)
            if control.fail:
                raise RuntimeError("Synthetic provider refusal")
            return [_vector(self.output_dimensionality) for _ in texts]

    async def query(
        text: str, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        assert model is not None and dimensions is not None
        return _vector(dimensions)

    monkeypatch.setattr(processing, "get_rag_embeddings", Client)
    monkeypatch.setattr(retrieval, "embed_rag_query_cached", query)
    return control


async def _prepare(engine: AsyncEngine, document: RAGDocument, dimensions: int) -> SpaceRebuild:
    async with AsyncSession(engine) as db:
        await reindex._persist_reindex_intent(db, [document.id], dimensions)
        value = await db.scalar(
            select(RAGSpace.embedding_rebuild).where(RAGSpace.id == document.space_id)
        )
        state = rebuild_of(value)
        assert state is not None
        return state


async def _read(owner: UUID) -> list[str]:
    context = await retrieval.retrieve_rag_context(owner, "complete passage")
    assert context is not None
    return [chunk.content for chunk in context.chunks]


async def _process(document: RAGDocument) -> bool:
    assert document.user_id is not None
    return await processing.process_document(
        document_id=document.id,
        space_id=document.space_id,
        user_id=document.user_id,
        filename=document.filename,
        original_filename=document.original_filename,
        content_type=document.content_type,
    )


@pytest.mark.parametrize(
    "new_model,new_dimensions", [(_NEW, 768), (_OLD, 768), (_NEW, None), (_OLD, None)]
)
async def test_rebuild_serves_complete_data_across_model_dimensions_and_configuration_drift(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
    new_model: str,
    new_dimensions: int | None,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path)
    target_dimensions = new_dimensions or settings.rag_spaces_embedding_dimensions
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", new_model)
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", target_dimensions)
    state = await _prepare(async_engine, document, target_dimensions)
    assert await _read(owner) == [_OLD_WORDS]

    provider.drift = True
    assert await _process(document)

    async with AsyncSession(async_engine) as db:
        row = await db.get(RAGDocument, document.id)
        assert row is not None
        assert row.embedding_model == new_model
        assert row.embedding_rebuild_id == state.id
        # Another configured target cannot replace this unfinished attempt.
        with pytest.raises(BaseAPIException) as error:
            await reindex._persist_reindex_intent(
                db, [document.id], settings.rag_spaces_embedding_dimensions
            )
        assert error.value.status_code == 409
        monkeypatch.setattr(settings, "rag_spaces_embedding_model", new_model)
        monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", target_dimensions)
        assert await reindex._persist_reindex_intent(db, [document.id], target_dimensions) == 0
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _LATER)
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 1024)
    await reindex.flip_pinned_spaces_if_ready()

    assert await _read(owner) == [_NEW_WORDS]
    async with AsyncSession(async_engine) as db:
        space = await db.get(RAGSpace, document.space_id)
        assert space is not None and space.embedding_rebuild is None
        chunks = list(await db.scalars(select(RAGChunk).where(RAGChunk.document_id == document.id)))
        assert chunks and all(chunk.embedding_model == new_model for chunk in chunks)
        assert all(len(chunk.embedding) == target_dimensions for chunk in chunks)


async def test_provider_failure_keeps_the_last_good_passage_readable(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path)
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 768)
    state = await _prepare(async_engine, document, 768)
    provider.fail = True

    assert not await _process(document)
    await reindex.flip_pinned_spaces_if_ready()

    assert await _read(owner) == [_OLD_WORDS]
    async with AsyncSession(async_engine) as db:
        value = await db.scalar(
            select(RAGSpace.embedding_rebuild).where(RAGSpace.id == document.space_id)
        )
        assert rebuild_of(value) == state


async def test_a_source_held_during_setup_is_queued_only_after_it_releases(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path, leased=True)
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 768)
    await _prepare(async_engine, document, 768)
    await reindex.flip_pinned_spaces_if_ready()
    assert await _read(owner) == [_OLD_WORDS]
    async with AsyncSession(async_engine) as db:
        row = await db.get(RAGDocument, document.id)
        assert row is not None and row.status == RAGDocumentStatus.READY
        assert row.worker_id == "live-source-owner"
        await db.execute(
            update(RAGDocument)
            .where(RAGDocument.id == document.id)
            .values(worker_id=None, lease_expires_at=None)
        )
        await db.commit()
    await reindex.flip_pinned_spaces_if_ready()
    assert await _process(document)
    await reindex.flip_pinned_spaces_if_ready()
    assert await _read(owner) == [_NEW_WORDS]


async def test_two_targets_cannot_claim_the_same_space(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    provider: _Provider,
    tmp_path: Path,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path)

    async def prepare(model: str) -> UUID | None:
        async with AsyncSession(async_engine) as db:
            try:
                states = await RAGGenerationRepository(db).prepare(
                    [document.id], EmbeddingGeneration(model=model, dimensions=768)
                )
                await db.commit()
                return states[document.space_id].id
            except BaseAPIException as error:
                await db.rollback()
                assert error.status_code == 409
                return None

    results = await asyncio.gather(prepare(_NEW), prepare(_LATER))
    assert sum(result is not None for result in results) == 1
    assert await _read(owner) == [_OLD_WORDS]


async def test_a_stale_attempt_cannot_flip_its_successor(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path)
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    state = await _prepare(async_engine, document, settings.rag_spaces_embedding_dimensions)
    assert await _process(document)
    async with AsyncSession(async_engine) as db:
        assert not await reindex._flip_one_space_if_ready(
            db, document.space_id, _OLD, _NEW, attempt_id=uuid4()
        )
        value = await db.scalar(
            select(RAGSpace.embedding_rebuild).where(RAGSpace.id == document.space_id)
        )
        assert rebuild_of(value) == state
    assert await _read(owner) == [_OLD_WORDS]


async def test_target_is_recorded_when_the_only_document_is_already_processing(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
) -> None:
    """A live producer is part of the rebuild scope even though setup cannot steal its lease."""
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path, leased=True)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(RAGDocument)
            .where(RAGDocument.id == document.id)
            .values(status=RAGDocumentStatus.PROCESSING)
        )
        await db.commit()
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 768)

    async def no_cache() -> None:
        return None

    monkeypatch.setattr(reindex, "_get_redis", no_cache)
    async with AsyncSession(async_engine) as db:
        result = await reindex.start_reindexation(db, run_in_background=False)
        assert result["total_documents"] == 1
        value = await db.scalar(
            select(RAGSpace.embedding_rebuild).where(RAGSpace.id == document.space_id)
        )
    state = rebuild_of(value)
    assert state is not None and state.target == EmbeddingGeneration(model=_NEW, dimensions=768)
    assert result.get("completed") is False
    assert await _read(owner) == [_OLD_WORDS]


async def test_shadow_vectors_cannot_starve_the_serving_generation(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
) -> None:
    """An ANN scan must not read shadow neighbors as evidence that the serving corpus is empty."""
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path)
    dimensions = settings.rag_spaces_embedding_dimensions
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    await _prepare(async_engine, document, dimensions)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(RAGChunk)
            .where(RAGChunk.document_id == document.id)
            .values(embedding=[0.8, 0.6] + [0.0] * (dimensions - 2))
        )
        neighbors = int(str(await db.scalar(text("SHOW hnsw.ef_search")))) * 3
        db.add_all(
            [
                RAGChunk(
                    document_id=document.id,
                    space_id=document.space_id,
                    user_id=owner,
                    chunk_index=index,
                    content="Unpublished shadow passage",
                    embedding=[1.0, 0.01 * (index + 1) / neighbors] + [0.0] * (dimensions - 2),
                    embedding_model=_NEW,
                )
                for index in range(neighbors)
            ]
        )
        await db.commit()
        # Exercise the real ANN path even for this deliberately compact corpus.
        await db.execute(text("SET LOCAL enable_seqscan = off"))
        await db.execute(text("SET LOCAL enable_sort = off"))
        statements: list[str] = []

        def capture(
            connection: Connection,
            clause: ClauseElement,
            multiple: object,
            parameters: object,
            options: object,
        ) -> None:
            statements.append(
                str(
                    clause.compile(
                        dialect=connection.dialect, compile_kwargs={"literal_binds": True}
                    )
                )
            )

        event.listen(async_engine.sync_engine, "before_execute", capture)
        try:
            rows = await RAGChunkRepository(db).search_by_similarity(
                owner, [document.space_id], _vector(dimensions), limit=1, embedding_model=_OLD
            )
        finally:
            event.remove(async_engine.sync_engine, "before_execute", capture)
        plans = [
            str((await db.execute(text("EXPLAIN (FORMAT JSON) " + statement))).scalar_one())
            for statement in statements
        ]
        assert any(f"ix_rag_chunks_embedding_{dimensions}" in plan for plan in plans), plans
    assert len(rows) == 1
    assert rows[0][0].content == _OLD_WORDS
    assert rows[0][1] == pytest.approx(0.8, abs=0.001)


@pytest.mark.parametrize("fail", [False, True])
async def test_inline_result_reports_completion_without_an_informational_cache(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
    fail: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _seed(async_engine, owner, tmp_path)
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 768)
    provider.fail = fail

    async def no_cache() -> None:
        return None

    monkeypatch.setattr(reindex, "_get_redis", no_cache)
    async with AsyncSession(async_engine) as db:
        result = await reindex.start_reindexation(db, run_in_background=False)
    assert result.get("completed") is (not fail)
    assert result["total_documents"] == 1
    assert (await reindex.get_reindex_status())["in_progress"] is fail
    assert await _read(owner) == [_OLD_WORDS if fail else _NEW_WORDS]


async def test_resume_after_publication_only_flips_without_paying_again(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path)
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 768)
    await _prepare(async_engine, document, 768)
    assert await _process(document)
    provider.started.clear()

    async def no_cache() -> None:
        return None

    monkeypatch.setattr(reindex, "_get_redis", no_cache)
    async with AsyncSession(async_engine) as db:
        result = await reindex.start_reindexation(db, run_in_background=False)
    assert result.get("completed") is True
    assert not provider.started.is_set()
    assert await _read(owner) == [_NEW_WORDS]


async def test_dimension_change_reuses_last_passages_when_the_original_is_missing(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    document = await _seed(async_engine, owner, tmp_path)
    original = tmp_path / str(owner) / str(document.space_id) / document.filename
    await asyncio.to_thread(original.unlink)
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 768)
    await _prepare(async_engine, document, 768)

    assert await _read(owner) == [_OLD_WORDS]
    assert await _process(document)
    await reindex.flip_pinned_spaces_if_ready()

    assert await _read(owner) == [_OLD_WORDS]
    async with AsyncSession(async_engine) as db:
        chunks = list(await db.scalars(select(RAGChunk).where(RAGChunk.document_id == document.id)))
        assert chunks and all(len(chunk.embedding) == 768 for chunk in chunks)


@pytest.mark.parametrize("takeover", [False, True])
async def test_the_drainer_holds_its_token_over_a_provider_wait_and_respects_takeover(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    provider: _Provider,
    tmp_path: Path,
    redis_client: Redis,
    takeover: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _seed(async_engine, owner, tmp_path)
    monkeypatch.setattr(settings, "rag_spaces_embedding_model", _NEW)
    monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 768)
    monkeypatch.setattr(settings, "rag_reindex_lock_ttl_seconds", 2)
    release = asyncio.Event()
    provider.release = release

    async def cache() -> Redis:
        return redis_client

    async def run() -> reindex.ReindexResponseData:
        async with AsyncSession(async_engine) as db:
            return await reindex.start_reindexation(db, run_in_background=False)

    monkeypatch.setattr(reindex, "_get_redis", cache)
    task = asyncio.create_task(run())
    try:
        await asyncio.wait_for(provider.started.wait(), timeout=5)
        token = await redis_client.get(reindex.REINDEX_FLAG_KEY)
        assert token is not None
        if takeover:
            await redis_client.set(reindex.REINDEX_FLAG_KEY, "successor-token", ex=30)
            await redis_client.set(reindex.REINDEX_STATUS_KEY, "successor-status", ex=30)
            result = await asyncio.wait_for(asyncio.shield(task), timeout=5)
            assert result.get("completed") is False
            assert await redis_client.get(reindex.REINDEX_FLAG_KEY) == "successor-token"
            assert await redis_client.get(reindex.REINDEX_STATUS_KEY) == "successor-status"
            assert await _read(owner) == [_OLD_WORDS]
        else:
            await asyncio.sleep(settings.rag_reindex_lock_ttl_seconds + 0.2)
            assert await redis_client.get(reindex.REINDEX_FLAG_KEY) == token
            release.set()
            result = await asyncio.wait_for(asyncio.shield(task), timeout=5)
            assert result.get("completed") is True
            assert await redis_client.get(reindex.REINDEX_FLAG_KEY) is None
            assert await _read(owner) == [_NEW_WORDS]
    finally:
        release.set()
        await task
        await redis_client.delete(reindex.REINDEX_FLAG_KEY, reindex.REINDEX_STATUS_KEY)
