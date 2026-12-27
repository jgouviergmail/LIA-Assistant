"""The ReAct loop goes on when a call's arguments did not read (ADR-310, amended).

The router read ``tool_calls`` alone: a reply whose only call did not read was a finished turn,
answered with what the model had written around it.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    InvalidToolCall,
    ToolCall,
    ToolMessage,
)

from src.domains.agents.constants import (
    NODE_REACT_CALL_MODEL,
    NODE_REACT_EXECUTE_TOOLS,
    NODE_REACT_FINALIZE,
)
from src.domains.agents.models import (
    MessagesState,
    add_messages_with_truncate,
    create_initial_state,
)
from src.domains.agents.nodes import react_nodes as rn
from src.domains.agents.nodes.react_execution import pending_calls
from src.domains.agents.nodes.react_output_guard import model_call_update
from src.domains.agents.nodes.routing import route_from_react_call_model

pytestmark = pytest.mark.unit

_PROMISE = "I am going to look at your agenda."


def _unread(call_id: str = "bad") -> InvalidToolCall:
    return InvalidToolCall(
        type="invalid_tool_call", name="get_events_tool", args="{day: today}", id=call_id, error="x"
    )


def _whole(call_id: str = "good") -> ToolCall:
    return ToolCall(name="get_emails_tool", args={"q": "x"}, id=call_id, type="tool_call")


def _after(reply: AIMessage, *, budget: int = 70) -> MessagesState:
    """The loop's state once this reply came back, merged as the graph merges it."""
    state = create_initial_state(uuid.uuid4(), session_id="s", run_id="r")
    state["react_max_iterations_effective"] = budget
    update = model_call_update(reply, iteration=1, elapsed_seconds=3.0)
    written: list[BaseMessage] = update.pop("messages")
    state["messages"] = add_messages_with_truncate([HumanMessage("Today?", id="h1")], written)
    state.update(update)  # type: ignore[typeddict-item]
    return state


def test_with_nothing_else_to_run_the_model_writes_its_call_again() -> None:
    state = _after(AIMessage(_PROMISE, id="a1", invalid_tool_calls=[_unread()]))

    assert route_from_react_call_model(state) == NODE_REACT_CALL_MODEL
    answer = state["messages"][-1]
    assert isinstance(answer, ToolMessage)
    assert (answer.tool_call_id, answer.status) == ("bad", "error")


def test_the_calls_that_read_run_first() -> None:
    state = _after(AIMessage("", id="a1", tool_calls=[_whole()], invalid_tool_calls=[_unread()]))

    assert route_from_react_call_model(state) == NODE_REACT_EXECUTE_TOOLS
    assert [call["id"] for call in pending_calls(state)[1]] == ["good"]


@pytest.mark.parametrize("beside", [(), (_whole(),)], ids=["alone", "beside_one_that_read"])
async def test_a_budget_that_ends_there_is_told_and_no_promise_is_served(
    beside: tuple[ToolCall, ...],
) -> None:
    reply = AIMessage(_PROMISE, id="a1", tool_calls=list(beside), invalid_tool_calls=[_unread()])
    state = _after(reply, budget=2)

    assert route_from_react_call_model(state) == NODE_REACT_FINALIZE
    result: dict[str, Any] = (await rn.react_finalize_node(state, {}))["react_agent_result"]
    assert result["final_message"] == ""
    assert result["truncation"]["reason"] == "max_iterations"
