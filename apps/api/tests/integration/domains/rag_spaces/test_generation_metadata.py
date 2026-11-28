"""Stored generation discovery stays complete without reading every vector in a space."""

import random
from uuid import UUID

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.sql import ClauseElement

from src.domains.rag_spaces.generation_repository import RAGGenerationRepository
from src.domains.rag_spaces.models import RAGDocument, RAGSpace
from tests.helpers.alembic_migrations import load_migration
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _document(db: AsyncSession, owner: UUID, *, space: UUID | None = None) -> RAGDocument:
    """Create a genuine owned parent; the caller owns its transaction."""
    if space is None:
        parent = RAGSpace(user_id=owner, name="Synthetic generation corpus")
        db.add(parent)
        await db.flush()
        space = parent.id
    document = RAGDocument(
        user_id=owner,
        space_id=space,
        filename="generation.txt",
        original_filename="generation.txt",
        file_size=16,
        content_type="text/plain",
    )
    db.add(document)
    await db.flush()
    return document


async def _passages(
    db: AsyncSession, document: RAGDocument, model: str, dimensions: int, count: int
) -> None:
    """Use non-compressible vectors so PostgreSQL exercises real out-of-line storage."""
    rng = random.Random(dimensions)
    vector = "[" + ",".join(str(rng.random()) for _ in range(dimensions)) + "]"
    await db.execute(
        text(
            "INSERT INTO rag_chunks (id, document_id, space_id, user_id, chunk_index, "
            "content, embedding_model, embedding, created_at, updated_at) "
            "SELECT gen_random_uuid(), :document, :space, :owner, n, 'Synthetic passage', "
            ":model, CAST(:vector AS vector), CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
            "FROM generate_series(1, :count) n"
        ),
        {
            "document": document.id,
            "space": document.space_id,
            "owner": document.user_id,
            "model": model,
            "vector": vector,
            "count": count,
        },
    )


def _visited_rows(plan: object) -> int:
    """Count work rather than machine-dependent timing, including rejected candidates."""
    assert isinstance(plan, dict)
    rows, removed, loops = (
        plan.get(key, 0) for key in ("Actual Rows", "Rows Removed by Filter", "Actual Loops")
    )
    assert isinstance(rows, int) and isinstance(removed, int) and isinstance(loops, int)
    children = plan.get("Plans", [])
    assert isinstance(children, list)
    return (rows + removed) * loops + sum(_visited_rows(child) for child in children)


@pytest.mark.parametrize("passages_per_generation", [2048, 16384])
async def test_metadata_discovery_does_not_visit_every_passage(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    passages_per_generation: int,
) -> None:
    """A reintroduced DISTINCT scan must fail even on a fast or fully cached database."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        first = await _document(db, owner)
        second = await _document(db, owner)
        await _passages(db, first, "shared-model", 1536, passages_per_generation)
        await _passages(db, first, "shared-model", 768, passages_per_generation)
        await _passages(db, second, "other-model", 768, 1)
        await db.execute(text("ANALYZE rag_chunks"))
        statements: list[ClauseElement] = []

        def capture(
            connection: Connection,
            clause: ClauseElement,
            multiparams: object,
            params: object,
            options: object,
        ) -> None:
            statements.append(clause)

        event.listen(async_engine.sync_engine, "before_execute", capture)
        try:
            generations = await RAGGenerationRepository(db).stored_generations(
                [second.space_id, first.space_id]
            )
        finally:
            event.remove(async_engine.sync_engine, "before_execute", capture)
        assert {
            key: [(g.model, g.dimensions) for g in value] for key, value in generations.items()
        } == {
            first.space_id: [("shared-model", 768), ("shared-model", 1536)],
            second.space_id: [("other-model", 768)],
        }
        assert len(statements) == 1, "Discover every space in one SQL snapshot and round trip"
        sql = str(
            statements[0].compile(
                dialect=async_engine.dialect, compile_kwargs={"literal_binds": True}
            )
        )
        explained = (
            await db.execute(text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON, TIMING OFF) " + sql))
        ).scalar_one()
        assert isinstance(explained, list) and isinstance(explained[0], dict)
        # Three identities need a few index seeks, independent of passage count.
        assert _visited_rows(explained[0]["Plan"]) < 100, explained[0]


async def test_metadata_discovery_preserves_scope_and_observes_committed_changes(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """Mixed widths, quoted names, duplicates and removals cannot hide or invent an identity."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as writer:
        parents = [await _document(writer, owner) for _ in range(4)]
        first, excluded, second, empty = sorted(parents, key=lambda document: document.space_id)
        await _passages(writer, first, "model", 3, 2)
        await _passages(writer, first, "model", 5, 2)
        await _passages(writer, first, "model-next", 3, 1)
        await _passages(writer, second, "z' quoted model", 7, 1)
        await _passages(writer, excluded, "must-not-escape", 4, 1)
        scope = [second.space_id, first.space_id, first.space_id, empty.space_id]
        first_id, second_id = first.space_id, second.space_id
        await writer.commit()
        async with AsyncSession(async_engine) as reader:
            repository = RAGGenerationRepository(reader)
            actual = await repository.stored_generations(scope)
            assert {
                key: [(g.model, g.dimensions) for g in value] for key, value in actual.items()
            } == {
                first_id: [("model", 3), ("model", 5), ("model-next", 3)],
                second_id: [("z' quoted model", 7)],
            }
            await reader.commit()
            await writer.execute(
                text(
                    "DELETE FROM rag_chunks WHERE space_id = :space AND vector_dims(embedding) = 3"
                ),
                {"space": first_id},
            )
            await writer.execute(
                text("UPDATE rag_chunks SET embedding = '[1,0,0,0]' WHERE space_id = :space"),
                {"space": second_id},
            )
            await writer.commit()
            after = await repository.stored_generations(scope)
            assert {
                key: [(g.model, g.dimensions) for g in value] for key, value in after.items()
            } == {
                first_id: [("model", 5)],
                second_id: [("z' quoted model", 4)],
            }
            assert await repository.stored_generations([empty.space_id]) == {}
            assert await repository.stored_generations([]) == {}


async def test_lookup_index_migration_preserves_mixed_vectors_and_round_trips(
    async_engine: AsyncEngine,
) -> None:
    """Upgrade/downgrade add no state and never rewrite the serving vectors."""
    migration = load_migration("2026_11_21_1800-f03c2d4e8b71_rag_generation_lookup_index.py")

    def exercise(connection: Connection) -> None:
        connection.execute(text("CREATE SCHEMA rag_generation_lookup_proof"))
        connection.execute(text("SET LOCAL search_path = rag_generation_lookup_proof, public"))
        connection.execute(
            text(
                "CREATE TABLE rag_chunks (id int PRIMARY KEY, space_id uuid NOT NULL, "
                "embedding_model varchar(100) NOT NULL, embedding vector NOT NULL)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO rag_chunks VALUES "
                "(1, gen_random_uuid(), 'same-model', '[1,0.25,0.5]'), "
                "(2, gen_random_uuid(), 'same-model', '[1,0,0,0]')"
            )
        )

        def passages() -> list[tuple[int, UUID, str, str]]:
            return [
                (identity, space, model, vector)
                for identity, space, model, vector in connection.execute(
                    text(
                        "SELECT id, space_id, embedding_model, embedding::text FROM rag_chunks ORDER BY id"
                    )
                )
            ]

        before = passages()
        storage = connection.scalar(text("SELECT pg_relation_filenode('rag_chunks')"))
        with Operations.context(MigrationContext.configure(connection)):
            for _ in range(2):
                migration.upgrade()
                assert passages() == before
                assert (
                    connection.scalar(text("SELECT pg_relation_filenode('rag_chunks')")) == storage
                )
                assert connection.scalar(
                    text(
                        "SELECT indisvalid AND indisready FROM pg_index "
                        "WHERE indexrelid = 'ix_rag_chunks_generation'::regclass"
                    )
                )
                migration.downgrade()
                assert passages() == before
                assert (
                    connection.scalar(text("SELECT pg_relation_filenode('rag_chunks')")) == storage
                )
                assert (
                    connection.scalar(
                        text(
                            "SELECT to_regclass('rag_generation_lookup_proof.ix_rag_chunks_generation')"
                        )
                    )
                    is None
                )

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.run_sync(exercise)
        finally:
            await transaction.rollback()
