"""An Apple contact preview binds the discovered collection before the actual PUT."""

from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from src.domains.agents.draft_source import SourceTargetChangedError
from src.domains.agents.tools.contact_source import prepare_contact_destination
from src.domains.agents.tools.contacts_draft_executors import execute_contact_draft
from src.domains.connectors import provider_resolver
from src.domains.connectors.clients.apple_contacts_client import AppleContactsClient
from src.domains.connectors.schemas import AppleCredentials
from src.domains.connectors.session_scope import DetachedConnectorService


def _client(book: str, requests: list[httpx.Request]) -> AppleContactsClient:
    """Serve real three-step discovery and writes on a hermetic HTTP transport."""

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "PUT":
            return httpx.Response(201)
        assert request.method == "PROPFIND"
        payload = request.content.decode()
        if "current-user-principal" in payload:
            body = "<d:current-user-principal><d:href>/account/principal/</d:href></d:current-user-principal>"
        elif "addressbook-home-set" in payload:
            body = (
                "<c:addressbook-home-set><d:href>/account/books/</d:href></c:addressbook-home-set>"
            )
        else:
            body = "<d:resourcetype><c:addressbook/></d:resourcetype>"
        xml = f'<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav"><d:response><d:href>/{book}/</d:href><d:propstat><d:prop>{body}</d:prop></d:propstat></d:response></d:multistatus>'
        return httpx.Response(207, text=xml)

    client = AppleContactsClient(
        uuid4(),
        AppleCredentials(apple_id="preview@example.test", app_password="unit"),
        DetachedConnectorService(),
    )
    client._http_client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return client


@pytest.mark.parametrize("same_book", [True, False])
async def test_confirmation_rechecks_discovery_then_puts_only_in_the_previewed_book(
    monkeypatch: pytest.MonkeyPatch, same_book: bool
) -> None:
    preview_requests: list[httpx.Request] = []
    preview = _client("first", preview_requests)
    monkeypatch.setattr(preview, "_rate_limit", AsyncMock())
    try:
        source = await prepare_contact_destination(preview)
    finally:
        await preview.close()
    current_requests: list[httpx.Request] = []
    current = _client("first" if same_book else "second", current_requests)
    transport = current._http_client
    assert transport is not None
    monkeypatch.setattr(current, "_rate_limit", AsyncMock())
    monkeypatch.setattr(current, "_invalidate_contacts_cache", AsyncMock())
    monkeypatch.setattr(
        provider_resolver,
        "resolve_client_for_category",
        AsyncMock(return_value=(current, current.connector_type)),
    )
    content: dict[str, object] = {
        "name": "Synthetic contact",
        "source_target": source.model_dump(mode="json"),
    }
    if same_book:
        await execute_contact_draft(content, current.user_id, object())
    else:
        with pytest.raises(SourceTargetChangedError):
            await execute_contact_draft(content, current.user_id, object())
    puts = [request for request in current_requests if request.method == "PUT"]
    assert [request.method for request in current_requests] == ["PROPFIND"] * 3 + (
        ["PUT"] if same_book else []
    )
    assert all(request.url.path.startswith("/first/") for request in puts)
    assert transport.is_closed


async def test_preview_discovery_respects_the_native_client_admission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []
    client = _client("first", requests)
    monkeypatch.setattr(client, "_rate_limit", AsyncMock(side_effect=RuntimeError("read denied")))
    try:
        with pytest.raises(RuntimeError, match="read denied"):
            await prepare_contact_destination(client)
    finally:
        await client.close()
    assert requests == []
