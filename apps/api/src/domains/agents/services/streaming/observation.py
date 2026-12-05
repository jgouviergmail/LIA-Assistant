"""Passive projections of existing stream facts, on a separate optional transport.

No model, database, cache, task join or business mutation belongs here. Node
updates are observations of completion; their delivery intervals are not an
invented sum of parallel node runtimes.
"""

from collections.abc import Mapping
from functools import partial

from src.core.debug_observation import ObservationStatus, observation_active, observe
from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.agents.observation_values import node_value
from src.infrastructure.observability.debug_values import callback_value

_STATE_FACTS = (
    "query_intelligence",
    "tool_selection_result",
    "planning_result",
    "execution_plan",
    "validation_result",
    "semantic_validation",
    "completed_steps",
    "agent_results",
    "draft_action_result",
    "draft_edit_iteration",
    "for_each_cancelled",
    "tool_confirmation_result",
    "react_iteration",
    "react_max_iterations_effective",
    "react_productive_iterations",
    "react_tool_names",
    "react_elapsed_seconds",
    "react_tool_seconds",
    "react_agent_result",
    "react_activated_skills",
    "react_script_runs",
    "compaction_result",
    "execution_errors",
)
_STATUSES: dict[str, ObservationStatus] = {
    "started": "running",
    "completed": "success",
    "failed": "error",
    "cancelled": "cancelled",
    "pending": "waiting",
}
_CHUNKS = frozenset(
    {
        "execution_step",
        "router_decision",
        "hitl_interrupt",
        "hitl_interrupt_metadata",
        "hitl_interrupt_complete",
        "voice_comment_start",
        "voice_complete",
        "voice_error",
        "error",
        "done",
    }
)


def observe_node_updates(chunk: Mapping[str, object], run_id: str, interval_ms: float) -> None:
    """Publish the actual update order, retaining neither checkpoint nor arbitrary objects."""
    if not observation_active(run_id):
        return
    for node, update in chunk.items():
        if node.startswith("__") or not isinstance(update, dict):
            continue
        observe(
            "node",
            node,
            partial(_node_facts, update, interval_ms),
            run_id=run_id,
            status="completed",
        )


def _node_facts(update: Mapping[str, object], interval_ms: float) -> dict[str, object]:
    # The same adapter as the node's own end: nested typed contracts cross by their fields.
    facts = {key: update[key] for key in _STATE_FACTS if key in update}
    return {
        "delivery_only": True,
        "delivery_interval_ms": interval_ms,
        "facts": callback_value(facts, node_value),
    }


def observe_stream_chunk(chunk: ChatStreamChunk) -> None:
    """Read only the small declared fact families; token/audio bodies are never inspected."""
    if chunk.type not in _CHUNKS or not observation_active():
        return
    metadata = chunk.metadata or {}
    if chunk.type == "execution_step":
        _observe_execution_step(metadata)
        return
    status: ObservationStatus = "completed" if chunk.type == "done" else "unknown"
    if chunk.type.startswith("hitl_interrupt"):
        status = "waiting"
    elif chunk.type in {"error", "voice_error"}:
        status = "error"
    observe(
        "summary" if chunk.type == "done" else "snapshot",
        chunk.type,
        lambda: metadata,
        status=status,
    )


def _observe_execution_step(metadata: Mapping[str, object]) -> None:
    """Keep the chat's delivery labels apart from actual operation measurements."""
    key = metadata.get("step_key")
    # The sole node-step producer emits from LangGraph's completed updates,
    # with the chat's historical "started" label. Do not change that wire.
    status: ObservationStatus = (
        "completed"
        if metadata.get("step_type") == "node"
        else _STATUSES.get(str(metadata.get("status")), "unknown")
    )
    observe(
        "tool" if metadata.get("step_type") == "tool" else "node",
        str(metadata.get("step_name") or "execution_step"),
        lambda: {**metadata, "delivery_only": True},
        operation_id=key if isinstance(key, str) else None,
        status=status,
    )


def observe_invocation_end(status: str, *, error: bool, elapsed_ms: float) -> None:
    """Transport completion is never a successful business action; cancellation stays explicit."""
    outcome: ObservationStatus = "unknown"
    if error or status == "error":
        outcome = "error"
    elif status in {"cancelled", "killed"}:
        outcome = "cancelled"
    elif status == "completed":
        outcome = "completed"
    observe(
        "invocation",
        "closed",
        lambda: {"transport_status": status},
        status=outcome,
        elapsed_ms=elapsed_ms,
    )


def observe_invocation_start(kind: str) -> None:
    """An admitted invocation, distinct from any later checkpoint or HITL segment."""
    observe("invocation", "started", lambda: {"kind": kind}, status="running")
