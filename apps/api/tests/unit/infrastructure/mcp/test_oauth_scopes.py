"""Which scopes an MCP authorization asks for (MCP authorization spec, scope selection).

Measured on 2026-11-25: Dropbox's protected resource declares 9 scopes, its authorization
server publishes 39 (``files.permanent_delete`` and team administration among them), and LIA
asked for the 39 because it read the server's list only. The reference SDK (``mcp`` 2.2.0,
``get_client_metadata_scopes``) is the oracle for every rung it shares with LIA.
"""

import pytest
from mcp.client.auth.utils import get_client_metadata_scopes
from mcp.shared.auth import OAuthMetadata, ProtectedResourceMetadata

from src.infrastructure.mcp.oauth_scopes import ScopeSelection, select_authorization_scope

DROPBOX_RESOURCE = [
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
DROPBOX_SERVER = [
    *DROPBOX_RESOURCE,
    "contacts.read",
    "files.permanent_delete",
    "members.delete",
    "team_data.member",
    "openid",
    "email",
]


def _select(
    *,
    requested: str | None = None,
    challenged: str | None = None,
    resource_scopes: object = None,
    server_scopes: object = None,
) -> ScopeSelection:
    return select_authorization_scope(
        requested=requested,
        challenged=challenged,
        resource_scopes=resource_scopes,
        server_scopes=server_scopes,
    )


class TestTheRungs:
    def test_the_person_s_scopes_win_verbatim(self) -> None:
        selection = _select(
            requested="  repo   read:user ",
            challenged="a",
            resource_scopes=["b"],
            server_scopes=["c", "offline_access"],
        )

        assert selection == ScopeSelection(scope="repo read:user", source="person")

    def test_an_empty_person_scope_is_no_choice(self) -> None:
        selection = _select(requested="  ", resource_scopes=["b"], server_scopes=["c"])

        assert selection == ScopeSelection(scope="b", source="resource")

    def test_the_challenge_wins_over_the_resource(self) -> None:
        selection = _select(challenged="mcp:read", resource_scopes=DROPBOX_RESOURCE)

        assert selection == ScopeSelection(scope="mcp:read", source="challenge")

    def test_the_resource_wins_over_its_authorization_server(self) -> None:
        selection = _select(resource_scopes=DROPBOX_RESOURCE, server_scopes=DROPBOX_SERVER)

        assert selection.source == "resource"
        assert selection.tokens == tuple(DROPBOX_RESOURCE)
        assert "files.permanent_delete" not in selection.tokens

    def test_the_authorization_server_is_the_last_rung(self) -> None:
        selection = _select(server_scopes=["s1", "s2"])

        assert selection == ScopeSelection(scope="s1 s2", source="server")

    def test_nothing_published_asks_nothing(self) -> None:
        assert _select() == ScopeSelection(scope=None, source="none")

    def test_a_resource_declaring_no_scope_stops_the_descent(self) -> None:
        selection = _select(resource_scopes=[], server_scopes=DROPBOX_SERVER)

        assert selection == ScopeSelection(scope=None, source="resource")


class TestOfflineAccess:
    def test_it_is_added_once_when_the_server_publishes_it(self) -> None:
        selection = _select(resource_scopes=["a"], server_scopes=["a", "offline_access"])

        assert selection.scope == "a offline_access"
        assert selection.asks_offline_access

    def test_it_is_never_doubled(self) -> None:
        selection = _select(server_scopes=["a", "offline_access"])

        assert selection.tokens == ("a", "offline_access")

    def test_it_never_joins_the_person_s_scopes(self) -> None:
        selection = _select(requested="repo", server_scopes=["offline_access"])

        assert selection.scope == "repo"
        assert not selection.asks_offline_access

    def test_a_server_that_does_not_publish_it_gets_none(self) -> None:
        selection = _select(resource_scopes=DROPBOX_RESOURCE, server_scopes=DROPBOX_SERVER)

        assert not selection.asks_offline_access


class TestUntrustedValues:
    def test_a_document_list_is_reduced_to_scope_tokens(self) -> None:
        selection = _select(resource_scopes=["ok", 'bad"quote', "two words", 3, "", "back\\slash"])

        assert selection.tokens == ("ok",)

    def test_a_value_that_is_not_a_list_is_no_declaration(self) -> None:
        selection = _select(resource_scopes="files.content.read", server_scopes=["s1"])

        assert selection == ScopeSelection(scope="s1", source="server")

    def test_a_challenge_is_reduced_to_scope_tokens(self) -> None:
        selection = _select(challenged='read "write"', resource_scopes=["b"])

        assert selection == ScopeSelection(scope="read", source="challenge")


def _sdk_scope(
    challenged: str | None, resource: list[str] | None, server: list[str] | None
) -> str | None:
    resource_document = ProtectedResourceMetadata(
        resource="https://mcp.example.com/mcp",
        authorization_servers=["https://auth.example.com"],
        scopes_supported=resource,
    )
    server_document = OAuthMetadata(
        issuer="https://auth.example.com",
        authorization_endpoint="https://auth.example.com/authorize",
        token_endpoint="https://auth.example.com/token",
        scopes_supported=server,
    )
    selected = get_client_metadata_scopes(
        challenged,
        resource_document,
        server_document,
        client_grant_types=["authorization_code", "refresh_token"],
    )
    if selected is None:
        return None
    return " ".join(selected.split()) or None


@pytest.mark.parametrize(
    ("challenged", "resource", "server"),
    [
        (None, None, None),
        (None, None, ["s1", "s2"]),
        (None, ["r1"], ["s1"]),
        ("c1 c2", ["r1"], ["s1"]),
        (None, ["r1"], ["s1", "offline_access"]),
        (None, ["r1", "offline_access"], ["offline_access"]),
        (None, [], ["s1", "offline_access"]),
        ("", ["r1"], ["offline_access"]),
        (None, DROPBOX_RESOURCE, DROPBOX_SERVER),
    ],
)
def test_every_shared_rung_agrees_with_the_reference_sdk(
    challenged: str | None, resource: list[str] | None, server: list[str] | None
) -> None:
    selection = _select(challenged=challenged, resource_scopes=resource, server_scopes=server)

    assert selection.scope == _sdk_scope(challenged, resource, server)
