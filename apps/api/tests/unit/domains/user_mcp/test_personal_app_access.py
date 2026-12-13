"""A widget of a personal MCP server cannot reach what the person switched off.

An MCP App rendered in an old message keeps calling its server through the proxy; the
proxy reads the row and the tool's state before any RPC: a server switched off (or no
longer active) refuses every call and read, a switched-off tool refuses its call. Those
reads end their session BEFORE the server is called: nothing is held across its answer
(ADR-304). A proxied call answers the widget with the whole result — its content and
its ``_meta``, as the tool's own call did (owner request 2026-12-11).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.core.exceptions import AuthorizationError
from src.domains.user_mcp.router import app_proxy_call_tool, app_proxy_read_resource
from src.domains.user_mcp.schemas import McpAppCallToolRequest, McpAppReadResourceRequest
from src.domains.user_mcp.tool_disable_repository import UserMCPToolDisableRepository
from src.infrastructure.mcp.utils import MCPResultText

pytestmark = pytest.mark.unit


def _row(*, enabled: bool = True, status: str = "active", managed_by: str | None = None) -> Any:
    return SimpleNamespace(
        id=uuid4(), user_id=UUID(int=1), is_enabled=enabled, status=status, managed_by=managed_by
    )


def _user() -> Any:
    return SimpleNamespace(id=UUID(int=1))


async def _call(
    row: Any,
    *,
    disabled: frozenset[str] = frozenset(),
    read: bool = False,
    answer: str = "ok",
    sessions: list[str] | None = None,
) -> tuple[Any, Any]:
    events = sessions if sessions is not None else []

    @asynccontextmanager
    async def checks() -> AsyncIterator[MagicMock]:
        events.append("opened")
        yield MagicMock()
        events.append("closed")

    async def server(*_args: object, **_kwargs: object) -> str:
        events.append("server called")
        return answer

    pool = MagicMock()
    pool.call_tool, pool.read_resource = AsyncMock(side_effect=server), AsyncMock(return_value="x")
    with (
        patch("src.domains.user_mcp.router.get_db_context", checks),
        patch(
            "src.domains.user_mcp.router.UserMCPServerService.get_with_ownership_check",
            AsyncMock(return_value=row),
        ),
        patch.object(
            UserMCPToolDisableRepository,
            "disabled_for",
            AsyncMock(return_value={row.id: disabled} if disabled else {}),
        ),
        patch("src.infrastructure.mcp.user_pool.get_user_mcp_pool", return_value=pool),
    ):
        if read:
            response = await app_proxy_read_resource(
                row.id, McpAppReadResourceRequest(uri="ui://widget"), _user()
            )
        else:
            response = await app_proxy_call_tool(
                row.id,
                McpAppCallToolRequest(tool_name="send_note", arguments={}),
                _user(),
            )
    return pool, response


@pytest.mark.parametrize("read", [False, True])
@pytest.mark.parametrize(
    ("row", "code"),
    [
        (_row(enabled=False), "MCP_SERVER_DISABLED"),
        (_row(status="error"), "MCP_SERVER_UNAVAILABLE"),
        (_row(status="auth_required"), "MCP_SERVER_UNAVAILABLE"),
    ],
)
async def test_a_server_switched_off_or_not_active_refuses_before_any_rpc(
    row: Any, code: str, read: bool
) -> None:
    with pytest.raises(AuthorizationError) as refused:
        await _call(row, read=read)

    assert refused.value.detail["error_code"] == code


async def test_a_switched_off_tool_refuses_its_call() -> None:
    with pytest.raises(AuthorizationError) as refused:
        await _call(_row(), disabled=frozenset({"send_note"}))

    assert refused.value.detail["error_code"] == "MCP_TOOL_DISABLED"


async def test_a_tool_left_on_is_called() -> None:
    pool, _ = await _call(_row(), disabled=frozenset({"another_tool"}))

    pool.call_tool.assert_awaited_once()


@pytest.mark.parametrize("read", [False, True])
async def test_the_checks_end_their_session_before_the_server_is_asked(read: bool) -> None:
    sessions: list[str] = []

    await _call(_row(), read=read, sessions=sessions)

    assert sessions[:2] == ["opened", "closed"]


async def test_a_proxied_call_answers_with_the_whole_result() -> None:
    answer = MCPResultText(
        '{"trail": {"id": 1}}',
        blocks=({"type": "text", "text": "One trail"},),
        meta={"pins": {"1": [6.8, 45.9]}},
    )

    _, response = await _call(_row(), answer=answer)

    assert response.success is True
    assert response.result == '{"trail": {"id": 1}}'
    assert response.content == [{"type": "text", "text": "One trail"}]
    assert response.meta == {"pins": {"1": [6.8, 45.9]}}


async def test_a_platform_s_server_refuses_while_its_platform_is_unavailable() -> None:
    from src.domains.user_mcp import app_access

    with (
        patch.object(app_access, "available_platforms", AsyncMock(return_value=frozenset())),
        pytest.raises(AuthorizationError) as refused,
    ):
        await _call(_row(managed_by="composio"))

    assert refused.value.detail["error_code"] == "MCP_PLATFORM_UNAVAILABLE"


async def test_a_platform_s_server_is_called_while_its_platform_is_available() -> None:
    from src.domains.user_mcp import app_access
    from src.domains.user_mcp.platforms import ManagedPlatform

    with patch.object(
        app_access,
        "available_platforms",
        AsyncMock(return_value=frozenset({ManagedPlatform.COMPOSIO})),
    ):
        pool, _ = await _call(_row(managed_by="composio"))

    pool.call_tool.assert_awaited_once()
