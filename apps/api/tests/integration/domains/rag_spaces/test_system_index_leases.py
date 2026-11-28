"""Real system-index ownership: takeover, renewal, cancellation and atomic replacement."""

import asyncio
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.rag_spaces import retrieval, source_worker_runtime, system_indexer
from src.domains.rag_spaces.generations import (
    EmbeddingGeneration,
    configured_generation,
    rebuild_of,
)
from src.domains.rag_spaces.models import RAGChunk, RAGSpace
from src.domains.rag_spaces.source_worker_lease import SourceLeaseLost
from src.domains.rag_spaces.system_index_claim import SystemIndexClaim
from src.domains.rag_spaces.system_indexer import SystemSpaceIndexer
from tests.helpers.alembic_migrations import load_migration
from tests.integration.domains.rag_spaces.test_embedding_spend_bounds import budgets as budgets
from tests.integration.domains.rag_spaces.test_system_index_single_writer import (
    indexing_environment as indexing_environment,
)
from tests.integration.domains.rag_spaces.test_system_index_single_writer import (
    knowledge_dir as knowledge_dir,
)
from tests.integration.domains.rag_spaces.test_system_index_single_writer import (
    stale_system_space as stale_system_space,
)

pytestmark = pytest.mark.integration


async def _take(engine: AsyncEngine, identity: UUID) -> SystemIndexClaim | None:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        return await SystemIndexClaim.take(db, identity, configured_generation())


async def _expire(engine: AsyncEngine, identity: UUID) -> None:
    async with AsyncSession(engine) as db:
        await db.execute(
            update(RAGSpace)
            .where(RAGSpace.id == identity)
            .values(
                system_index_lease_expires_at=func.clock_timestamp() - timedelta(seconds=1),
                # An unrelated edit is never a lease renewal.
                updated_at=func.clock_timestamp() + timedelta(days=1),
            )
        )
        await db.commit()


async def _record(engine: AsyncEngine, identity: UUID) -> tuple[str | None, tuple[UUID, ...]]:
    async with AsyncSession(engine) as db:
        content_hash = await db.scalar(select(RAGSpace.content_hash).where(RAGSpace.id == identity))
        rows = tuple(
            await db.scalars(
                select(RAGChunk.id).where(RAGChunk.space_id == identity).order_by(RAGChunk.id)
            )
        )
    return content_hash, rows


async def test_expired_owner_cannot_renew_publish_or_close_its_successor(
    async_engine: AsyncEngine, stale_system_space: UUID
) -> None:
    first = await _take(async_engine, stale_system_space)
    assert first is not None
    assert await _take(async_engine, stale_system_space) is None
    await _expire(async_engine, stale_system_space)
    with pytest.raises(SourceLeaseLost):
        await first.renew()
    second = await _take(async_engine, stale_system_space)
    assert second is not None and second.rebuild.id != first.rebuild.id
    try:
        await first.close()
        async with AsyncSession(async_engine) as db:
            with pytest.raises(SourceLeaseLost):
                await first.require(db)
            await db.rollback()
            current = await second.require(db)
            assert rebuild_of(current.embedding_rebuild) == second.rebuild
            current.content_hash = "successor-published"
            await db.commit()
        with pytest.raises(SourceLeaseLost):
            await first.renew()
        assert (await _record(async_engine, stale_system_space))[0] == "successor-published"
    finally:
        await second.close()


@pytest.mark.parametrize(
    "outcome", ["success", "cancel", "lost", "invalid_vectors", "publish_failure"]
)
async def test_candidate_keeps_the_serving_corpus_until_owned_publication(
    async_engine: AsyncEngine,
    stale_system_space: UUID,
    knowledge_dir: Path,
    indexing_environment: None,
    budgets: None,
    monkeypatch: pytest.MonkeyPatch,
    outcome: str,
) -> None:
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        assert (await SystemSpaceIndexer(db).index_faq_space())["status"] == "success"
    before = await _record(async_engine, stale_system_space)
    assert before[1]
    (knowledge_dir / "extra.md").write_text("# Extra\n\n## Added?\nYes.\n", encoding="utf-8")
    entered, release, stopped, renewed = (asyncio.Event() for _ in range(4))
    renewals = 0
    original_renew = SystemIndexClaim.renew

    async def renew(claim: SystemIndexClaim) -> None:
        nonlocal renewals
        await original_renew(claim)
        renewals += 1
        if renewals >= 2:
            renewed.set()

    # This interval also bounds each SQL renewal. Fifty milliseconds made the
    # test deny a healthy owner under concurrent CI load before the provider ran.
    monkeypatch.setattr(source_worker_runtime, "_heartbeat_interval", lambda: 1.0)
    monkeypatch.setattr(SystemIndexClaim, "renew", renew)

    class Provider:
        def __init__(self, generation: EmbeddingGeneration) -> None:
            self.dimensions = generation.dimensions

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            entered.set()
            try:
                await release.wait()
                dimensions = (
                    self.dimensions - 1 if outcome == "invalid_vectors" else self.dimensions
                )
                return [[1.0] + [0.0] * (dimensions - 1) for _ in texts]
            finally:
                stopped.set()

    monkeypatch.setattr(system_indexer, "get_rag_embeddings", Provider)

    async def query_vector(
        query: str, model: str | None = None, dimensions: int | None = None
    ) -> list[float]:
        assert dimensions is not None
        return [1.0] + [0.0] * (dimensions - 1)

    monkeypatch.setattr(retrieval, "embed_rag_query_cached", query_vector)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        indexer = SystemSpaceIndexer(db)
        if outcome == "publish_failure":

            async def refuse_hash(space_id: UUID, content_hash: str) -> RAGSpace:
                raise RuntimeError("synthetic failure after inserting candidate chunks")

            monkeypatch.setattr(indexer.service, "update_system_space_hash", refuse_hash)
        task = asyncio.create_task(indexer.index_faq_space())
        try:
            await asyncio.wait_for(entered.wait(), 5)
            assert not db.in_transaction()
            assert await _record(async_engine, stale_system_space) == before
            served = await retrieval.retrieve_rag_context(None, "LIA", system_only=True)
            assert served is not None and len(served.chunks) == len(before[1])
            assert await _take(async_engine, stale_system_space) is None
            await asyncio.wait_for(renewed.wait(), 5)
            if outcome == "cancel":
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            elif outcome == "lost":
                await _expire(async_engine, stale_system_space)
                with pytest.raises(SourceLeaseLost):
                    await asyncio.wait_for(task, 5)
            else:
                release.set()
                if outcome in {"invalid_vectors", "publish_failure"}:
                    with pytest.raises(
                        ValueError if outcome == "invalid_vectors" else RuntimeError
                    ):
                        await task
                else:
                    assert (await task)["status"] == "success"
        finally:
            release.set()
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert stopped.is_set()
    if outcome != "success":
        assert await _record(async_engine, stale_system_space) == before
    else:
        after = await _record(async_engine, stale_system_space)
        assert after[0] != before[0] and len(after[1]) == len(before[1]) + 1
    async with AsyncSession(async_engine) as observer:
        space = await observer.get(RAGSpace, stale_system_space)
        assert space is not None
        assert space.embedding_rebuild is None and space.system_index_lease_expires_at is None
    # Cleanup is joined: after the task has ended, no heartbeat can revive its claim.
    assert renewals >= 2


async def test_lease_migration_preserves_records_and_refuses_to_discard_an_owner(
    async_engine: AsyncEngine,
) -> None:
    """Exercise populated upgrade/downgrade and both live and expired ownership."""
    migration = load_migration("2026_11_21_1930-a14d3e5f9c82_system_index_lease.py")

    def exercise(connection: Connection) -> None:
        connection.execute(text("CREATE SCHEMA rag_system_lease_proof"))
        connection.execute(text("SET LOCAL search_path = rag_system_lease_proof, public"))
        connection.execute(
            text(
                "CREATE TABLE rag_spaces (id int PRIMARY KEY, content_hash text, "
                "embedding_rebuild jsonb, updated_at timestamptz)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO rag_spaces VALUES (1, 'serving-corpus', "
                '\'{"id":"preserved-owner"}\', CURRENT_TIMESTAMP)'
            )
        )
        snapshot = text("SELECT id, content_hash, embedding_rebuild, updated_at FROM rag_spaces")
        before = connection.execute(snapshot).one()
        storage = connection.scalar(text("SELECT pg_relation_filenode('rag_spaces')"))
        with Operations.context(MigrationContext.configure(connection)):
            for interval in (timedelta(hours=1), timedelta(hours=-1)):
                migration.upgrade()
                assert connection.execute(snapshot).one() == before
                assert (
                    connection.scalar(text("SELECT pg_relation_filenode('rag_spaces')")) == storage
                )
                assert (
                    connection.scalar(text("SELECT system_index_lease_expires_at FROM rag_spaces"))
                    is None
                )
                connection.execute(
                    text(
                        "UPDATE rag_spaces SET system_index_lease_expires_at = "
                        "clock_timestamp() + CAST(:interval AS interval)"
                    ),
                    {"interval": interval},
                )
                with pytest.raises(RuntimeError, match="Stop indexing workers"):
                    migration.downgrade()
                assert connection.scalar(
                    text("SELECT system_index_lease_expires_at IS NOT NULL FROM rag_spaces")
                )
                connection.execute(
                    text("UPDATE rag_spaces SET system_index_lease_expires_at = NULL")
                )
                migration.downgrade()
                assert connection.execute(snapshot).one() == before
                assert (
                    connection.scalar(text("SELECT pg_relation_filenode('rag_spaces')")) == storage
                )

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.run_sync(exercise)
        finally:
            await transaction.rollback()
