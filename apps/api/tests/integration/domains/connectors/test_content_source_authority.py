"""Selected source identity follows committed SQL authority without a token refresh."""

from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.content_source import content_source_binding
from src.core.exceptions import AuthorizationError
from src.domains.connectors.clients.microsoft_calendar_client import MicrosoftCalendarClient
from src.domains.connectors.discussion_authority import read_connector_scope
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType, OAuthGrant
from src.domains.connectors.oauth_bulk import scopes_for_connector
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture
async def source(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> AsyncIterator[tuple[UUID, UUID]]:
    owner = await commit_owner(async_engine, committed_user_ids)
    grant_id = uuid4()
    async with AsyncSession(async_engine) as db:
        db.add(
            OAuthGrant(
                id=grant_id,
                user_id=owner,
                provider="microsoft",
                client_id="source-test",
                subject="account-a",
                scopes=list(scopes_for_connector(ConnectorType.MICROSOFT_CALENDAR)),
                credentials_encrypted="not-refreshed",
            )
        )
        await db.flush()
        db.add(
            Connector(
                user_id=owner,
                connector_type=ConnectorType.MICROSOFT_CALENDAR,
                status=ConnectorStatus.ACTIVE,
                oauth_grant_id=grant_id,
                scopes=list(scopes_for_connector(ConnectorType.MICROSOFT_CALENDAR)),
                credentials_encrypted="not-read-for-a-grant",
            )
        )
        await db.commit()
    try:
        yield owner, grant_id
    finally:
        async with AsyncSession(async_engine) as db:
            await db.execute(delete(Connector).where(Connector.user_id == owner))
            await db.execute(delete(OAuthGrant).where(OAuthGrant.user_id == owner))
            await db.commit()


async def test_rotating_tokens_preserves_identity_but_replacing_the_grant_withdraws_it(
    async_engine: AsyncEngine, source: tuple[UUID, UUID]
) -> None:
    owner, grant_id = source
    client = MicrosoftCalendarClient(
        owner,
        ConnectorCredentials(access_token="token-a", account_binding=str(grant_id)),
        DetachedConnectorService(),
    )
    try:
        initial = await read_connector_scope(owner, client.connector_type, category="calendar")
        assert initial.split(":")[1] == content_source_binding(client)
        async with AsyncSession(async_engine) as db:
            await db.execute(
                update(OAuthGrant)
                .where(OAuthGrant.id == grant_id)
                .values(credentials_encrypted="rotated-token")
            )
            await db.commit()
        assert (
            await read_connector_scope(owner, client.connector_type, category="calendar") == initial
        )
        other = uuid4()
        async with AsyncSession(async_engine) as db:
            db.add(
                OAuthGrant(
                    id=other,
                    user_id=owner,
                    provider="microsoft",
                    client_id="source-test",
                    subject="account-b",
                    scopes=[],
                    credentials_encrypted="not-refreshed",
                )
            )
            await db.flush()
            await db.execute(
                update(Connector).where(Connector.user_id == owner).values(oauth_grant_id=other)
            )
            await db.commit()
        changed = await read_connector_scope(owner, client.connector_type, category="calendar")
        assert changed.split(":")[1] != content_source_binding(client)
        # No credentials were decrypted or renewed: these intentionally are not valid ciphertext.
        async with AsyncSession(async_engine) as db:
            assert (
                await db.scalar(
                    select(OAuthGrant.credentials_encrypted).where(OAuthGrant.id == grant_id)
                )
                == "rotated-token"
            )
    finally:
        await client.close()


async def test_committed_provider_replacement_withdraws_the_old_category_source(
    async_engine: AsyncEngine, source: tuple[UUID, UUID]
) -> None:
    owner, grant_id = source
    old = ConnectorType.MICROSOFT_CALENDAR
    assert await read_connector_scope(owner, old, category="calendar")
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(Connector)
            .where(Connector.user_id == owner)
            .values(status=ConnectorStatus.INACTIVE)
        )
        db.add(
            Connector(
                user_id=owner,
                connector_type=ConnectorType.GOOGLE_CALENDAR,
                status=ConnectorStatus.ACTIVE,
                oauth_grant_id=grant_id,
                scopes=[],
                credentials_encrypted="not-read-for-a-grant",
            )
        )
        await db.commit()
    with pytest.raises(AuthorizationError):
        await read_connector_scope(owner, old, category="calendar")
    assert await read_connector_scope(owner, ConnectorType.GOOGLE_CALENDAR, category="calendar")


async def test_current_entitlements_are_required_but_preferences_do_not_change_the_account(
    async_engine: AsyncEngine, source: tuple[UUID, UUID]
) -> None:
    owner, _ = source
    kind = ConnectorType.MICROSOFT_CALENDAR
    initial = await read_connector_scope(
        owner, kind, category="calendar", require_entitlements=True
    )
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(Connector)
            .where(Connector.user_id == owner)
            .values(preferences_encrypted="changed")
        )
        await db.commit()
    preferred = await read_connector_scope(
        owner, kind, category="calendar", require_entitlements=True
    )
    assert preferred.split(":")[1] == initial.split(":")[1]
    async with AsyncSession(async_engine) as db:
        await db.execute(update(Connector).where(Connector.user_id == owner).values(scopes=[]))
        await db.commit()
    with pytest.raises(AuthorizationError):
        await read_connector_scope(owner, kind, category="calendar", require_entitlements=True)
