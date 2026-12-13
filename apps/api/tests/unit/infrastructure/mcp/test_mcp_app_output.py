"""An MCP App receives the result it was built for: its content AND its ``_meta``.

The MCP Apps protocol hands a widget the whole ``CallToolResult``. LIA handed it the words
alone: AllTrails' map merges ``structuredContent`` with the result's ``_meta`` and reads its
pins there (measured in its widget, 2026-12-11), so the map came without a single trail on
it. The registry item now carries both, the content bounded by what a page can hold.
"""

from __future__ import annotations

import json

import pytest

from src.core.constants import MCP_APP_RESULT_CONTENT_MAX_BYTES
from src.infrastructure.mcp.utils import MCPResultText, build_mcp_app_output

pytestmark = pytest.mark.unit

PINS = {"pins": {"10445054": [6.87215, 45.91689]}}


def _payload(raw_result: str) -> dict[str, object]:
    output = build_mcp_app_output(
        raw_result=raw_result,
        html_content="<html></html>",
        tool_name="find_trails_near_location",
        adapter_name="mcp_alltrails_find_trails_near_location",
        server_display_name="AllTrails",
        server_id="server-id",
        server_key="",
        server_source="user",
        resource_uri="ui://widget/trails_search_map.html",
        source_label="user_abcd",
    )
    (item,) = output.registry_updates.values()
    return item.payload


def test_the_widget_gets_the_results_metadata_and_content() -> None:
    raw = MCPResultText(
        json.dumps({"trails": [{"id": 10445054}]}),
        blocks=({"type": "text", "text": "3 trails"},),
        meta=PINS,
    )

    payload = _payload(raw)

    assert payload["tool_result"] == raw
    assert payload["tool_result_meta"] == PINS
    assert payload["tool_result_content"] == [{"type": "text", "text": "3 trails"}]


def test_a_content_past_what_a_page_holds_falls_back_to_the_words() -> None:
    picture = "A" * MCP_APP_RESULT_CONTENT_MAX_BYTES
    raw = MCPResultText(
        "chart",
        blocks=({"type": "image", "data": picture, "mimeType": "image/png"},),
        meta=PINS,
    )

    payload = _payload(raw)

    # The words reach the widget as they always did; the metadata, small, still does.
    assert payload["tool_result_content"] is None
    assert payload["tool_result_meta"] == PINS


def test_plain_words_carry_nothing_more() -> None:
    payload = _payload("just words")

    assert payload["tool_result_content"] is None
    assert payload["tool_result_meta"] == {}
