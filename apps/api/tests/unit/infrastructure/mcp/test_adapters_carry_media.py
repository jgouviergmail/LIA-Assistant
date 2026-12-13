"""Both MCP pools carry what a result shows to the answer (owner request 2026-12-11).

A personal server's structured items each carry their own media; its words-only result
carries the whole call's; the pictures a call sends belong to no item and ride a carrier;
an admin server's result, which built no item at all, gets one when it shows something.
What a model reads does not grow: the media are display-only, a carrier's payload the
call's identity alone.
"""

from __future__ import annotations

import base64
import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from PIL import Image

from src.domains.agents.data_registry.card_payload import display_fields
from src.domains.agents.data_registry.models import RegistryItemType
from src.infrastructure.mcp.tool_adapter import MCPToolAdapter
from src.infrastructure.mcp.user_tool_adapter import UserMCPToolAdapter
from src.infrastructure.mcp.utils import MCPResultText

pytestmark = pytest.mark.unit

VIDEO_ID = "dQw4w9WgXcQ"


def _png() -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (6, 4), "orange").save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _user_adapter() -> UserMCPToolAdapter:
    return UserMCPToolAdapter.from_discovered_tool(
        server_id=uuid4(),
        user_id=uuid4(),
        server_name="YouTube",
        tool_name="search_videos",
        description="Search videos",
        input_schema={"type": "object", "properties": {}},
    )


async def _user_call(raw: str) -> object:
    pool = MagicMock()
    pool.call_tool = AsyncMock(return_value=raw)
    with patch("src.infrastructure.mcp.user_pool.get_user_mcp_pool", return_value=pool):
        return await _user_adapter()._call_server()


def _media(item: object) -> list[dict[str, object]]:
    media = display_fields(item).get("_media")
    return list(media["items"]) if isinstance(media, dict) else []


async def test_each_structured_item_carries_its_own_video() -> None:
    raw = json.dumps(
        {
            "items": [
                {"id": {"kind": "youtube#video", "videoId": VIDEO_ID}, "snippet": {"title": "A"}},
                {
                    "id": {"kind": "youtube#video", "videoId": "abcdefghijk"},
                    "snippet": {"title": "B"},
                },
            ]
        }
    )

    result = await _user_call(raw)

    items = list(result.registry_updates.values())
    assert [[m["link"] for m in _media(item)] for item in items] == [
        [f"https://www.youtube.com/watch?v={VIDEO_ID}"],
        ["https://www.youtube.com/watch?v=abcdefghijk"],
    ]
    # Display-only: the payload a model reads names no medium it did not already hold.
    assert all("_media" not in item.payload for item in items)


async def test_a_words_only_result_carries_the_whole_call_s_media() -> None:
    raw = MCPResultText(
        f"Watch https://youtu.be/{VIDEO_ID}",
        blocks=(
            {"type": "text", "text": "x"},
            {"type": "image", "data": _png(), "mimeType": "image/png"},
        ),
    )

    result = await _user_call(raw)

    (item,) = result.registry_updates.values()
    assert [m["kind"] for m in _media(item)] == ["video", "image"]
    # The transport never crosses a serialisation boundary.
    assert type(item.payload["result"]) is str
    assert type(result.structured_data["result"]) is str


async def test_pictures_a_structured_call_sends_ride_a_carrier() -> None:
    raw = MCPResultText(
        json.dumps([{"name": "Row 1"}, {"name": "Row 2"}]),
        blocks=({"type": "image", "data": _png(), "mimeType": "image/png"},),
    )

    result = await _user_call(raw)

    items = list(result.registry_updates.values())
    assert len(items) == 3
    carrier = items[-1]
    assert carrier.type == RegistryItemType.MCP_RESULT
    assert carrier.payload == {"tool_name": "search_videos", "server_name": "YouTube"}
    assert [m["kind"] for m in _media(carrier)] == ["image"]


async def test_a_structured_call_with_nothing_to_show_gets_no_carrier() -> None:
    result = await _user_call(json.dumps([{"name": "Row 1"}]))

    assert len(result.registry_updates) == 1


def _admin_adapter() -> MCPToolAdapter:
    return MCPToolAdapter.from_mcp_tool("charts", "draw_chart", "Draw a chart", {})


async def _admin_call(raw: str) -> object:
    manager = SimpleNamespace(call_tool=AsyncMock(return_value=raw))
    with patch(
        "src.infrastructure.mcp.client_manager.get_mcp_client_manager", return_value=manager
    ):
        return await _admin_adapter()._call_server()


async def test_an_admin_result_that_shows_something_gets_its_carrier() -> None:
    raw = MCPResultText(
        "The chart.", blocks=({"type": "image", "data": _png(), "mimeType": "image/png"},)
    )

    result = await _admin_call(raw)

    (carrier,) = result.registry_updates.values()
    assert carrier.payload == {"tool_name": "draw_chart", "server_name": "charts"}
    assert [m["kind"] for m in _media(carrier)] == ["image"]
    # What a model reads is what it read before.
    assert result.structured_data["result"] == "The chart."


async def test_an_admin_result_with_nothing_to_show_builds_no_item_as_before() -> None:
    result = await _admin_call("Just words.")

    assert not result.registry_updates
