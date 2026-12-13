"""Composio's API through the real base client, the vendor played by a mock transport.

What the vendor answered on 2026-12-09 (sanitised recordings) is what the transport
answers: the client authenticates by ``x-api-key``, reads the shapes LIA uses, says every
failure by LIA's code (never the vendor's message), and sends a creation ONCE.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.domains.connectors.clients.composio_client import ComposioClient
from src.domains.connectors.clients.composio_models import (
    ComposioError,
    ComposioErrorCode,
    classify,
    session_config,
    session_update,
)
from src.domains.connectors.schemas import APIKeyCredentials

pytestmark = pytest.mark.unit

KEY = "ak_test_key_never_real"
SESSION = {
    "session_id": "trs_abc",
    "mcp": {"type": "http", "url": "https://backend.composio.dev/tool_router/trs_abc/mcp"},
    "tool_router_tools": ["GMAIL_FETCH_EMAILS", "GMAIL_SEND_EMAIL"],
}


@pytest.fixture(autouse=True)
def _fresh_breaker() -> Iterator[None]:
    from src.infrastructure.resilience.circuit_breaker import CircuitBreakerRegistry

    CircuitBreakerRegistry.clear()
    yield
    CircuitBreakerRegistry.clear()


def _client(answer: Callable[[httpx.Request], httpx.Response]) -> tuple[ComposioClient, list]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)

    client = ComposioClient(None, APIKeyCredentials(api_key=KEY))
    client._http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client, seen


def _json(status: int, body: Any) -> httpx.Response:
    return httpx.Response(
        status, content=json.dumps(body).encode(), headers={"content-type": "application/json"}
    )


@pytest.fixture(autouse=True)
def _no_wait() -> Iterator[None]:
    with (
        patch.object(ComposioClient, "_rate_limit", AsyncMock()),
        patch("src.domains.connectors.clients.base_api_key_client.asyncio.sleep", AsyncMock()),
    ):
        yield


async def test_it_authenticates_by_x_api_key_and_reads_a_session() -> None:
    client, seen = _client(lambda request: _json(201, SESSION))

    session = await client.create_session("lia-1", "gmail", ["GMAIL_SEND_EMAIL"])

    assert seen[0].headers["x-api-key"] == KEY
    assert "authorization" not in seen[0].headers
    assert seen[0].url.path == "/api/v3.1/tool_router/session"
    assert session.session_id == "trs_abc"
    assert session.mcp_url.endswith("/tool_router/trs_abc/mcp")
    assert session.tools == ("GMAIL_FETCH_EMAILS", "GMAIL_SEND_EMAIL")


def test_the_session_exposes_exactly_the_chosen_tools_and_no_meta_tool() -> None:
    """Measured 2026-12-09: without ``instant: false`` a session turns Instant Tools on,
    which spend the organisation's balance."""
    assert session_config("lia-1", "gmail", ["GMAIL_FETCH_EMAILS", "GMAIL_SEND_EMAIL"]) == {
        "user_id": "lia-1",
        "toolkits": {"enable": ["gmail"]},
        "tools": {"gmail": {"enable": ["GMAIL_FETCH_EMAILS", "GMAIL_SEND_EMAIL"]}},
        "manage_connections": {"enable": False},
        "workbench": {"enable": False},
        "preload": {"tools": "all"},
        "search": {"enable": False},
        "execute": {"enable_multi_execute": False},
        "instant": False,
    }


def test_an_update_restates_the_shape_without_the_user() -> None:
    """Measured 2026-12-09: an update naming ``user_id`` is refused (HTTP 400)."""
    update = session_update("gmail", ["GMAIL_FETCH_EMAILS"])

    assert "user_id" not in update
    assert update == {
        key: value
        for key, value in session_config("lia-1", "gmail", ["GMAIL_FETCH_EMAILS"]).items()
        if key != "user_id"
    }


async def test_the_update_sent_is_the_update_shape() -> None:
    client, seen = _client(lambda request: _json(200, SESSION))

    await client.update_session("trs_abc", "gmail", ["GMAIL_SEND_EMAIL"])

    assert seen[0].method == "PATCH"
    assert json.loads(seen[0].content) == session_update("gmail", ["GMAIL_SEND_EMAIL"])


async def test_a_creation_whose_answer_is_lost_is_sent_once() -> None:
    def lost(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("reset", request=request)

    client, seen = _client(lost)

    with pytest.raises(ComposioError) as caught:
        await client.create_session("lia-1", "gmail", [])

    assert caught.value.code is ComposioErrorCode.UNAVAILABLE
    assert len(seen) == 1


async def test_a_read_is_resent_after_a_transport_failure() -> None:
    answers = iter([None, _json(200, {"items": [], "next_cursor": None, "total_items": 0})])

    def flaky(request: httpx.Request) -> httpx.Response:
        answer = next(answers)
        if answer is None:
            raise httpx.ConnectError("reset", request=request)
        return answer

    client, seen = _client(flaky)

    toolkits = await client.list_toolkits()

    assert toolkits == () and len(seen) == 2


async def test_the_whole_catalogue_is_read_page_after_page() -> None:
    pages = {
        None: {"items": [{"slug": "gmail", "name": "Gmail"}], "next_cursor": "c2"},
        "c2": {"items": [{"slug": "slack", "name": "Slack"}], "next_cursor": None},
    }

    def answer(request: httpx.Request) -> httpx.Response:
        return _json(200, pages[request.url.params.get("cursor")])

    client, seen = _client(answer)

    toolkits = await client.list_toolkits()

    assert [kit.slug for kit in toolkits] == ["gmail", "slack"] and len(seen) == 2


async def test_a_catalogue_whose_cursor_never_ends_is_a_failure_never_a_cut() -> None:
    def endless(request: httpx.Request) -> httpx.Response:
        return _json(200, {"items": [{"slug": "x", "name": "X"}], "next_cursor": "again"})

    client, _ = _client(endless)

    with pytest.raises(ComposioError) as caught:
        await client.list_toolkits()

    assert caught.value.code is ComposioErrorCode.UNAVAILABLE


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (401, {"error": {"code": 801, "message": "Invalid API key: ak_**_000"}}, "key_rejected"),
        (403, {"error": {"code": 1}}, "key_rejected"),
        (404, {"error": {"code": 4331}}, "session_missing"),
        (404, {"error": {"code": 1}}, "not_found"),
        # 4300 is the tool router's generic refusal (an auth config missing, a tool
        # slug unknown…): « setup required » is decided from the catalogue, never here.
        (400, {"error": {"code": 4300}}, "invalid_request"),
        (400, {"error": {"code": 10400}}, "invalid_request"),
        (429, {}, "rate_limited"),
        (503, {}, "unavailable"),
    ],
)
def test_every_failure_has_its_code(status: int, body: dict[str, Any], code: str) -> None:
    assert classify(status, body).value == code


async def test_a_refused_request_is_said_by_its_code_never_by_the_vendor_s_message() -> None:
    body = {
        "error": {
            "code": 4300,
            "message": "toolkits require auth configs: spotify",
            "request_id": "r-1",
        }
    }
    client, _ = _client(lambda request: _json(400, body))

    with pytest.raises(ComposioError) as caught:
        await client.create_session("lia-1", "spotify", [])

    assert caught.value.code is ComposioErrorCode.INVALID_REQUEST
    assert caught.value.status == 400 and caught.value.request_id == "r-1"
    assert "spotify" not in str(caught.value)


async def test_a_refused_key_is_key_rejected() -> None:
    client, _ = _client(lambda request: _json(401, {"error": {"code": 801}}))

    with pytest.raises(ComposioError) as caught:
        await client.check_key()

    assert caught.value.code is ComposioErrorCode.KEY_REJECTED


async def test_deleting_what_is_already_gone_is_no_failure() -> None:
    client, _ = _client(lambda request: _json(404, {"error": {"code": 4331}}))
    await client.delete_session("trs_gone")

    client, _ = _client(lambda request: _json(404, {"error": {"code": 1}}))
    await client.delete_connected_account("ca_gone")


async def test_a_connect_link_names_its_account() -> None:
    link = {
        "link_token": "lk_1",
        "redirect_url": "https://connect.composio.dev/link/lk_1",
        "connected_account_id": "ca_1",
    }
    client, seen = _client(lambda request: _json(201, link))

    answer = await client.create_link(
        "trs_abc", "gmail", "https://lia.example/api/v1/mcp/composio/callback"
    )

    assert json.loads(seen[0].content) == {
        "toolkit": "gmail",
        "callback_url": "https://lia.example/api/v1/mcp/composio/callback",
    }
    assert (answer.redirect_url, answer.connected_account_id) == (link["redirect_url"], "ca_1")


async def test_connected_accounts_are_read_with_their_toolkit_and_status() -> None:
    page = {
        "items": [
            {"id": "ca_1", "toolkit": {"slug": "gmail"}, "status": "active", "user_id": "lia-1"}
        ]
    }
    client, seen = _client(lambda request: _json(200, page))

    accounts = await client.list_connected_accounts("lia-1", ["gmail"])

    assert seen[0].url.params["user_ids"] == "lia-1"
    assert seen[0].url.params["toolkit_slugs"] == "gmail"
    assert [(a.id, a.toolkit, a.status) for a in accounts] == [("ca_1", "gmail", "ACTIVE")]


async def test_a_session_whose_endpoint_is_off_the_vendor_s_origin_is_refused() -> None:
    """The person's key is sent to a session's endpoint: never to another origin."""
    foreign = {**SESSION, "mcp": {"type": "http", "url": "https://evil.example/mcp"}}
    client, _ = _client(lambda request: _json(201, foreign))

    with pytest.raises(ComposioError) as caught:
        await client.create_session("lia-1", "gmail", [])

    assert caught.value.code is ComposioErrorCode.UNAVAILABLE


async def test_a_session_answer_without_its_identity_is_unavailable() -> None:
    client, _ = _client(lambda request: _json(201, {"mcp": {}}))

    with pytest.raises(ComposioError) as caught:
        await client.update_session("trs_abc", "gmail", [])

    assert caught.value.code is ComposioErrorCode.UNAVAILABLE


async def test_a_connect_link_that_is_not_https_is_unavailable() -> None:
    link = {"redirect_url": "http://connect.composio.dev/link/lk_1", "connected_account_id": "ca_1"}
    client, _ = _client(lambda request: _json(201, link))

    with pytest.raises(ComposioError) as caught:
        await client.create_link("trs_abc", "gmail", "https://lia.example/cb")

    assert caught.value.code is ComposioErrorCode.UNAVAILABLE


async def test_every_page_of_a_toolkit_s_tools_is_read() -> None:
    pages = {
        None: {"items": [{"slug": "A"}, {"slug": "B"}], "next_cursor": "c2"},
        "c2": {"items": [{"slug": "C"}], "next_cursor": None},
    }
    client, seen = _client(lambda request: _json(200, pages[request.url.params.get("cursor")]))

    tools = await client.list_tools("github")

    assert [tool.slug for tool in tools] == ["A", "B", "C"]
    assert [request.url.params.get("cursor") for request in seen] == [None, "c2"]


async def test_a_cursor_that_never_ends_is_bounded() -> None:
    client, seen = _client(
        lambda request: _json(200, {"items": [{"slug": "A"}], "next_cursor": "again"})
    )

    with pytest.raises(ComposioError) as caught:
        await client.list_tools("loop")

    assert caught.value.code is ComposioErrorCode.UNAVAILABLE
    assert len(seen) == __import__("src.core.constants", fromlist=["x"]).COMPOSIO_MAX_PAGES


async def test_every_page_of_a_user_s_connected_accounts_is_read() -> None:
    pages = {
        None: {
            "items": [{"id": "ca_1", "toolkit": {"slug": "gmail"}, "status": "ACTIVE"}],
            "next_cursor": "c2",
        },
        "c2": {"items": [{"id": "ca_2", "toolkit": {"slug": "slack"}, "status": "FAILED"}]},
    }
    client, _ = _client(lambda request: _json(200, pages[request.url.params.get("cursor")]))

    accounts = await client.list_connected_accounts("lia-1")

    assert [account.id for account in accounts] == ["ca_1", "ca_2"]


async def test_tools_are_read_at_the_version_sessions_expose_without_the_deprecated() -> None:
    """Measured 2026-12-09: unversioned, the listing serves a base version whose slugs a
    session refuses; at ``latest`` it matches a session, deprecated tools apart."""
    page = {
        "items": [
            {"slug": "GMAIL_FETCH_EMAILS"},
            {"slug": "GMAIL_OLD", "is_deprecated": True},
        ]
    }
    client, seen = _client(lambda request: _json(200, page))

    tools = await client.list_tools("gmail")

    assert seen[0].url.params["toolkit_versions"] == "latest"
    assert [tool.slug for tool in tools] == ["GMAIL_FETCH_EMAILS"]


@pytest.mark.parametrize(
    ("raw", "needs"),
    [
        ({"slug": "spotify", "auth_schemes": ["OAUTH2"]}, True),
        ({"slug": "s2s", "auth_schemes": ["S2S_OAUTH2"]}, True),
        (
            {
                "slug": "gmail",
                "auth_schemes": ["OAUTH2"],
                "composio_managed_auth_schemes": ["OAUTH2"],
            },
            False,
        ),
        ({"slug": "telegram", "auth_schemes": ["API_KEY"]}, False),
        ({"slug": "mixed", "auth_schemes": ["API_KEY", "OAUTH2"]}, False),
        ({"slug": "dcr", "auth_schemes": ["DCR_OAUTH"]}, False),
        ({"slug": "basic", "auth_schemes": ["BASIC"]}, False),
        ({"slug": "free", "auth_schemes": ["NO_AUTH"], "no_auth": True}, False),
    ],
)
def test_a_toolkit_needs_a_project_auth_config_only_when_nobody_else_can_make_one(
    raw: dict[str, Any], needs: bool
) -> None:
    from src.domains.connectors.clients.composio_models import ComposioToolkit

    assert ComposioToolkit.from_api(raw).needs_project_auth_config is needs


async def test_the_project_s_auth_config_is_named_for_the_toolkit_only() -> None:
    page = {
        "items": [
            {"id": "ac_off", "status": "DISABLED", "toolkit": {"slug": "spotify"}},
            {"id": "ac_other", "status": "ENABLED", "toolkit": {"slug": "other"}},
        ]
    }
    client, seen = _client(lambda request: _json(200, page))
    assert await client.project_auth_config("spotify") is None
    assert seen[0].url.params["toolkit_slug"] == "spotify"

    page["items"].append({"id": "ac_on", "status": "ENABLED", "toolkit": {"slug": "spotify"}})
    assert await client.project_auth_config("spotify") == "ac_on"


async def test_a_session_names_the_project_s_auth_config_when_one_is_given() -> None:
    """Measured 2026-12-09: a toolkit with no Composio-managed app gets a session only when
    the session NAMES the project's auth config — its mere presence does not suffice."""
    client, seen = _client(lambda request: _json(201, SESSION))

    await client.create_session("lia-1", "spotify", ["SPOTIFY_PLAY"], auth_config="ac_1")
    await client.create_session("lia-1", "gmail", ["GMAIL_SEND_EMAIL"])

    named, plain = (json.loads(request.content) for request in seen)
    assert named == {
        **session_config("lia-1", "spotify", ["SPOTIFY_PLAY"]),
        "auth_configs": {"spotify": "ac_1"},
    }
    assert "auth_configs" not in plain


async def test_an_auth_config_is_created_once_from_the_person_s_values() -> None:
    created = {
        "toolkit": {"slug": "spotify"},
        "auth_config": {"id": "ac_new", "auth_scheme": "OAUTH2", "is_composio_managed": False},
    }
    client, seen = _client(lambda request: _json(201, created))

    identifier = await client.create_auth_config(
        "spotify", "OAUTH2", "Spotify", {"client_id": "id", "client_secret": "secret"}
    )

    assert identifier == "ac_new"
    assert (seen[0].method, seen[0].url.path) == ("POST", "/api/v3.1/auth_configs")
    assert json.loads(seen[0].content) == {
        "toolkit": {"slug": "spotify"},
        "auth_config": {
            "type": "use_custom_auth",
            "authScheme": "OAUTH2",
            "name": "Spotify",
            "credentials": {"client_id": "id", "client_secret": "secret"},
        },
    }


async def test_an_auth_config_whose_answer_is_lost_is_sent_once() -> None:
    def lost(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("reset", request=request)

    client, seen = _client(lost)

    with pytest.raises(ComposioError) as caught:
        await client.create_auth_config("spotify", "OAUTH2", "Spotify", {"client_id": "id"})

    assert caught.value.code is ComposioErrorCode.UNAVAILABLE
    assert len(seen) == 1


async def test_an_answer_naming_no_auth_config_is_unavailable() -> None:
    client, _ = _client(lambda request: _json(201, {"toolkit": {"slug": "spotify"}}))

    with pytest.raises(ComposioError) as caught:
        await client.create_auth_config("spotify", "OAUTH2", "Spotify", {"client_id": "id"})

    assert caught.value.code is ComposioErrorCode.UNAVAILABLE


#: One toolkit read alone, as the vendor describes it (measured 2026-12-09, trimmed).
SHOPIFY_ALONE = {
    "slug": "shopify",
    "auth_config_details": [
        {
            "mode": "OAUTH2",
            "name": "Shopify",
            "fields": {
                "auth_config_creation": {
                    "required": [
                        {
                            "name": "client_id",
                            "displayName": "Client id",
                            "type": "string",
                            "description": "Client id of the app",
                            "required": True,
                            "default": None,
                            "user_visible": True,
                        },
                        {
                            "name": "client_secret",
                            "displayName": "Client secret",
                            "type": "string",
                            "description": "Client secret of the app",
                            "required": True,
                            "default": None,
                            "user_visible": True,
                        },
                    ],
                    "optional": [
                        {
                            "name": "oauth_redirect_uri",
                            "displayName": "Redirect URI",
                            "type": "string",
                            "required": False,
                            "user_visible": True,
                            "default": "https://backend.composio.dev/api/v1/auth-apps/add",
                            "description": "Add this Redirect URL to your app's OAuth allow list.",
                        },
                        {
                            "name": "scopes",
                            "displayName": "Scopes",
                            "type": "string",
                            "required": False,
                            "user_visible": True,
                            "default": "read_products",
                            "description": "Scopes to request from the user, comma separated",
                        },
                        {
                            "name": "hidden",
                            "displayName": "Hidden",
                            "type": "string",
                            "required": False,
                            "user_visible": False,
                            "default": None,
                        },
                    ],
                }
            },
        },
        {"mode": "S2S_OAUTH2", "name": "Shopify", "fields": {}},
    ],
}


async def test_a_toolkit_s_creation_fields_are_read_from_its_own_description() -> None:
    client, seen = _client(lambda request: _json(200, SHOPIFY_ALONE))

    oauth, s2s = await client.auth_schemes("shopify")

    assert seen[0].url.path == "/api/v3/toolkits/shopify"
    assert (oauth.mode, s2s.mode, s2s.fields) == ("OAUTH2", "S2S_OAUTH2", ())
    by_name = {field.name: field for field in oauth.fields}
    assert set(by_name) == {"client_id", "client_secret", "oauth_redirect_uri", "scopes"}
    assert by_name["client_secret"].required and by_name["client_secret"].label == "Client secret"
    assert not by_name["scopes"].required and by_name["scopes"].default == "read_products"
    assert by_name["oauth_redirect_uri"].default.endswith("/api/v1/auth-apps/add")
