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

    async with httpx.AsyncClient(transport=httpx.MockTransport(google)) as http:
        client._http_client = http
        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
        ):
            await client.list_events(calendar_id="someone@example.com")

    counted = _operations_counted()
    assert "GET /calendars/{address}/events" in counted
    assert not [label for label in counted if "@" in label or "%40" in label]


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


def test_the_label_is_bounded() -> None:
    label = operation_label("GET", "/" + "/".join(["segment"] * 40))

    assert len(label) == OPERATION_LABEL_MAX_CHARS
