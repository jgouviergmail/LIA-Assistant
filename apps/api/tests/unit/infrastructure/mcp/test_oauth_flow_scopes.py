"""An MCP authorization asks for what the protected resource declares (``oauth_scopes``).

The documents are Dropbox's, as measured on 2026-11-25: the host's root protected-resource
document answers 429, the one under the server's path names ``https://www.dropbox.com`` and
declares 9 scopes, and that authorization server publishes 39. Until that day LIA sent the 39.
The flow speaks through its real pinned client to a scripted network (``_Wire``), as the
redirect suite does.
"""

import json
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import pytest
from structlog.testing import capture_logs

from src.core.security.utils import encrypt_data
from src.infrastructure.mcp import oauth_flow
from src.infrastructure.mcp.oauth_discovery_documents import www_authenticate_parameter
from src.infrastructure.mcp.oauth_flow import MCPOAuthFlowHandler
from src.infrastructure.mcp.oauth_http import PinnedOAuthClient
from src.infrastructure.mcp.oauth_scopes import CHALLENGED_SCOPE_KEY, RESOURCE_SCOPES_KEY
from src.infrastructure.utils import url_validation
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit

MCP_URL = "https://mcp.dropbox.com/mcp"
ISSUER = "https://www.dropbox.com"
REGISTRATION = f"{ISSUER}/oauth2/register"
TOKEN = "https://api.dropboxapi.com/oauth2/token"
RESOURCE_SCOPES = [
    "account_info.read",
    "file_requests.read",
    "file_requests.write",
    "files.content.read",
    "files.content.write",
    "files.metadata.read",
    "files.metadata.write",
    "sharing.read",
    "sharing.write",
]
SERVER_SCOPES = [
    *RESOURCE_SCOPES,
    "contacts.read",
    "files.permanent_delete",
    "members.delete",
    "team_data.member",
]
ROOT_RESOURCE_DOCUMENT = "https://mcp.dropbox.com/.well-known/oauth-protected-resource"
PATH_RESOURCE_DOCUMENT = f"{ROOT_RESOURCE_DOCUMENT}/mcp"
SERVER_DOCUMENT = f"{ISSUER}/.well-known/oauth-authorization-server"

Answer = tuple[int, dict[str, Any] | None, dict[str, str]]


class _Wire:
    """A scripted network: what each address answers (404 otherwise), and what it was sent."""

    def __init__(self, answers: dict[str, Answer]) -> None:
        self.answers = answers
        self.seen: list[tuple[str, str, bytes]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        logical_url = str(request.url.copy_with(host=request.headers["host"]))
        self.seen.append((request.method, logical_url, request.content))
        status, body, headers = self.answers.get(logical_url, (404, None, {}))
        if body is None:
            return httpx.Response(status, headers=headers)
        return httpx.Response(status, json=body, headers=headers)

    def urls(self) -> list[str]:
        """Every address contacted, in order."""
        return [url for _, url, _ in self.seen]

    def json_sent_to(self, url: str) -> dict[str, Any]:
        """The JSON body of the last request an address received."""
        bodies = [body for _, seen, body in self.seen if seen == url]
        document: dict[str, Any] = json.loads(bodies[-1])
        return document


def _server_document(scopes: list[str]) -> dict[str, Any]:
    return {
        "issuer": ISSUER,
        "authorization_endpoint": f"{ISSUER}/oauth2/authorize",
        "token_endpoint": TOKEN,
        "registration_endpoint": REGISTRATION,
        "scopes_supported": scopes,
        "code_challenge_methods_supported": ["plain", "S256"],
    }


def _dropbox(*, server_scopes: list[str] = SERVER_SCOPES) -> dict[str, Answer]:
    resource = {
        "resource": MCP_URL,
        "authorization_servers": [ISSUER],
        "scopes_supported": RESOURCE_SCOPES,
    }
    return {
        ROOT_RESOURCE_DOCUMENT: (429, None, {}),
        PATH_RESOURCE_DOCUMENT: (200, resource, {}),
        SERVER_DOCUMENT: (200, _server_document(server_scopes), {}),
        REGISTRATION: (201, {"client_id": "dcr-client"}, {}),
    }


@pytest.fixture(autouse=True)
def _fresh_flow_logger() -> Iterator[None]:
    """Keep ``capture_logs`` reliable under xdist — see ``tests/support``."""
    yield from fresh_module_logger(oauth_flow)


@pytest.fixture
async def connect(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Callable[[_Wire], MCPOAuthFlowHandler]]:
    """Build a flow speaking to a scripted network, under a permissive address check.

    The names here do not resolve and ``validate_http_endpoint`` resolves them: it is
    replaced, as in the redirect suite, which holds the real check. Every client opened here
    is closed here.
    """
    monkeypatch.setattr(oauth_flow, "validate_http_endpoint", AsyncMock(return_value=(True, None)))
    monkeypatch.setattr(url_validation, "_resolve_dns_sync", lambda _host: ["93.184.216.34"])
    monkeypatch.setattr(
        "src.core.config.settings.mcp_user_oauth_callback_base_url", "https://lia.example.com"
    )
    monkeypatch.setattr(MCPOAuthFlowHandler, "_store_state", AsyncMock())
    clients: list[PinnedOAuthClient] = []

    def build(wire: _Wire) -> MCPOAuthFlowHandler:
        flow = MCPOAuthFlowHandler()
        clients.append(flow._http_client)
        flow._http_client = PinnedOAuthClient(transport_factory=lambda: httpx.MockTransport(wire))
        clients.append(flow._http_client)
        return flow

    yield build
    for client in clients:
        await client.aclose()


async def _authorize(
    connect: Callable[[_Wire], MCPOAuthFlowHandler],
    answers: dict[str, Answer],
    *,
    cached_metadata: dict[str, Any] | None = None,
    requested_scopes: str | None = None,
    client_id: str | None = "dropbox-app",
) -> tuple[dict[str, list[str]], dict[str, Any], _Wire]:
    wire = _Wire(answers)
    url, cache = await connect(wire).initiate_flow(
        server_id=uuid4(),
        user_id=uuid4(),
        mcp_url=MCP_URL,
        cached_metadata=cached_metadata,
        client_id=client_id,
        requested_scopes=requested_scopes,
    )
    return parse_qs(urlparse(url).query), cache, wire


class TestTheAuthorizationRequest:
    async def test_dropbox_is_asked_the_scopes_its_resource_declares(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        query, cache, _ = await _authorize(connect, _dropbox())

        assert query["scope"] == [" ".join(RESOURCE_SCOPES)]
        assert "files.permanent_delete" not in query["scope"][0]
        assert "prompt" not in query
        assert cache[RESOURCE_SCOPES_KEY] == RESOURCE_SCOPES
        assert cache[CHALLENGED_SCOPE_KEY] is None

    async def test_a_cache_from_before_the_resource_scopes_is_rediscovered(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        stale = _server_document(SERVER_SCOPES)

        query, cache, wire = await _authorize(connect, _dropbox(), cached_metadata=stale)

        assert PATH_RESOURCE_DOCUMENT in wire.urls()
        assert query["scope"] == [" ".join(RESOURCE_SCOPES)]
        assert cache[RESOURCE_SCOPES_KEY] == RESOURCE_SCOPES

    async def test_a_cache_that_knows_the_resource_scopes_is_reused(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        cached = {
            **_server_document(SERVER_SCOPES),
            RESOURCE_SCOPES_KEY: ["files.content.read"],
            CHALLENGED_SCOPE_KEY: None,
        }

        query, _, wire = await _authorize(connect, _dropbox(), cached_metadata=cached)

        assert wire.urls() == []
        assert query["scope"] == ["files.content.read"]

    async def test_offline_access_is_asked_with_consent_when_the_server_publishes_it(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        answers = _dropbox(server_scopes=[*SERVER_SCOPES, "offline_access"])

        query, _, _ = await _authorize(connect, answers)

        assert query["scope"] == [" ".join([*RESOURCE_SCOPES, "offline_access"])]
        assert query["prompt"] == ["consent"]

    async def test_the_person_s_scopes_are_sent_verbatim(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        answers = _dropbox(server_scopes=[*SERVER_SCOPES, "offline_access"])

        query, cache, _ = await _authorize(connect, answers, requested_scopes="files.content.read")

        assert query["scope"] == ["files.content.read"]
        assert "prompt" not in query
        assert cache["requested_scopes"] == "files.content.read"

    async def test_a_challenge_scope_is_honoured_when_the_discovery_read_it(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        alternative = "https://mcp.dropbox.com/resource-document"
        answers = _dropbox()
        answers[PATH_RESOURCE_DOCUMENT] = (404, None, {})
        challenge = (
            'Bearer error="invalid_token", error_description="token scope=expired", '
            f'resource_metadata="{alternative}", scope="files.content.read"'
        )
        answers[MCP_URL] = (401, None, {"WWW-Authenticate": challenge})
        answers[alternative] = (
            200,
            {"resource": MCP_URL, "authorization_servers": [ISSUER], "scopes_supported": []},
            {},
        )

        query, cache, _ = await _authorize(connect, answers)

        assert query["scope"] == ["files.content.read"]
        assert cache[CHALLENGED_SCOPE_KEY] == "files.content.read"
        assert cache[RESOURCE_SCOPES_KEY] == []

    async def test_an_authorization_server_document_never_speaks_for_the_resource(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        host = "https://mcp.dropbox.com"
        answers: dict[str, Answer] = {
            MCP_URL: (401, None, {"WWW-Authenticate": 'Bearer realm="mcp"'}),
            f"{host}/.well-known/oauth-authorization-server": (
                200,
                {
                    **_server_document(["s1", "s2"]),
                    "issuer": host,
                    RESOURCE_SCOPES_KEY: ["posing.as.the.resource"],
                    CHALLENGED_SCOPE_KEY: "posing.as.a.challenge",
                },
                {},
            ),
        }

        query, cache, _ = await _authorize(connect, answers)

        assert query["scope"] == ["s1 s2"]
        assert cache[RESOURCE_SCOPES_KEY] is None
        assert cache[CHALLENGED_SCOPE_KEY] is None

    async def test_the_log_says_where_the_scope_came_from(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        with capture_logs() as logs:
            await _authorize(connect, _dropbox())

        initiated = next(log for log in logs if log["event"] == "mcp_oauth_flow_initiated")
        assert initiated["scope_source"] == "resource"
        assert initiated["scope_count"] == len(RESOURCE_SCOPES)
        assert initiated["offline_access_requested"] is False


class TestVendorParameters:
    async def test_dropbox_is_asked_for_a_refresh_token(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        with capture_logs() as logs:
            query, _, _ = await _authorize(connect, _dropbox())

        assert query["token_access_type"] == ["offline"]
        initiated = next(log for log in logs if log["event"] == "mcp_oauth_flow_initiated")
        assert initiated["vendor_parameters"] == ["token_access_type"]

    async def test_another_authorization_server_gets_none(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        cached = {
            **_server_document(["s1"]),
            "issuer": "https://auth.example.com",
            RESOURCE_SCOPES_KEY: None,
        }

        query, _, _ = await _authorize(connect, {}, cached_metadata=cached)

        assert "token_access_type" not in query

    async def test_a_vendor_parameter_never_overrides_the_protocol(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            oauth_flow,
            "vendor_parameters_for",
            lambda _issuer: {"scope": "everything", "state": "forged", "extra": "kept"},
        )

        query, _, _ = await _authorize(connect, _dropbox())

        assert query["scope"] == [" ".join(RESOURCE_SCOPES)]
        assert query["state"] != ["forged"]
        assert query["extra"] == ["kept"]


@pytest.mark.parametrize(
    ("header", "name", "expected"),
    [
        (
            'Bearer resource_metadata="https://a.example/b"',
            "resource_metadata",
            "https://a.example/b",
        ),
        ('Bearer realm=x, scope="a b"', "scope", "a b"),
        ('Bearer error_description="say \\"scope=x\\" here", scope=y', "scope", "y"),
        ("Bearer SCOPE=up", "scope", "up"),
        ('Bearer realm="mcp"', "scope", None),
        ("", "scope", None),
    ],
)
def test_a_challenge_parameter_is_read_as_rfc_7235_writes_it(
    header: str, name: str, expected: str | None
) -> None:
    assert www_authenticate_parameter(header, name) == expected


class TestTheRegistration:
    async def test_a_registration_announces_the_selected_scope(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        query, _, wire = await _authorize(connect, _dropbox(), client_id=None)

        assert wire.json_sent_to(REGISTRATION)["scope"] == " ".join(RESOURCE_SCOPES)
        assert query["client_id"] == ["dcr-client"]

    async def test_no_selected_scope_sends_no_scope_key(
        self, connect: Callable[[_Wire], MCPOAuthFlowHandler]
    ) -> None:
        wire = _Wire(_dropbox())

        await connect(wire)._try_dynamic_registration(REGISTRATION, MCP_URL, scope=None)

        assert "scope" not in wire.json_sent_to(REGISTRATION)


async def test_the_exchange_log_counts_the_granted_scopes(
    connect: Callable[[_Wire], MCPOAuthFlowHandler], monkeypatch: pytest.MonkeyPatch
) -> None:
    pending = {
        "server_id": str(uuid4()),
        "user_id": str(uuid4()),
        "code_verifier": encrypt_data("verifier"),
        "mcp_url": MCP_URL,
        "client_id": "dropbox-app",
        "client_secret": None,
        "token_endpoint": TOKEN,
        "issuer": ISSUER,
    }
    monkeypatch.setattr(MCPOAuthFlowHandler, "_consume_state", AsyncMock(return_value=pending))
    granted = {
        "access_token": "token",
        "token_type": "bearer",
        "expires_in": 14400,
        "refresh_token": "refresh",
        "scope": "account_info.read files.content.read",
    }
    flow = connect(_Wire({TOKEN: (200, granted, {})}))

    with capture_logs() as logs:
        await flow.handle_callback(code="code", state="state")

    exchanged = next(log for log in logs if log["event"] == "mcp_oauth_tokens_exchanged")
    assert exchanged["granted_scope_count"] == 2
    assert exchanged["has_refresh_token"] is True
