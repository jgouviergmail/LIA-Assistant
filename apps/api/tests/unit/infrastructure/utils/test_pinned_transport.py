"""Origin pool ownership, cancellation and capacity remain bounded until stream closure."""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest

from src.infrastructure.utils import pinned_transport
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import (
    UrlValidationResult,
    pinned_request_parts,
    pinned_stream,
)

pytestmark = pytest.mark.unit


class _Body(httpx.AsyncByteStream):
    def __init__(self) -> None:
        self.closed = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b"synthetic"

    async def aclose(self) -> None:
        self.closed += 1


class _Wire(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.closed = 0
        self.bodies: list[_Body] = []
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = _Body()
        self.bodies.append(body)
        return httpx.Response(200, stream=body)

    async def aclose(self) -> None:
        self.closed += 1


@pytest.fixture
def wires(monkeypatch: pytest.MonkeyPatch) -> list[_Wire]:
    """Replace the network only; client routing, slots and stream ownership stay native."""
    result: list[_Wire] = []

    def create(origin: str, **options: object) -> _Wire:
        wire = _Wire()
        result.append(wire)
        return wire

    monkeypatch.setattr(pinned_transport, "_native_transport", create)
    return result


def _verdict(host: str) -> UrlValidationResult:
    return UrlValidationResult(valid=True, url=f"https://{host}/", resolved_ips=("93.184.216.34",))


async def test_a_response_owns_its_slot_until_close_and_a_cancelled_waiter_owns_none(
    wires: list[_Wire],
) -> None:
    limits = httpx.Limits(max_connections=1, max_keepalive_connections=1)
    async with PinnedAsyncClient(limits=limits, trust_env=False) as client:
        async with pinned_stream(client, "GET", _verdict("first.example")):
            with pytest.raises(httpx.PoolTimeout):
                async with pinned_stream(client, "GET", _verdict("second.example"), timeout=0.01):
                    pytest.fail("An unclosed response still owns the only slot")

            async def wait_for_slot() -> None:
                async with pinned_stream(client, "GET", _verdict("second.example")):
                    pytest.fail("A cancelled waiter must never send")

            waiter = asyncio.create_task(wait_for_slot())
            await asyncio.sleep(0)
            waiter.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiter
            assert len(wires) == 1
        async with pinned_stream(client, "GET", _verdict("second.example")) as response:
            assert await response.aread() == b"synthetic"
    assert [wire.closed for wire in wires] == [1, 1]
    assert all(body.closed == 1 for wire in wires for body in wire.bodies)


async def test_idle_origins_are_evicted_but_streams_in_flight_remain_usable(
    wires: list[_Wire],
) -> None:
    limits = httpx.Limits(max_connections=2, max_keepalive_connections=1)
    async with PinnedAsyncClient(limits=limits, trust_env=False) as client:
        async with pinned_stream(client, "GET", _verdict("first.example")) as first:
            async with pinned_stream(client, "GET", _verdict("second.example")) as second:
                assert [wire.closed for wire in wires] == [0, 0]
                assert await second.aread() == b"synthetic"
            assert wires[0].closed == 0
            assert await first.aread() == b"synthetic"
        async with pinned_stream(client, "GET", _verdict("first.example")):
            assert len(wires) == 2
    assert [wire.closed for wire in wires] == [1, 1]


async def test_cancelled_reader_closes_its_stream_and_allows_the_next_request(
    wires: list[_Wire],
) -> None:
    limits = httpx.Limits(max_connections=1, max_keepalive_connections=0)
    async with PinnedAsyncClient(limits=limits, trust_env=False) as client:
        with pytest.raises(asyncio.CancelledError):
            async with pinned_stream(client, "GET", _verdict("first.example")):
                raise asyncio.CancelledError
        async with pinned_stream(client, "GET", _verdict("first.example")) as response:
            assert await response.aread() == b"synthetic"
    assert len(wires) == 2
    assert [wire.closed for wire in wires] == [1, 1]
    assert all(body.closed == 1 for wire in wires for body in wire.bodies)


@pytest.mark.parametrize("hosts", [(), ("first.example", "second.example", "first.example")])
async def test_an_injected_transport_is_owned_once_across_origins_and_evictions(
    hosts: tuple[str, ...],
) -> None:
    wire = _Wire()
    async with PinnedAsyncClient(
        transport=wire, limits=httpx.Limits(max_keepalive_connections=0), trust_env=False
    ) as client:
        for host in hosts:
            async with pinned_stream(client, "GET", _verdict(host)) as response:
                assert await response.aread() == b"synthetic"
            assert wire.closed == 0, "A supplied transport belongs to the client, not an origin"
    assert wire.closed == 1
    assert [request.headers["host"] for request in wire.requests] == list(hosts)


@pytest.mark.parametrize("port", ["", ":8443"])
def test_ipv6_literal_authority_keeps_its_brackets_in_the_host_header(port: str) -> None:
    address = "2606:2800:220:1:248:1893:25c8:1946"
    verdict = UrlValidationResult(
        valid=True, url=f"https://[{address}]{port}/", resolved_ips=(address,)
    )
    _, headers, extensions = pinned_request_parts(verdict)
    assert headers["Host"] == f"[{address}]{port}"
    assert extensions["sni_hostname"] == address
