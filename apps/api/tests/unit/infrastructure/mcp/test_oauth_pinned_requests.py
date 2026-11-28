"""OAuth keeps its logical origin while connecting to the address the check validated."""

import asyncio
import socket
from collections.abc import AsyncIterator, Callable
from unittest.mock import AsyncMock

import httpx
import pytest

from src.core.config import settings
from src.infrastructure.mcp.oauth_flow import MCPOAuthFlowHandler
from src.infrastructure.utils import url_validation

pytestmark = pytest.mark.unit

_ADDRESS = "93.184.216.34"
_ORIGIN = "https://vendor.example"


@pytest.fixture
async def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace DNS alone; both the address policy and HTTPX request construction stay real."""
    monkeypatch.setattr(
        asyncio.get_running_loop(),
        "getaddrinfo",
        AsyncMock(return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", (_ADDRESS, 443))]),
    )
    monkeypatch.setattr(url_validation, "_resolve_dns_sync", lambda _host: [_ADDRESS])
    monkeypatch.setattr(settings, "mcp_user_oauth_callback_base_url", "https://lia.example")


@pytest.fixture
async def handler(
    public_dns: None,
) -> AsyncIterator[MCPOAuthFlowHandler]:
    async with MCPOAuthFlowHandler() as flow:
        yield flow


async def _wire(
    handler: MCPOAuthFlowHandler, answer: Callable[[httpx.Request], httpx.Response]
) -> None:
    """Keep the owning client's lifecycle explicit when replacing only its transport."""
    await handler._http_client.aclose()
    handler._http_client = type(handler._http_client)(
        transport_factory=lambda: httpx.MockTransport(answer)
    )


@pytest.mark.parametrize("operation", ["discovery", "registration", "heuristic"])
async def test_every_discovery_request_connects_to_the_validated_address(
    handler: MCPOAuthFlowHandler, operation: str
) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"client_id": "synthetic", "issuer": _ORIGIN})

    await _wire(handler, answer)
    if operation == "discovery":
        assert await handler._try_fetch_json(f"{_ORIGIN}/metadata") is not None
    elif operation == "registration":
        assert (
            await handler._try_dynamic_registration(
                f"{_ORIGIN}/register", "https://lia.example/callback"
            )
            is not None
        )
    else:
        assert await handler._try_heuristic_endpoints(_ORIGIN) is not None

    assert len(seen) == 1
    assert seen[0].url.host == _ADDRESS, "HTTPX must not resolve the hostname a second time"
    assert seen[0].headers["host"] == "vendor.example"
    assert seen[0].extensions["sni_hostname"] == "vendor.example"


@pytest.mark.parametrize("next_host", ["vendor.example", "other.example"])
async def test_redirect_cookie_scope_is_the_hostname_even_when_hosts_share_an_address(
    handler: MCPOAuthFlowHandler, next_host: str
) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(
                308,
                headers={
                    "Location": f"https://{next_host}/next",
                    "Set-Cookie": "session=synthetic; Path=/; Secure",
                },
            )
        return httpx.Response(200, json={"issuer": _ORIGIN})

    await _wire(handler, answer)
    assert await handler._try_fetch_json(f"{_ORIGIN}/metadata") is not None
    assert len(seen) == 2
    assert seen[1].headers.get("cookie", "") == (
        "session=synthetic" if next_host == "vendor.example" else ""
    )
    assert all(request.url.host == _ADDRESS for request in seen)
