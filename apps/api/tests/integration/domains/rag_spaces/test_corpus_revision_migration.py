"""The real migration covers bulk writers, moves, rollback, cascades and truncation."""

from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.helpers.alembic_migrations import load_migration

pytestmark = pytest.mark.integration


async def test_populated_revision_upgrade_covers_every_sql_mutation_and_downgrades(
    async_engine: AsyncEngine,
) -> None:
    migration = load_migration("2026_11_21_2355-b25e4f6a0d93_rag_corpus_revisions.py")

    def exercise(db: Connection) -> None:
        schema = f"corpus_revision_{uuid4().hex}"
        db.execute(text(f'CREATE SCHEMA "{schema}"'))
        db.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
        db.execute(text("CREATE TABLE rag_spaces (id uuid PRIMARY KEY)"))
        db.execute(text("""
            CREATE TABLE rag_chunks (
                id int PRIMARY KEY, space_id uuid REFERENCES rag_spaces(id) ON DELETE CASCADE,
                content text, embedding_model text, embedding vector
            )
        """))
        first, second = uuid4(), uuid4()
        db.execute(text("INSERT INTO rag_spaces VALUES (:id)"), {"id": first})
        db.execute(
            text("""
            INSERT INTO rag_chunks VALUES (1, :space, 'Original fact', 'old', '[1,0.5,0.25]')
        """),
            {"space": first},
        )

        def rows() -> list[tuple[object, ...]]:
            return [tuple(row) for row in db.execute(text("SELECT * FROM rag_chunks ORDER BY id"))]

        def revision(identity: object) -> int:
            value = db.scalar(
                text("SELECT revision FROM rag_corpus_revisions WHERE id = :id"), {"id": identity}
            )
            assert isinstance(value, int)
            return value

        original = rows()
        with Operations.context(MigrationContext.configure(db)):
            migration.upgrade()
            assert rows() == original
            assert revision(first) == 0
            db.execute(text("INSERT INTO rag_spaces VALUES (:id)"), {"id": second})
            assert revision(second) == 0
            db.execute(
                text("""
                INSERT INTO rag_chunks
                SELECT n, :space, 'Batch fact', 'old', '[1,0,0]'::vector FROM generate_series(2, 101) n
            """),
                {"space": first},
            )
            assert revision(first) == 1, "One statement advances once, not once per passage"
            db.execute(
                text("UPDATE rag_chunks SET space_id = :space WHERE id = 1"), {"space": second}
            )
            assert (revision(first), revision(second)) == (2, 1)
            before_rollback = rows()
            with db.begin_nested() as transaction:
                db.execute(text("""
                    UPDATE rag_chunks SET content = 'Uncommitted', embedding_model = 'new', embedding = '[1,0]'
                    WHERE id = 2
                """))
                assert revision(first) == 3
                transaction.rollback()
            assert revision(first) == 2 and rows() == before_rollback
            db.execute(text("DELETE FROM rag_chunks WHERE id = 2"))
            assert revision(first) == 3
            db.execute(text("DELETE FROM rag_spaces WHERE id = :id"), {"id": second})
            assert db.scalar(text("SELECT count(*) FROM rag_corpus_revisions")) == 1
            assert db.scalar(text("SELECT count(*) FROM rag_chunks WHERE id = 1")) == 0
            db.execute(text("TRUNCATE rag_chunks"))
            assert revision(first) == 4
            before_downgrade = rows()
            migration.downgrade()
            assert rows() == before_downgrade
            assert db.scalar(text("SELECT count(*) FROM rag_spaces")) == 1

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.run_sync(exercise)
        finally:
            await transaction.rollback()
