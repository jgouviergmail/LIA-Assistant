"""What an MCP tool answered reaches LIA whole: its words, its pictures and its metadata.

The transport used to keep the text blocks alone: the user pool dropped every image a
server returned, and the admin client wrote « [Binary data] » in its place; the result's
``_meta`` (where an MCP App such as AllTrails' map puts its pins) was lost on both. The text
seam is unchanged for every reader of words; the blocks and the metadata ride beside it on
``MCPResultText`` (owner request 2026-12-11).
"""

from __future__ import annotations

from collections import deque
from unittest.mock import AsyncMock

import mcp.types as mcp_types
import pytest

from src.infrastructure.mcp.client_manager import MCPClientManager
from src.infrastructure.mcp.schemas import MCPServerConfig, MCPTransportType
from src.infrastructure.mcp.utils import (
    MCPResultText,
    mcp_result_text,
    result_blocks,
    result_meta,
)

pytestmark = pytest.mark.unit

PNG = "iVBORw0KGgo="


def _result(**fields: object) -> mcp_types.CallToolResult:
    return mcp_types.CallToolResult.model_validate(fields)


def test_text_alone_stays_the_plain_text_it_always_was() -> None:
    text = mcp_result_text(_result(content=[{"type": "text", "text": "Bonjour"}]))

    assert text == "Bonjour"
    assert result_blocks(text) == ()
    assert result_meta(text) == {}


def test_pictures_and_metadata_ride_beside_the_words() -> None:
    result = _result(
        content=[
            {"type": "text", "text": "Voici la carte"},
            {"type": "image", "data": PNG, "mimeType": "image/png"},
            {
                "type": "resource_link",
                "uri": "https://ex.test/a.jpg",
                "name": "a",
                "mimeType": "image/jpeg",
            },
        ],
        _meta={"pins": {"10445054": [6.87, 45.91]}},
    )

    text = mcp_result_text(result)

    # The words every reader already reads, untouched.
    assert str(text) == "Voici la carte"
    assert isinstance(text, MCPResultText)
    assert result_blocks(text) == (
        {"type": "text", "text": "Voici la carte"},
        {"type": "image", "data": PNG, "mimeType": "image/png"},
        {
            "type": "resource_link",
            "uri": "https://ex.test/a.jpg",
            "name": "a",
            "mimeType": "image/jpeg",
        },
    )
    assert result_meta(text) == {"pins": {"10445054": [6.87, 45.91]}}


def test_structured_content_keeps_its_json_its_notes_and_the_rest() -> None:
    result = _result(
        content=[
            {"type": "text", "text": "Trois sentiers."},
            {"type": "image", "data": PNG, "mimeType": "image/png"},
        ],
        structuredContent={"trails": [{"name": "TMB"}]},
        _meta={"pins": {}},
    )

    text = mcp_result_text(result)

    assert str(text) == '{"trails": [{"name": "TMB"}]}'
    assert isinstance(text, MCPResultText)
    assert text.text_content == "Trois sentiers."
    assert [block["type"] for block in result_blocks(text)] == ["text", "image"]
    assert result_meta(text) == {"pins": {}}


def test_a_plain_string_carries_nothing_beside_its_words() -> None:
    assert result_blocks("plain") == ()
    assert result_meta("plain") == {}


@pytest.fixture
def manager() -> MCPClientManager:
    mgr = MCPClientManager()
    mgr._sessions["shared"] = AsyncMock()
    mgr._servers["shared"] = MCPServerConfig(
        transport=MCPTransportType.STDIO, command="npx", timeout_seconds=30
    )
    mgr._call_timestamps["shared"] = deque()
    return mgr


async def test_an_admin_server_answers_through_the_same_transport(
    manager: MCPClientManager,
) -> None:
    manager._sessions["shared"].call_tool = AsyncMock(
        return_value=_result(
            content=[
                {"type": "text", "text": "Le graphique"},
                {"type": "image", "data": PNG, "mimeType": "image/png"},
            ]
        )
    )

    text = await manager.call_tool("shared", "chart", {})

    # The picture is a picture, never « [Binary data] » in the words.
    assert str(text) == "Le graphique"
    assert [block["type"] for block in result_blocks(text)] == ["text", "image"]
