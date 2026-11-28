"""The OpenWeatherMap retirement migration, executed on a real PostgreSQL.

``ConnectorType`` no longer knows ``OPENWEATHERMAP``, yet both connector tables
store enum NAMES through a non-native enum: a row the revision left behind
would make every ORM load of its owner's connectors fail. The statements are
module constants, so this test runs the SAME SQL the revision runs on rows the
retired code would have written, then reads the account back through the ORM —
which is what proves the stored values left are ones the application can load.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.connectors.models import (
    Connector,
    ConnectorGlobalConfig,
    ConnectorStatus,
    ConnectorType,
)
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "2026_11_20_1800-9b4e2c7a1d35_retire_openweathermap.py"
)


def _load_migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("retire_openweathermap", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load_migration()


async def _account(session: AsyncSession) -> UUID:
    user = User(
        email=f"owm_{uuid4().hex}@example.com",
        hashed_password="x",
        is_active=True,
        is_verified=True,
    )
    session.add(user)
    await session.flush()
    return UUID(str(user.id))


def _row(user_id: UUID, connector_type: ConnectorType) -> Connector:
    return Connector(
        user_id=user_id,
        connector_type=connector_type,
        status=ConnectorStatus.ACTIVE,
        scopes=[],
        credentials_encrypted="{}",
        connector_metadata={},
    )


async def _store_as_retired(session: AsyncSession, connector_id: UUID) -> None:
    """Give a row the NAME the retired member stored — the ORM can no longer write it."""
    await session.execute(
        text("UPDATE connectors SET connector_type = :retired WHERE id = :id"),
        {"retired": MIGRATION.RETIRED_STORED_TYPE, "id": connector_id},
    )


def test_the_retired_name_is_no_member_any_more() -> None:
    assert MIGRATION.RETIRED_STORED_TYPE not in ConnectorType.__members__


@pytest.mark.asyncio
async def test_upgrade_deletes_the_retired_rows_and_nothing_else(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    retired = _row(owner, ConnectorType.BRAVE_SEARCH)
    kept = _row(owner, ConnectorType.PERPLEXITY)
    async_session.add_all([retired, kept])
    async_session.add(ConnectorGlobalConfig(connector_type=ConnectorType.WIKIPEDIA))
    await async_session.flush()
    await _store_as_retired(async_session, retired.id)
    await async_session.execute(
        text(
            "INSERT INTO connector_global_config (id, connector_type, is_enabled, created_at,"
            " updated_at) VALUES (gen_random_uuid(), :retired, false, now(), now())"
        ),
        MIGRATION.statement_params(),
    )

    await async_session.execute(MIGRATION.DELETE_RETIRED_CONNECTORS, MIGRATION.statement_params())
    await async_session.execute(
        MIGRATION.DELETE_RETIRED_GLOBAL_CONFIG, MIGRATION.statement_params()
    )
    async_session.expire_all()

    # The account loads again through the ORM: no stored name it cannot read.
    rows = (
        (await async_session.execute(select(Connector).where(Connector.user_id == owner)))
        .scalars()
        .all()
    )
    assert [row.connector_type for row in rows] == [ConnectorType.PERPLEXITY]
    configs = (await async_session.execute(select(ConnectorGlobalConfig))).scalars().all()
    assert ConnectorType.WIKIPEDIA in {config.connector_type for config in configs}
    left = await async_session.execute(
        text("SELECT count(*) FROM connector_global_config WHERE connector_type = :retired"),
        MIGRATION.statement_params(),
    )
    assert left.scalar_one() == 0
