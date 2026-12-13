"""ADR-406's migration: the two tables, and every SMS account keeps today's behaviour.

The SMS push switch moves into the per-event grid. An account that had turned it off
received neither a push NOR the in-app toast (the whole fan-out was cancelled), so it
lands on ``sms: {push: false, toast: false}`` and nothing else; the key leaves
``users.sms_preferences``, whose model forbids unknown keys. The downgrade puts the
switch back from the grid.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.notifications.models import NotificationNotice, NotificationPreference
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic/versions/2026_12_07_1900-d720f0ec4fd3_notification_channels_and_notices.py"
)
_TABLES = ("notification_preferences", "notification_notices")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("notification_channels", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sms_preferences(connection: Connection, ids: dict[str, UUID]) -> dict[str, Any]:
    rows = connection.execute(
        text("SELECT id, sms_preferences FROM users WHERE id = ANY(:ids)"),
        {"ids": list(ids.values())},
    ).all()
    by_id = {row.id: row.sms_preferences for row in rows}
    return {name: by_id[identity] for name, identity in ids.items()}


def _grid(connection: Connection, ids: dict[str, UUID]) -> dict[str, Any]:
    rows = connection.execute(
        text("SELECT user_id, overrides FROM notification_preferences WHERE user_id = ANY(:ids)"),
        {"ids": list(ids.values())},
    ).all()
    by_id = {row.user_id: row.overrides for row in rows}
    return {name: by_id[identity] for name, identity in ids.items() if identity in by_id}


def _tables(connection: Connection) -> set[str]:
    return set(inspect(connection).get_table_names()) & set(_TABLES)


async def test_the_sms_switch_moves_into_the_grid_and_back(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    accounts = {
        "silenced": {"ingestion_enabled": True, "assistant_enabled": True, "push_enabled": False},
        "pushed": {"ingestion_enabled": True, "assistant_enabled": False, "push_enabled": True},
        "never_set": None,
        "without_key": {"ingestion_enabled": False},
    }
    users = {
        name: User(
            email=f"sms-grid-{name}-{uuid4().hex[:6]}@example.com",
            hashed_password="x",
            is_active=True,
            sms_preferences=preferences,
        )
        for name, preferences in accounts.items()
    }
    async_session.add_all(users.values())
    await async_session.commit()
    ids = {name: user.id for name, user in users.items()}
    module = _load()

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.downgrade()
        assert _tables(connection) == set()
        # The schema starts at head: the switch as the previous revision stored it.
        connection.execute(
            text("UPDATE users SET sms_preferences = CAST(:value AS jsonb) WHERE id = :id"),
            [
                {
                    "id": ids["silenced"],
                    "value": '{"ingestion_enabled": true, '
                    '"assistant_enabled": true, "push_enabled": false}',
                },
                {
                    "id": ids["pushed"],
                    "value": '{"ingestion_enabled": true, '
                    '"assistant_enabled": false, "push_enabled": true}',
                },
            ],
        )

        module.upgrade()

        assert _tables(connection) == set(_TABLES)
        assert _grid(connection, ids) == {"silenced": {"sms": {"push": False, "toast": False}}}
        assert _sms_preferences(connection, ids) == {
            "silenced": {"ingestion_enabled": True, "assistant_enabled": True},
            "pushed": {"ingestion_enabled": True, "assistant_enabled": False},
            "never_set": None,
            "without_key": {"ingestion_enabled": False},
        }

        module.downgrade()

        assert _tables(connection) == set()
        restored = _sms_preferences(connection, ids)
        assert restored["silenced"] == {
            "ingestion_enabled": True,
            "assistant_enabled": True,
            "push_enabled": False,
        }
        # ON was the default and stays the default: nothing to write back.
        assert restored["pushed"] == {"ingestion_enabled": True, "assistant_enabled": False}
        assert restored["never_set"] is None

        module.upgrade()
        assert _grid(connection, ids) == {"silenced": {"sms": {"push": False, "toast": False}}}

    await (await async_session.connection()).run_sync(migrate)


async def test_the_upgrade_builds_what_the_models_declare(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load()

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.downgrade()
        module.upgrade()
        inspector = inspect(connection)
        for model in (NotificationPreference, NotificationNotice):
            table = model.__table__
            columns = {column["name"]: column for column in inspector.get_columns(table.name)}
            assert set(columns) == set(table.columns.keys())
            for name, column in table.columns.items():
                assert columns[name]["nullable"] is column.nullable, name
        notice_checks = {
            check["name"] for check in inspector.get_check_constraints("notification_notices")
        }
        assert "ck_notification_notices_one_target" in notice_checks
        notice_indexes = {
            index["name"]: index for index in inspector.get_indexes("notification_notices")
        }
        assert notice_indexes["uq_notification_notices_message"]["unique"]
        assert notice_indexes["uq_notification_notices_sms_message"]["unique"]
        assert "ix_notification_notices_owner_recent" in notice_indexes
        foreign_keys = {
            tuple(key["constrained_columns"]): (key["referred_table"], key["options"])
            for key in inspector.get_foreign_keys("notification_notices")
        }
        assert foreign_keys[("message_id",)][0] == "conversation_messages"
        assert foreign_keys[("user_id", "sms_message_id")][0] == "sms_messages"
        assert all(options.get("ondelete") == "CASCADE" for _, options in foreign_keys.values())
        preference_keys = inspector.get_unique_constraints("notification_preferences")
        assert any(key["column_names"] == ["user_id"] for key in preference_keys)

    await (await async_session.connection()).run_sync(migrate)
