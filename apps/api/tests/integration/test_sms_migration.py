"""The actual frozen Alembic revision must recreate its ORM contract."""

import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import CheckConstraint, inspect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from src.infrastructure.database.session import Base

pytestmark = pytest.mark.integration


async def test_sms_migration_round_trip_matches_columns_and_indexes(
    async_engine: AsyncEngine,
) -> None:
    path = (
        Path(__file__).resolve().parents[2]
        / "alembic/versions/2026_10_19_2000-1c294a7e820f_phone_ingestion_sms.py"
    )
    spec = importlib.util.spec_from_file_location("sms_migration", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    next_path = path.parent / "2026_10_20_0118-3fd106ace921_sms_proactive.py"
    next_spec = importlib.util.spec_from_file_location("sms_proactive_migration", next_path)
    assert next_spec and next_spec.loader
    proactive = importlib.util.module_from_spec(next_spec)
    next_spec.loader.exec_module(proactive)
    # The schema starts at head, where a later revision dropped the private
    # marker `proactive` adds (ADR-357 amendment 2026-10-23): it is undone
    # first and redone last, so each revision runs against the schema it expects.
    marker_path = path.parent / "2026_10_23_1430-213b9ac595c5_heartbeat_drop_sms_private_marker.py"
    marker_spec = importlib.util.spec_from_file_location("sms_private_marker_drop", marker_path)
    assert marker_spec and marker_spec.loader
    marker_drop = importlib.util.module_from_spec(marker_spec)
    marker_spec.loader.exec_module(marker_drop)
    display_path = path.parent / "2026_11_09_0400-c83a51f09d62_sms_display_index.py"
    display_spec = importlib.util.spec_from_file_location("sms_display_index", display_path)
    assert display_spec and display_spec.loader
    display_index = importlib.util.module_from_spec(display_spec)
    display_spec.loader.exec_module(display_index)
    # SMS sending (2026-11-18): both directions and the hand-off tables, undone first.
    sending_path = path.parent / "2026_11_18_2300-2e1c95ce6744_sms_sending.py"
    sending_spec = importlib.util.spec_from_file_location("sms_sending", sending_path)
    assert sending_spec and sending_spec.loader
    sending = importlib.util.module_from_spec(sending_spec)
    sending_spec.loader.exec_module(sending)
    # The address the iPhone watches, proven by a code (2026-11-19): undone first of all.
    destination_path = path.parent / "2026_11_19_0300-b8f2d6c41e73_sms_sending_destination.py"
    destination_spec = importlib.util.spec_from_file_location(
        "sms_sending_destination", destination_path
    )
    assert destination_spec and destination_spec.loader
    destination = importlib.util.module_from_spec(destination_spec)
    destination_spec.loader.exec_module(destination)
    # The banner's notices point at an SMS (ADR-406, 2026-12-07): undone before all.
    notices_path = path.parent / "2026_12_07_1900-d720f0ec4fd3_notification_channels_and_notices.py"
    notices_spec = importlib.util.spec_from_file_location("notification_notices", notices_path)
    assert notices_spec and notices_spec.loader
    notices = importlib.util.module_from_spec(notices_spec)
    notices_spec.loader.exec_module(notices)
    names = {
        "ingestion_sources",
        "ingestion_tokens",
        "ingestion_receipts",
        "ingestion_deliveries",
        "sms_messages",
        "sms_search_terms",
        "sms_sender_blocks",
        "sms_outgoing",
        "sms_sending_settings",
    }

    def cycle(connection: Connection) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            notices.downgrade()
            destination.downgrade()
            sending.downgrade()
            display_index.downgrade()
            marker_drop.downgrade()
            proactive.downgrade()
            migration.downgrade()
            assert not names & set(inspect(connection).get_table_names())
            migration.upgrade()
            proactive.upgrade()
            marker_drop.upgrade()
            display_index.upgrade()
            sending.upgrade()
            destination.upgrade()
            notices.upgrade()
        reflection = inspect(connection)
        assert {
            column["name"] for column in reflection.get_columns("heartbeat_notifications")
        } == set(Base.metadata.tables["heartbeat_notifications"].columns.keys())
        for name in names:
            assert {column["name"] for column in reflection.get_columns(name)} == set(
                Base.metadata.tables[name].columns.keys()
            )
            assert {
                index["name"]
                for index in reflection.get_indexes(name)
                if not index.get("duplicates_constraint")
            } == {index.name for index in Base.metadata.tables[name].indexes}
            model = Base.metadata.tables[name]
            expected_foreign_keys = {
                (
                    tuple(fk.column_keys),
                    fk.referred_table.name,
                    tuple(element.column.name for element in fk.elements),
                    fk.ondelete,
                )
                for fk in model.foreign_key_constraints
            }
            actual_foreign_keys = {
                (
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    tuple(fk["referred_columns"]),
                    fk["options"].get("ondelete"),
                )
                for fk in reflection.get_foreign_keys(name)
            }
            assert actual_foreign_keys == expected_foreign_keys
            assert {check["name"] for check in reflection.get_check_constraints(name)} == {
                constraint.name
                for constraint in model.constraints
                if isinstance(constraint, CheckConstraint)
            }
        assert {"sms_preferences", "ingestion_key_encrypted"} <= {
            column["name"] for column in reflection.get_columns("users")
        }

    async with async_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.run_sync(cycle)
        finally:
            await transaction.rollback()
