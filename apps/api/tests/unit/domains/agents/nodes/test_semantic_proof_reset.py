"""Both execution engines discard the previous turn's checkpointed proof clock."""

from typing import Literal, TypedDict
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.models import MessagesState, create_initial_state
from src.domains.agents.nodes.router_node_v3 import router_node_v3
from src.domains.agents.semantic.value_bindings import binding_scope_from_config
from src.domains.conversations.checkpointer import _CHECKPOINT_ALLOWED_MODULES
from tests.helpers.runtime_context import make_runtime_context

pytestmark = pytest.mark.unit


class TurnInput(TypedDict):
    """Each new turn publishes its message diff, not the restored checkpoint."""

    messages: list[BaseMessage]


async def _record_proof(state: MessagesState, config: RunnableConfig) -> dict[str, object]:
    # The context is the current account even if an older config carries no id.
    _, account, _ = binding_scope_from_config(config)
    return {
        "semantic_source_valid_after": "2026-11-29T12:00:00+00:00",
        "semantic_source_revision": "completed-effect",
        "semantic_registry_proofs": {
            "location_fixture": {
                "revision": "completed-effect",
                "account_id": account,
                "usable": True,
            }
        },
    }


def _graph(
    saver: InMemorySaver, *, resetting: bool
) -> CompiledStateGraph[MessagesState, LiaRuntimeContext, TurnInput, MessagesState]:
    builder: StateGraph[MessagesState, LiaRuntimeContext, TurnInput, MessagesState] = StateGraph(
        MessagesState,
        context_schema=LiaRuntimeContext,
        input_schema=TurnInput,
        output_schema=MessagesState,
    )
    builder.add_node("turn", router_node_v3 if resetting else _record_proof)
    builder.add_edge(START, "turn")
    builder.add_edge("turn", END)
    return builder.compile(checkpointer=saver)


@pytest.mark.parametrize("mode", ["pipeline", "react"])
async def test_real_router_resets_the_full_proof_sidecar_after_checkpoint(
    monkeypatch: pytest.MonkeyPatch, mode: Literal["pipeline", "react"]
) -> None:
    intelligence = QueryIntelligence(
        original_query="remind me on saturday",
        english_query="remind me on saturday",
        immediate_intent="create",
        immediate_confidence=0.9,
        user_goal=next(iter(UserGoal)),
        goal_reasoning="A reminder was requested",
        domains=["reminder"],
        primary_domain="reminder",
        turn_type="ACTION",
        route_to="planner",
        confidence=0.9,
        reasoning_trace=["domain=reminder"],
    )
    analyzer = MagicMock()
    analyzer.analyze_full = AsyncMock(return_value=intelligence)
    monkeypatch.setattr(
        "src.domains.agents.services.query_analyzer_service.get_query_analyzer_service",
        lambda: analyzer,
    )
    user = uuid4()
    context = make_runtime_context(
        user_id=user, thread_id="proof-reset", conversation_id="proof-reset", execution_mode=mode
    )
    config: RunnableConfig = {"configurable": {"thread_id": "proof-reset"}}
    saver = InMemorySaver(
        serde=JsonPlusSerializer(allowed_msgpack_modules=_CHECKPOINT_ALLOWED_MODULES)
    )
    first = _graph(saver, resetting=False)
    state = create_initial_state(user, session_id="proof-reset", run_id="proof-reset")
    state["messages"] = [HumanMessage(content="First turn")]
    await first.ainvoke(state, config, context=context)
    checkpoint = (await first.aget_state(config)).values
    assert checkpoint["semantic_source_revision"] == "completed-effect"
    assert checkpoint["semantic_registry_proofs"]["location_fixture"] == {
        "revision": "completed-effect",
        "account_id": str(user),
        "usable": True,
    }
    second = _graph(saver, resetting=True)
    await second.ainvoke({"messages": [HumanMessage(content="Next turn")]}, config, context=context)
    restarted = (await second.aget_state(config)).values
    assert restarted["semantic_source_revision"] is None
    assert restarted["semantic_source_valid_after"] is None
    assert restarted["semantic_registry_proofs"] == {}
    assert checkpoint["semantic_registry_proofs"], "Reset must not mutate the historical checkpoint"
