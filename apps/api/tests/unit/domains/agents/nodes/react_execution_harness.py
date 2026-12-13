"""Real graph execution for tests that inspect a complete model-requested lot."""

from __future__ import annotations

import uuid
from typing import Any
from uuid import UUID

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import TypeAdapter

from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.effects import runtime as gate_runtime
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.react_nodes import react_execute_tools_node
from src.domains.agents.nodes.routing import route_from_react_execute_tools
from src.domains.conversations.checkpointer import _CHECKPOINT_ALLOWED_MODULES


def state_result(value: object) -> MessagesState:
    """Validate LangGraph's generic output against the actual production state contract."""
    return TypeAdapter(MessagesState).validate_python(value)


def execution_graph(
    checkpointer: InMemorySaver | None = None,
) -> CompiledStateGraph[MessagesState, LiaRuntimeContext, MessagesState, MessagesState]:
    """Use the production node, router, reducers and state schema."""
    builder: StateGraph[MessagesState, LiaRuntimeContext, MessagesState, MessagesState] = (
        StateGraph(
            MessagesState,
            context_schema=LiaRuntimeContext,
            input_schema=MessagesState,
            output_schema=MessagesState,
        )
    )
    builder.add_node("react_execute_tools", react_execute_tools_node)
    builder.add_edge(START, "react_execute_tools")
    builder.add_conditional_edges(
        "react_execute_tools",
        route_from_react_execute_tools,
        {
            "react_execute_tools": "react_execute_tools",
            "react_finalize": END,
            "react_call_model": END,
            "hitl_dispatch": END,
        },
    )
    return builder.compile(checkpointer=checkpointer)


async def execute_all(state: MessagesState) -> dict[str, object]:
    """Return all segments rather than assuming one node executes the whole lot."""
    context = LiaRuntimeContext(user_id=UUID(int=0), thread_id="test", conversation_id="test")
    with treatment_collector():
        result: object = await execution_graph().ainvoke(state, context=context)
    if not isinstance(result, dict):
        raise AssertionError("The production state graph must return its state mapping")
    return {str(key): value for key, value in result.items()}


def production_saver() -> InMemorySaver:
    """An in-memory checkpointer that serializes as production does (its allowed modules)."""
    return InMemorySaver(
        serde=JsonPlusSerializer(allowed_msgpack_modules=_CHECKPOINT_ALLOWED_MODULES)
    )


class ServingLedger:
    """The effect register's claim: a repeated key is served its first record, as the real one does."""

    def __init__(self) -> None:
        self.keys: list[str] = []

    async def claim(self, request: Any) -> Any:
        if request.idempotency_key in self.keys:
            return gate_runtime.ClaimTicket(
                effect_id=uuid.uuid4(),
                claim_token=None,
                served_result={"success": True, "data": {"served": True}},
            )
        self.keys.append(request.idempotency_key)
        return gate_runtime.ClaimTicket(
            effect_id=uuid.uuid4(), claim_token=uuid.uuid4(), served_result=None
        )

    async def close(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def abandon(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def refuse(self, *args: Any, **kwargs: Any) -> None:
        return None
