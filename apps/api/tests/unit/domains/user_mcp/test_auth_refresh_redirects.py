"""A token refresh reaches a token endpoint that answers on another host, and nowhere else.

The refresh posts the refresh token (and the client secret) to the token endpoint stored
when the server was authorized. That endpoint may redirect to the host that really answers
(an apex to ``www``, measured 2026-11-18): the refresh follows it where the method is kept,
never where the request would be rewritten, and never to an address the check refuses —
the stored endpoint included, re-checked at the moment it is used.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest

from src.infrastructure.mcp import oauth_flow
from src.infrastructure.mcp.auth import MCPOAuth2Auth, MCPRefreshTransientError
from src.infrastructure.mcp.oauth_http import PinnedOAuthClient
from src.infrastructure.utils import url_validation

pytestmark = pytest.mark.unit

_ASKED = "https://vendor.example/api/mcp/token"
_ANSWERS = "https://www.vendor.example/api/mcp/token"
_CREDENTIALS = {"access_token": "old", "refresh_token": "refresh-1", "client_id": "client-1"}

_Answer = Callable[[httpx.Request], httpx.Response]


class _Wire:
    """A scripted network: what each address answers, and what it received, in order."""

    def __init__(self, answers: dict[str, _Answer]) -> None:
        self.answers = answers
        self.seen: list[tuple[str, str, bytes]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        logical_url = str(request.url.copy_with(host=request.headers["host"]))
        assert request.url.host == "93.184.216.34"
        self.seen.append((request.method, logical_url, request.content))
        answer = self.answers.get(logical_url)
        return answer(request) if answer else httpx.Response(404)


def _redirect(target: str, status: int) -> _Answer:
    return lambda _request: httpx.Response(status, headers={"Location": target})


def _tokens(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"access_token": "new", "expires_in": 60})


def _auth(token_endpoint: str = _ASKED) -> MCPOAuth2Auth:
    return MCPOAuth2Auth(
        server_id=uuid4(),
        get_creds_fn=AsyncMock(),
        update_creds_fn=AsyncMock(),
        mark_auth_required_fn=AsyncMock(),
        token_endpoint=token_endpoint,
        client_id="client-1",
    )


@contextmanager
def _network(wire: _Wire) -> Iterator[None]:
    """Route the refresh's own client to the scripted network, without Redis."""

    def client() -> PinnedOAuthClient:
        return PinnedOAuthClient(transport_factory=lambda: httpx.MockTransport(wire))

    with (
        patch("src.infrastructure.mcp.auth.PinnedOAuthClient", side_effect=client),
        patch(
            "src.infrastructure.cache.redis.get_redis_session",
            side_effect=ConnectionError("no redis in unit tests"),
        ),
    ):
        yield


@pytest.fixture
def permissive_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """The names used here do not resolve; the real check is held on literals below."""
    monkeypatch.setattr(oauth_flow, "validate_http_endpoint", AsyncMock(return_value=(True, None)))
    monkeypatch.setattr(url_validation, "_resolve_dns_sync", lambda _host: ["93.184.216.34"])


async def test_a_refresh_is_resent_whole_to_the_host_that_answers(permissive_check: None) -> None:
    wire = _Wire({_ASKED: _redirect(_ANSWERS, 308), _ANSWERS: _tokens})

    with _network(wire):
        refreshed = await _auth()._refresh_tokens(dict(_CREDENTIALS))

    assert refreshed is not None and refreshed["access_token"] == "new"
    asked, answered = wire.seen
    assert (asked[0], answered[0]) == ("POST", "POST")
    assert answered[1] == _ANSWERS
    assert answered[2] == asked[2]
    assert parse_qs(answered[2].decode())["refresh_token"] == ["refresh-1"]


async def test_a_refresh_never_follows_a_redirect_that_drops_its_method(
    permissive_check: None,
) -> None:
    """Refused, and transient: a redirect is no proof the person's grant was revoked."""
    wire = _Wire({_ASKED: _redirect(_ANSWERS, 302), _ANSWERS: _tokens})
    auth = _auth()

    with _network(wire), pytest.raises(MCPRefreshTransientError):
        await auth._refresh_tokens(dict(_CREDENTIALS))

    assert [url for _, url, _ in wire.seen] == [_ASKED]
    auth._update_creds_fn.assert_not_awaited()


async def test_a_refresh_is_not_sent_to_an_endpoint_the_address_check_refuses() -> None:
    """The REAL check, on a literal: the stored endpoint is re-checked when it is used."""
    private = "https://10.0.0.5/token"
    wire = _Wire({private: _tokens})

    with _network(wire), pytest.raises(MCPRefreshTransientError):
        await _auth(token_endpoint=private)._refresh_tokens(dict(_CREDENTIALS))

    assert wire.seen == []
