"""The revision that lets every consolidation read the exchange history (ADR-416 amendment).

The upgrade turns the column's default to true and switches the existing accounts on;
the downgrade restores the former default and cannot restore who had the switch off.
Proven on PostgreSQL, the revision's own statements run against the test connection.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.users.models import User

pytestmark = pytest.mark.integration

_REVISION = (
    Path(__file__).resolve().parents[2]
    / "alembic/versions/2026_12_10_2100-c7e4a19d5b30_journal_reads_exchanges_by_default.py"
)
_COLUMN = "journal_consolidation_with_history"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_c7e4a19d5b30", _REVISION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _default(connection: Connection) -> str:
    """The column's server default and comment, as the database states them."""
    columns = {column["name"]: column for column in inspect(connection).get_columns("users")}
    return f"{columns[_COLUMN]['default']} / {columns[_COLUMN]['comment']}"


def _switches(connection: Connection, owners: list[UUID]) -> dict[UUID, bool]:
    rows = connection.execute(
        text(f"SELECT id, {_COLUMN} FROM users WHERE id = ANY(:owners)"), {"owners": owners}
    ).all()
    return {row[0]: bool(row[1]) for row in rows}


async def test_the_revision_follows_the_chain() -> None:
    module = _load()

    assert (module.revision, module.down_revision) == ("c7e4a19d5b30", "0b9e504e2844")


async def test_the_upgrade_switches_every_account_on_and_the_downgrade_keeps_them(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    off = User(email=f"off-{uuid4().hex[:8]}@test.local", hashed_password="x")
    on = User(email=f"on-{uuid4().hex[:8]}@test.local", hashed_password="x")
    async_session.add_all([off, on])
    await async_session.flush()
    owners = [off.id, on.id]
    module = _load()
    seen: dict[str, object] = {}

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        # The state the revision starts from: the former default, one account off.
        module.downgrade()
        connection.execute(
            text(f"UPDATE users SET {_COLUMN} = (id = :on) WHERE id = ANY(:owners)"),
            {"on": on.id, "owners": owners},
        )
        seen["default before"] = _default(connection)
        seen["before"] = _switches(connection, owners)

        module.upgrade()
        seen["default after"] = _default(connection)
        seen["after"] = _switches(connection, owners)

        module.downgrade()
        seen["default restored"] = _default(connection)
        seen["restored"] = _switches(connection, owners)
        # Leave the schema as the models declare it for the tests that follow.
        module.upgrade()

    await (await async_session.connection()).run_sync(migrate)

    before = f"false / {module._FORMER_COMMENT}"
    assert seen["default before"] == before and seen["before"] == {off.id: False, on.id: True}
    # The comment the ORM declares: the replay gate compares comments (F042).
    after = f"true / {User.__table__.c[_COLUMN].comment}"
    assert seen["default after"] == after and seen["after"] == {off.id: True, on.id: True}
    # Who had it off was not kept: the downgrade restores the default and comment alone.
    assert seen["default restored"] == before
    assert seen["restored"] == {off.id: True, on.id: True}
