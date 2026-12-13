"""The route the page calls once per server whose icon lookup is due.

Ownership first (a server of someone else is not found), then the one lookup door: the
route adds nothing of its own, so what the lookup proves holds for the page too.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.core.exceptions import ResourceNotFoundError
from src.domains.user_mcp.router import look_up_icon

pytestmark = pytest.mark.unit

ICON = "data:image/webp;base64,UklGRg=="


def _user() -> Any:
    return SimpleNamespace(id=UUID(int=7))


async def test_the_owner_s_server_is_looked_up_through_the_one_door() -> None:
    server = SimpleNamespace(id=uuid4(), url="https://mcp.acme.example/mcp", name="Acme")
    lookup = AsyncMock(return_value=ICON)
    db = MagicMock()
    with (
        patch(
            "src.domains.user_mcp.router.UserMCPServerService.get_with_ownership_check",
            AsyncMock(return_value=server),
        ) as owned,
        patch("src.domains.user_mcp.router.look_up_server_icon", lookup),
    ):
        answer = await look_up_icon(server.id, _user(), db)

    owned.assert_awaited_once_with(server.id, UUID(int=7))
    lookup.assert_awaited_once_with(db, server, user_id=UUID(int=7))
    assert answer.icon == ICON


async def test_a_server_of_someone_else_is_not_found_and_nothing_is_looked_up() -> None:
    lookup = AsyncMock()
    with (
        patch(
            "src.domains.user_mcp.router.UserMCPServerService.get_with_ownership_check",
            AsyncMock(side_effect=ResourceNotFoundError("user_mcp_server", "x")),
        ),
        patch("src.domains.user_mcp.router.look_up_server_icon", lookup),
        pytest.raises(ResourceNotFoundError),
    ):
        await look_up_icon(uuid4(), _user(), MagicMock())
    lookup.assert_not_awaited()
