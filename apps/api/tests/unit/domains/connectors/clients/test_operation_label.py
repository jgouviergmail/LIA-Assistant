"""The ``operation`` label of the connector metrics names a ROUTE, never a person (ADR-317).

``connector_api_requests_total`` and ``connector_api_duration_seconds`` carry the
request path, its resource segments replaced by placeholders so a series counts a
route. A Google Calendar id IS an address (``someone@example.com``, percent-encoded
in the path), and it reached Prometheus verbatim: the label kept the address of every
person whose calendar was read, for the whole retention, shown by Grafana.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest

from src.domains.connectors.clients.google_calendar_client import GoogleCalendarClient
from src.domains.connectors.clients.operation_label import (
    OPERATION_LABEL_MAX_CHARS,
    operation_label,
)
from src.domains.connectors.schemas import ConnectorCredentials
from src.infrastructure.observability.metrics import connector_api_requests_total
from tests.helpers.prometheus_children import cleared_prometheus_children

pytestmark = pytest.mark.unit


def _operations_counted() -> list[str]:
    return [
        sample.labels.get("operation", "")
        for metric in connector_api_requests_total.collect()
        for sample in metric.samples
    ]


async def test_a_calendar_read_is_counted_under_its_route_not_its_owner() -> None:
    """The real client, reading a calendar whose id is an address, labels the route."""
    credentials = ConnectorCredentials(
        access_token="test-token",
        refresh_token="test-refresh",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    client = GoogleCalendarClient(uuid4(), credentials, MagicMock())

    def google(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": []})

    # Only what THIS read counts. The registry is the process's: a route another test
    # counted may rightly hold a sign of the API's own (Google Tasks' ``@me``), and
    # reading every series made this test pass or fail by the order of its worker.
    with cleared_prometheus_children():
        async with httpx.AsyncClient(transport=httpx.MockTransport(google)) as http:
            client._http_client = http
            with (
                patch.object(client, "_rate_limit", AsyncMock()),
                patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
            ):
                await client.list_events(calendar_id="someone@example.com")
        counted = set(_operations_counted())

    assert counted == {"GET /calendars/{address}/events"}


@pytest.mark.parametrize(
    ("endpoint", "expected"),
    [
        # A primary calendar is the person's address, percent-encoded by the client.
        ("/calendars/someone%40example.com/events", "GET /calendars/{address}/events"),
        # A secondary or shared calendar id carries one too.
        (
            "/calendars/family0123456789%40group.calendar.google.com/events",
            "GET /calendars/{address}/events",
        ),
        # A holiday calendar mixes two escapes.
        (
            "/calendars/fr.french%23holiday%40group.v.calendar.google.com/events",
            "GET /calendars/{address}/events",
        ),
        # An address left unescaped in a path is the same fact.
        ("/users/someone@example.com/messages", "GET /users/{address}/messages"),
    ],
)
def test_an_address_in_a_path_never_reaches_the_label(endpoint: str, expected: str) -> None:
    label = operation_label("get", endpoint)

    assert label == expected
    assert "@" not in label
    assert "%40" not in label


@pytest.mark.parametrize(
    ("method", "endpoint", "expected"),
    [
        ("get", "/users/me/labels", "GET /users/me/labels"),
        ("GET", "/users/me/messages/18c2f0a9b4d7e6f1", "GET /users/me/messages/{hex_id}"),
        ("GET", "/items/0123", "GET /items/{id}"),
        (
            "DELETE",
            "/things/123e4567-e89b-12d3-a456-426614174000",
            "DELETE /things/{uuid}",
        ),
        ("GET", "/lists/MTIzNDU2Nzg5MDEyMzQ1Njc4OTA/tasks", "GET /lists/{token}/tasks"),
        # The query string and a trailing slash never split a route in two.
        ("GET", "/users/me/messages?q=from%3Asomeone%40example.com", "GET /users/me/messages"),
        ("GET", "/users/me/labels/", "GET /users/me/labels"),
        # Short literal segments are the route itself.
        ("GET", "/users/me/labels/INBOX", "GET /users/me/labels/INBOX"),
    ],
)
def test_route_segments_keep_the_placeholders_they_had(
    method: str, endpoint: str, expected: str
) -> None:
    assert operation_label(method, endpoint) == expected


@pytest.mark.parametrize(
    ("method", "endpoint", "expected"),
    [
        # A Gmail label of the person's own is a short id: one series per label and per
        # account until 2026-12-09 (seen in prod: ``Label_102``).
        ("GET", "/users/me/labels/Label_102", "GET /users/me/labels/{id}"),
        # A Drive id shorter than a token (seen in prod: a 19-character root id).
        ("GET", "/files/0APwavCP9TCjVUk9PVA", "GET /files/{id}"),
        # A Graph id is base64, padding included.
        ("GET", "/me/messages/AAMkAGI2THVSAAA%3D", "GET /me/messages/{id}"),
        # A resource glued to its action keeps the action, never the resource.
        (
            "PATCH",
            "/people/c1234567890:updateContact",
            "PATCH /people/{id}:updateContact",
        ),
        ("POST", "/contactGroups/4a8b9c/members:modify", "POST /contactGroups/{id}/members:modify"),
        # A range of a sheet can be its name: it is the sheet's, never the route's.
        (
            "POST",
            "/spreadsheets/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms/values/Budget:append",
            "POST /spreadsheets/{token}/values/{id}:append",
        ),
        # OneDrive's search carries the person's words; its path addressing carries names.
        (
            "GET",
            "/me/drive/root/search(q='holiday%20photos')",
            "GET /me/drive/root/search({args})",
        ),
        (
            "PUT",
            "/me/drive/items/ABC%21123:/report%20final.pdf:/content",
            "PUT /me/drive/items/{id}:/{path}:/content",
        ),
        ("GET", "/me/drive/root:/Documents/Notes", "GET /me/drive/root:/{path}"),
    ],
)
def test_no_resource_of_the_person_reaches_the_label(
    method: str, endpoint: str, expected: str
) -> None:
    assert operation_label(method, endpoint) == expected


@pytest.mark.parametrize(
    "endpoint",
    [
        "/users/me/labels/INBOX",
        "/calendars/primary/events",
        "/people:searchContacts",
        "/me/mailFolders/inbox",
        "/users/@me/lists",
        # Google Tasks names the person's default list itself: no address, no resource.
        "/lists/@default/tasks",
        "/users/@me/lists/@default",
        "/me/photo/$value",
    ],
)
def test_a_route_word_stays_what_it_is(endpoint: str) -> None:
    assert operation_label("GET", endpoint) == f"GET {endpoint}"


def test_the_label_is_bounded() -> None:
    label = operation_label("GET", "/" + "/".join(["segment"] * 40))

    assert len(label) == OPERATION_LABEL_MAX_CHARS
