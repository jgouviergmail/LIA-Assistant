"""An erased account takes what LIA created at Composio with it — on PostgreSQL.

The erasure reads the person's stored key and their Composio servers' sessions BEFORE the
purge removes them, asks the vendor (a fake here) to delete LIA's accounts and sessions,
then purges the rows as for any account.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security.utils import encrypt_data
from src.core.storage_roots import per_account_roots
from src.domains.connectors.clients.composio_models import (
    ComposioConnectedAccount,
    ComposioToolkit,
)
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.connectors.schemas import APIKeyCredentials
from src.domains.conversations import cleanup_port
from src.domains.user_mcp.composio import erasure
from src.domains.user_mcp.composio.identity import composio_user_id
from src.domains.user_mcp.composio.rows import claim_server
from src.domains.user_mcp.models import UserMCPServer
from src.domains.users import account_cleanup_port
from src.domains.users.account_deletion_service import AccountDeletionService
from src.domains.users.models import User
from src.infrastructure.account_cleanup_runtime import NativeAccountCleanup
from src.infrastructure.conversation_cleanup_runtime import NativeRuntimeCleanup
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def native_cleanup(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Install production cleanup ports on the disposable database and file roots."""
    monkeypatch.setattr(account_cleanup_port, "_cleanup", NativeAccountCleanup())
    monkeypatch.setattr(cleanup_port, "_runtime_cleanup", NativeRuntimeCleanup())
    for root in per_account_roots():
        monkeypatch.setattr(settings, root.setting, str(tmp_path / root.setting))


class _Vendor:
    """The person's Composio project: what the erasure asked of it, in order."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.keys: list[str] = []

    def __call__(self, user_id: UUID | None, credentials: APIKeyCredentials) -> _Vendor:
        self.keys.append(credentials.api_key)
        return self

    async def list_connected_accounts(self, user_id: str) -> tuple[ComposioConnectedAccount, ...]:
        self.asked.append(f"list:{user_id}")
        return (
            ComposioConnectedAccount(id="ca_1", toolkit="gmail", status="ACTIVE", user_id=user_id),
        )

    async def delete_connected_account(self, account_id: str) -> None:
        self.asked.append(f"account:{account_id}")

    async def delete_session(self, session_id: str) -> None:
        self.asked.append(f"session:{session_id}")

    async def close(self) -> None:
        self.asked.append("closed")


async def test_the_erasure_deletes_lia_s_composio_resources_before_the_purge(
    async_session: AsyncSession,
    test_user: User,
    test_superuser: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async_session.add(
        Connector(
            user_id=test_user.id,
            connector_type=ConnectorType.COMPOSIO,
            status=ConnectorStatus.ACTIVE,
            scopes=[],
            credentials_encrypted=encrypt_data(
                APIKeyCredentials(api_key="ak_erasure_test").model_dump_json()
            ),
        )
    )
    claimed = await claim_server(
        async_session, test_user.id, ComposioToolkit(slug="gmail", name="Gmail")
    )
    server = await async_session.get(UserMCPServer, claimed.server_id)
    assert server is not None
    server.managed_state = {**(server.managed_state or {}), "session_id": "trs_1"}
    test_user.is_active = False
    await async_session.commit()
    vendor = _Vendor()
    monkeypatch.setattr(erasure, "ComposioClient", vendor)

    await AccountDeletionService(async_session).delete_account(
        user_id=test_user.id, admin_user_id=test_superuser.id
    )

    assert vendor.keys == ["ak_erasure_test"]
    assert vendor.asked == [
        f"list:{composio_user_id(test_user.id)}",
        "account:ca_1",
        "session:trs_1",
        "closed",
    ]
    remaining = await async_session.scalars(
        select(UserMCPServer).where(UserMCPServer.user_id == test_user.id)
    )
    assert list(remaining) == []
