"""The real migration retains populated vectors and refuses lossy downgrades."""

from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.rag_spaces.generation_repository import ensure_generation_index
from tests.helpers.alembic_migrations import load_migration

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("refusal", ["unfinished", "mixed", "oversized"])
async def test_populated_upgrade_and_refused_downgrade_preserve_every_passage(
    async_engine: AsyncEngine, refusal: str
) -> None:
    migration = load_migration("2026_11_21_1240-e92b1c3d7a60_rag_generation_dimensions.py")

    def exercise(connection: Connection) -> None:
        schema = f"rag_generation_{uuid4().hex}"
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
        connection.execute(
            text("CREATE TABLE rag_spaces (id int PRIMARY KEY, serving_embedding_model text)")
        )
        connection.execute(text("CREATE TABLE rag_documents (id int PRIMARY KEY)"))
        connection.execute(
            text("CREATE TABLE rag_chunks (id int PRIMARY KEY, content text, embedding vector(3))")
        )
        connection.execute(
            text(
                "CREATE INDEX ix_rag_chunks_embedding ON rag_chunks USING hnsw (embedding vector_cosine_ops)"
            )
        )
        connection.execute(text("INSERT INTO rag_spaces (id) VALUES (1)"))
        connection.execute(text("INSERT INTO rag_documents VALUES (1)"))
        connection.execute(
            text("INSERT INTO rag_chunks VALUES (1, 'Last known good', '[1,0.25,0.5]')")
        )

        def passages() -> list[tuple[int, str, str]]:
            return [
                (identity, words, vector)
                for identity, words, vector in connection.execute(
                    text("SELECT id, content, embedding::text FROM rag_chunks ORDER BY id")
                )
            ]

        original = passages()
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            assert passages() == original
            assert connection.scalar(text("SELECT embedding_rebuild IS NULL FROM rag_spaces"))
            if refusal == "unfinished":
                connection.execute(
                    text(
                        'UPDATE rag_spaces SET embedding_rebuild = \'{"id": "unfinished"}\'::jsonb'
                    )
                )
                reason = "Finish RAG generation rebuilds"
            elif refusal == "mixed":
                connection.execute(
                    text("INSERT INTO rag_chunks VALUES (2, 'New generation', '[1,0,0,0]')")
                )
                reason = "Mixed RAG dimensions"
            else:
                connection.execute(
                    text("UPDATE rag_chunks SET embedding = CAST(:vector AS vector)"),
                    {"vector": "[" + ",".join(["1"] + ["0"] * 2000) + "]"},
                )
                reason = "previous full precision index limit"
            before_refusal = passages()
            with pytest.raises(RuntimeError, match=reason):
                migration.downgrade()
            assert passages() == before_refusal

            connection.execute(text("UPDATE rag_spaces SET embedding_rebuild = NULL"))
            connection.execute(text("DELETE FROM rag_chunks WHERE id = 2"))
            connection.execute(text("UPDATE rag_chunks SET embedding = '[1,0.25,0.5]'"))
            migration.downgrade()
            assert passages() == original
            migration.upgrade()
            assert passages() == original

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.run_sync(exercise)
        finally:
            await transaction.rollback()


@pytest.mark.parametrize("operation", ["upgrade", "downgrade", "runtime"])
async def test_hnsw_build_survives_container_shared_memory_limit(
    async_engine: AsyncEngine, operation: str
) -> None:
    """Force the production parallel-build path at 128 MiB on Docker's 64 MiB /dev/shm.

    A table reloption makes the worker decision independent of fixture size.
    The oracle is actual DDL plus retained rows, never a mock of CREATE INDEX.
    """
    migration = load_migration("2026_11_21_1240-e92b1c3d7a60_rag_generation_dimensions.py")
    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            schema = f"rag_index_memory_{uuid4().hex}"
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            await connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
            await connection.execute(
                text("CREATE TABLE rag_spaces (id int PRIMARY KEY, serving_embedding_model text)")
            )
            await connection.execute(text("CREATE TABLE rag_documents (id int PRIMARY KEY)"))
            await connection.execute(
                text("CREATE TABLE rag_chunks (id int PRIMARY KEY, embedding vector(3))")
            )
            await connection.execute(
                text(
                    "INSERT INTO rag_chunks SELECT n, '[1,0.25,0.5]'::vector FROM generate_series(1,32) n"
                )
            )
            if operation == "downgrade":
                # Build the starting schema without provoking the unrelated upgrade path.
                await connection.execute(text("SET LOCAL max_parallel_maintenance_workers = 0"))

                def prepare(sync: Connection) -> None:
                    with Operations.context(MigrationContext.configure(sync)):
                        migration.upgrade()

                await connection.run_sync(prepare)
            await connection.execute(text("ALTER TABLE rag_chunks SET (parallel_workers = 2)"))
            await connection.execute(text("SET LOCAL maintenance_work_mem = '128MB'"))
            await connection.execute(text("SET LOCAL max_parallel_maintenance_workers = 2"))
            await connection.execute(text("SET LOCAL min_parallel_table_scan_size = 0"))
            if operation == "runtime":
                async with AsyncSession(bind=connection) as db:
                    await ensure_generation_index(db, 3)
            else:

                def exercise(sync: Connection) -> None:
                    with Operations.context(MigrationContext.configure(sync)):
                        if operation == "upgrade":
                            migration.upgrade()
                        else:
                            migration.downgrade()

                await connection.run_sync(exercise)
            assert await connection.scalar(text("SELECT count(*) FROM rag_chunks")) == 32
            assert await connection.scalar(
                text("SELECT bool_and(embedding::text = '[1,0.25,0.5]') FROM rag_chunks")
            )
        finally:
            await transaction.rollback()
