"""Provider-native account and entitlement contracts share the situated revalidation door."""

from uuid import UUID, uuid4

import pytest

from src.core.content_source import (
    ContentSourceIdentity,
    content_source_scope,
    observe_content_source,
)
from src.core.security.utils import encrypt_data
from src.domains.agents.semantic.source_accounts import _identity_current
from src.domains.connectors.clients.apple_calendar_client import AppleCalendarClient
from src.domains.connectors.clients.google_calendar_client import GoogleCalendarClient
from src.domains.connectors.clients.microsoft_calendar_client import MicrosoftCalendarClient
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.connectors.oauth_bulk import scopes_for_connector
from src.domains.connectors.schemas import AppleCredentials, ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService
from tests.helpers.connector_source_authority import install_connector_authority

pytestmark = pytest.mark.unit


def _client(
    owner: UUID, kind: ConnectorType, binding: str
) -> GoogleCalendarClient | MicrosoftCalendarClient | AppleCalendarClient:
    if kind.is_apple:
        return AppleCalendarClient(
            owner,
            AppleCredentials(apple_id=binding, app_password="app-secret"),
            DetachedConnectorService(),
        )
    credentials = ConnectorCredentials(access_token="token", account_binding=binding)
    if kind.is_google:
        return GoogleCalendarClient(owner, credentials, DetachedConnectorService())
    return MicrosoftCalendarClient(owner, credentials, DetachedConnectorService())


@pytest.mark.parametrize(
    "kind",
    [
        ConnectorType.GOOGLE_CALENDAR,
        ConnectorType.MICROSOFT_CALENDAR,
        ConnectorType.APPLE_CALENDAR,
    ],
)
@pytest.mark.parametrize("change", ["permissions", "account"])
async def test_each_provider_uses_its_own_identity_and_entitlements(
    monkeypatch: pytest.MonkeyPatch, kind: ConnectorType, change: str
) -> None:
    owner = uuid4()
    binding = "person@example.test" if kind.is_apple else str(uuid4())
    client = _client(owner, kind, binding)
    sources: list[ContentSourceIdentity] = []
    row = Connector(
        user_id=owner,
        connector_type=kind,
        status=ConnectorStatus.ACTIVE,
        scopes=[] if kind.is_apple else list(scopes_for_connector(kind)),
        oauth_grant_id=None if kind.is_apple else UUID(binding),
        credentials_encrypted=encrypt_data(client.credentials.model_dump_json()),
    )
    sessions = install_connector_authority(monkeypatch, lambda: row)
    try:
        with content_source_scope(sources.append):
            observe_content_source(client, kind.value, "calendar")
        assert await _identity_current(sources[0], str(owner))
        if change == "permissions":
            row.scopes = []
        elif kind.is_apple:
            row.credentials_encrypted = encrypt_data(
                AppleCredentials(
                    apple_id="other@example.test", app_password="different-app-secret"
                ).model_dump_json()
            )
        else:
            row.oauth_grant_id = uuid4()
        assert await _identity_current(sources[0], str(owner)) is (
            change == "permissions" and kind.is_apple
        )
        for db in sessions:
            db.close.assert_awaited_once()
    finally:
        await client.close()
