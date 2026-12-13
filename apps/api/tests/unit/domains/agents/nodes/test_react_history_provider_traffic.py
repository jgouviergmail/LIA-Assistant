"""A later turn's request carries no execution traffic of an earlier turn (ADR-404 amendment).

Measured 2026-12-07 on the dev API (deferred tools): the model called a LIA tool and
searched for tools in ONE reply; the search's result came at the head of the NEXT
reply, the turn's answer. On the following turn the history kept that answer whole
and dropped the reply holding the search: Anthropic refused every later call
(« Each `tool_search_tool_result` block must have a corresponding `server_tool_use`
block before it »). These tests run the ReAct history window, then the vendors' own
message converters, on that shape.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_anthropic.chat_models import _format_messages
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_openai.chat_models.base import _construct_responses_api_input

from src.domains.agents.nodes.react_history import window_messages_for_react

pytestmark = pytest.mark.unit


def _anthropic_turns() -> list[BaseMessage]:
    """An earlier turn in the split shape, then the current question."""
    return [
        HumanMessage(content="Where am I tonight?"),
        AIMessage(
            content=[
                {"type": "tool_use", "id": "toolu_1", "name": "get_events_tool", "input": {}},
                {
                    "type": "server_tool_use",
                    "id": "srvtoolu_1",
                    "name": "tool_search_tool_bm25",
                    "input": {"query": "places"},
                },
            ],
            tool_calls=[{"id": "toolu_1", "name": "get_events_tool", "args": {}}],
        ),
        ToolMessage(content="{}", tool_call_id="toolu_1"),
        AIMessage(
            content=[
                {
                    "type": "tool_search_tool_result",
                    "tool_use_id": "srvtoolu_1",
                    "content": {
                        "type": "tool_search_tool_search_result",
                        "tool_references": [
                            {"type": "tool_reference", "tool_name": "get_places_tool"}
                        ],
                    },
                },
                {"type": "text", "text": "You are at the theatre."},
            ]
        ),
        HumanMessage(content="Find an Italian restaurant halfway."),
    ]


def _block_types(formatted: list[dict[str, Any]]) -> list[str]:
    return [
        block.get("type", "")
        for message in formatted
        if isinstance(message.get("content"), list)
        for block in message["content"]
        if isinstance(block, dict)
    ]


def test_a_later_claude_request_holds_no_earlier_server_block() -> None:
    _system, formatted = _format_messages(window_messages_for_react(_anthropic_turns()))

    assert not {"server_tool_use", "tool_search_tool_result"} & set(_block_types(formatted))
    assert formatted[-1] == {"role": "user", "content": "Find an Italian restaurant halfway."}
    assert any("You are at the theatre." in str(message["content"]) for message in formatted)


def test_the_current_turn_replays_its_own_traffic_whole() -> None:
    """Inside the turn the loop continues, the provider needs both halves back."""
    turns = _anthropic_turns()
    current = [HumanMessage(content="Plan it."), *turns[1:4]]

    _system, formatted = _format_messages(window_messages_for_react(current))

    kinds = _block_types(formatted)
    assert kinds.index("server_tool_use") < kinds.index("tool_search_tool_result")


def test_a_later_openai_request_keeps_reasoning_only_before_what_it_produced() -> None:
    history = [
        HumanMessage(content="Where am I tonight?"),
        AIMessage(
            content=[
                {"type": "reasoning", "id": "rs_1", "summary": []},
                {"type": "tool_search_call", "id": "ts_1", "status": "completed"},
                {"type": "tool_search_output", "id": "tso_1", "status": "completed"},
                {"type": "reasoning", "id": "rs_2", "summary": []},
                {"type": "text", "text": "At the theatre.", "annotations": [], "id": "msg_1"},
            ]
        ),
        HumanMessage(content="Find an Italian restaurant halfway."),
    ]

    items = _construct_responses_api_input(window_messages_for_react(history))

    kinds = [item.get("type") or item.get("role") for item in items]
    assert "tool_search_call" not in kinds and "tool_search_output" not in kinds
    reasoning_at = [index for index, kind in enumerate(kinds) if kind == "reasoning"]
    assert [items[index]["id"] for index in reasoning_at] == ["rs_2"]
    assert items[reasoning_at[0] + 1].get("type") == "message"


def test_a_later_request_to_another_provider_carries_no_earlier_claude_block() -> None:
    """Measured offline 2026-12-07: Gemini's converter raises on a Claude server block.

    (« Unrecognized message part type: server_tool_use »), the Chat Completions one
    forwards it raw. A thread that ran a deferred Claude turn must survive a change
    of the ReAct model.
    """
    from langchain_google_genai.chat_models import _parse_chat_history

    _system, contents = _parse_chat_history(window_messages_for_react(_anthropic_turns()))

    assert len(contents) == 3
