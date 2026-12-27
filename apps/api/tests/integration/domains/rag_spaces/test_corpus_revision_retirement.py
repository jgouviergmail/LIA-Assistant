"""The per-space corpus revisions leave with the in-memory lexical index they kept fresh.

ADR-242 amendment 2026-12-21: the lexical road reads the passages' words in the database,
so nothing reads ``rag_corpus_revisions`` any more. Migration ``22910f87dbba`` drops the
table, its two functions and its five triggers; its downgrade puts them back as the
migration that created them (``b25e4f6a0d93``) did, every existing space seeded. Proven on
a disposable schema of the test database: the state before, the drop, the passages
writing as before, the way back.
"""

from collections.abc import Callable
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.helpers.alembic_migrations import load_migration

pytestmark = pytest.mark.integration

CREATED = "2026_11_21_2355-b25e4f6a0d93_rag_corpus_revisions.py"
DROPPED = "2026_12_21_1630-22910f87dbba_drop_rag_corpus_revisions.py"


def _authority(db: Connection) -> tuple[bool, list[str], list[str]]:
    """Whether the table exists, and the names of its triggers and functions, in this schema."""
    table = db.scalar(
        text(
            "SELECT count(*) FROM pg_class WHERE relname = 'rag_corpus_revisions' "
            "AND relnamespace = current_schema()::regnamespace"
        )
    )
    triggers = list(
        db.scalars(
            text(
                "SELECT tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                "WHERE c.relnamespace = current_schema()::regnamespace "
                "AND tgname LIKE 'rag_corpus_revision%' ORDER BY tgname"
            )
        )
    )
    functions = list(
        db.scalars(
            text(
                "SELECT proname FROM pg_proc WHERE pronamespace = current_schema()::regnamespace "
                "AND proname LIKE 'rag_corpus_revision%' ORDER BY proname"
            )
        )
    )
    return bool(table), triggers, functions


def _schema(db: Connection) -> tuple[UUID, Callable[[], list[tuple[object, ...]]]]:
    """A disposable schema holding the two tables the triggers watch, one space, one passage."""
    schema = f"corpus_retirement_{uuid4().hex}"
    db.execute(text(f'CREATE SCHEMA "{schema}"'))
    db.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
    db.execute(text("CREATE TABLE rag_spaces (id uuid PRIMARY KEY)"))
    db.execute(
        text(
            "CREATE TABLE rag_chunks (id int PRIMARY KEY, "
            "space_id uuid REFERENCES rag_spaces(id) ON DELETE CASCADE, content text)"
        )
    )
    space = uuid4()
    db.execute(text("INSERT INTO rag_spaces VALUES (:id)"), {"id": space})
    db.execute(text("INSERT INTO rag_chunks VALUES (1, :space, 'Kept fact')"), {"space": space})

    def rows() -> list[tuple[object, ...]]:
        return [tuple(row) for row in db.execute(text("SELECT * FROM rag_chunks ORDER BY id"))]

    return space, rows


async def test_the_drop_removes_the_whole_authority_and_passages_write_as_before(
    async_engine: AsyncEngine,
) -> None:
    created, dropped = load_migration(CREATED), load_migration(DROPPED)

    def exercise(db: Connection) -> None:
        space, rows = _schema(db)
        with Operations.context(MigrationContext.configure(db)):
            created.upgrade()
            table, triggers, functions = _authority(db)
            assert table and len(triggers) == 5 and len(functions) == 2
            before = rows()

            dropped.upgrade()

            assert _authority(db) == (False, [], [])
            assert rows() == before
            db.execute(
                text("INSERT INTO rag_chunks VALUES (2, :space, 'New fact')"), {"space": space}
            )
            db.execute(text("UPDATE rag_chunks SET content = 'Edited fact' WHERE id = 2"))
            db.execute(text("DELETE FROM rag_chunks WHERE id = 1"))
            db.execute(text("INSERT INTO rag_spaces VALUES (:id)"), {"id": uuid4()})
            db.execute(text("TRUNCATE rag_chunks"))
            assert rows() == []

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.run_sync(exercise)
        finally:
            await transaction.rollback()


async def test_the_downgrade_restores_the_authority_as_it_was_created(
    async_engine: AsyncEngine,
) -> None:
    created, dropped = load_migration(CREATED), load_migration(DROPPED)

    def exercise(db: Connection) -> None:
        space, rows = _schema(db)
        with Operations.context(MigrationContext.configure(db)):
            created.upgrade()
            expected = _authority(db)
            dropped.upgrade()
            later = uuid4()
            db.execute(text("INSERT INTO rag_spaces VALUES (:id)"), {"id": later})

            dropped.downgrade()

            assert _authority(db) == expected
            seeded = dict(
                db.execute(text("SELECT id, revision FROM rag_corpus_revisions")).tuples().all()
            )
            assert seeded == {space: 0, later: 0}
            db.execute(
                text("INSERT INTO rag_chunks VALUES (2, :space, 'New fact')"), {"space": space}
            )
            revision = db.scalar(
                text("SELECT revision FROM rag_corpus_revisions WHERE id = :id"), {"id": space}
            )
            assert revision == 1, "a passage written after the way back moves its space's revision"
            assert len(rows()) == 2

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.run_sync(exercise)
        finally:
            await transaction.rollback()
