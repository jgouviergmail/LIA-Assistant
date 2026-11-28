"""A native Live migration retains unknown ownership and ordinary encrypted recaps."""

import importlib.util
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine

pytestmark = pytest.mark.integration
_VERSIONS = Path(__file__).resolve().parents[4] / "alembic/versions"


def _migration(filename: str) -> ModuleType:
    """Load the actual declared migration, with no copied DDL implementation."""
    spec = importlib.util.spec_from_file_location(filename, _VERSIONS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_backfill_preserves_authority_recaps_and_refuses_unresolved_downgrade(
    async_engine: AsyncEngine,
) -> None:
    parent = _migration("2026_11_10_0800-c58d9e2f4a61_conversation_execution_authority.py")
    workers = _migration("2026_11_10_2115-a5810c2d4e61_live_reservation_work.py")
    recaps = _migration("2026_11_11_0200-d8f6b4a10c2e_standby_relay_results.py")
    migration = _migration("b7d04e92a316_native_live_destinations.py")
    owner, activity, worker, token, work = (uuid4() for _ in range(5))

    def check(connection: Connection) -> None:
        schema = f"training_live_{uuid4().hex}"
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        connection.execute(text("CREATE TABLE users (id uuid PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE training_attempts (id uuid PRIMARY KEY)"))
        connection.execute(text("INSERT INTO users VALUES (:owner)"), {"owner": owner})
        with Operations.context(MigrationContext.configure(connection)):
            parent.upgrade()
            workers.upgrade()
            recaps.upgrade()
            connection.execute(
                text(
                    "INSERT INTO conversation_executions (id,user_id,conversation_id,conversation_revision,"
                    "runtime_id,conversation_kind,kind,phase,owner_token,worker_id,run_id,stream_id,relayed,"
                    "cancellable,heartbeat_at,created_at,updated_at) VALUES "
                    "(:id,:owner,:conversation,2,:conversation,'secondary','live','recovering',"
                    ":token,:worker,'run','stream',false,false,now(),now(),now())"
                ),
                {
                    "id": activity,
                    "owner": owner,
                    "conversation": uuid4(),
                    "token": token,
                    "worker": worker,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO conversation_reservation_work (id,activity_id,worker_id,owner_token,purpose,phase,"
                    "standby_relay_settled,standby_recap) VALUES "
                    "(:id,:activity,:worker,:token,'relay','unknown',true,'synthetic-ciphertext')"
                ),
                {"id": work, "activity": activity, "worker": worker, "token": token},
            )
            before = connection.execute(
                text(
                    "SELECT id,user_id,owner_token,worker_id,fence,phase FROM conversation_executions"
                )
            ).one()
            migration.upgrade()
            assert (
                connection.execute(
                    text(
                        "SELECT id,user_id,owner_token,worker_id,fence,phase FROM live_reservations"
                    )
                ).one()
                == before
            )
            assert (
                connection.scalar(text("SELECT ordinary_execution_id FROM live_reservations"))
                == activity
            )
            assert (
                connection.scalar(
                    text("SELECT content_encrypted FROM conversation_reservation_recaps")
                )
                == "synthetic-ciphertext"
            )
            assert "standby_recap" not in {
                column["name"]
                for column in inspect(connection).get_columns("conversation_reservation_work")
            }
            with pytest.raises(RuntimeError, match="Drain every native Live"):
                migration.downgrade()
            connection.execute(
                text(
                    "UPDATE live_reservations SET phase='closed',closed_at=now(),capacity_held=false"
                )
            )
            with pytest.raises(RuntimeError, match="Drain every native Live"):
                migration.downgrade()
            connection.execute(
                text("UPDATE conversation_reservation_work SET phase='closed',closed_at=now()")
            )
            connection.execute(
                text("UPDATE conversation_executions SET phase='closed',closed_at=now()")
            )
            migration.downgrade()
            assert (
                connection.scalar(text("SELECT standby_recap FROM conversation_reservation_work"))
                == "synthetic-ciphertext"
            )
            assert not inspect(connection).has_table("live_reservations")
            assert (
                connection.scalar(text("SELECT owner_token FROM conversation_executions")) == token
            )

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.run_sync(check)
        finally:
            await transaction.rollback()
