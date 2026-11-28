"""Reconcile the measured legacy schema without weakening provenance or losing rows."""

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, delete, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.interests.models import UserInterest
from src.domains.journals.models import JournalEntry
from src.domains.shared.provenance import ProvenanceReference
from src.domains.users.models import User
from src.infrastructure.database.schema_drift import structural_diffs

pytestmark = pytest.mark.integration


def _migration() -> ModuleType:
    """Load the immutable revision without importing the application's Alembic env."""
    path = (
        Path(__file__).resolve().parents[2]
        / "alembic/versions/2026_11_17_0900-c7d29e4a6b81_reconcile_historical_schema.py"
    )
    spec = importlib.util.spec_from_file_location("historical_reconciliation", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _exercise(
    connection: Connection, legacy: bool, owner: UUID, entry: UUID, interest: UUID
) -> None:
    """Exercise real PostgreSQL DDL, constraints and cascades inside a rollback scope."""
    migration = _migration()
    original = uuid4()
    table = ProvenanceReference.__table__
    connection.execute(table.insert().values(id=original, user_id=owner, journal_entry_id=entry))
    if legacy:
        connection.execute(
            text("ALTER TABLE provenance_references DROP COLUMN interest_id CASCADE")
        )
        connection.execute(
            text(
                "ALTER TABLE provenance_references ADD CONSTRAINT ck_provenance_exactly_one_subject "
                "CHECK ((journal_entry_id IS NOT NULL)::int + (memory_id IS NOT NULL)::int = 1)"
            )
        )
        connection.execute(text("COMMENT ON COLUMN users.live_preferences IS NULL"))
    else:
        connection.execute(table.insert().values(user_id=owner, interest_id=interest))
    with Operations.context(MigrationContext.configure(connection)):
        migration.upgrade()
        assert not structural_diffs(connection)
        assert connection.scalar(select(table.c.id).where(table.c.id == original)) == original
        connection.execute(table.insert().values(user_id=owner, interest_id=interest))
        for subjects in ({}, {"journal_entry_id": entry, "interest_id": interest}):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(table.insert().values(user_id=owner, **subjects))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(table.insert().values(user_id=owner, interest_id=uuid4()))
        before = list(connection.scalars(select(table.c.id).order_by(table.c.id)))
        migration.downgrade()
        migration.upgrade()
        assert list(connection.scalars(select(table.c.id).order_by(table.c.id))) == before
        assert not structural_diffs(connection)
    connection.execute(delete(UserInterest).where(UserInterest.id == interest))
    assert list(connection.scalars(select(table.c.id))) == [original]
    checks = inspect(connection).get_check_constraints("provenance_references")
    assert len(checks) == 1 and "interest_id" in checks[0]["sqltext"]


@pytest.mark.parametrize("legacy", [False, True], ids=["canonical-parent", "measured-legacy"])
async def test_reconciliation_preserves_records_and_the_canonical_parent(
    async_engine: AsyncEngine, legacy: bool
) -> None:
    """Both upgrade paths retain records; downgrade never removes parent-owned data."""
    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            async with AsyncSession(connection) as db:
                owner = User(email=f"schema-{uuid4()}@example.test", full_name="Schema fixture")
                db.add(owner)
                await db.flush()
                entry = JournalEntry(
                    user_id=owner.id,
                    title="Fixture",
                    content="Fixture",
                    theme="learnings",
                    char_count=7,
                )
                interest = UserInterest(
                    user_id=owner.id, topic="Fixture", last_mentioned_at=datetime.now(UTC)
                )
                db.add_all([entry, interest])
                await db.flush()
                await connection.run_sync(_exercise, legacy, owner.id, entry.id, interest.id)
        finally:
            await transaction.rollback()


async def test_invalid_legacy_row_aborts_the_entire_repair(async_engine: AsyncEngine) -> None:
    """A failed revalidation rolls back column, FK and index creation together."""
    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.execute(
                text("ALTER TABLE provenance_references DROP COLUMN interest_id CASCADE")
            )
            await connection.execute(
                text(
                    "ALTER TABLE provenance_references ADD CONSTRAINT "
                    "ck_provenance_exactly_one_subject CHECK (true)"
                )
            )
            async with AsyncSession(connection) as db:
                owner = User(email=f"invalid-schema-{uuid4()}@example.test", full_name="Fixture")
                db.add(owner)
                await db.flush()
                await connection.execute(
                    text(
                        "INSERT INTO provenance_references "
                        "(id, user_id, created_at, updated_at, captured_at, outcome) "
                        "VALUES (:id, :owner, now(), now(), now(), 'origin')"
                    ),
                    {"id": uuid4(), "owner": owner.id},
                )

                def repair(sync: Connection) -> None:
                    with Operations.context(MigrationContext.configure(sync)):
                        _migration().upgrade()

                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.run_sync(repair)
                columns = await connection.run_sync(
                    lambda sync: inspect(sync).get_columns("provenance_references")
                )
                assert "interest_id" not in {column["name"] for column in columns}
                assert (
                    await connection.scalar(text("SELECT count(*) FROM provenance_references")) == 1
                )
        finally:
            await transaction.rollback()
