"""One Gmail read of a message for every reader of the same moment (ADR-414).

Opening a message on the Tools' mail screen asked it four times at once — the message, its
HTML, its ways out, its images —, each request reading the whole message from Gmail
(measured in production on 2026-12-09: 42 ``messages.get`` for 16 opens). A read now holds a
claim while Gmail answers and publishes its copy; a reader of the same message arriving
meanwhile takes that copy. A FRESH read never takes a copy Gmail answered before it began.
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

from src.core.constants import REDIS_KEY_GMAIL_MESSAGE_PREFIX
from src.core.field_names import FIELD_CACHED_AT
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.schemas import ConnectorCredentials
from tests.unit.domains.connectors.clients.redis_fakes import FakeRedis

pytestmark = pytest.mark.unit

MESSAGE = {
    "id": "m1",
    "threadId": "t1",
    "labelIds": ["INBOX", "UNREAD"],
    "internalDate": "1765270000000",
    "payload": {
        "mimeType": "text/plain",
        "headers": [{"name": "Subject", "value": "Hello"}],
        "body": {"data": "SGVsbG8="},
    },
}


class _Gmail:
    """Gmail answering each message read after a short while, counting the reads."""

    def __init__(self) -> None:
        self.reads = 0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.reads += 1
        await asyncio.sleep(0.05)
        return httpx.Response(200, json=MESSAGE)


@pytest.fixture
def redis() -> Iterator[FakeRedis]:
    cache = FakeRedis()
    with (
        patch(
            "src.domains.connectors.clients.google_gmail_client.get_redis_cache",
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


def _client() -> GoogleGmailClient:
    credentials = ConnectorCredentials(
        access_token="token",
        refresh_token="refresh",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    return GoogleGmailClient(USER, credentials, MagicMock())


async def _with_gmail(gmail: _Gmail, *reads: Any) -> list[Any]:
    client = _client()
    async with httpx.AsyncClient(transport=httpx.MockTransport(gmail)) as http:
        client._http_client = http
        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
        ):
            return list(await asyncio.gather(*(read(client) for read in reads)))


def _fresh(client: GoogleGmailClient) -> Any:
    return client.get_message("m1", use_cache=False, shared=True)


def _copy_ok(client: GoogleGmailClient) -> Any:
    return client.get_message("m1", shared=True)


@pytest.mark.parametrize("first", ["fresh", "copy"])
async def test_readers_of_one_message_at_once_cost_one_read(redis: FakeRedis, first: str) -> None:
    """The message, its HTML, its ways out: one click, one ``messages.get``, whoever asks first."""
    gmail = _Gmail()
    order = [_fresh, _copy_ok, _copy_ok] if first == "fresh" else [_copy_ok, _fresh, _copy_ok]

    answers = await _with_gmail(gmail, *order)

    assert gmail.reads == 1
    assert {answer["id"] for answer in answers} == {"m1"}
    # What Gmail answered after a reader began is no cached copy, for any of them.
    assert [answer["from_cache"] for answer in answers] == [False, False, False]


async def test_a_fresh_read_never_takes_a_copy_answered_before_it(redis: FakeRedis) -> None:
    gmail = _Gmail()
    await _with_gmail(gmail, _copy_ok)
    for key in [key for key in redis.store if key.startswith(REDIS_KEY_GMAIL_MESSAGE_PREFIX)]:
        older = json.loads(redis.store[key])
        older[FIELD_CACHED_AT] = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
        redis.store[key] = json.dumps(older)

    (answer,) = await _with_gmail(gmail, _fresh)

    assert gmail.reads == 2
    assert answer["from_cache"] is False


async def test_a_reader_that_takes_a_copy_still_finds_one_kept(redis: FakeRedis) -> None:
    gmail = _Gmail()
    await _with_gmail(gmail, _fresh)

    (answer,) = await _with_gmail(gmail, _copy_ok)

    # The fresh read published what it read: the HTML read that follows costs nothing.
    assert gmail.reads == 1
    assert answer["from_cache"] is True


async def test_without_a_cache_each_reader_reads_alone(redis: FakeRedis) -> None:
    gmail = _Gmail()
    unreachable = AsyncMock(side_effect=ConnectionError("no redis"))
    with (
        patch("src.domains.connectors.clients.google_gmail_client.get_redis_cache", unreachable),
        patch("src.infrastructure.utils.shared_flight.get_redis_cache", unreachable),
    ):
        await _with_gmail(gmail, _fresh, _copy_ok)

    assert gmail.reads == 2


async def test_a_reader_that_shares_nothing_reads_as_it_always_did(redis: FakeRedis) -> None:
    """Only the readers of one screen meet (ADR-414 rule 2): any other fresh read bypasses the
    cache whole, reading nothing from it and keeping nothing in it, and claims nothing."""
    gmail = _Gmail()

    async def alone(client: GoogleGmailClient) -> Any:
        return await client.get_message("m1", use_cache=False)

    await _with_gmail(gmail, alone, alone)

    assert gmail.reads == 2
    assert redis.store == {}


async def test_readers_that_share_nothing_keep_the_cache_aside(redis: FakeRedis) -> None:
    """A search's hits and the assistant's reads are no screen's routes: each takes a kept copy
    or reads Gmail and keeps it, never waiting on another reader's read (ADR-414 rule 2)."""
    gmail = _Gmail()

    async def cached(client: GoogleGmailClient) -> Any:
        return await client.get_message("m1")

    await _with_gmail(gmail, cached, cached)
    # Both missed at once and neither waited on the other.
    assert gmail.reads == 2

    (answer,) = await _with_gmail(gmail, cached)

    assert gmail.reads == 2
    assert answer["from_cache"] is True
