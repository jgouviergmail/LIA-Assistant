"""Optional execution facts from the same callbacks that drive existing accounting.

There is no network, task, prompt construction or billing in this observer. It
keeps only bounded operation coordinates and monotonic starts, never input data.
"""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from functools import wraps
from time import perf_counter
from typing import ParamSpec, TypeVar
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import BaseMessage, ToolMessage
from langchain_core.outputs import LLMResult
from langgraph.errors import GraphInterrupt

from src.core.constants import DEBUG_OBSERVATION_PROJECTION_NODES
from src.core.debug_observation import (
    ObservationKind,
    ObservationStatus,
    billing_operation,
    observation_active,
    observe,
)
from src.core.tool_outcome import explicit_success
from src.infrastructure.observability.debug_graph import graph_task_id
from src.infrastructure.observability.debug_model import ObservedModel
from src.infrastructure.observability.debug_values import (
    ValueProjector,
    callback_value,
    state_overview,
)

P = ParamSpec("P")
T = TypeVar("T")


def observed_billing(
    function: Callable[P, Awaitable[T]],
) -> Callable[P, Coroutine[object, object, T]]:
    """Carry a callback's exact run id through the existing, unchanged accountant."""

    @wraps(function)
    async def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
        operation = kwargs.get("run_id")
        if not isinstance(operation, UUID | str) or not observation_active():
            return await function(*args, **kwargs)
        with billing_operation(operation):
            return await function(*args, **kwargs)

    return wrapped


@dataclass(frozen=True, slots=True)
class _Operation:
    kind: ObservationKind
    phase: str
    parent: str | None
    started: float
    graph_task: str | None

    def task_fields(self) -> dict[str, object]:
        """Keep the accepted task coordinate on both the start and its final receipt."""
        return {"graph_task_id": self.graph_task} if self.graph_task else {}


class DebugObservationCallback(AsyncCallbackHandler):
    """One invocation-owned callback; no retained state is created while hidden."""

    def __init__(self, *, projector: ValueProjector | None = None) -> None:
        super().__init__()
        self._debug_projector = projector
        self._debug_operations: dict[UUID, _Operation] | None = None
        self._debug_parents: dict[UUID, UUID | None] | None = None

    def _parent(self, parent: UUID | None) -> str | None:
        """Follow actual runnable ancestry, never match names or arrival proximity."""
        original = parent
        for _ in range(DEBUG_OBSERVATION_PROJECTION_NODES):
            if parent is None or parent in (self._debug_operations or {}):
                return str(parent) if parent else None
            if self._debug_parents is None or parent not in self._debug_parents:
                break
            parent = self._debug_parents[parent]
        return str(original) if original else None

    @property
    def retained_operations(self) -> int:
        """Count small coordinates, never retained content."""
        return len(self._debug_operations or ())

    def _begin(
        self,
        kind: ObservationKind,
        phase: str,
        inputs: object,
        run_id: UUID,
        parent: UUID | None,
        identity: Callable[[], dict[str, object]] | None = None,
        metadata: dict[str, object] | None = None,
    ) -> None:
        if not observation_active():
            return
        operations = self._debug_operations
        if operations is not None and (
            run_id in operations or len(operations) >= DEBUG_OBSERVATION_PROJECTION_NODES
        ):
            return
        operation = _Operation(
            kind, phase[:128], self._parent(parent), perf_counter(), graph_task_id(metadata)
        )
        # A node's input is the whole graph state: shown as an index of what it ran
        # with; each value was produced, and is shown whole, by an earlier step.
        entry = state_overview if kind == "node" else callback_value
        accepted = observe(
            kind,
            operation.phase,
            lambda: {
                **operation.task_fields(),
                **(identity() if identity else {}),
                "inputs": entry(inputs, self._debug_projector),
            },
            operation_id=str(run_id),
            parent_id=operation.parent,
            status="running",
        )
        if accepted:
            if self._debug_operations is None:
                self._debug_operations = {}
            self._debug_operations[run_id] = operation

    def _finish(self, run_id: UUID, output: object, status: ObservationStatus) -> None:
        operation = self._debug_operations.pop(run_id, None) if self._debug_operations else None
        if operation is None or not observation_active():
            return
        observe(
            operation.kind,
            operation.phase,
            lambda: {
                **operation.task_fields(),
                "outputs": callback_value(output, self._debug_projector),
            },
            operation_id=str(run_id),
            parent_id=operation.parent,
            status=status,
            elapsed_ms=max(0.0, (perf_counter() - operation.started) * 1000),
        )

    def _failure(self, run_id: UUID, error: BaseException) -> None:
        status: ObservationStatus = "error"
        if isinstance(error, GraphInterrupt):
            status = "waiting"
        elif isinstance(error, asyncio.CancelledError):
            status = "cancelled"
        self._finish(run_id, {"error_type": type(error).__name__}, status)

    async def on_chain_start(
        self,
        serialized: dict[str, object] | None,
        inputs: object,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, object] | None = None,
        **kwargs: object,
    ) -> None:
        """LangGraph marks node invocations; inner runnable sequences are not nodes."""
        if not observation_active():
            return
        if self._debug_parents is None:
            self._debug_parents = {}
        if len(self._debug_parents) < DEBUG_OBSERVATION_PROJECTION_NODES:
            self._debug_parents[run_id] = parent_run_id
        node = (metadata or {}).get("langgraph_node")
        if isinstance(node, str) and any(tag.startswith("graph:step:") for tag in tags or ()):
            self._begin("node", node, inputs, run_id, parent_run_id, metadata=metadata)

    async def on_chain_end(self, outputs: object, *, run_id: UUID, **kwargs: object) -> None:
        """Completed execution is not an inferred business success."""
        self._finish(run_id, outputs, "completed")
        if self._debug_parents:
            self._debug_parents.pop(run_id, None)

    async def on_chain_error(self, error: BaseException, *, run_id: UUID, **kwargs: object) -> None:
        self._failure(run_id, error)
        if self._debug_parents:
            self._debug_parents.pop(run_id, None)

    async def on_chat_model_start(
        self,
        serialized: dict[str, object],
        messages: list[list[BaseMessage]],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        metadata: dict[str, object] | None = None,
        tags: list[str] | None = None,
        **kwargs: object,
    ) -> None:
        if not observation_active():
            return
        node = (metadata or {}).get("node_name_override") or (metadata or {}).get("langgraph_node")
        self._begin(
            "llm",
            node if isinstance(node, str) else "model",
            messages,
            run_id,
            parent_run_id,
            lambda: ObservedModel.from_invocation(
                metadata or {}, kwargs.get("invocation_params")
            ).fields(),
            metadata=metadata,
        )

    async def on_llm_start(
        self,
        serialized: dict[str, object],
        prompts: list[str],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        metadata: dict[str, object] | None = None,
        **kwargs: object,
    ) -> None:
        if not observation_active():
            return
        node = (metadata or {}).get("langgraph_node")
        self._begin(
            "llm",
            node if isinstance(node, str) else "model",
            prompts,
            run_id,
            parent_run_id,
            lambda: ObservedModel.from_invocation(
                metadata or {}, kwargs.get("invocation_params")
            ).fields(),
            metadata=metadata,
        )

    async def on_llm_end(
        self,
        response: LLMResult,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        **kwargs: object,
    ) -> None:
        self._finish(run_id, response, "success")

    async def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: object) -> None:
        self._failure(run_id, error)

    async def on_tool_start(
        self,
        serialized: dict[str, object],
        input_str: str,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        inputs: dict[str, object] | None = None,
        metadata: dict[str, object] | None = None,
        **kwargs: object,
    ) -> None:
        if not observation_active():
            return
        name = serialized.get("name")
        self._begin(
            "tool",
            name if isinstance(name, str) else "tool",
            inputs if inputs is not None else input_str,
            run_id,
            parent_run_id,
            metadata=metadata,
        )

    async def on_tool_end(self, output: object, *, run_id: UUID, **kwargs: object) -> None:
        if not observation_active():
            self._finish(run_id, None, "unknown")
            return
        failed = (
            output.status == "error"
            if isinstance(output, ToolMessage)
            else not explicit_success(output)
        )
        self._finish(run_id, output, "error" if failed else "success")

    async def on_tool_error(self, error: BaseException, *, run_id: UUID, **kwargs: object) -> None:
        self._failure(run_id, error)
