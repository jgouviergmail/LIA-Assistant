"""ADR-405's migration: the comparison stamp, and the directives keep their shield.

Every active directive was shielded from the retention purge by its CATEGORY alone.
That shield is withdrawn (the pin is now the only protection from forgetting), so the
upgrade pins the active directives, and nothing else. The downgrade drops the column
and keeps the pins: the rows it pinned cannot be told apart from those already pinned.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from uuid import UUID

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.memories.models import Memory
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic/versions/2026_12_07_1700-77a522764a21_memory_pin_only_forgetting.py"
)
_COLUMN = "consolidation_checked_at"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("memory_pin_only_forgetting", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pins(connection: Connection, ids: dict[str, UUID]) -> dict[str, bool]:
    """The pins as stored, read without the ORM (the column may be absent)."""
    rows = connection.execute(
        text("SELECT id, pinned FROM memories WHERE id = ANY(:ids)"),
        {"ids": list(ids.values())},
    ).all()
    by_id = {row.id: row.pinned for row in rows}
    return {name: by_id[identity] for name, identity in ids.items()}


def _has_column(connection: Connection) -> bool:
    return _COLUMN in {column["name"] for column in inspect(connection).get_columns("memories")}


async def test_the_upgrade_pins_active_directives_and_adds_the_stamp(
    async_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = {
        "active_directive": Memory(
            user_id=test_user.id, content="Answer briefly", category="procedural", pinned=False
        ),
        "retired_directive": Memory(
            user_id=test_user.id,
            content="Answer at length",
            category="procedural",
            pinned=False,
            invalidated_at=datetime.now(UTC),
        ),
        "fact": Memory(user_id=test_user.id, content="I live in Lyon", category="personal"),
        "pinned_fact": Memory(
            user_id=test_user.id, content="I was born in Nantes", category="personal", pinned=True
        ),
    }
    async_session.add_all(rows.values())
    await async_session.commit()
    ids = {name: row.id for name, row in rows.items()}
    module = _load()

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.downgrade()
        assert not _has_column(connection)
        for _ in range(2):
            module.upgrade()
            columns = {
                column["name"]: column for column in inspect(connection).get_columns("memories")
            }
            stamp = columns[_COLUMN]
            owner = Memory.__table__.c[_COLUMN]
            assert stamp["nullable"] is True and owner.nullable is True
            assert stamp["type"].timezone is True
            assert stamp["comment"] == owner.comment
            assert _pins(connection, ids) == {
                "active_directive": True,
                "retired_directive": False,
                "fact": False,
                "pinned_fact": True,
            }
            module.downgrade()
            assert not _has_column(connection)
            # The pins stay: the rows the upgrade pinned are indistinguishable.
            assert _pins(connection, ids)["active_directive"] is True
        module.upgrade()
        assert _has_column(connection)

    await (await async_session.connection()).run_sync(migrate)
