"""A provider-free, real graph/callback/accountant trace shared with browser tests.

Only volatile IDs, wall times and elapsed times are normalized for a stable fixture.
Inputs, outputs, parent relationships, outcomes and billed usage remain the producers'.
"""

from typing import TypedDict
from unittest.mock import patch
from uuid import uuid4

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph

from src.core.debug_observation import ObservationEvent
from src.core.field_names import FIELD_LLM_PROVIDER
from src.domains.agents.observation_values import node_value
from src.domains.agents.services.streaming.observation import (
    observe_invocation_end,
    observe_invocation_start,
)
from src.domains.chat.service import TrackingContext
from src.infrastructure.llm.invoke_helpers import enrich_config_with_node_metadata
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from tests.helpers.debug_observation import observing


class _State(TypedDict):
    messages: list[BaseMessage]


async def captured_execution() -> list[ObservationEvent]:
    """Exercise the same callback that the orchestration service installs."""
    tracker = TrackingContext(
        run_id="execution-001",
        user_id=uuid4(),
        session_id="synthetic",
        conversation_id=uuid4(),
        auto_commit=False,
    )
    callback = TokenTrackingCallback(tracker, "execution-001", observation_projector=node_value)
    model = FakeMessagesListChatModel(
        metadata={FIELD_LLM_PROVIDER: "fixture-provider"},
        responses=[
            AIMessage(
                content="Votre prochain rendez-vous est demain à 10 h : Consultation.",
                usage_metadata={
                    "input_tokens": 100,
                    "output_tokens": 20,
                    "total_tokens": 120,
                    "input_token_details": {"cache_read": 60, "cache_creation": 10},
                },
                response_metadata={"model_name": "synthetic-model"},
            )
        ],
    ).bind(model="synthetic-configured-alias")

    async def lookup(query: str) -> dict[str, object]:
        assert query == "demain"
        return {"success": True, "events": [{"title": "Consultation", "start": "10:00"}]}

    tool = StructuredTool.from_function(
        coroutine=lookup, name="search_events_tool", description="Read the synthetic agenda."
    )

    async def response(state: _State, config: RunnableConfig) -> _State:
        await tool.ainvoke({"query": "demain"}, config)
        model_config = enrich_config_with_node_metadata(config, "response")
        return {"messages": [await model.ainvoke(state["messages"], model_config)]}

    graph = StateGraph(_State)
    graph.add_node("response", response)
    graph.add_edge(START, "response")
    graph.add_edge("response", END)
    with (
        observing("execution-001") as probe,
        patch(
            "src.infrastructure.cache.pricing_cache.get_cached_cost_usd_eur",
            return_value=(0.003, 0.002),
        ),
        patch("src.infrastructure.cache.pricing_cache.get_cached_usd_eur_rate", return_value=0.9),
    ):
        observe_invocation_start("graph")
        await graph.compile().ainvoke(
            {"messages": [HumanMessage(content="Quel est mon prochain rendez-vous ?")]},
            RunnableConfig(callbacks=[callback]),
        )
        observe_invocation_end("completed", error=False, elapsed_ms=1)
        events = probe.events
    assert len(tracker._node_records) == 1
    assert callback.retained_operations == 0
    return events


def normalized(events: list[ObservationEvent]) -> list[dict[str, object]]:
    """Normalize clocks and opaque identities, never fabricate a payload field."""
    identities: dict[str, str] = {}
    tasks: dict[str, int] = {}

    def identity(value: str | None) -> str | None:
        if value is None:
            return None
        return identities.setdefault(value, f"operation-{len(identities) + 1}")

    result: list[dict[str, object]] = []
    for index, event in enumerate(events, 1):
        row = event.model_dump(mode="json")
        row.update(
            event_id=f"00000000-0000-4000-8000-{index:012d}",
            conversation_id="00000000-0000-4000-8000-000000000002",
            producer_id="00000000-0000-4000-8000-0000000000ab",
            sequence=index,
            observed_at=f"2026-12-03T10:00:{index:02d}Z",
            operation_id=identity(event.operation_id),
            parent_id=identity(event.parent_id),
            elapsed_ms=None if event.elapsed_ms is None else 100 * index,
        )
        data = dict(event.data)
        task = data.get("graph_task_id")
        if isinstance(task, str):
            number = tasks.setdefault(task, len(tasks) + 1)
            data["graph_task_id"] = f"00000000-0000-c000-2000-{number:012d}"
        if "duration_ms" in data:
            data["duration_ms"] = row["elapsed_ms"]
        if "started_offset_ms" in data:
            data["started_offset_ms"] = 0
        if "billing_started_at" in data:
            data["billing_started_at"] = "2026-12-03T10:00:04+00:00"
        row["data"] = data
        result.append(row)
    return result
