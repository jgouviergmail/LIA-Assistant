"""Useful diagnostics cross real LangGraph and LangChain callback boundaries."""

import asyncio
from decimal import Decimal
from typing import TypedDict
from unittest.mock import Mock, PropertyMock
from uuid import UUID, uuid4

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.config import var_child_runnable_config
from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph

from src.core.debug_observation import billing_operation_id
from src.core.field_names import FIELD_LLM_PROVIDER
from src.domains.agents.observation_values import node_value
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.chat.observation import observe_billing_record
from src.domains.chat.tracking_records import TokenUsageRecord
from src.infrastructure.llm.invoke_helpers import enrich_config_with_node_metadata
from src.infrastructure.observability.debug_callback import (
    DebugObservationCallback,
    observed_billing,
)
from src.infrastructure.observability.debug_graph import graph_task_id
from tests.helpers.debug_observation import observing

pytestmark = pytest.mark.unit


def test_graph_ancestry_exports_only_the_canonical_task_identifier() -> None:
    task = str(uuid4())
    for malformed in [
        123,
        "PRIVATE",
        task,
        "PRIVATE:" + "x" * 36,
        "PRIVATE:" + task.replace("-", "_"),
    ]:
        assert graph_task_id({"langgraph_checkpoint_ns": malformed}) is None
    assert graph_task_id({"langgraph_checkpoint_ns": "PRIVATE|nested:" + task.upper()}) == task


def test_adapter_metadata_preserves_a_real_ambient_task_without_replacing_an_explicit_one() -> None:
    ambient, explicit = str(uuid4()), str(uuid4())
    token = var_child_runnable_config.set(
        RunnableConfig(metadata={"langgraph_checkpoint_ns": "work:" + ambient})
    )
    try:
        assert graph_task_id({FIELD_LLM_PROVIDER: "adapter"}) == ambient
        assert graph_task_id({"langgraph_checkpoint_ns": "subgraph:" + explicit}) == explicit
        assert graph_task_id({"langgraph_checkpoint_ns": "unreadable"}) is None
    finally:
        var_child_runnable_config.reset(token)


async def test_parallel_accountants_keep_their_identity_and_restore_it_after_failure() -> None:
    first, second = uuid4(), uuid4()
    gate = asyncio.Event()
    seen: list[str | None] = []

    @observed_billing
    async def accountant(*, run_id: object) -> None:
        seen.append(billing_operation_id())
        if len(seen) == 2:
            gate.set()
        await gate.wait()
        assert billing_operation_id() == str(run_id)
        if run_id == first:
            raise RuntimeError("synthetic accounting failure")

    with observing():
        results = await asyncio.gather(
            accountant(run_id=first), accountant(run_id=second), return_exceptions=True
        )
        assert isinstance(results[0], RuntimeError)
        assert results[1] is None
        assert set(seen) == {str(first), str(second)}
        assert billing_operation_id() is None


class State(TypedDict):
    messages: list[BaseMessage]


async def test_graph_task_links_flattened_callbacks_and_direct_bills_across_repeated_nodes() -> (
    None
):
    callback = DebugObservationCallback()
    model = FakeMessagesListChatModel(
        responses=[
            AIMessage(
                content="answer",
                usage_metadata={"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
            )
        ]
    )
    record = TokenUsageRecord("embedding", "vector", 4, 0, 0, 0, 0, Decimal("1"))

    async def work(state: State, config: RunnableConfig) -> State:
        # The production response and ReAct nodes flatten the callback manager in this helper.
        enriched = enrich_config_with_node_metadata(config, "model_slot")
        reply = await model.ainvoke(state["messages"], enriched)
        observe_billing_record(record, "run")
        return {"messages": [*state["messages"], reply]}

    graph = StateGraph(State)
    graph.add_node("work", work)
    graph.add_edge(START, "work")
    graph.add_conditional_edges("work", lambda s: "work" if len(s["messages"]) < 3 else END)
    with observing() as probe:
        await graph.compile().ainvoke(
            {"messages": [HumanMessage(content="begin")]},
            config=RunnableConfig(callbacks=[callback]),
        )
        observe_billing_record(record, "run")
        events = probe.events
    tasks = [
        e.data.get("graph_task_id") for e in events if e.kind == "node" and e.status == "running"
    ]
    assert len(set(tasks)) == len(tasks) == 2
    assert all(isinstance(task, str) and str(UUID(task)) == task for task in tasks)
    assert [
        e.data.get("graph_task_id") for e in events if e.kind == "node" and e.status == "completed"
    ] == tasks
    assert [
        e.data.get("graph_task_id") for e in events if e.kind == "llm" and e.status == "running"
    ] == tasks
    assert [e.data.get("graph_task_id") for e in events if e.data.get("billing_record")] == [
        *tasks,
        None,
    ]
    assert callback.retained_operations == 0


async def test_real_graph_exposes_node_input_output_and_elapsed_without_mutating_them() -> None:
    callback = DebugObservationCallback()
    answer = AIMessage(content="SYNTHETIC ANSWER")

    async def response(state: State) -> State:
        assert state["messages"][0].content == "SYNTHETIC QUESTION"
        return {"messages": [answer]}

    graph = StateGraph(State)
    graph.add_node("response", response)
    graph.add_edge(START, "response")
    graph.add_edge("response", END)
    with observing() as probe:
        result = await graph.compile().ainvoke(
            {"messages": [HumanMessage(content="SYNTHETIC QUESTION")]},
            config=RunnableConfig(callbacks=[callback]),
        )
        events = probe.events
    assert result["messages"][0] is answer
    assert [event.status for event in events] == ["running", "completed"]
    assert events[0].operation_id == events[1].operation_id
    assert "SYNTHETIC QUESTION" in events[0].model_dump_json()
    assert "SYNTHETIC ANSWER" in events[1].model_dump_json()
    assert events[1].elapsed_ms is not None and events[1].elapsed_ms >= 0


@pytest.mark.parametrize("chat", [False, True])
async def test_configured_model_is_visible_before_a_bill_even_when_the_call_fails(
    chat: bool,
) -> None:
    callback = DebugObservationCallback()
    call_id = uuid4()
    metadata: dict[str, object] = {
        FIELD_LLM_PROVIDER: "configured-provider",
        "langgraph_node": "response",
    }
    params = {"model_name": "configured-alias", "_type": "openai-chat", "api_key": "PRIVATE"}
    with observing() as probe:
        if chat:
            await callback.on_chat_model_start(
                {}, [[]], run_id=call_id, metadata=metadata, invocation_params=params
            )
        else:
            await callback.on_llm_start(
                {}, [], run_id=call_id, metadata=metadata, invocation_params=params
            )
        await callback.on_llm_error(RuntimeError("failed"), run_id=call_id)
        start, end = probe.events
    assert start.data["provider"] == "configured-provider"
    assert start.data["requested_model"] == "configured-alias"
    assert "PRIVATE" not in start.model_dump_json()
    assert end.status == "error"
    assert "cost_eur" not in start.data


async def test_model_messages_tool_calls_and_billing_share_one_operation() -> None:
    callback = DebugObservationCallback()
    call_id = uuid4()
    result = LLMResult(
        generations=[
            [
                ChatGeneration(
                    message=AIMessage(
                        content="SYNTHETIC OUTPUT",
                        tool_calls=[
                            {
                                "id": "tool-1",
                                "name": "search_events_tool",
                                "args": {"query": "agenda"},
                            }
                        ],
                    )
                )
            ]
        ]
    )

    @observed_billing
    async def bill(*, run_id: object) -> None:
        observe_billing_record(
            TokenUsageRecord(
                "response",
                "synthetic",
                100,
                20,
                70,
                0.01,
                0.009,
                Decimal("0.9"),
                status="success",
                duration_ms=120,
            ),
            "run",
        )

    with observing() as probe:
        await callback.on_chat_model_start(
            {},
            [[HumanMessage(content="SYNTHETIC INPUT")]],
            run_id=call_id,
            metadata={"langgraph_node": "response"},
        )
        await callback.on_llm_end(result, run_id=call_id)
        await bill(run_id=call_id)
        events = probe.events
    assert len(events) == 3
    assert {event.operation_id for event in events} == {str(call_id)}
    assert "SYNTHETIC INPUT" in events[0].model_dump_json()
    assert "SYNTHETIC OUTPUT" in events[1].model_dump_json()
    assert "tool-1" in events[1].model_dump_json()
    assert events[2].data["cost_eur"] == "0.009"


def test_unreadable_client_metadata_cannot_interrupt_work_or_be_read_while_hidden() -> None:
    from src.infrastructure.observability.debug_model import ObservedModel

    client = Mock()
    metadata = PropertyMock(side_effect=RuntimeError("adapter unavailable"))
    type(client).metadata = metadata
    with observing() as probe:
        probe.visible = False
        assert ObservedModel.from_client(client) is None
        metadata.assert_not_called()
        probe.visible = True
        assert ObservedModel.from_client(client) is None
        metadata.assert_called_once_with()


async def test_detached_call_keeps_its_client_identity_without_changing_the_bill() -> None:
    from src.infrastructure.observability.debug_model import ObservedModel

    record = TokenUsageRecord("extraction", "served-version", 2, 1, 0, 0, 0, Decimal("1"))
    client = Mock(
        model_name="configured-alias", metadata={FIELD_LLM_PROVIDER: "configured-provider"}
    )
    with observing() as probe:
        model = ObservedModel.from_client(client)
        client.metadata[FIELD_LLM_PROVIDER] = "changed-later"
        observe_billing_record(record, "run", model)
        assert probe.events[0].data["requested_model"] == "configured-alias"
        assert probe.events[0].data["provider"] == "configured-provider"
        assert probe.events[0].data["model_name"] == "served-version"
        assert record.provider is None and record.requested_model is None
        probe.visible = False
        assert ObservedModel.from_client(client) is None
        assert ObservedModel.from_embedding("google", "embed") is None
        observe_billing_record(record, "run", model)
        assert len(probe.events) == 1


async def test_tool_declared_failure_retains_arguments_result_and_cause() -> None:
    callback = DebugObservationCallback()
    call_id = uuid4()
    failure = {"success": False, "error_code": "NOT_FOUND", "message": "No matching event"}
    with observing() as probe:
        await callback.on_tool_start(
            {"name": "search_events_tool"},
            "unused",
            inputs={"query": "SYNTHETIC QUERY", "api_key": "SECRET"},
            run_id=call_id,
        )
        await callback.on_tool_end(failure, run_id=call_id)
        events = probe.events
    assert [event.status for event in events] == ["running", "error"]
    assert "SYNTHETIC QUERY" in events[0].model_dump_json()
    assert "SECRET" not in events[0].model_dump_json()
    assert "NOT_FOUND" in events[1].model_dump_json()
    assert failure == {"success": False, "error_code": "NOT_FOUND", "message": "No matching event"}


async def test_hidden_callbacks_do_not_project_or_retain_payloads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = Mock(side_effect=AssertionError("Hidden projection"))
    graph_context = Mock()
    monkeypatch.setattr(
        "src.infrastructure.observability.debug_graph.var_child_runnable_config", graph_context
    )
    callback = DebugObservationCallback(projector=project)
    with observing() as probe:
        probe.visible = False
        await callback.on_chain_start(
            {},
            {"private": object()},
            run_id=uuid4(),
            tags=["graph:step:1"],
            metadata={"langgraph_node": "response"},
        )
        await callback.on_chat_model_start({}, [[HumanMessage(content="secret")]], run_id=uuid4())
        observe_billing_record(
            TokenUsageRecord("embedding", "vector", 2, 0, 0, 0, 0, Decimal("1")), "run"
        )
        assert not probe.bodies
    project.assert_not_called()
    graph_context.get.assert_not_called()
    assert callback.retained_operations == 0


async def test_parallel_repeated_tools_and_cancellation_remain_separate() -> None:
    callback = DebugObservationCallback()
    first, second = uuid4(), uuid4()
    with observing() as probe:
        for call in (first, second):
            await callback.on_tool_start({"name": "same_tool"}, "input", run_id=call)
        await callback.on_tool_end({"success": True, "result": "second"}, run_id=second)
        await callback.on_tool_error(asyncio.CancelledError(), run_id=first)
        assert [event.status for event in probe.events] == [
            "running",
            "running",
            "success",
            "cancelled",
        ]
        assert probe.events[2].operation_id == str(second)
        assert probe.events[3].operation_id == str(first)
        assert callback.retained_operations == 0


async def test_real_model_and_tool_callbacks_preserve_nested_ancestry() -> None:
    callback = DebugObservationCallback(projector=node_value)
    model = FakeMessagesListChatModel(responses=[AIMessage(content="MODEL ANSWER")])

    async def lookup(query: str) -> dict[str, object]:
        return {"success": True, "result": "TOOL OUTPUT", "query": query}

    tool = StructuredTool.from_function(
        coroutine=lookup, name="lookup", description="Synthetic lookup"
    )

    async def response(state: State, config: RunnableConfig) -> State:
        await tool.ainvoke({"query": "TOOL INPUT"}, config=config)
        answer = await model.ainvoke(state["messages"], config=config)
        return {"messages": [answer]}

    graph = StateGraph(State)
    graph.add_node("response", response)
    graph.add_edge(START, "response")
    graph.add_edge("response", END)
    with observing() as probe:
        await graph.compile().ainvoke(
            {"messages": [HumanMessage(content="QUESTION")]},
            config=RunnableConfig(callbacks=[callback]),
        )
        events = probe.events
    assert [event.kind for event in events] == ["node", "tool", "tool", "llm", "llm", "node"]
    assert all(event.parent_id == events[0].operation_id for event in events[1:-1])
    assert "TOOL INPUT" in events[1].model_dump_json()
    assert "TOOL OUTPUT" in events[2].model_dump_json()
    assert "MODEL ANSWER" in events[4].model_dump_json()


async def test_hidden_completion_discards_coordinates_without_projecting_a_late_result() -> None:
    callback = DebugObservationCallback(projector=node_value)
    operation = uuid4()
    with observing() as probe:
        await callback.on_tool_start({"name": "lookup"}, "input", run_id=operation)
        probe.visible = False
        await callback.on_tool_end(object(), run_id=operation)
        assert len(probe.bodies) == 1
    assert callback.retained_operations == 0


async def test_typed_tool_output_and_projection_failure_never_change_business_objects() -> None:
    callback = DebugObservationCallback(projector=node_value)
    operation = uuid4()
    output = UnifiedToolOutput(
        success=False,
        message="Refused",
        error_code="NOT_FOUND",
        structured_data={"query": "agenda"},
    )
    with observing() as probe:
        await callback.on_tool_start({"name": "lookup"}, "input", run_id=operation)
        await callback.on_tool_end(output, run_id=operation)
        assert probe.events[-1].status == "error"
        assert "agenda" in probe.events[-1].model_dump_json()
        broken = DebugObservationCallback(projector=Mock(side_effect=RuntimeError("bad projector")))
        await broken.on_tool_start(
            {"name": "lookup"}, "", inputs={"data": object()}, run_id=uuid4()
        )
        assert broken.retained_operations == 0
    assert output.structured_data == {"query": "agenda"}
