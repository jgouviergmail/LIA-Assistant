"""Wire contracts of OAuth: encoded forms, bounded responses, identity and failure ownership."""

import asyncio
import gzip
from collections.abc import AsyncIterator
from urllib.parse import parse_qs

import httpx
import pytest

from src.infrastructure.mcp import oauth_http
from src.infrastructure.mcp.oauth_http import PinnedOAuthClient
from src.infrastructure.utils import url_validation

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(url_validation, "_resolve_dns_sync", lambda _host: ["93.184.216.34"])


@pytest.mark.parametrize("host", ["vendor.example", "münchen.example", "vendor.example:8443"])
async def test_form_encoding_host_sni_and_response_keep_the_logical_identity(host: str) -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"access_token": "synthetic"})

    url = httpx.URL(f"https://{host}/token?tenant=one")
    form = {"refresh_token": "a+b &=é", "client_secret": "secret+中文"}
    async with PinnedOAuthClient(transport_factory=lambda: httpx.MockTransport(answer)) as client:
        response = await client.post(str(url), data=form)
    assert response.json() == {"access_token": "synthetic"}
    assert response.request.url == url
    assert len(requests) == 1
    sent = requests[0]
    assert sent.url.host == "93.184.216.34"
    assert sent.url.port == url.port
    assert sent.headers["host"] == url.netloc.decode()
    assert sent.extensions["sni_hostname"] == url.raw_host.decode()
    assert parse_qs(sent.content.decode()) == {key: [value] for key, value in form.items()}
    assert sent.headers["content-type"] == "application/x-www-form-urlencoded"


@pytest.mark.parametrize("addresses", [[], ["127.0.0.1"], ["93.184.216.34", "10.0.0.1"]])
async def test_no_request_leaves_when_dns_is_empty_or_contains_a_private_address(
    monkeypatch: pytest.MonkeyPatch, addresses: list[str]
) -> None:
    monkeypatch.setattr(url_validation, "_resolve_dns_sync", lambda _host: addresses)
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    async with PinnedOAuthClient(transport_factory=lambda: httpx.MockTransport(answer)) as client:
        with pytest.raises(httpx.RequestError):
            await client.post("https://vendor.example/token", data={"code": "synthetic"})
    assert not seen


class _Body(httpx.AsyncByteStream):
    """A raw compressed response whose close and cancellation are observable."""

    def __init__(self, body: bytes, *, cancelled: bool = False) -> None:
        self.body = body
        self.cancelled = cancelled
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        if self.cancelled:
            raise asyncio.CancelledError
        yield self.body

    async def aclose(self) -> None:
        self.closed = True


@pytest.mark.parametrize("size", [127, 128, 129])
async def test_compressed_response_is_decoded_once_and_refused_above_its_ceiling(
    monkeypatch: pytest.MonkeyPatch, size: int
) -> None:
    monkeypatch.setattr(oauth_http, "MCP_OAUTH_MAX_RESPONSE_BYTES", 128)
    expected = b"x" * size
    stream = _Body(gzip.compress(expected))

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-encoding": "gzip"}, stream=stream)

    async with PinnedOAuthClient(transport_factory=lambda: httpx.MockTransport(answer)) as client:
        if size > 128:
            with pytest.raises(httpx.RequestError, match="exceeds"):
                await client.get("https://vendor.example/metadata")
        else:
            response = await client.get("https://vendor.example/metadata")
            assert response.content == expected
            assert "content-encoding" not in response.headers
    assert stream.closed


async def test_cancellation_closes_the_response_and_propagates() -> None:
    stream = _Body(b"", cancelled=True)

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=stream)

    async with PinnedOAuthClient(transport_factory=lambda: httpx.MockTransport(answer)) as client:
        with pytest.raises(asyncio.CancelledError):
            await client.get("https://vendor.example/metadata")
    assert stream.closed


async def test_a_cookie_that_no_header_can_carry_does_not_break_the_next_oauth_hop() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            headers=[
                (b"set-cookie", "broken=café; Path=/".encode()),
                (b"set-cookie", b"session=synthetic; Path=/; Secure"),
            ],
        )

    async with PinnedOAuthClient(transport_factory=lambda: httpx.MockTransport(answer)) as client:
        await client.get("https://vendor.example/first")
        await client.get("https://vendor.example/next")
    assert len(seen) == 2
    assert seen[1].headers["cookie"] == "session=synthetic"


@pytest.mark.parametrize("failure", [httpx.ReadTimeout, httpx.ReadError])
async def test_an_unknown_token_exchange_is_never_sent_again(
    monkeypatch: pytest.MonkeyPatch, failure: type[httpx.RequestError]
) -> None:
    monkeypatch.setattr(
        url_validation, "_resolve_dns_sync", lambda _host: ["93.184.216.34", "93.184.216.35"]
    )
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        raise failure("synthetic lost answer", request=request)

    async with PinnedOAuthClient(transport_factory=lambda: httpx.MockTransport(answer)) as client:
        with pytest.raises(failure):
            await client.post("https://vendor.example/token", data={"code": "synthetic"})
    assert len(seen) == 1
