"""Stream facts remain truthful and observational across closure and mutable updates."""

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage

from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.agents.services.streaming.observation import (
    observe_invocation_end,
    observe_node_updates,
    observe_stream_chunk,
)
from tests.fixtures.conversation_cases import streaming_target
from tests.helpers.debug_observation import observing

pytestmark = pytest.mark.unit


def test_hidden_chunk_and_token_payloads_are_never_read() -> None:
    class Unreadable(dict[str, object]):
        def get(self, key: str, default: object = None) -> object:
            raise AssertionError("Hidden payload inspected")

    with observing() as observer:
        observer.visible = False
        chunk = ChatStreamChunk.model_construct(
            type="execution_step", content="", metadata=Unreadable()
        )
        observe_stream_chunk(chunk)
        observer.visible = True
        observe_stream_chunk(ChatStreamChunk.model_construct(type="token", content=Unreadable()))
        assert observer.events == []


def test_node_snapshots_are_detached_and_do_not_claim_parallel_cpu_time() -> None:
    update = {"query_intelligence": {"route_to": "react"}, "messages": ["PRIVATE"]}
    with observing() as observer:
        observe_node_updates({"router": update, "parallel": update}, "run", 100.0)
        update["query_intelligence"] = {"route_to": "different"}
        first, second = observer.events
        assert first.data["facts"] == {"query_intelligence": {"route_to": "react"}}
        assert first.data["delivery_interval_ms"] == second.data["delivery_interval_ms"] == 100
        assert first.elapsed_ms is None and second.elapsed_ms is None
        assert first.status == "completed"
        assert "PRIVATE" not in first.model_dump_json()


def test_waiting_cancellation_and_clean_transport_end_are_different_facts() -> None:
    with observing() as observer:
        observe_stream_chunk(
            ChatStreamChunk(
                type="hitl_interrupt_metadata",
                content="",
                metadata={"action_type": "tool_confirmation"},
            )
        )
        observe_invocation_end("completed", error=False, elapsed_ms=120.0)
        observe_invocation_end("cancelled", error=False, elapsed_ms=150.0)
        assert [event.status for event in observer.events] == ["waiting", "completed", "cancelled"]


def test_repeated_tool_attempts_keep_their_own_ids_and_declared_failures() -> None:
    with observing() as observer:
        for key, status in [("call_a", "failed"), ("call_b", "completed")]:
            observe_stream_chunk(
                ChatStreamChunk(
                    type="execution_step",
                    content="",
                    metadata={
                        "step_type": "tool",
                        "step_name": "external_alias",
                        "step_key": key,
                        "status": status,
                    },
                )
            )
        assert [(event.operation_id, event.status) for event in observer.events] == [
            ("call_a", "error"),
            ("call_b", "success"),
        ]


async def test_real_stream_is_identical_with_and_without_observation_and_never_joins_debug() -> (
    None
):
    from src.domains.agents.services.streaming.service import StreamingService

    async def graph() -> AsyncGenerator[tuple[str, object]]:
        yield "values", {"routing_history": [], "messages": []}
        yield "updates", {"router": {"query_intelligence": {"route_to": "conversation"}}}
        yield "messages", (
            AIMessage(content="Same answer", id="answer"),
            {"langgraph_node": "response"},
        )

    target = streaming_target(uuid4())
    results: list[list[tuple[str, object]]] = []
    with patch("src.infrastructure.async_utils.await_run_id_tasks", new=AsyncMock()) as join:
        with observing() as observer:
            for visible in (False, True):
                observer.visible = visible
                service = StreamingService()
                chunks = [pair async for pair in service.stream_sse_chunks(graph(), target, "run")]
                results.append([(chunk.type, chunk.content) for chunk, _ in chunks])
                if not visible:
                    assert not observer.events
            assert any(event.phase == "router" for event in observer.events)
        join.assert_not_awaited()
    assert results[0] == results[1]
    assert not {kind for kind, _ in results[0]} & {"debug_metrics", "debug_metrics_update"}


def test_typed_plan_is_projected_without_reclassifying_planned_work_as_performed() -> None:
    from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
    from src.domains.agents.services.planner.planning_result import PlanningResult

    plan = ExecutionPlan(
        user_id="owner",
        steps=[
            ExecutionStep(
                step_id="step_1",
                step_type=StepType.TOOL,
                agent_name="email_agent",
                tool_name="mail_alias",
                parameters={"query": "synthetic", "api_key": "SECRET"},
            )
        ],
    )
    with observing() as probe:
        observe_node_updates(
            {
                "planner": {
                    "execution_plan": plan,
                    "planning_result": PlanningResult(plan, True),
                }
            },
            "run",
            12.0,
        )
    event = probe.events[0]
    assert event.status == "completed"
    facts = event.data["facts"]
    assert isinstance(facts, dict)
    projected_plan = facts["execution_plan"]
    assert isinstance(projected_plan, dict)
    steps = projected_plan["steps"]
    assert isinstance(steps, list) and len(steps) == 1
    step = steps[0]
    assert isinstance(step, dict) and step["tool_name"] == "mail_alias"
    planning_result = facts["planning_result"]
    assert isinstance(planning_result, dict) and planning_result["success"] is True
    assert "SECRET" not in probe.bodies[0]


@pytest.mark.parametrize("kind", ["done", "execution_step"])
def test_transport_and_completed_node_have_a_terminal_lifecycle_without_claiming_an_action(
    kind: str,
) -> None:
    metadata = {"step_type": "node", "step_name": "router", "status": "started"}
    with observing() as probe:
        observe_stream_chunk(ChatStreamChunk(type=kind, content="", metadata=metadata))
    assert probe.events[0].status == "completed"
    assert metadata["status"] == "started", "The ordinary chat contract must remain unchanged"


def test_a_genuinely_unknown_close_stays_unknown() -> None:
    with observing() as probe:
        observe_invocation_end("unrecognized", error=False, elapsed_ms=1.0)
    assert probe.events[0].status == "unknown"
