"""Supply SQL rows while keeping native source and provider authority readers real."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import Select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.connectors import discussion_authority
from src.domains.connectors.models import Connector, ConnectorGlobalConfig, OAuthGrant
from src.domains.users.models import User


def install_connector_authority(
    monkeypatch: pytest.MonkeyPatch,
    current: Callable[[], Connector],
    *,
    enabled: bool = True,
    active_owner: bool = True,
) -> list[AsyncMock]:
    """Install a bounded SQL double, never mock the account-scope verdict.

    Args:
        monkeypatch: Test-owned patch lifetime.
        current: Current persisted connector row, read anew for each statement.
        enabled: Instance permission for the connector.
        active_owner: Whether the owner reader finds an active account.

    Returns:
        Owned sessions so a caller can assert every one was closed. The double
        supplies projections, not a SQL engine; transaction/filter semantics
        require the separate PostgreSQL integration suite.
    """
    sessions: list[AsyncMock] = []

    async def scalar(statement: Select[tuple[object, ...]]) -> object:
        row = current()
        entity = statement.column_descriptions[0].get("entity")
        if entity is User:
            return row.user_id if active_owner else None
        if entity is Connector:
            if statement.selected_columns.keys() == ["connector_type"]:
                return row.connector_type
            return row
        if entity is ConnectorGlobalConfig:
            return enabled
        if entity is OAuthGrant:
            return row.oauth_grant_id
        raise AssertionError("Unexpected source-authority SQL projection")

    async def execute(statement: Select[tuple[object, ...]]) -> MagicMock:
        assert statement.column_descriptions[0].get("entity") is ConnectorGlobalConfig
        result = MagicMock()
        result.scalar_one_or_none.return_value = ConnectorGlobalConfig(
            connector_type=current().connector_type, is_enabled=enabled
        )
        return result

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        db = AsyncMock(spec=AsyncSession)
        db.scalar.side_effect = scalar
        db.execute.side_effect = execute
        sessions.append(db)
        try:
            yield db
        finally:
            await db.close()

    monkeypatch.setattr(discussion_authority, "get_db_context", session)
    return sessions
