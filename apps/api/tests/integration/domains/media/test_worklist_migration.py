"""Replay the actual Media migrations against legacy rows, then refuse lossy downgrades."""

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, runtime_checkable
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration
VERSIONS = Path(__file__).resolve().parents[4] / "alembic" / "versions"
CURRENT = "2026_12_01_0400-b7e29c5d810a_media_worklist.py"


@runtime_checkable
class Migration(Protocol):
    """The two executable operations required of a revision module."""

    def upgrade(self) -> None: ...
    def downgrade(self) -> None: ...


def load(name: str) -> Migration:
    spec = importlib.util.spec_from_file_location("stream_migration_probe", VERSIONS / name)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert isinstance(module, Migration)
    return module


async def test_real_migrations_preserve_film_records_and_refuse_series_or_personal_choices(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    schema = f"stream_migration_{uuid4().hex}"
    row_id = uuid4()
    stamp = datetime(2026, 11, 29, 12, 30, tzinfo=UTC)

    def exercise(connection: Connection) -> None:
        connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
        connection.exec_driver_sql(f"SET LOCAL search_path TO {schema}, public")
        with Operations.context(MigrationContext.configure(connection)):
            for name in (
                "2026_11_26_2100-b5e1d93c7a20_media_preferences.py",
                "2026_11_27_0500-c3a91f6d2b84_media_watchlist.py",
                "2026_11_27_1200-e7a5c2d94b18_media_airing_alerts.py",
                "2026_11_28_0200-f8b6d3a05c29_media_personal_settings.py",
            ):
                load(name).upgrade()
            connection.execute(
                text(
                    """INSERT INTO media_watchlist
                (id,user_id,tmdb_id,title,original_title,release_date,poster_path,alerted_airing_at,created_at,updated_at)
                VALUES (:id,:owner,42,'Legacy film','Original','2024-02-29','/poster.jpg',:stamp,:stamp,:stamp)"""
                ),
                {"id": row_id, "owner": owner, "stamp": stamp},
            )
            connection.execute(
                text("""INSERT INTO media_preferences
                (user_id,country,created_at,updated_at) VALUES (:owner,'GB',:stamp,:stamp)"""),
                {"owner": owner, "stamp": stamp},
            )
            before = dict(
                connection.execute(text("SELECT * FROM media_watchlist")).mappings().one()
            )
            revision = load(CURRENT)
            revision.upgrade()
            after = dict(connection.execute(text("SELECT * FROM media_watchlist")).mappings().one())
            assert after.pop("kind") == "movie" and after == before
            preferences = (
                connection.execute(text("SELECT * FROM media_preferences")).mappings().one()
            )
            assert preferences["country"] == "GB" and preferences["stream_view"] == "all"
            assert preferences["favorite_stream_platforms"] == []
            revision.downgrade()
            assert (
                dict(connection.execute(text("SELECT * FROM media_watchlist")).mappings().one())
                == before
            )
            revision.upgrade()
            connection.execute(
                text("""INSERT INTO media_watchlist
                (id,user_id,tmdb_id,kind,title,created_at,updated_at)
                VALUES (:id,:owner,42,'tv','Series',:stamp,:stamp)"""),
                {"id": uuid4(), "owner": owner, "stamp": stamp},
            )
            with pytest.raises(RuntimeError, match="saved series"):
                revision.downgrade()
            assert connection.scalar(text("SELECT count(*) FROM media_watchlist")) == 2
            connection.execute(text("DELETE FROM media_watchlist WHERE kind='tv'"))
            connection.execute(text("UPDATE media_preferences SET stream_view='gems'"))
            with pytest.raises(RuntimeError, match="Stream preferences"):
                revision.downgrade()
            assert connection.scalar(text("SELECT stream_view FROM media_preferences")) == "gems"
        connection.exec_driver_sql("SET LOCAL search_path TO public")
        connection.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")

    async with async_engine.begin() as connection:
        await connection.run_sync(exercise)


async def test_scoped_migration_preserves_rows_and_refuses_merging_independent_lists(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    schema = f"stream_scope_{uuid4().hex}"

    def exercise(connection: Connection) -> None:
        connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
        connection.exec_driver_sql(f"SET LOCAL search_path TO {schema}, public")
        with Operations.context(MigrationContext.configure(connection)):
            for name in (
                "2026_11_26_2100-b5e1d93c7a20_media_preferences.py",
                "2026_11_27_0500-c3a91f6d2b84_media_watchlist.py",
                "2026_11_27_1200-e7a5c2d94b18_media_airing_alerts.py",
                "2026_11_28_0200-f8b6d3a05c29_media_personal_settings.py",
                CURRENT,
            ):
                load(name).upgrade()
            for kind in ("movie", "tv"):
                connection.execute(
                    text("""INSERT INTO media_watchlist
                    (id,user_id,kind,tmdb_id,title,created_at,updated_at)
                    VALUES (:id,:owner,:kind,42,'Retained work',now(),now())"""),
                    {"id": uuid4(), "owner": owner, "kind": kind},
                )
            before = list(
                connection.execute(text("SELECT * FROM media_watchlist ORDER BY kind")).mappings()
            )
            migration = load("2026_12_01_1200-a6c40e93b217_media_watchlist_scopes.py")
            migration.upgrade()
            after = list(
                connection.execute(text("SELECT * FROM media_watchlist ORDER BY kind")).mappings()
            )
            for old, new in zip(before, after, strict=True):
                saved = dict(new)
                assert saved.pop("scope") == ("cinema" if old["kind"] == "movie" else "stream")
                assert saved == old
            migration.downgrade()
            assert (
                list(
                    connection.execute(
                        text("SELECT * FROM media_watchlist ORDER BY kind")
                    ).mappings()
                )
                == before
            )
            migration.upgrade()
            connection.execute(
                text("""INSERT INTO media_watchlist
                (id,user_id,scope,kind,tmdb_id,title,created_at,updated_at)
                VALUES (:id,:owner,'stream','movie',42,'Stream film',now(),now())"""),
                {"id": uuid4(), "owner": owner},
            )
            with pytest.raises(RuntimeError, match="independent Stream films"):
                migration.downgrade()
            assert connection.scalar(text("SELECT count(*) FROM media_watchlist")) == 3
        connection.exec_driver_sql("SET LOCAL search_path TO public")
        connection.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")

    async with async_engine.begin() as connection:
        await connection.run_sync(exercise)
