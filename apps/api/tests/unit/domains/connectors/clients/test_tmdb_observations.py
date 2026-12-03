"""The successful HTTP attempt owns the observation and the complete body time bound."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx
import pytest

from src.domains.connectors.clients import tmdb_client
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def unshaped(monkeypatch: pytest.MonkeyPatch) -> None:
    async def shape() -> None:
        return None

    monkeypatch.setattr(TmdbClient, "_shape", staticmethod(shape))


async def test_observation_starts_at_successful_retry_not_the_first_failed_attempt() -> None:
    starts: list[datetime] = []

    async def handle(request: httpx.Request) -> httpx.Response:
        starts.append(datetime.now(UTC))
        await asyncio.sleep(0.01)
        return httpx.Response(502) if len(starts) == 1 else httpx.Response(200, json={"id": 42})

    async with TmdbClient("test", transport=httpx.MockTransport(handle)) as client:
        result = await client.get_observed("/tv/42", {})
    assert result.payload == {"id": 42}
    assert starts[0] < result.observed_at <= starts[1]


class SlowBody(httpx.AsyncByteStream):
    def __init__(self) -> None:
        self.closed = False
        self.started = asyncio.Event()

    async def __aiter__(self) -> AsyncIterator[bytes]:
        self.started.set()
        yield b'{"id":'
        await asyncio.sleep(10)
        yield b"42}"

    async def aclose(self) -> None:
        self.closed = True


async def test_total_attempt_deadline_closes_a_body_that_keeps_waiting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tmdb_client, "TMDB_TIMEOUT_SECONDS", 0.02)
    body = SlowBody()
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=body))
    async with TmdbClient("test", transport=transport) as client:
        with pytest.raises(TmdbError) as error:
            await client.get("/tv/42", {})
    assert error.value.reason == "transport"
    assert body.closed


async def test_cancellation_closes_the_body_and_pool_without_repeating_the_request() -> None:
    body = SlowBody()
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, stream=body)

    client = TmdbClient("test", transport=httpx.MockTransport(handle))

    async def read() -> None:
        async with client:
            await client.get_observed("/tv/42", {})

    task = asyncio.create_task(read())
    await asyncio.wait_for(body.started.wait(), timeout=1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert body.closed and client._http.is_closed
    assert len(requests) == 1
