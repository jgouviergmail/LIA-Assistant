"""One Graph read of a message for every reader of the same moment (ADR-414, parity with Gmail).

Opening a message on the Tools' mail screen asks, at once, the message, its HTML and its ways
out: three requests, each reading ``/me/messages/{id}`` again. With a cache, the readers that meet
share one read, its body and its internet headers included; a FRESH reader never takes a copy
Graph answered before it began; a body Graph keeps as text is still asked for as HTML, apart;
any write to the mailbox retires every copy (its generation moves). Without a cache, each reader
reads what it needs, as before.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from structlog.testing import capture_logs

from src.core.constants import REDIS_KEY_OUTLOOK_MESSAGE_PREFIX
from src.core.exceptions import ConnectorAPIError
from src.core.field_names import FIELD_CACHED_AT
from src.domains.connectors.clients.mail_unsubscribe import Unsubscribe
from src.domains.connectors.clients.microsoft_outlook_client import MicrosoftOutlookClient
from src.domains.connectors.schemas import ConnectorCredentials
from tests.unit.domains.connectors.clients.redis_fakes import FakeRedis

pytestmark = pytest.mark.unit

LEAVE = "<https://example.org/leave>"

MESSAGE: dict[str, Any] = {
    "id": "m1",
    "conversationId": "c1",
    "subject": "Hello",
    "from": {"emailAddress": {"address": "ana@example.org", "name": "Ana"}},
    "toRecipients": [],
    "body": {"contentType": "html", "content": "<p>Hello there</p>"},
    "receivedDateTime": "2026-12-09T09:00:00Z",
    "isRead": False,
    "internetMessageHeaders": [{"name": "List-Unsubscribe", "value": LEAVE}],
    "attachments": [],
}


class _Graph:
    """Graph answering after a short while, keeping every request it was sent."""

    def __init__(self, message: dict[str, Any] | None = None) -> None:
        self.message = message or MESSAGE
        self.asked: list[httpx.Request] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        await asyncio.sleep(0.05)
        if request.method != "GET":
            return httpx.Response(200, json={"id": "m1"})
        if "Prefer" in request.headers:
            return httpx.Response(
                200, json={"body": {"contentType": "html", "content": "<p>Rendered</p>"}}
            )
        return httpx.Response(200, json=self.message)

    @property
    def reads(self) -> list[httpx.Request]:
        return [request for request in self.asked if request.method == "GET"]


@pytest.fixture
def redis() -> Iterator[FakeRedis]:
    cache = FakeRedis()
    with (
        patch(
            "src.domains.connectors.clients.microsoft_outlook_client.get_redis_cache",
            AsyncMock(return_value=cache),
        ),
        patch(
            "src.infrastructure.utils.shared_flight.get_redis_cache",
            AsyncMock(return_value=cache),
        ),
    ):
        yield cache


#: One mailbox for every read of a test: the cache is the mailbox's.
USER = uuid4()


def _client() -> MicrosoftOutlookClient:
    credentials = ConnectorCredentials(
        access_token="token",
        refresh_token="refresh",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    return MicrosoftOutlookClient(USER, credentials, MagicMock())


async def _with_graph(graph: _Graph, *reads: Any) -> list[Any]:
    client = _client()
    async with httpx.AsyncClient(transport=httpx.MockTransport(graph)) as http:
        client._http_client = http
        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
        ):
            return list(await asyncio.gather(*(read(client) for read in reads)))


@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("may_be_gone", [False, True])
async def test_a_message_no_longer_there_is_an_error_unless_its_reader_expects_it(
    redis: FakeRedis, may_be_gone: bool, shared: bool
) -> None:
    """The same answer as Gmail's: raised either way, logged when nobody expected it."""
    client = _client()
    gone = httpx.MockTransport(lambda _request: httpx.Response(404, json={}))
    async with httpx.AsyncClient(transport=gone) as http:
        client._http_client = http
        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
            capture_logs() as logs,
            pytest.raises(ConnectorAPIError) as refused,
        ):
            await client.get_message("m1", shared=shared, may_be_gone=may_be_gone)

    assert refused.value.status_code == 404
    errors = [line["event"] for line in logs if line["log_level"] == "error"]
    assert errors == ([] if may_be_gone else ["api_client_error"])


def _fresh(client: MicrosoftOutlookClient) -> Any:
    return client.get_message("m1", use_cache=False, shared=True)


def _html(client: MicrosoftOutlookClient) -> Any:
    return client.get_message_html("m1")


def _ways(client: MicrosoftOutlookClient) -> Any:
    return client.read_unsubscribe("m1")


@pytest.mark.parametrize("first", ["message", "html"])
async def test_readers_of_one_message_at_once_cost_one_read(redis: FakeRedis, first: str) -> None:
    """The message, its HTML, its ways out: one click, one read of the message, whoever asks first."""
    graph = _Graph()
    order = [_fresh, _html, _ways] if first == "message" else [_html, _fresh, _ways]

    answers = await _with_graph(graph, *order)

    (read,) = graph.reads
    asked = read.url.params["$select"].split(",")
    assert {"body", "internetMessageHeaders"} <= set(asked)
    message = answers[order.index(_fresh)]
    assert message["id"] == "m1"
    # What Graph answered after the reader began is no cached copy.
    assert message["from_cache"] is False
    assert message[FIELD_CACHED_AT] is not None
    assert answers[order.index(_html)] == "<p>Hello there</p>"
    assert answers[order.index(_ways)] == Unsubscribe(
        web_url="https://example.org/leave", mail_to=None, one_click=False
    )


async def test_a_body_kept_as_text_is_asked_for_as_html_apart(redis: FakeRedis) -> None:
    graph = _Graph({**MESSAGE, "body": {"contentType": "text", "content": "Hello there"}})

    _message, html = await _with_graph(graph, _fresh, _html)

    assert len(graph.reads) == 2
    rendered = graph.reads[1]
    assert rendered.url.params["$select"] == "body"
    assert rendered.headers["Prefer"] == 'outlook.body-content-type="html"'
    assert html == "<p>Rendered</p>"


async def test_a_fresh_read_never_takes_a_copy_answered_before_it(redis: FakeRedis) -> None:
    graph = _Graph()
    await _with_graph(graph, _fresh)
    for key in [key for key in redis.store if key.startswith(REDIS_KEY_OUTLOOK_MESSAGE_PREFIX)]:
        older = json.loads(redis.store[key])
        older[FIELD_CACHED_AT] = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
        redis.store[key] = json.dumps(older)

    (message,) = await _with_graph(graph, _fresh)

    assert len(graph.reads) == 2
    assert message["from_cache"] is False


async def test_the_html_and_the_ways_out_after_the_message_cost_nothing(redis: FakeRedis) -> None:
    graph = _Graph()
    await _with_graph(graph, _fresh)

    html, ways = await _with_graph(graph, _html, _ways)

    # The read of the message kept what it read: the body and the headers do not change.
    assert len(graph.reads) == 1
    assert html == "<p>Hello there</p>"
    assert ways is not None


async def test_a_write_to_the_mailbox_retires_every_copy(redis: FakeRedis) -> None:
    graph = _Graph()
    await _with_graph(graph, _fresh)

    async def write(client: MicrosoftOutlookClient) -> Any:
        return await client._make_request("PATCH", "/me/messages/m1", json_data={"isRead": True})

    await _with_graph(graph, write)
    await _with_graph(graph, _html)

    assert [request.method for request in graph.asked] == ["GET", "PATCH", "GET"]


async def test_without_a_cache_each_reader_reads_what_it_needs(redis: FakeRedis) -> None:
    graph = _Graph()
    unreachable = AsyncMock(side_effect=ConnectionError("no redis"))
    with (
        patch(
            "src.domains.connectors.clients.microsoft_outlook_client.get_redis_cache",
            unreachable,
        ),
        patch("src.infrastructure.utils.shared_flight.get_redis_cache", unreachable),
    ):
        message, html, ways = await _with_graph(graph, _fresh, _html, _ways)

    # Whichever lands first: the message's own read, the body asked for as HTML, the headers.
    selects = [request.url.params["$select"] for request in graph.reads]
    assert len(selects) == 3
    assert {"body", "internetMessageHeaders"} <= set(selects)
    assert message["from_cache"] is False
    assert html == "<p>Rendered</p>"
    assert ways is not None


async def test_a_reader_that_shares_nothing_reads_as_it_always_did(redis: FakeRedis) -> None:
    """Only the readers of one screen meet (ADR-414 rule 2): any other read of the message asks
    Graph itself, keeps nothing and claims nothing."""
    graph = _Graph()

    async def alone(client: MicrosoftOutlookClient) -> Any:
        return await client.get_message("m1")

    await _with_graph(graph, alone, alone)

    assert len(graph.reads) == 2
    assert "internetMessageHeaders" not in graph.reads[0].url.params["$select"]
    assert not [key for key in redis.store if key.startswith(REDIS_KEY_OUTLOOK_MESSAGE_PREFIX)]
