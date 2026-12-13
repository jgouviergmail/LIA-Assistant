"""ADR-415's migration: the count of days, the mark of a faded fact, the directives' pin.

The upgrade adds the account's count of days (held between its bounds by a CHECK) and
the mark of a faded fact, and pins the active directives a person may have unpinned.
It pins nothing else: the unpinned facts an account already holds stay unpinned. The
downgrade drops both columns and keeps the pins.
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
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    MEMORY_PASSING_RETENTION_DAYS_DEFAULT,
    MEMORY_PASSING_RETENTION_DAYS_MAX,
    MEMORY_PASSING_RETENTION_DAYS_MIN,
)
from src.domains.memories.models import Memory
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic/versions/2026_12_10_0300-072f066e1ab0_memory_lifetimes.py"
)
_DAYS = "memory_passing_retention_days"
_CHECK = "ck_users_memory_passing_retention_days"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("memory_lifetimes", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pins(connection: Connection, ids: dict[str, UUID]) -> dict[str, bool]:
    """The pins as stored, read without the ORM (a mapped column may be absent)."""
    rows = connection.execute(
        text("SELECT id, pinned FROM memories WHERE id = ANY(:ids)"),
        {"ids": list(ids.values())},
    ).all()
    by_id = {row.id: row.pinned for row in rows}
    return {name: by_id[identity] for name, identity in ids.items()}


def _columns(connection: Connection, table: str) -> dict[str, dict[str, object]]:
    return {column["name"]: dict(column) for column in inspect(connection).get_columns(table)}


def _checks(connection: Connection) -> set[str | None]:
    return {check["name"] for check in inspect(connection).get_check_constraints("users")}


async def test_the_migration_adds_both_columns_and_pins_active_directives_only(
    async_session: AsyncSession, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = {
        "unpinned_directive": Memory(
            user_id=test_user.id, content="Answer briefly", category="procedural", pinned=False
        ),
        "retired_directive": Memory(
            user_id=test_user.id,
            content="Answer at length",
            category="procedural",
            pinned=False,
            invalidated_at=datetime.now(UTC),
        ),
        "unpinned_fact": Memory(
            user_id=test_user.id, content="A trip in April", category="event", pinned=False
        ),
        "pinned_fact": Memory(
            user_id=test_user.id, content="I was born in spring", category="personal", pinned=True
        ),
    }
    async_session.add_all(rows.values())
    await async_session.commit()
    ids = {name: row.id for name, row in rows.items()}
    module = _load()

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.downgrade()
        assert _DAYS not in _columns(connection, "users")
        assert "forgotten" not in _columns(connection, "memories")
        assert _CHECK not in _checks(connection)
        for _ in range(2):
            module.upgrade()
            days = _columns(connection, "users")[_DAYS]
            owner = User.__table__.c[_DAYS]
            assert days["nullable"] is False and owner.nullable is False
            assert days["comment"] == owner.comment
            forgotten = _columns(connection, "memories")["forgotten"]
            assert forgotten["nullable"] is False
            assert forgotten["comment"] == Memory.__table__.c["forgotten"].comment
            assert _CHECK in _checks(connection)
            # An account that existed before starts at the default count.
            assert connection.execute(
                text(f"SELECT {_DAYS} FROM users WHERE id = :id"), {"id": test_user.id}
            ).scalar_one() == (MEMORY_PASSING_RETENTION_DAYS_DEFAULT)
            assert _pins(connection, ids) == {
                "unpinned_directive": True,
                "retired_directive": False,
                "unpinned_fact": False,
                "pinned_fact": True,
            }
            module.downgrade()
            assert _DAYS not in _columns(connection, "users")
            # The pins stay: the rows the upgrade pinned are indistinguishable.
            assert _pins(connection, ids)["unpinned_directive"] is True
        module.upgrade()

    await (await async_session.connection()).run_sync(migrate)


@pytest.mark.parametrize(
    "days", [MEMORY_PASSING_RETENTION_DAYS_MIN - 1, MEMORY_PASSING_RETENTION_DAYS_MAX + 1]
)
async def test_the_count_of_days_is_held_between_its_bounds_by_the_database(
    async_session: AsyncSession, test_user: User, days: int
) -> None:
    with pytest.raises(IntegrityError):
        await async_session.execute(
            text(f"UPDATE users SET {_DAYS} = :days WHERE id = :id"),
            {"days": days, "id": test_user.id},
        )
