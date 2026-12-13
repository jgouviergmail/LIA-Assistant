"""The server's card and the assistant's read surface say which tools are switched off.

Each listed tool carries its state and the row its exact count of switched-off tools that
the catalogue still lists (a name the server stopped listing counts for nothing). The list
reads every server's states in one query; a single row's answer and the assistant's read
surface count the same way.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.projection import owned_server_response, server_to_response
from src.domains.user_mcp.router import list_servers
from src.domains.users.models import User
from src.infrastructure.mcp.catalogue_snapshot import build_snapshot, snapshot_to_jsonb

pytestmark = pytest.mark.unit

_TOOLS: list[dict[str, Any]] = [
    {"name": "delete_note", "input_schema": {}},
    {"name": "read_note", "input_schema": {}},
]


def _row(name: str = "Notes") -> UserMCPServer:
    """A server as a read hands it back: transient, no session needed."""
    now = datetime(2026, 12, 9, tzinfo=UTC)
    return UserMCPServer(
        id=uuid4(),
        user_id=UUID(int=1),
        name=name,
        url="https://notes.example/mcp",
        auth_type="none",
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
        last_error=None,
        created_at=now,
        updated_at=now,
        discovered_tools_cache=snapshot_to_jsonb(
            build_snapshot(
                tools=_TOOLS,
                configuration_fingerprint="cfg",
                discovered_at=now,
                generation=1,
            )
        ),
    )


def _service() -> MagicMock:
    service = MagicMock()
    service.build_response_metadata.return_value = {
        "header_name": None,
        "has_credentials": False,
        "has_oauth_credentials": False,
        "oauth_scopes": None,
        "oauth_redirections": [],
    }
    service.repository.tool_choices = AsyncMock(return_value={})
    return service


def test_a_row_states_each_tool_and_counts_only_listed_ones() -> None:
    response = server_to_response(
        _row(), _service(), disabled_tools=frozenset({"delete_note", "vanished_tool"})
    )

    assert {tool.tool_name: tool.enabled for tool in response.tools} == {
        "delete_note": False,
        "read_note": True,
    }
    assert response.disabled_tool_count == 1


async def test_the_list_reads_every_server_s_states_once() -> None:
    notes, files = _row("Notes"), _row("Files")
    service = _service()
    service.list_servers = AsyncMock(return_value=[notes, files])
    service.repository.disabled_tools = AsyncMock(return_value={notes.id: frozenset({"read_note"})})
    user = User(id=UUID(int=1), mcp_hitl_required=None)
    with (
        patch("src.domains.user_mcp.router.UserMCPServerService", return_value=service),
        patch("src.domains.user_mcp.router.capability_origins", AsyncMock(return_value={})),
        patch("src.domains.user_mcp.router.capability_shares", AsyncMock(return_value={})),
        patch("src.domains.user_mcp.router.icon_views", AsyncMock(return_value={})),
    ):
        listed = await list_servers(user, MagicMock(spec=AsyncSession))

    service.repository.disabled_tools.assert_awaited_once_with([notes.id, files.id])
    assert [s.disabled_tool_count for s in listed.servers] == [1, 0]


async def test_a_single_row_answer_counts_the_same_way() -> None:
    row = _row()
    service = _service()
    service.repository.disabled_tools = AsyncMock(return_value={row.id: frozenset({"read_note"})})
    with (
        patch("src.domains.user_mcp.projection.capability_origins", AsyncMock(return_value={})),
        patch("src.domains.user_mcp.projection.capability_shares", AsyncMock(return_value={})),
        patch("src.domains.user_mcp.projection.icon_views", AsyncMock(return_value={})),
    ):
        response = await owned_server_response(MagicMock(spec=AsyncSession), row, service)

    assert response.disabled_tool_count == 1


async def test_the_assistant_reads_the_same_states() -> None:
    from src.domains.user_mcp.management_projection import read_personal_mcp_metadata

    row = _row()
    service = _service()
    service.repository.get_page_for_user = AsyncMock(return_value=([row], 1))
    service.repository.disabled_tools = AsyncMock(return_value={row.id: frozenset({"read_note"})})
    with patch(
        "src.domains.user_mcp.management_projection.UserMCPServerService", return_value=service
    ):
        items, _ = await read_personal_mcp_metadata(
            MagicMock(),
            UUID(int=1),
            server_id=None,
            offset=0,
            limit=10,
            tools_offset=0,
            tools_limit=10,
        )

    (item,) = items
    assert item.disabled_tool_count == 1
    assert {tool.tool_name: tool.enabled for tool in item.tools} == {
        "delete_note": True,
        "read_note": False,
    }
