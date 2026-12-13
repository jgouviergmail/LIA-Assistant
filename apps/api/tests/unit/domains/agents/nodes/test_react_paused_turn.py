"""A turn the provider paused is continued, never taken for the answer (ADR-404 amendment).

Deferred tool loading runs a tool inside the provider: the search. Anthropic may
pause a long run of such tools — ``stop_reason: "pause_turn"`` — and the turn goes on
when the unfinished reply is sent back as is. The loop read every reply without tool
calls as the answer: a paused one would have ended the turn half-written. Now the
reply enters the thread, the router sends it back to the model, and the budgets
still bound it.
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from src.domains.agents.constants import NODE_REACT_CALL_MODEL, NODE_REACT_FINALIZE
from src.domains.agents.models import MessagesState, create_initial_state
from src.domains.agents.nodes.react_output_guard import model_call_update
from src.domains.agents.nodes.routing import route_from_react_call_model
from src.domains.agents.utils.react_budget import loop_cut_reason

pytestmark = [pytest.mark.unit]


def _paused() -> AIMessage:
    return AIMessage(
        content=[
            {
                "type": "server_tool_use",
                "id": "srvtoolu_1",
                "name": "tool_search_tool_bm25",
                "input": {"query": "places"},
            }
        ],
        response_metadata={"stop_reason": "pause_turn"},
    )


def _loop_state(*messages: BaseMessage, iteration: int = 2, budget: int = 70) -> MessagesState:
    """A real ``MessagesState``, built by the production constructor."""
    state = create_initial_state(uuid.uuid4(), session_id="s", run_id="r")
    state["messages"] = list(messages)
    state["react_iteration"] = iteration
    state["react_max_iterations_effective"] = budget
    state["react_elapsed_seconds"] = 3.0
    state["react_recovery_passes"] = []
    return state


def test_the_paused_reply_enters_the_thread_to_be_sent_back() -> None:
    paused = _paused()

    update = model_call_update(paused, iteration=1, elapsed_seconds=1.0)

    assert update["messages"] == [paused]
    assert "react_output_truncated" not in update


def test_the_router_sends_a_paused_reply_back_to_the_model() -> None:
    state = _loop_state(HumanMessage("q"), _paused())

    with patch("src.domains.agents.nodes.routing.note_stop_reason"):
        assert route_from_react_call_model(state) == NODE_REACT_CALL_MODEL


def test_a_budget_that_ran_out_still_ends_the_loop() -> None:
    state = _loop_state(HumanMessage("q"), _paused(), iteration=70, budget=70)

    with patch("src.domains.agents.nodes.routing.note_stop_reason"):
        assert route_from_react_call_model(state) == NODE_REACT_FINALIZE


def test_the_finalize_never_takes_a_paused_reply_for_a_finished_answer() -> None:
    state = _loop_state(HumanMessage("q"), _paused(), iteration=70, budget=70)

    assert loop_cut_reason(state, state["messages"][-1]) == "max_iterations"


def test_a_finished_reply_is_judged_as_before() -> None:
    finished = AIMessage("Here.", response_metadata={"stop_reason": "end_turn"})
    state = _loop_state(HumanMessage("q"), finished, iteration=70, budget=70)

    assert loop_cut_reason(state, finished) is None
