"""A server's card says which other host its authorization goes through.

An authorization server may answer on another host than the one the server names (an apex
that redirects to ``www``). LIA follows it, and says so: the redirections recorded when the
authorization started are part of the server's answer, for the card to state (owner request
2026-11-18).
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest

from src.domains.user_mcp.projection import server_to_response
from src.domains.user_mcp.response_metadata import build_response_metadata
from src.domains.user_mcp.schemas import MCPOAuthRedirectionResponse

pytestmark = pytest.mark.unit

_STORED = {"asked_host": "vendor.example", "contacted_host": "www.vendor.example"}


def _row(oauth_metadata: dict[str, Any] | None) -> Any:
    now = datetime(2026, 11, 18, tzinfo=UTC)
    return SimpleNamespace(
        id=uuid4(),
        user_id=UUID(int=1),
        name="Vendor",
        url="https://www.vendor.example/api/mcp",
        auth_type="oauth2",
        managed_by=None,
        managed_item=None,
        status="active",
        is_enabled=True,
        plugin_id=None,
        domain_description=None,
        timeout_seconds=30,
        hitl_required=None,
        iterative_mode=False,
        react_expand_iterative=None,
        last_connected_at=None,
        last_used_at=None,
        last_error=None,
        created_at=now,
        updated_at=now,
        discovered_tools_cache=None,
        required_header_name=None,
        credentials_encrypted=None,
        oauth_metadata=oauth_metadata,
    )


def _service() -> MagicMock:
    """A service whose metadata is the real projection of the row (no stored credentials)."""
    service = MagicMock()
    service.build_response_metadata.side_effect = lambda row: build_response_metadata(row, None)
    return service


def test_the_metadata_lists_the_redirections_the_authorization_recorded() -> None:
    row = _row({"requested_scopes": "read", "redirections": [_STORED]})

    assert build_response_metadata(row, None)["oauth_redirections"] == [_STORED]


@pytest.mark.parametrize(
    "oauth_metadata",
    [None, {"requested_scopes": "read"}, {"redirections": "vendor.example"}],
    ids=["no-metadata", "never-redirected", "unreadable"],
)
def test_a_server_that_recorded_no_redirection_lists_none(
    oauth_metadata: dict[str, Any] | None,
) -> None:
    assert build_response_metadata(_row(oauth_metadata), None)["oauth_redirections"] == []


def test_a_server_that_left_oauth_states_no_redirection_of_its_past() -> None:
    """The metadata of a server switched to a key may still hold its former discovery."""
    row = _row({"redirections": [_STORED]})
    row.auth_type = "api_key"

    assert build_response_metadata(row, None)["oauth_redirections"] == []


def test_the_answer_of_a_server_carries_its_redirections() -> None:
    answer = server_to_response(_row({"redirections": [_STORED]}), _service())

    assert answer.oauth_redirections == [
        MCPOAuthRedirectionResponse(
            asked_host="vendor.example", contacted_host="www.vendor.example"
        )
    ]


def test_the_answer_of_a_server_never_redirected_carries_none() -> None:
    assert server_to_response(_row(None), _service()).oauth_redirections == []
