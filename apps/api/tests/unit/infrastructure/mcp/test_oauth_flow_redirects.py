"""The MCP OAuth flow reaches an authorization server that answers on another host.

The production defect (2026-11-18): a server's protected-resource document named its
authorization server on the apex, whose every address answered ``308`` to ``www``. The flow
followed no redirect and read anything but ``200`` as absent, so the discovery, the client
registration and the token exchange were all impossible, and the only thing logged was
``ValueError``.

Each test below speaks to a scripted network through the handler's real ``httpx`` client:
the oracle is the requests that left, and the reason a failure names.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from unittest.mock import AsyncMock
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
from structlog.testing import capture_logs

from src.core.security.utils import encrypt_data
from src.infrastructure.mcp import oauth_flow, oauth_transport
from src.infrastructure.mcp.oauth_failure import MCPOAuthFailure, MCPOAuthFlowError
from src.infrastructure.mcp.oauth_flow import MCPOAuthFlowHandler
from src.infrastructure.mcp.oauth_http import PinnedOAuthClient
from src.infrastructure.mcp.oauth_scopes import RESOURCE_SCOPES_KEY
from src.infrastructure.mcp.oauth_transport import OAuthRedirection
from src.infrastructure.utils import url_validation
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit

_MCP_URL = "https://www.vendor.example/api/mcp"
_ISSUER = "https://vendor.example"
_WWW = "https://www.vendor.example"
_RESOURCE_DOCUMENT = f"{_WWW}/.well-known/oauth-protected-resource"
_METADATA_PATH = "/.well-known/oauth-authorization-server"
_REDIRECTION = OAuthRedirection("vendor.example", "www.vendor.example")
_STORED_REDIRECTION = {"asked_host": "vendor.example", "contacted_host": "www.vendor.example"}

_Answer = Callable[[httpx.Request], httpx.Response]


def _metadata(issuer: str = _ISSUER) -> dict[str, object]:
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{_ISSUER}/api/mcp/authorize",
        "token_endpoint": f"{_ISSUER}/api/mcp/token",
        "registration_endpoint": f"{_ISSUER}/api/mcp/register",
        "code_challenge_methods_supported": ["S256"],
    }


def _cached(issuer: str = _ISSUER) -> dict[str, object]:
    """A discovery as the server record caches it since 2026-11-25 (``oauth_scopes``)."""
    return {**_metadata(issuer), RESOURCE_SCOPES_KEY: None}


def _document(payload: dict[str, object], status: int = 200) -> _Answer:
    return lambda _request: httpx.Response(status, json=payload)


def _redirect(target: str, status: int = 308) -> _Answer:
    return lambda _request: httpx.Response(status, headers={"Location": target})


class _Wire:
    """A scripted network: what each address answers (404 otherwise), and what it received."""

    def __init__(self, answers: dict[str, _Answer]) -> None:
        self.answers = answers
        self.seen: list[tuple[str, str, bytes]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        logical_url = str(request.url.copy_with(host=request.headers["host"]))
        assert request.url.host == "93.184.216.34"
        self.seen.append((request.method, logical_url, request.content))
        answer = self.answers.get(logical_url)
        return answer(request) if answer else httpx.Response(404)

    def requests_to(self, url: str) -> list[tuple[str, bytes]]:
        """The method and body of every request an address received."""
        return [(method, body) for method, seen, body in self.seen if seen == url]


def _vendor_network(**overrides: _Answer) -> _Wire:
    """The measured shape: the apex names itself the issuer and redirects everything to www."""
    answers: dict[str, _Answer] = {
        _RESOURCE_DOCUMENT: _document({"resource": _WWW, "authorization_servers": [_ISSUER]}),
        f"{_ISSUER}{_METADATA_PATH}": _redirect(f"{_WWW}{_METADATA_PATH}"),
        f"{_WWW}{_METADATA_PATH}": _document(_metadata()),
        f"{_ISSUER}/api/mcp/register": _redirect(f"{_WWW}/api/mcp/register"),
        f"{_WWW}/api/mcp/register": _document({"client_id": "registered-client"}, status=201),
        f"{_ISSUER}/api/mcp/token": _redirect(f"{_WWW}/api/mcp/token"),
        f"{_WWW}/api/mcp/token": _document({"access_token": "granted", "token_type": "Bearer"}),
    }
    answers.update(overrides)
    return _Wire(answers)


@pytest.fixture(autouse=True)
def _fresh_flow_logger():
    """Keep ``capture_logs`` reliable under xdist — see ``tests/support``."""
    yield from fresh_module_logger(oauth_flow)


@pytest.fixture(autouse=True)
def _fresh_door_logger():
    """The door logs the hops it follows and refuses from its own module."""
    yield from fresh_module_logger(oauth_transport)


@pytest.fixture
def callback_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.core.config.settings.mcp_user_oauth_callback_base_url", "https://lia.example.com"
    )


@pytest.fixture
async def connect(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Callable[[_Wire], MCPOAuthFlowHandler]]:
    """Build a handler speaking to a scripted network, under a permissive address check.

    The names used here do not resolve, and the real check (``validate_http_endpoint``)
    resolves them: it is replaced, as in ``test_oauth_flow.py``. The check itself is held by
    ``test_a_redirect_to_a_private_address_is_never_contacted`` below, on address literals.
    """
    monkeypatch.setattr(oauth_flow, "validate_http_endpoint", AsyncMock(return_value=(True, None)))
    monkeypatch.setattr(url_validation, "_resolve_dns_sync", lambda _host: ["93.184.216.34"])
    # Every client opened here is closed here: the handler's own, replaced, and the scripted one.
    clients: list[PinnedOAuthClient] = []

    def build(wire: _Wire) -> MCPOAuthFlowHandler:
        handler = MCPOAuthFlowHandler()
        clients.append(handler._http_client)
        handler._http_client = PinnedOAuthClient(
            transport_factory=lambda: httpx.MockTransport(wire)
        )
        clients.append(handler._http_client)
        return handler

    yield build
    for client in clients:
        await client.aclose()


def _pending_state(**overrides: object) -> dict[str, object]:
    state: dict[str, object] = {
        "server_id": str(uuid4()),
        "user_id": str(uuid4()),
        "code_verifier": encrypt_data("verifier-123"),
        "mcp_url": _MCP_URL,
        "client_id": "registered-client",
        "client_secret": None,
        "token_endpoint": f"{_ISSUER}/api/mcp/token",
        "issuer": _ISSUER,
    }
    state.update(overrides)
    return state


async def test_discovery_follows_the_authorization_server_to_the_host_that_answers(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
) -> None:
    wire = _vendor_network()
    handler = connect(wire)

    metadata = await handler.discover_auth_server(_MCP_URL)

    assert metadata.issuer == _ISSUER
    assert metadata.token_endpoint == f"{_ISSUER}/api/mcp/token"
    assert handler.redirections == (_REDIRECTION,)


async def test_a_redirected_document_naming_another_issuer_is_not_used(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
) -> None:
    """RFC 8414 §3.3: the document must name the issuer it was asked for."""
    wire = _vendor_network(
        **{f"{_WWW}{_METADATA_PATH}": _document(_metadata(issuer="https://elsewhere.example"))}
    )
    handler = connect(wire)

    with capture_logs() as logs, pytest.raises(MCPOAuthFlowError) as failure:
        await handler.discover_auth_server(_MCP_URL)

    assert failure.value.failure is MCPOAuthFailure.METADATA_UNAVAILABLE
    assert handler.redirections == ()
    refused = [entry for entry in logs if entry["event"] == "mcp_oauth_redirected_issuer_refused"]
    assert refused and refused[0]["asked_host"] == "vendor.example"


async def test_a_redirect_to_a_document_that_is_not_used_is_not_said(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
) -> None:
    """The card names a host only when the authorization really goes through it."""
    elsewhere = "https://elsewhere.vendor.example/.well-known/oauth-protected-resource"
    wire = _vendor_network(
        **{
            _RESOURCE_DOCUMENT: _redirect(elsewhere),
            # A document, but no authorization server named in it: discovery moves on.
            elsewhere: _document({"resource": _WWW}),
            # The server's own host is its authorization server (strategy 3).
            f"{_WWW}{_METADATA_PATH}": _document(_metadata(issuer=_WWW)),
        }
    )
    handler = connect(wire)

    metadata = await handler.discover_auth_server(_MCP_URL)

    assert metadata.issuer == _WWW
    assert handler.redirections == ()


@pytest.mark.parametrize(
    "named",
    [[], [""], [7], "https://vendor.example"],
    ids=["empty-list", "empty-name", "not-a-name", "not-a-list"],
)
async def test_a_resource_document_naming_no_usable_server_is_passed_over(
    connect: Callable[[_Wire], MCPOAuthFlowHandler], named: object
) -> None:
    """Measured before 2026-11-18: an empty list raised IndexError, read as an unknown failure."""
    wire = _vendor_network(
        **{
            _RESOURCE_DOCUMENT: _document({"resource": _WWW, "authorization_servers": named}),
            f"{_WWW}{_METADATA_PATH}": _document(_metadata(issuer=_WWW)),
        }
    )
    handler = connect(wire)

    metadata = await handler.discover_auth_server(_MCP_URL)

    assert metadata.issuer == _WWW


async def test_a_document_read_on_its_own_host_keeps_the_leniency_it_had(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
) -> None:
    """Only a document reached through another host is held to the issuer it was asked for."""
    wire = _vendor_network(
        **{
            f"{_ISSUER}{_METADATA_PATH}": _document(_metadata(issuer="https://alias.example")),
        }
    )
    handler = connect(wire)

    metadata = await handler.discover_auth_server(_MCP_URL)

    assert metadata.issuer == "https://alias.example"
    assert handler.redirections == ()


async def test_a_redirect_to_a_private_address_is_never_contacted() -> None:
    """The REAL address check, on literals (no lookup): the private hop receives nothing."""
    public = "https://93.184.216.34"
    private = "https://10.0.0.5/.well-known/oauth-protected-resource"
    wire = _Wire({f"{public}/.well-known/oauth-protected-resource": _redirect(private)})
    handler = MCPOAuthFlowHandler()
    await handler.close()
    handler._http_client = PinnedOAuthClient(transport_factory=lambda: httpx.MockTransport(wire))
    try:
        with capture_logs() as logs, pytest.raises(MCPOAuthFlowError) as failure:
            await handler.discover_auth_server(f"{public}/mcp")
    finally:
        await handler.close()

    assert failure.value.failure is MCPOAuthFailure.AUTHORIZATION_SERVER_NOT_FOUND
    assert all("10.0.0.5" not in url for _, url, _ in wire.seen)
    refusals = [entry for entry in logs if entry["event"] == "mcp_oauth_redirect_refused"]
    assert refusals and refusals[0]["reason"] == "unsafe_target"


async def test_registration_is_resent_whole_to_the_host_that_answers(
    connect: Callable[[_Wire], MCPOAuthFlowHandler], callback_configured: None
) -> None:
    wire = _vendor_network()
    handler = connect(wire)

    registered = await handler._try_dynamic_registration(f"{_ISSUER}/api/mcp/register", _MCP_URL)

    assert registered == {"client_id": "registered-client"}
    (asked,) = wire.requests_to(f"{_ISSUER}/api/mcp/register")
    (answered,) = wire.requests_to(f"{_WWW}/api/mcp/register")
    assert asked == answered
    assert asked[0] == "POST" and b"redirect_uris" in asked[1]
    assert handler.redirections == (_REDIRECTION,)


async def test_registration_is_not_resent_where_the_redirect_drops_its_method(
    connect: Callable[[_Wire], MCPOAuthFlowHandler], callback_configured: None
) -> None:
    wire = _vendor_network(
        **{f"{_ISSUER}/api/mcp/register": _redirect(f"{_WWW}/api/mcp/register", status=302)}
    )
    handler = connect(wire)

    assert await handler._try_dynamic_registration(f"{_ISSUER}/api/mcp/register", _MCP_URL) is None
    assert wire.requests_to(f"{_WWW}/api/mcp/register") == []


async def test_the_code_is_exchanged_at_the_host_that_answers(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
    callback_configured: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wire = _vendor_network()
    handler = connect(wire)
    monkeypatch.setattr(
        MCPOAuthFlowHandler, "_consume_state", AsyncMock(return_value=_pending_state())
    )

    _, _, encrypted = await handler.handle_callback(code="auth-code", state="state-1")

    assert encrypted
    (asked,) = wire.requests_to(f"{_ISSUER}/api/mcp/token")
    (answered,) = wire.requests_to(f"{_WWW}/api/mcp/token")
    assert asked == answered
    assert parse_qs(answered[1].decode())["code"] == ["auth-code"]


async def test_the_code_never_follows_a_redirect_that_drops_its_method(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
    callback_configured: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wire = _vendor_network(
        **{f"{_ISSUER}/api/mcp/token": _redirect(f"{_WWW}/api/mcp/token", status=303)}
    )
    handler = connect(wire)
    monkeypatch.setattr(
        MCPOAuthFlowHandler, "_consume_state", AsyncMock(return_value=_pending_state())
    )

    with pytest.raises(ValueError, match="Token exchange failed"):
        await handler.handle_callback(code="auth-code", state="state-1")

    assert wire.requests_to(f"{_WWW}/api/mcp/token") == []


async def test_an_authorization_states_the_hosts_it_was_redirected_to(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
    callback_configured: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The discovery and the registration cross the same two hosts: said once."""
    monkeypatch.setattr(MCPOAuthFlowHandler, "_store_state", AsyncMock())
    handler = connect(_vendor_network())

    authorization_url, metadata_cache = await handler.initiate_flow(
        server_id=uuid4(), user_id=uuid4(), mcp_url=_MCP_URL
    )

    assert authorization_url.startswith(f"{_ISSUER}/api/mcp/authorize?")
    assert "client_id=registered-client" in authorization_url
    assert metadata_cache["redirections"] == [_STORED_REDIRECTION]
    # The endpoints stay the ones the server published: the refresh is bound to them.
    assert metadata_cache["token_endpoint"] == f"{_ISSUER}/api/mcp/token"


async def test_a_reused_discovery_keeps_the_redirections_it_recorded(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
    callback_configured: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(MCPOAuthFlowHandler, "_store_state", AsyncMock())
    wire = _vendor_network()
    handler = connect(wire)

    _, metadata_cache = await handler.initiate_flow(
        server_id=uuid4(),
        user_id=uuid4(),
        mcp_url=_MCP_URL,
        cached_metadata={**_cached(), "redirections": [_STORED_REDIRECTION]},
        client_id="stored-client",
    )

    assert wire.seen == []
    assert metadata_cache["redirections"] == [_STORED_REDIRECTION]


async def test_an_authorization_that_crossed_no_host_stores_no_redirection(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
    callback_configured: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(MCPOAuthFlowHandler, "_store_state", AsyncMock())
    handler = connect(_Wire({}))

    _, metadata_cache = await handler.initiate_flow(
        server_id=uuid4(),
        user_id=uuid4(),
        mcp_url=_MCP_URL,
        cached_metadata=_cached(),
        client_id="stored-client",
    )

    assert "redirections" not in metadata_cache


def _without(key: str) -> dict[str, object]:
    return {name: value for name, value in _cached().items() if name != key}


@pytest.mark.parametrize(
    ("cached_metadata", "client_id", "stored_issuer", "callback_base", "expected"),
    [
        pytest.param(
            None,
            "stored-client",
            None,
            "https://lia.example.com",
            MCPOAuthFailure.AUTHORIZATION_SERVER_NOT_FOUND,
            id="no-authorization-server",
        ),
        pytest.param(
            _without("code_challenge_methods_supported"),
            "stored-client",
            None,
            "https://lia.example.com",
            MCPOAuthFailure.PKCE_UNSUPPORTED,
            id="pkce-unsupported",
        ),
        pytest.param(
            _without("registration_endpoint"),
            None,
            None,
            "https://lia.example.com",
            MCPOAuthFailure.CLIENT_REQUIRED,
            id="no-client",
        ),
        pytest.param(
            _without("registration_endpoint"),
            "stored-client",
            "https://previous.example",
            "https://lia.example.com",
            MCPOAuthFailure.ISSUER_CHANGED,
            id="issuer-changed",
        ),
        pytest.param(
            _cached(),
            "stored-client",
            None,
            None,
            MCPOAuthFailure.CALLBACK_NOT_CONFIGURED,
            id="callback-not-configured",
        ),
    ],
)
async def test_an_authorization_that_cannot_start_names_why(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
    monkeypatch: pytest.MonkeyPatch,
    cached_metadata: dict[str, object] | None,
    client_id: str | None,
    stored_issuer: str | None,
    callback_base: str | None,
    expected: MCPOAuthFailure,
) -> None:
    monkeypatch.setattr("src.core.config.settings.mcp_user_oauth_callback_base_url", callback_base)
    monkeypatch.setattr(MCPOAuthFlowHandler, "_store_state", AsyncMock())
    handler = connect(_Wire({}))

    with pytest.raises(MCPOAuthFlowError) as failure:
        await handler.initiate_flow(
            server_id=uuid4(),
            user_id=uuid4(),
            mcp_url=_MCP_URL,
            cached_metadata=cached_metadata,
            client_id=client_id,
            stored_issuer=stored_issuer,
        )

    assert failure.value.failure is expected


async def test_an_authorization_endpoint_off_https_is_refused_by_name(
    callback_configured: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real address check: the browser is never sent to a plain-HTTP endpoint."""
    monkeypatch.setattr(MCPOAuthFlowHandler, "_store_state", AsyncMock())
    cached = {**_cached(), "authorization_endpoint": "http://93.184.216.34/authorize"}

    async with MCPOAuthFlowHandler() as handler:
        with pytest.raises(MCPOAuthFlowError) as failure:
            await handler.initiate_flow(
                server_id=uuid4(),
                user_id=uuid4(),
                mcp_url=_MCP_URL,
                cached_metadata=cached,
                client_id="stored-client",
            )

    assert failure.value.failure is MCPOAuthFailure.AUTHORIZATION_ENDPOINT_REFUSED


def test_every_failure_of_an_authorization_stays_a_value_error() -> None:
    """The flow's other callers catch ``ValueError``: the typed failure must still be one."""
    assert issubclass(MCPOAuthFlowError, ValueError)
