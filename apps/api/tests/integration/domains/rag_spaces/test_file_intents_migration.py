"""Rollback cannot discard the only coordinates of any unfinished RAG file or tree effect."""

from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.helpers.alembic_migrations import load_migration

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("kind", "status"),
    [
        ("file", "writing"),
        ("file", "retired"),
        ("file", "removing"),
        ("space", "retired"),
        ("space", "removing"),
    ],
)
async def test_populated_journal_refuses_downgrade_and_keeps_its_recovery_coordinates(
    async_engine: AsyncEngine, kind: str, status: str
) -> None:
    migration = load_migration("2026_11_21_0745-d81f0a2796e3_rag_file_intents.py")

    def exercise(connection: Connection) -> None:
        schema = f"rag_io_{uuid4().hex}"
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            identity = uuid4()
            connection.execute(
                text(
                    "INSERT INTO rag_file_intents "
                    "(id,user_id,space_id,filename,kind,status,worker_id,owner_token,allow_unobserved) "
                    "VALUES (:id,:user_id,:space_id,:filename,:kind,:status,:worker,:token,false)"
                ),
                {
                    "id": identity,
                    "user_id": uuid4(),
                    "space_id": uuid4(),
                    "filename": "candidate.txt" if kind == "file" else "",
                    "kind": kind,
                    "status": status,
                    "worker": uuid4() if status != "retired" else None,
                    "token": uuid4() if status != "retired" else None,
                },
            )
            with pytest.raises(RuntimeError, match="Resolve RAG file intents"):
                migration.downgrade()
            assert connection.scalar(text("SELECT id FROM rag_file_intents")) == identity
            assert not inspect(connection).get_foreign_keys("rag_file_intents")
            connection.execute(text("DELETE FROM rag_file_intents"))
            migration.downgrade()
            assert not inspect(connection).has_table("rag_file_intents")
            migration.upgrade()
            assert connection.scalar(text("SELECT count(*) FROM rag_file_intents")) == 0

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.run_sync(exercise)
        finally:
            await transaction.rollback()
