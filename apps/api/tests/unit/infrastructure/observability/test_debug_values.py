"""Callback values become plain facts: a model's words, reasoning and stop, a node's entry index."""

from datetime import time
from enum import StrEnum

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from src.core.debug_projection import OMITTED_MARKER, SUMMARY_MARKER, project_observation
from src.infrastructure.observability.debug_values import callback_value, state_overview

pytestmark = pytest.mark.unit


class _Mode(StrEnum):
    PIPELINE = "pipeline"


class _Opaque:
    """A typed value no adapter declares."""


def test_a_generation_keeps_its_words_calls_reasoning_and_why_it_stopped() -> None:
    answer = AIMessage(
        content=[
            {"type": "thinking", "thinking": "The person asks for tomorrow.", "signature": "SIG"},
            {"type": "text", "text": "Demain à 10 h."},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
        tool_calls=[{"name": "search_events_tool", "args": {"day": "demain"}, "id": "call-1"}],
        response_metadata={"stop_reason": "max_tokens"},
    )
    result = LLMResult(generations=[[ChatGeneration(message=answer)]])
    copy, partial = project_observation({"outputs": callback_value(result)})
    outputs = copy["outputs"]
    assert isinstance(outputs, list)
    message = outputs[0]
    assert isinstance(message, dict)
    assert message["content"] == [
        {"type": "reasoning", "text": "The person asks for tomorrow."},
        {"type": "text", "text": "Demain à 10 h."},
        {"type": "image_url"},
    ]
    assert message["finish_reason"] == "max_tokens"
    tool_calls = message["tool_calls"]
    assert isinstance(tool_calls, list) and isinstance(tool_calls[0], dict)
    assert tool_calls[0]["args"] == {"day": "demain"}
    # Neither a provider signature nor an image's bytes leave the process.
    assert "SIG" not in str(copy) and "AAAA" not in str(copy)
    assert partial is False


def test_a_separate_reasoning_field_and_a_tool_result_status_are_kept() -> None:
    reasoning = AIMessage(content="Réponse", additional_kwargs={"reasoning_content": "Je compte."})
    failure = ToolMessage("Not found", tool_call_id="call-2", status="error")
    copy = callback_value([reasoning, failure])
    assert copy == [
        {"role": "ai", "content": "Réponse", "reasoning": "Je compte."},
        {"role": "tool", "content": "Not found", "tool_call_id": "call-2", "status": "error"},
    ]


def test_a_node_entry_is_an_index_of_its_state_never_the_whole_checkpoint() -> None:
    state = {
        "messages": [SystemMessage("S" * 50_000), HumanMessage("Mes rendez-vous de demain ?")],
        "current_turn_id": 7,
        "user_language": "fr",
        "execution_mode": _Mode.PIPELINE,
        "personality_instruction": "P" * 2_000,
        "registry": {"a": 1, "b": 2},
        "query_intelligence": _Opaque(),
        "planner_error": None,
        "quiet_from": time(22, 30),
    }
    overview = state_overview(state)
    assert overview == {
        "message_count": 2,
        "last_message": {"role": "human", "content": "Mes rendez-vous de demain ?"},
        "current_turn_id": 7,
        "user_language": "fr",
        "execution_mode": _Mode.PIPELINE,
        "personality_instruction": {SUMMARY_MARKER: {"kind": "text", "count": 2_000}},
        "registry": {SUMMARY_MARKER: {"kind": "items", "count": 2}},
        "query_intelligence": {SUMMARY_MARKER: {"kind": "object", "type": "_Opaque"}},
        "quiet_from": time(22, 30),
    }
    copy, partial = project_observation({"inputs": overview})
    inputs = copy["inputs"]
    assert isinstance(inputs, dict)
    assert inputs["execution_mode"] == "pipeline"
    # Every standard scalar reads as itself, a time of day included.
    assert inputs["quiet_from"] == "22:30:00"
    assert partial is False


def test_an_adapter_budget_counts_what_it_leaves() -> None:
    rows = list(range(10_000))
    copy = callback_value(rows)
    assert isinstance(copy, list)
    marker = copy[-1]
    assert isinstance(marker, dict)
    assert len(copy) - 1 + marker[OMITTED_MARKER] == len(rows)
