"""
Parallel Execution Module (Phase 5.2B-asyncio).

This module implements TRUE parallel execution using Python's native asyncio.gather(),
replacing the broken LangGraph Command+Send pattern (GitHub issues #3329, #3240, #1406).

Architecture (asyncio Pattern):
    Task Orchestrator
        ↓ execute_plan_parallel()
    Parallel Executor (this module)
        ↓ asyncio.gather([step1, step2, step3])
    _execute_single_step_async() ← Executes steps in parallel
        ↓ Returns StepResults
    Merge results → Calculate next wave
        ↓
    If incomplete:
        → asyncio.gather(next wave)
    If complete:
        → Return all results

Responsibilities:
- Execute ExecutionPlan with true parallel execution
- Wave-by-wave execution based on dependency graph
- TOOL and CONDITIONAL step execution
- Reference resolution ($steps.X.field)
- CONDITIONAL branching (on_success/on_fail routing)
- Error handling (failed steps don't crash execution)

Key Design Decisions:
1. **Native asyncio**: No LangGraph framework coupling
2. **Wave-based**: Respect dependencies via DependencyGraph
3. **Immutable Results**: StepResult frozen Pydantic models
4. **Reuse**: Copy-paste from step_executor_node.py and wave_aggregator_node.py
5. **Thread Safety**: No shared mutable state

Advantages over LangGraph Map-Reduce:
- Works reliably (no framework bugs)
- Less framework coupling
- Better performance (no graph overhead)
- Easier debugging

Integration:
- Called by task_orchestrator_node._handle_execution_plan()
- Returns completed_steps dict for response_node

Best Practices (2025):
- Type hints everywhere
- Structured logging
- Comprehensive error handling
- Minimal dependencies

Phase 5.3 Extensions:
- HITL support (await user approval)
- Dynamic plan modification
- Advanced retry strategies

Example Usage:
    >>> plan = ExecutionPlan(steps=[...])
    >>> completed_steps = await execute_plan_parallel(
    ...     execution_plan=plan,
    ...     config=config,
    ... )
    >>> # Returns: {"step1": {...}, "step2": {...}}

References:
    - dependency_graph.py: Wave calculation
    - step_executor_node.py: Original worker implementation (copied from)
    - wave_aggregator_node.py: Original reducer implementation (copied from)
    - plan_executor.py: Legacy sequential executor
"""

from __future__ import annotations

import asyncio
import inspect
import json
import threading
import time
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import structlog
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ConfigDict, Field

from src.core.config import settings
from src.core.field_names import (
    FIELD_CORRELATION_PARENT_ID,
    FIELD_ERROR_CODE,
    FIELD_INTERMEDIATE_STEP,
    FIELD_METADATA,
    FIELD_NODE_NAME,
    FIELD_RESULT,
    FIELD_TOOL_NAME,
    FIELD_TURN_ID,
)
from src.core.tool_outcome import error_code_of
from src.domains.agents.browser.address_provenance import records_in_reach
from src.domains.agents.constants import TOOL_LOCAL_QUERY_ENGINE
from src.domains.agents.context.runtime_context import (
    runtime_context_if_running,
    runtime_user_id_str,
)
from src.domains.agents.data_registry.merge import merge_registry_items_into
from src.domains.agents.effects.label_targets import publishing_label_items
from src.domains.agents.effects.scope import effect_scope, scope_from_config, step_effect_key
from src.domains.agents.orchestration.condition_evaluator import (
    ConditionEvaluator,
    ReferenceResolver,
)
from src.domains.agents.orchestration.dependency_graph import DependencyGraph
from src.domains.agents.orchestration.for_each_aggregation import (
    LIMIT,
    STOPPED,
    LeftOut,
    aggregate_for_each_results,
)
from src.domains.agents.orchestration.for_each_utils import (
    is_for_each_ready_for_expansion,
    items_walked,
    reads_an_item,
)

# Issue #41: Jinja2 template evaluation for conditional parameters
from src.domains.agents.orchestration.held_steps import ONE_PER_TURN, held_now
from src.domains.agents.orchestration.jinja_evaluator import (
    EmptyResultError,
    JinjaTemplateEvaluator,
)
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.orchestration.step_results import (
    PendingDraftInfo,
    ToolExecutionResult,
    draft_ids,
    pending_draft_infos,
    project_tool_result,
)
from src.domains.agents.orchestration.step_scopes import exclusive_scope_of, one_per_scope
from src.domains.agents.orchestration.step_timeouts import compute_step_timeout

# 2026-01: Text compaction for token optimization (post-Jinja evaluation)
from src.domains.agents.orchestration.text_compaction import compact_text_params
from src.domains.agents.orchestration.type_coercion import (
    coerce_args_to_schema as _coerce_args_to_schema,
)
from src.domains.agents.orchestration.unresolved_input import unresolved_input
from src.domains.agents.registry.input_requirements import (
    get_jinja_required_params as _get_jinja_required_params,
)
from src.domains.agents.registry.input_requirements import (
    validate_required_params as _validate_required_params,
)
from src.domains.agents.registry.value_contracts import SemanticContractError
from src.domains.agents.semantic.argument_guard import guard_tool_arguments
from src.domains.agents.semantic.param_guard import (
    person_names_from_config,
    request_from_config,
    strip_placeholder_arguments,
)
from src.domains.agents.semantic.plan_proof_scope import (
    effective_registry_proofs,
    effective_source_cutoff,
    effective_source_revision,
    file_readings,
    plan_proof_config,
    plan_proof_scope,
)
from src.domains.agents.semantic.reference_bindings import parameters_before_interpolation
from src.domains.agents.services.connector_error_notice import (
    emit_connector_notice_for_exception,
)
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.input_validation import validated_tool_input
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.utils.rate_regulation import regulated_call

if TYPE_CHECKING:
    from src.domains.agents.registry.catalogue import ToolManifest

logger = structlog.get_logger(__name__)


# ============================================================================
# Data Registry LOT 5.2: Execution Result with Registry
# ============================================================================


class ParallelExecutionResult(BaseModel):
    """
    Result of parallel plan execution with data registry support.

    Data Registry LOT 5.2: Contains both step results and accumulated registry items.
    Data Registry LOT 4.3: Contains pending draft info for HITL draft_critique flow.

    Attributes:
        completed_steps: Dict mapping step_id -> result data (for response_node)
        registry: Data registry items accumulated from all registry-enabled tools
                  Keys are registry IDs (e.g., "contact_abc123")
                  Values are serialized RegistryItem dicts
        pending_draft: First draft requiring confirmation (backwards compat, single-draft path)
                      None if no draft requires confirmation
        pending_drafts: All drafts requiring confirmation (batch path for FOR_EACH)
                       Empty list if no drafts require confirmation
        out_of_time: The steps the plan had no time left to start, left to the pass that
                    follows; empty when none does (each is then a failure of its own)
    """

    completed_steps: dict[str, dict[str, Any]]
    registry: dict[str, Any]  # Serialized RegistryItem dicts
    pending_draft: PendingDraftInfo | None = None  # Data Registry LOT 4.3
    pending_drafts: list[PendingDraftInfo] = []  # Batch support for FOR_EACH
    # Spec D7: each step that reads a draft's result waits, with the drafts it waits for.
    held_steps: dict[str, list[str]] = {}
    out_of_time: list[str] = []
    semantic_source_valid_after: str | None = Field(
        default=None, description="Latest admitted-effect boundary for checkpointed evidence"
    )
    semantic_source_revision: str | None = Field(
        default=None, description="Opaque effect revision for checkpointed read provenance"
    )
    semantic_registry_proofs: dict[str, dict[str, object]] = Field(
        default_factory=dict, description="Execution-owned proof sidecar; never card data"
    )


# Issue #41: Module-level Jinja2 evaluator instance (thread-safe, reusable)
# Issue #60 Fix: Use configurable max_recursion_depth instead of hardcoded 10
from src.core.config import get_settings  # noqa: E402

_settings = get_settings()
_jinja_evaluator = JinjaTemplateEvaluator(max_recursion_depth=_settings.jinja_max_recursion_depth)

# ============================================================================
# StreamWriter for Non-Graph Tool Execution (Session 22)
# ============================================================================


class NullStreamWriter:
    """
    Minimal StreamWriter for non-graph tool execution.

    LangGraph v1.0 Best Practice:
    - StreamWriter is a Callable protocol (abstract)
    - Cannot be instantiated with StreamWriter(None, None)
    - Must create concrete subclass implementing __call__

    Used when executing tools outside graph context where streaming
    is not available/needed. Silently discards stream writes.

    Architecture:
    - Implements __call__ to satisfy StreamWriter protocol
    - No-op implementation (discards all writes)
    - Thread-safe (no shared state)

    Session 22: Moved to module level from _execute_tool() for reusability.
    """

    def __call__(self, chunk: Any) -> None:
        """Ignore stream writes outside graph context."""
        pass


# ============================================================================
# Tool Registry (Delegating Wrapper)
# ============================================================================


class ToolRegistry:
    """
    Wrapper around the central tool registry.

    Delegates all operations to src.domains.agents.tools.tool_registry,
    which uses @registered_tool decorators for auto-registration.

    This class maintains API compatibility with existing code while
    eliminating hardcoded tool lists.

    Architecture:
    - Delegates to central tool_registry module
    - Tools auto-register via @registered_tool decorator
    - No hardcoded imports or tool lists
    - Thread-safe via central registry

    Usage:
        >>> registry = ToolRegistry.get_instance()
        >>> tool = registry.get_tool("get_contacts_tool")
        >>> result = await tool.ainvoke(args, config)

    Adding new tools:
        1. Create tool with @registered_tool decorator
        2. That's it! Tool is automatically available everywhere.
    """

    _instance: ToolRegistry | None = None
    _lock: threading.RLock = threading.RLock()

    @classmethod
    def get_instance(cls) -> ToolRegistry:
        """Get or create singleton instance."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        """Initialize registry (ensures tools are loaded)."""
        from src.domains.agents.tools.tool_registry import ensure_tools_loaded

        ensure_tools_loaded()

    def get_tool(self, tool_name: str) -> Any:
        """
        Get tool instance by name.

        Args:
            tool_name: Tool name (e.g., "get_contacts_tool")

        Returns:
            LangChain tool instance

        Raises:
            KeyError: If tool not found
        """
        from src.domains.agents.tools.tool_registry import get_tool_strict

        return get_tool_strict(tool_name)

    def has_tool(self, tool_name: str) -> bool:
        """Check if tool exists in registry."""
        from src.domains.agents.tools.tool_registry import has_tool

        return has_tool(tool_name)

    def list_tools(self) -> list[str]:
        """List all registered tool names."""
        from src.domains.agents.tools.tool_registry import list_tool_names

        return list_tool_names()


# ============================================================================
# Step Result Schema
# ============================================================================


class StepResult(BaseModel):
    """
    Result of executing a single step.

    Copied from step_executor_node.StepResult.

    Data Registry LOT 5.2: Added registry_updates field for registry-enabled tools.
    INTELLIPLANNER B+: Added structured_data field for Jinja2 template access.

    Attributes:
        step_id: Unique step identifier (e.g., "search", "validate")
        step_type: Type of step executed (TOOL, CONDITIONAL)
        tool_name: Name of tool executed (None for CONDITIONAL)
        args: Resolved arguments used (None for CONDITIONAL)
        result: Result returned by tool (dict ToolResponse)
        condition_result: Result of condition evaluation (bool, for CONDITIONAL)
        success: True if step succeeded
        error: Error message if failure
        error_code: Error code if failure
        execution_time_ms: Execution time in milliseconds
        hitl_approved: True if HITL approved (None if no HITL)
        wave_id: Wave number this step belonged to (for metrics)
        registry_updates: Data registry items from StandardToolOutput (None if legacy tool)
        structured_data: Queryable data for Jinja2 templates (None if legacy tool)

    Examples:
        >>> # TOOL step result with data registry
        >>> result = StepResult(
        ...     step_id="search",
        ...     step_type=StepType.TOOL,
        ...     tool_name="get_contacts_tool",
        ...     args={"query": "John"},
        ...     result={"success": True, "data": {"contacts": [...]}},
        ...     success=True,
        ...     execution_time_ms=250,
        ...     wave_id=0,
        ...     registry_updates={"contact_abc": {...}}
        ... )

        >>> # CONDITIONAL step result
        >>> result = StepResult(
        ...     step_id="validate_search",
        ...     step_type=StepType.CONDITIONAL,
        ...     condition_result=True,
        ...     success=True,
        ...     execution_time_ms=5,
        ...     wave_id=1
        ... )
    """

    step_id: str
    step_type: StepType
    tool_name: str | None = None
    args: dict[str, Any] | None = None
    result: dict[str, Any] | None = None
    condition_result: bool | None = None
    success: bool
    error: str | None = None
    error_code: ToolErrorCode | None = None
    execution_time_ms: int = 0
    hitl_approved: bool | None = None
    wave_id: int | None = None
    # Data Registry LOT 5.2: Registry updates from StandardToolOutput
    registry_updates: dict[str, Any] | None = None
    # Data Registry LOT 4.3: every draft the step asks the person to confirm
    draft_infos: list[dict[str, Any]] = []
    # INTELLIPLANNER B+: Structured data for Jinja2 templates
    structured_data: dict[str, Any] | None = None

    model_config = ConfigDict(frozen=True)  # Immutable after creation (performance + safety)

    @property
    def failure_code(self) -> str | None:
        """The code a failure carries: the typed one, else the free-form one of its payload."""
        return self.error_code.value if self.error_code else error_code_of(self.result)


# ============================================================================
# Reference Resolution & Condition Evaluation
# ============================================================================
#
# REFACTORED (2025-11-16 - Session 15):
# ReferenceResolver and ConditionEvaluator have been extracted to a shared module:
#   src/domains/agents/orchestration/condition_evaluator.py
#
# This eliminates 194 lines of duplication between parallel_executor.py and
# step_executor_node.py (Phase 1 - Code Duplication Refactoring).
#
# Both classes are now imported at the top of this file.


# ============================================================================
# Context Loading (Phase 8.5)
# ============================================================================


async def _load_execution_contexts(
    config: RunnableConfig,
    store: Any,
    run_id: str,
) -> dict[str, Any]:
    """
    Load all active contexts from store for context.X reference resolution.

    Phase 8.5: Enables Planner to reference previous tool results like
    context.contacts[0].resource_name in step parameters.

    Args:
        config: RunnableConfig with user_id, thread_id
        store: AsyncPostgresStore for context persistence
        run_id: Run ID for logging

    Returns:
        dict mapping domain_name -> list of context items
        Example: {"contacts": [item1_dict, item2_dict, ...]}

    Algorithm:
        1. Extract user_id and thread_id from config
        2. Load all active domains for this session
        3. For each domain, load context list (items)
        4. Build context dict {domain_name: items}

    Error Handling:
        - Missing user_id/thread_id: Return empty dict (non-blocking)
        - Failed domain load: Skip domain with warning (non-blocking)
        - Context resolution is optional enhancement

    Best Practices (2025):
        - Non-blocking: Failures don't crash execution
        - Comprehensive logging for debugging
        - Empty dict fallback (graceful degradation)
    """
    context: dict[str, Any] = {}

    try:
        user_id = runtime_user_id_str()
        thread_id = config.get("configurable", {}).get("thread_id")

        logger.info(
            "parallel_executor_context_loading_attempt",
            run_id=run_id,
            has_user_id=user_id is not None,
            has_thread_id=thread_id is not None,
            has_store=store is not None,
        )

        if not (user_id and thread_id and store):
            return context

        from src.domains.agents.context.manager import ToolContextManager

        context_manager = ToolContextManager()

        # Load all active domains for this session
        active_domains = await context_manager.list_active_domains(
            user_id=str(user_id), session_id=str(thread_id), store=store
        )

        logger.info(
            "parallel_executor_active_domains_loaded",
            run_id=run_id,
            active_domains_count=len(active_domains),
            domains=[d["domain"] for d in active_domains],
        )

        # Load data for each active domain into context dict
        for domain_info in active_domains:
            domain_name = domain_info["domain"]
            try:
                # Get list of items from context store
                context_list = await context_manager.get_list(
                    user_id=str(user_id),
                    session_id=str(thread_id),
                    domain=domain_name,
                    store=store,
                )

                if context_list and context_list.items:
                    # Convert ToolContextList to list for reference resolution
                    # Format: context["contacts"] = [item1_dict, item2_dict, ...]
                    # This allows $context.contacts.0, $context.contacts.1, etc.
                    context[domain_name] = context_list.items
                    logger.info(
                        "parallel_executor_domain_context_loaded",
                        run_id=run_id,
                        domain=domain_name,
                        items_count=len(context_list.items),
                    )
                else:
                    logger.warning(
                        "parallel_executor_domain_context_empty",
                        run_id=run_id,
                        domain=domain_name,
                    )
            except (ValueError, KeyError, RuntimeError, AttributeError) as e:
                logger.warning(
                    "context_load_failed_for_domain",
                    domain=domain_name,
                    error=str(e),
                    error_type=type(e).__name__,
                    exc_info=True,
                )

        logger.info(
            "parallel_executor_context_loaded",
            run_id=run_id,
            context_keys=list(context.keys()),
            total_contexts=len(context),
        )

    except (ValueError, KeyError, RuntimeError, AttributeError) as e:
        # Non-blocking: context resolution is optional enhancement
        logger.warning(
            "parallel_executor_context_load_failed",
            run_id=run_id,
            error=str(e),
            error_type=type(e).__name__,
            exc_info=True,
        )

    return context


# ============================================================================
# Plan Completion Checking
# ============================================================================


def _check_plan_completion(
    execution_plan: ExecutionPlan,
    completed_steps: dict[str, dict[str, Any]],
    run_id: str,
    held: set[str] | None = None,
) -> tuple[bool, bool]:
    """
    Check if execution plan is complete or deadlocked.

    Args:
        execution_plan: The execution plan being executed
        completed_steps: Steps completed so far
        run_id: Run ID for logging
        held: Steps waiting for the person's answer (spec D7) — not run, not
            failed, and no deadlock

    Returns:
        Tuple of (is_complete, is_deadlocked)
        - is_complete: True if all required steps completed
        - is_deadlocked: True if remaining steps cannot execute (dependency deadlock)

    Algorithm:
        1. Calculate all step IDs in plan
        2. Identify skipped steps (CONDITIONAL branching)
        3. Calculate required steps = all steps - skipped steps
        4. Check if completed >= required (complete)
        5. If not complete, log deadlock with remaining steps

    Best Practices (2025):
        - Clear separation of concerns (plan completion logic)
        - Comprehensive error logging for debugging deadlocks
        - Return tuple for explicit state communication
    """
    all_step_ids = {step.step_id for step in execution_plan.steps}
    skipped_steps = _identify_skipped_steps(execution_plan, completed_steps)
    required_steps = all_step_ids - skipped_steps - (held or set())

    # Dashboard 15 LangGraph plan execution metrics
    with suppress(Exception):
        from src.infrastructure.observability.metrics_agents import (
            langgraph_plan_execution_efficiency,
            langgraph_plan_steps_skipped_total,
        )

        plan_type = getattr(execution_plan, "execution_mode", "pipeline") or "pipeline"
        executed = len(set(completed_steps.keys()) & required_steps)
        total = len(all_step_ids)
        if total > 0:
            langgraph_plan_execution_efficiency.labels(plan_type=plan_type).observe(
                executed / total
            )
        for _skipped_id in skipped_steps:
            langgraph_plan_steps_skipped_total.labels(
                plan_type=plan_type, skip_reason="conditional_branch"
            ).inc()

    if set(completed_steps.keys()) >= required_steps:
        # Plan complete: all required steps executed
        return True, False

    # Plan incomplete: check if deadlocked
    remaining = required_steps - set(completed_steps.keys())
    logger.error(
        "parallel_execution_deadlock",
        run_id=run_id,
        plan_id=execution_plan.plan_id,
        completed=list(completed_steps.keys()),
        remaining=list(remaining),
    )
    return False, True


# ============================================================================
# Wave Execution
# ============================================================================

#: How a step is run: a wave and a loop each fill in what their steps share.
RunStep = Callable[[ExecutionStep], Awaitable[StepResult]]


async def _run_isolated(step: ExecutionStep, run: RunStep, wave_id: int) -> StepResult:
    """One step's result; an exception that escaped it is its failure, and its alone.

    It ends neither the steps beside it nor the plan. A cancellation is no failure (the turn
    is over): it goes through.

    Args:
        step: The step to run.
        run: How it is run.
        wave_id: Current wave number.

    Returns:
        The step's result, or the failure the exception amounts to.
    """
    try:
        return await run(step)
    except Exception as error:
        code = (
            ToolErrorCode.TIMEOUT
            if isinstance(error, TimeoutError)
            else ToolErrorCode.INTERNAL_ERROR
        )
        logger.error(
            "step_execution_exception",
            step_id=step.step_id,
            tool_name=step.tool_name,
            error_type=type(error).__name__,
            error_code=code.value,
            exc_info=True,
        )
        # Lot 3 P3 (ADR-134): typed connector auth failures surface an actionable
        # "reconnect" notice in the chat (best-effort, deduped frontend-side).
        emit_connector_notice_for_exception(error, tool_name=step.tool_name or "unknown")
        return _failure_of(step, f"{type(error).__name__}: {error}", code, wave_id)


def _failure_of(step: ExecutionStep, error: str, code: ToolErrorCode, wave_id: int) -> StepResult:
    """The failure of a step whose tool never answered, or was never called.

    Args:
        step: The step.
        error: What happened, for the model to read.
        code: Its code.
        wave_id: Current wave number.

    Returns:
        The step's failed result.
    """
    return StepResult(
        step_id=step.step_id,
        step_type=step.step_type,
        tool_name=step.tool_name,
        args=step.parameters,
        success=False,
        error=error,
        error_code=code,
        execution_time_ms=0,
        wave_id=wave_id,
    )


@dataclass(slots=True)
class _PlanClock:
    """The time a plan has, and what it left unstarted.

    Attributes:
        deadline: When the plan's time is up (``time.time()``).
        unstarted: The steps it had no time to start, a loop's items among them.
    """

    deadline: float
    unstarted: list[str] = field(default_factory=list)

    @property
    def is_up(self) -> bool:
        """Whether the plan's time is spent."""
        return time.time() > self.deadline


def _out_of_time(step: ExecutionStep, wave_id: int) -> StepResult:
    """The failure of a step the turn had no time left to start."""
    said = "The turn ran out of time before this step could start."
    return _failure_of(step, said, ToolErrorCode.TIMEOUT, wave_id)


async def _run_together(
    steps: Sequence[ExecutionStep], run: RunStep, wave_id: int
) -> list[StepResult]:
    """Run steps side by side.

    Args:
        steps: The steps, which share nothing two calls cannot use at once.
        run: How each is run.
        wave_id: Current wave number.

    Returns:
        Their results, in the order of the steps.

    Raises:
        asyncio.CancelledError: One was cancelled: the wave is over, once each has stopped.
    """
    outcomes = await asyncio.gather(
        *(_run_isolated(step, run, wave_id) for step in steps), return_exceptions=True
    )
    results: list[StepResult] = []
    for outcome in outcomes:
        if isinstance(outcome, BaseException):
            raise outcome
        results.append(outcome)
    return results


async def _execute_wave_parallel(
    next_wave: set[str],
    steps_by_id: dict[str, ExecutionStep],
    completed_steps: dict[str, dict[str, Any]],
    execution_plan: ExecutionPlan,
    config: RunnableConfig,
    store: Any,
    context: dict[str, Any],
    current_wave_id: int,
    run_id: str,
    accumulated_registry: dict[str, Any] | None = None,
    accumulated_drafts: list[dict[str, Any]] | None = None,
    current_turn_touched_ids: set[str] | None = None,
    turn_id: int | None = None,
) -> list[StepResult]:
    """
    Execute a single wave of steps in parallel using asyncio.gather().

    Data Registry LOT 5.2: Accumulates registry items from registry-enabled tools.
    Data Registry LOT 4.3: Collects draft_info from tools requiring confirmation.

    Args:
        next_wave: Set of step IDs to execute in this wave
        steps_by_id: Lookup dict of all steps {step_id: ExecutionStep}
        completed_steps: Steps completed so far (for reference resolution)
        execution_plan: The execution plan being executed
        config: RunnableConfig with user_id, thread_id
        store: AsyncPostgresStore for tool context management
        context: Conversation context data (for context.X resolution)
        current_wave_id: Current wave number (for metrics)
        run_id: Run ID for logging
        accumulated_registry: Optional dict to accumulate data registry items (modified in-place)
        accumulated_drafts: Optional list to accumulate draft_info (modified in-place)
        current_turn_touched_ids: Optional set to track IDs added/updated this turn (modified in-place)

    Returns:
        List of StepResult objects (one per step in wave)

    Algorithm:
        1. Log wave start
        2. Build asyncio tasks for all steps in wave
        3. Execute tasks in parallel with asyncio.gather()
        4. Merge results into completed_steps
        5. Accumulate data registry items
        6. Collect draft_info for HITL flow
        7. Auto-save tool contexts after wave completion
        8. Log wave completion

    Best Practices (2025):
        - True parallel execution (native asyncio)
        - Comprehensive logging for debugging
        - Auto-save contexts after wave (consistency)
        - Data registry accumulation for SSE side-channel
        - Draft collection for HITL draft_critique flow
    """
    wave_start_time = time.time()

    logger.info(
        "wave_execution_started",
        run_id=run_id,
        plan_id=execution_plan.plan_id,
        wave_id=current_wave_id,
        wave_size=len(next_wave),
        step_ids=sorted(next_wave),
    )

    # INTELLIA LocalQueryEngine: Pass accumulated_registry for local_query_engine_tool injection
    # BugFix 2025-12-19: Pass turn_id for RegistryItem.meta injection
    consumed = execution_plan.consumed_step_ids()

    def _run(step: ExecutionStep) -> Awaitable[StepResult]:
        return _execute_single_step_async(
            step=step,
            completed_steps=completed_steps,
            config=config,
            wave_id=current_wave_id,
            store=store,
            context=context,
            accumulated_registry=accumulated_registry,
            turn_id=turn_id,
            intermediate=step.step_id in consumed,
        )

    # NOTE: per-step timeouts are already enforced individually inside
    # `_execute_single_step_async` via `compute_step_timeout`, so each step
    # of the wave is already wall-clock bounded (sub-agent 180–300s,
    # browser 300–600s, generic 30–120s, image 90s, devops 120s). The
    # plan-wide budget (`task_orchestrator_execution_timeout_seconds`) is
    # enforced at the next-wave boundary in the outer loop — see the soft
    # check in `execute_plan_parallel` — to avoid cancelling a legitimate
    # sub-agent in flight.
    step_results = await _run_together(
        [steps_by_id[step_id] for step_id in sorted(next_wave)], _run, current_wave_id
    )

    # Merge results into completed_steps
    # Data Registry LOT 5.2: Also accumulate registry items
    # Data Registry LOT 4.3: Also collect draft_info for HITL flow
    # BugFix 2025-12-01 v2: Track touched IDs for current turn filtering
    for step_result in step_results:
        _merge_single_step_result(
            completed_steps,
            step_result,
            accumulated_registry,
            accumulated_drafts,
            current_turn_touched_ids,
        )

    wave_execution_time_ms = int((time.time() - wave_start_time) * 1000)

    logger.info(
        "wave_execution_completed",
        run_id=run_id,
        plan_id=execution_plan.plan_id,
        wave_id=current_wave_id,
        steps_completed=len(step_results),
        execution_time_ms=wave_execution_time_ms,
        total_completed=len(completed_steps),
    )

    # Auto-save tool contexts after wave completion
    await _auto_save_wave_contexts(
        step_results=step_results,
        execution_plan=execution_plan,
        config=config,
        store=store,
        wave_id=current_wave_id,
        turn_id=turn_id,
    )

    return step_results


# ============================================================================
# Context Auto-Save (Post-Wave)
# ============================================================================


async def _auto_save_wave_contexts(
    step_results: list[StepResult],
    execution_plan: ExecutionPlan,
    config: RunnableConfig,
    store: Any,
    wave_id: int,
    turn_id: int | None = None,
) -> None:
    """
    Auto-save tool contexts after a wave execution completes.

    This function is called after each wave completes to persist tool results
    to the context store (list/details/current). It consolidates results from
    all steps in the wave that produced context-worthy data.

    Why after wave (not after step):
    - Parallel execution: Multiple steps may run simultaneously
    - Consistency: Wait for full wave to avoid partial context states
    - Performance: Batch context saves reduce store operations

    Algorithm:
        1. Filter step_results to successful TOOL steps only
        2. For each step, lookup manifest from catalogue
        3. If manifest.context_key exists → call manager.auto_save()
        4. Handle errors gracefully (context save failures don't crash execution)

    Args:
        step_results: List of StepResult from the completed wave
        execution_plan: ExecutionPlan being executed (for step lookup)
        config: RunnableConfig with user_id, thread_id
        store: BaseStore for context persistence
        wave_id: Current wave ID (for logging)
        turn_id: The turn the saved list belongs to (ADR-367) — never the wave
            number, which read as a turn and dated every list wrongly.

    Example:
        >>> # After wave 0 completes with 2 steps:
        >>> # - Step "search" (get_contacts_tool) → 2 contacts found
        >>> # - Step "validate" (CONDITIONAL) → success
        >>> await _auto_save_wave_contexts(
        ...     step_results=[search_result, validate_result],
        ...     execution_plan=plan,
        ...     config=config,
        ...     store=store,
        ...     wave_id=0,
        ... )
        >>> # Result: Saves contacts to Store (list + auto-set current if 1 item)

    Context Save Logic (from manager.auto_save):
        - LIST mode: Overwrites list (search/list tools) + auto-manage current
        - CURRENT mode: Set current only (direct ID fetch), never touches list
        - Decorated tools signal _tcm_saved=True → skipped here (no double-save)

    Error Handling:
        - Auto-save failures are logged but DO NOT crash wave execution
        - Missing manifests → skip step (context tools don't have manifests)
        - Invalid tool results → skip step with warning

    Best Practices (2025):
        - Call after wave_execution_completed log
        - Use same config/store as step execution
        - Let manager.auto_save() handle classification (LIST vs DETAILS)
    """
    from src.domains.agents.context.manager import ToolContextManager
    from src.domains.agents.registry import get_global_registry
    from src.domains.agents.registry.catalogue import ToolManifestNotFound

    # Get global registry for manifest lookup
    registry = get_global_registry()
    manager = ToolContextManager()
    consumed = execution_plan.consumed_step_ids()

    # Extract user_id and session_id from config
    user_id = runtime_user_id_str()
    session_id = config.get("configurable", {}).get("thread_id", "")

    # Check store is available
    if not store:
        logger.warning(
            "auto_save_wave_skipped_missing_store",
            wave_id=wave_id,
        )
        return

    if not user_id:
        logger.warning(
            "auto_save_wave_skipped_missing_user_id",
            wave_id=wave_id,
        )
        return

    # Counter for logging
    saved_count = 0
    skipped_count = 0

    # Iterate over step results
    for step_result in step_results:
        # Only process successful TOOL steps
        if not step_result.success or step_result.step_type != StepType.TOOL:
            continue

        # Lookup step from execution plan
        step = next(
            (s for s in execution_plan.steps if s.step_id == step_result.step_id),
            None,
        )
        if not step:
            logger.warning(
                "auto_save_step_not_found_in_plan",
                step_id=step_result.step_id,
                wave_id=wave_id,
            )
            skipped_count += 1
            continue

        # Lookup manifest from catalogue
        # NOTE: get_tool_manifest() takes only tool_name (not agent_name)
        # Tools are globally unique in the catalogue
        try:
            manifest = registry.get_tool_manifest(step.tool_name)
        except (KeyError, ValueError, AttributeError, ToolManifestNotFound) as e:
            # Context tools (resolve_reference, etc.) don't have manifests.
            # User MCP tools (evolution F2) have manifests in ContextVar,
            # not in the global registry → ToolManifestNotFound.
            # Both cases: skip auto-save (no context_key for these tools).
            logger.debug(
                "auto_save_manifest_not_found",
                step_id=step_result.step_id,
                agent=step.agent_name,
                tool=step.tool_name,
                error=str(e),
            )
            skipped_count += 1
            continue

        # Check if tool has context_key (context-producing tools)
        if not manifest.context_key:
            # Tool doesn't produce context (e.g., CONDITIONAL, utility tools)
            skipped_count += 1
            continue

        # Extract result data for auto-save
        # step_result.result is the raw tool output (dict)
        result_data = step_result.result

        if not isinstance(result_data, dict):
            logger.warning(
                "auto_save_invalid_result_type",
                step_id=step_result.step_id,
                result_type=type(result_data).__name__,
                wave_id=wave_id,
            )
            skipped_count += 1
            continue

        # Skip if decorator already saved this tool's context (prevents double-save).
        # @auto_save_context sets _tcm_saved=True on tool_metadata after save.
        if result_data.get("_tcm_saved"):
            skipped_count += 1
            logger.debug(
                "auto_save_wave_skipped_already_saved",
                step_id=step_result.step_id,
                tool=step.tool_name,
            )
            continue

        # Inject tool_name for manager's classification
        enriched_result_data = {
            **result_data,
            FIELD_TOOL_NAME: step.tool_name,
        }

        # Build RunnableConfig for auto_save (same pattern as plan_executor.py)
        config_dict = {
            # Thread plumbing only: the acting user reaches ``auto_save`` through
            # the typed run context, not through a re-projected bag (ADR-231).
            "configurable": {"thread_id": session_id},
            FIELD_METADATA: {
                FIELD_TURN_ID: turn_id or 0,
                FIELD_INTERMEDIATE_STEP: step_result.step_id in consumed,
            },
        }
        save_config = RunnableConfig(**config_dict)

        try:
            # Save mode resolution for tools without decorator (e.g. MCP):
            # 1. tool output context_save_mode (rare, but possible)
            # 2. manifest.context_save_mode (legacy manifest opt-in)
            # 3. None → classify_save_mode defaults to LIST
            dynamic_mode = result_data.get("context_save_mode")
            effective_mode = (
                dynamic_mode if dynamic_mode is not None else manifest.context_save_mode
            )

            await manager.auto_save(
                context_type=manifest.context_key,
                result_data=enriched_result_data,
                config=save_config,
                store=store,
                explicit_mode=effective_mode,
            )

            saved_count += 1

            logger.info(
                "context_auto_saved_wave",
                step_id=step_result.step_id,
                context_key=manifest.context_key,
                wave_id=wave_id,
                user_id=str(user_id),
                session_id=session_id,
            )

        except (ValueError, KeyError, RuntimeError, AttributeError, OSError) as e:
            # Auto-save failures are non-fatal (defensive programming)
            logger.error(
                "context_auto_save_failed_wave",
                step_id=step_result.step_id,
                context_key=manifest.context_key,
                wave_id=wave_id,
                error=str(e),
                error_type=type(e).__name__,
                exc_info=True,
            )
            skipped_count += 1

    # Summary log
    if saved_count > 0 or skipped_count > 0:
        logger.info(
            "wave_context_auto_save_summary",
            wave_id=wave_id,
            saved_count=saved_count,
            skipped_count=skipped_count,
            total_steps=len(step_results),
        )


# ============================================================================
# Main Parallel Executor
# ============================================================================


async def execute_plan_parallel(
    execution_plan: ExecutionPlan,
    config: RunnableConfig,
    run_id: str,
    initial_registry: dict[str, Any] | None = None,
    turn_id: int | None = None,
    initial_completed_steps: dict[str, dict[str, Any]] | None = None,
    pre_executed_registry: dict[str, Any] | None = None,
    another_pass_follows: bool = False,
) -> ParallelExecutionResult:
    """
    Execute ExecutionPlan with true parallel execution using asyncio.

    Phase 5.2B-asyncio: Replaces broken LangGraph Command+Send pattern.
    Data Registry LOT 5.2: Accumulates registry items from registry-enabled tools.
    BugFix 2025-11-30: Added initial_registry to support items[N].field resolution
                       from previous turns (e.g., "details of the first" after a search).
    BugFix 2025-12-19: Added turn_id to inject into RegistryItem.meta for context resolution.
    BugFix 2026-01-19: Added initial_completed_steps for FOR_EACH HITL pre-execution.
                       When provider steps are pre-executed for accurate HITL count,
                       their results are passed here to avoid re-execution.
    BugFix 2026-01-24: Added pre_executed_registry to preserve registry items from pre-executed
                       steps. Unlike initial_registry (from previous turns), these items ARE
                       included in current_turn_touched_ids so they appear in the final registry.

    Args:
        execution_plan: ExecutionPlan to execute
        config: RunnableConfig with user_id, thread_id
        run_id: Run ID for logging/tracing
        initial_registry: Registry from state with items from previous turns
                          (required for items[N].field reference resolution)
        turn_id: Current turn ID to inject into RegistryItem.meta (for context resolution filtering)
        initial_completed_steps: Pre-executed step results (for FOR_EACH HITL flow).
                                 Steps in this dict will be skipped during execution.
        pre_executed_registry: Registry items from pre-executed steps (FOR_EACH HITL flow).
                              These are added to BOTH accumulated_registry AND current_turn_touched_ids.
        another_pass_follows: This run only comes first, and the plan runs whole after it: a
                              step it has no time to start is left to that run.

    Returns:
        ParallelExecutionResult with:
        - completed_steps: Dict mapping step_id -> result data
        - registry: Dict of data registry items (accumulated from all tools)
        - out_of_time: The steps left to the pass that follows, for lack of time

    Algorithm:
        1. Build dependency graph
        2. Calculate waves (topological sort)
        3. For each wave:
            a. Execute all steps in parallel using asyncio.gather()
            b. Merge results into completed_steps
            c. Accumulate data registry items
            d. Handle CONDITIONAL branching (identify skipped steps)
        4. Return ParallelExecutionResult

    Example:
        >>> plan = ExecutionPlan(steps=[
        ...     Step(id="search", tool="search_tool"),
        ...     Step(id="validate", tool="validate_tool", depends_on=["search"]),
        ... ])
        >>> result = await execute_plan_parallel(plan, config, "run123")
        >>> print(result.completed_steps)
        {"search": {...}, "validate": {...}}
        >>> print(result.registry)
        {"contact_abc": {...}, "contact_def": {...}}
    """
    # LangGraph v1.0: Store is NOT accessible via config in standalone functions
    # Store is ONLY injected in tools via InjectedStore pattern
    # For standalone functions called from nodes, we must use the global Store singleton
    from src.domains.agents.context.store import get_tool_context_store

    store = await get_tool_context_store()

    # Phase 8.5: Load ALL active contexts from store for context.X reference resolution
    # Session 22 - Helper #1: Context loading extracted for clarity
    context = await _load_execution_contexts(config, store, run_id)

    logger.info(
        "parallel_execution_started",
        run_id=run_id,
        plan_id=execution_plan.plan_id,
        total_steps=len(execution_plan.steps),
        has_store=store is not None,
        has_context=len(context) > 0,
    )

    # LOT 6 FIX: Handle empty plans gracefully
    # When max_iterations is reached in planner, the plan may have 0 steps
    # Return valid empty result instead of crashing on max() with empty iterable
    if not execution_plan.steps:
        logger.warning(
            "parallel_execution_empty_plan",
            run_id=run_id,
            plan_id=execution_plan.plan_id,
            msg="Plan has no steps to execute - returning empty result",
        )
        return ParallelExecutionResult(
            completed_steps={},
            registry={},
        )

    # Plan-level start time. Distinct from the per-step ``start_time`` declared
    # inside ``_execute_single_step_async`` and from ``wave_start_time`` inside
    # ``_execute_wave_parallel`` — those measure step / wave latency, this one
    # bounds the whole multi-wave execution against
    # ``settings.task_orchestrator_execution_timeout_seconds``.
    plan_start_time = time.time()
    clock = _PlanClock(
        deadline=plan_start_time + settings.task_orchestrator_execution_timeout_seconds
    )

    config = plan_proof_config(config, step_tools=execution_plan.step_tools())

    # Build dependency graph and calculate waves
    dep_graph = DependencyGraph(execution_plan)

    # Get initial wave info for metrics
    wave_info = dep_graph.get_wave_info()
    logger.info(
        "dependency_graph_analyzed",
        run_id=run_id,
        plan_id=execution_plan.plan_id,
        wave_info=wave_info,
    )

    # Execute waves iteratively
    # BugFix 2026-01-19: Initialize with pre-executed steps (FOR_EACH HITL flow)
    # When provider steps are pre-executed for accurate HITL count, they're passed here
    # to avoid re-execution. The dependency graph will skip these steps.
    completed_steps: dict[str, dict[str, Any]] = (
        dict(initial_completed_steps) if initial_completed_steps else {}
    )
    steps_by_id = {step.step_id: step for step in execution_plan.steps}
    current_wave_id = 0

    if initial_completed_steps:
        logger.info(
            "parallel_execution_using_pre_executed_steps",
            run_id=run_id,
            plan_id=execution_plan.plan_id,
            pre_executed_step_ids=list(initial_completed_steps.keys()),
        )

    # Data Registry LOT 5.2: Accumulate registry items from all registry-enabled tools
    # BugFix 2025-12-01: Separate initial_registry from current_turn_registry
    # - initial_registry: Items from previous turns (for items[N].field resolution)
    # - current_turn_registry: Items MODIFIED/ADDED this turn (for response_node filtering)
    # Previous bug: Mixing both caused response_node to show old items instead of new search results
    #
    # BugFix 2025-12-01 v2: Track MODIFIED items, not just new IDs
    # When get_contact_details updates an existing contact with enriched data,
    # the item must be included even if the ID already existed.
    # Solution: Track IDs that were touched this turn (added or updated)

    # For reference resolution: combine initial + current turn items
    accumulated_registry: dict[str, Any] = dict(initial_registry) if initial_registry else {}

    # Track IDs that are TOUCHED this turn (added or updated by tools)
    # This replaces the previous approach of excluding initial_registry_ids
    current_turn_touched_ids: set[str] = set()

    # BugFix 2026-01-24: Add pre-executed registry items to BOTH accumulated and touched
    # This preserves parent items (e.g., events from get_events_tool) when child steps
    # (e.g., routes) fail due to invalid destinations
    if pre_executed_registry:
        merge_registry_items_into(accumulated_registry, pre_executed_registry)
        current_turn_touched_ids.update(pre_executed_registry.keys())
        logger.info(
            "pre_executed_registry_propagated",
            run_id=run_id,
            pre_executed_count=len(pre_executed_registry),
            total_accumulated=len(accumulated_registry),
        )

    # Data Registry LOT 4.3: Collect draft_info from tools requiring confirmation
    accumulated_drafts: list[dict[str, Any]] = []

    # Track steps to exclude (CONDITIONAL branches not taken): those a run taken up again
    # had already set aside, then those of each wave containing CONDITIONAL steps.
    excluded_steps = _identify_skipped_steps(execution_plan, completed_steps)
    out_of_time: list[str] | None = None

    while True:
        # A loop whose items run one after the other stops at the same deadline.
        out_of_time = _stopped_by_the_clock(
            execution_plan,
            completed_steps,
            excluded_steps,
            accumulated_drafts,
            clock=clock,
            another_pass_follows=another_pass_follows,
            wave_id=current_wave_id,
        )
        if out_of_time is not None:
            break

        # Spec D7: a step reading a draft's result waits — never run on a placeholder.
        held = held_now(execution_plan, accumulated_drafts, completed_steps)

        # A loop whose turn has come is unfolded and run BEFORE the next wave is worked
        # out: its own step never runs, and what its items did changes what may run next.
        unfolded = await _expand_and_execute_for_each_if_ready(
            execution_plan=execution_plan,
            dep_graph=dep_graph,
            completed_steps=completed_steps,
            excluded_steps=excluded_steps | held.keys(),
            config=config,
            store=store,
            context=context,
            current_wave_id=current_wave_id,
            run_id=run_id,
            accumulated_registry=accumulated_registry,
            accumulated_drafts=accumulated_drafts,
            current_turn_touched_ids=current_turn_touched_ids,
            turn_id=turn_id,
            clock=clock,
        )
        if unfolded:
            execution_plan, dep_graph, steps_by_id = unfolded
            continue

        # Calculate next wave based on completed steps AND excluded steps
        # This is dynamic to handle CONDITIONAL branching
        # CRITICAL: excluded_steps prevents skipped branches from executing
        _unfiltered_wave = dep_graph.get_next_wave(
            completed=set(completed_steps.keys()), excluded=set()
        )
        next_wave = dep_graph.get_next_wave(
            completed=set(completed_steps.keys()), excluded=excluded_steps | held.keys()
        )
        # Steps sharing an exclusive scope (the browser session) wait for the next wave.
        next_wave = one_per_scope(next_wave, steps_by_id)

        # Dashboard 15: wave filtered counter (skipped-branch exclusion)
        with suppress(Exception):
            from src.infrastructure.observability.metrics_agents import (
                langgraph_plan_wave_filtered_total,
            )

            filtered_count = len(_unfiltered_wave) - len(next_wave)
            if filtered_count > 0:
                _plan_type = getattr(execution_plan, "execution_mode", "pipeline") or "pipeline"
                langgraph_plan_wave_filtered_total.labels(
                    plan_type=_plan_type, filter_type="excluded_steps"
                ).inc(filtered_count)

        if not next_wave:
            # Report completion or deadlock; an empty wave always ends execution.
            _check_plan_completion(execution_plan, completed_steps, run_id, held=set(held))
            break  # Exit loop regardless of completion status

        # Execute wave in parallel (Session 22 - Helper #3)
        # Data Registry LOT 5.2: Pass accumulated_registry for registry item collection
        # Data Registry LOT 4.3: Pass accumulated_drafts for draft_info collection
        # BugFix 2025-12-19: Pass turn_id for RegistryItem.meta injection
        await _execute_wave_parallel(
            next_wave=next_wave,
            steps_by_id=steps_by_id,
            completed_steps=completed_steps,
            execution_plan=execution_plan,
            config=config,
            store=store,
            context=context,
            current_wave_id=current_wave_id,
            run_id=run_id,
            accumulated_registry=accumulated_registry,
            accumulated_drafts=accumulated_drafts,
            current_turn_touched_ids=current_turn_touched_ids,
            turn_id=turn_id,
        )

        # CRITICAL FIX: After wave execution, identify newly skipped steps
        # If this wave contained CONDITIONAL steps, their untaken branches
        # must be excluded from future waves
        newly_skipped = _identify_skipped_steps(execution_plan, completed_steps)
        if newly_skipped - excluded_steps:
            # New steps to skip (CONDITIONAL branch not taken)
            added_skips = newly_skipped - excluded_steps
            excluded_steps.update(added_skips)
            logger.info(
                "conditional_branches_excluded",
                run_id=run_id,
                plan_id=execution_plan.plan_id,
                wave_id=current_wave_id,
                newly_excluded=sorted(added_skips),
                total_excluded=sorted(excluded_steps),
            )

        current_wave_id += 1

    if clock.unstarted:
        _report_cut_short(
            execution_plan, completed_steps, clock, left_to_a_pass=bool(out_of_time), run_id=run_id
        )

    total_execution_time_ms = int((time.time() - plan_start_time) * 1000)

    logger.info(
        "parallel_execution_completed",
        run_id=run_id,
        plan_id=execution_plan.plan_id,
        total_steps=len(execution_plan.steps),
        completed_steps=len(completed_steps),
        completed_steps_keys=list(completed_steps),
        total_waves=current_wave_id,
        total_time_ms=total_execution_time_ms,
    )

    # BugFix 2025-12-01 v2: Return items TOUCHED this turn (new + updated)
    # This allows response_node to correctly show updated details, not just new items
    # Previous approach excluded updates to existing items (e.g., get_contact_details on search result)
    #
    # BugFix 2025-12-07: PRESERVE INSERTION ORDER from accumulated_registry
    # Previous bug: Iterating over current_turn_touched_ids (a set) loses order
    # because sets don't preserve insertion order. This caused resolve_reference
    # to return wrong items (e.g., "3rd email" returned 1st email).
    # Fix: Iterate over accumulated_registry (dict preserves order) and filter by IDs.
    current_turn_registry = {
        item_id: item
        for item_id, item in accumulated_registry.items()
        if item_id in current_turn_touched_ids
    }

    # Data Registry LOT 5.2: Log accumulated registry if non-empty
    if current_turn_registry:
        initial_registry_count = len(initial_registry) if initial_registry else 0
        logger.info(
            "registry_execution_complete",
            run_id=run_id,
            plan_id=execution_plan.plan_id,
            current_turn_items=len(current_turn_registry),
            inherited_items=initial_registry_count,
            total_items=len(accumulated_registry),
            current_turn_ids=list(current_turn_registry.keys()),
        )

    # Data Registry LOT 4.3: Build pending drafts from accumulated draft info
    pending_drafts = pending_draft_infos(accumulated_drafts)
    pending_draft: PendingDraftInfo | None = None

    if pending_drafts:
        # Backwards compat: pending_draft = first draft (single-draft path)
        pending_draft = pending_drafts[0]

        logger.info(
            "registry_draft_execution_complete",
            run_id=run_id,
            plan_id=execution_plan.plan_id,
            draft_id=pending_draft.draft_id,
            draft_type=pending_draft.draft_type,
            total_drafts_count=len(pending_drafts),
        )

    # Return only current turn's new items in registry
    # (accumulated_registry includes initial_registry for reference resolution,
    #  but we only return current_turn_registry to response_node)
    return ParallelExecutionResult(
        completed_steps=completed_steps,
        registry=current_turn_registry,
        pending_draft=pending_draft,
        pending_drafts=pending_drafts,
        held_steps=held_now(execution_plan, accumulated_drafts, completed_steps),
        out_of_time=out_of_time or [],
        semantic_source_valid_after=effective_source_cutoff(config),
        semantic_source_revision=effective_source_revision(config),
        semantic_registry_proofs=effective_registry_proofs(config),
    )


def _stopped_by_the_clock(
    plan: ExecutionPlan,
    completed_steps: dict[str, dict[str, Any]],
    excluded_steps: set[str],
    accumulated_drafts: list[dict[str, Any]],
    *,
    clock: _PlanClock,
    another_pass_follows: bool,
    wave_id: int,
) -> list[str] | None:
    """Stop a plan whose time is up, and settle the steps it leaves unstarted.

    A soft bound (``settings.task_orchestrator_execution_timeout_seconds``), read between two
    waves: it bounds the plan without cutting a call short. A step it leaves out is a failure
    of its own, for a step absent from the results reads as one nobody asked for — unless
    another pass follows, which has a time of its own: the one that runs the plan whole, or
    the one the person's answer brings when an act awaits it.

    Args:
        plan: The plan as it runs.
        completed_steps: Steps completed so far (such a failure is added in place).
        excluded_steps: The branches not taken, which nobody misses.
        accumulated_drafts: What the person is asked to confirm.
        clock: The time the plan has (what it leaves unstarted is added in place).
        another_pass_follows: The plan runs whole after this run.
        wave_id: Current wave number.

    Returns:
        None while the plan goes on: time is left, or nothing is left to start. Once it is
        stopped, the steps left to the pass that follows, in plan order, empty when none does.
    """
    if not clock.is_up:
        return None
    waiting = held_now(plan, accumulated_drafts, completed_steps)
    settled = completed_steps.keys() | excluded_steps | waiting.keys()
    unstarted = [step for step in plan.steps if step.step_id not in settled]
    if not unstarted:
        return None
    clock.unstarted += [step.step_id for step in unstarted]
    if another_pass_follows or accumulated_drafts:
        return [step.step_id for step in unstarted]
    for step in unstarted:
        _merge_single_step_result(completed_steps, _out_of_time(step, wave_id))
    return []


def _report_cut_short(
    plan: ExecutionPlan,
    completed_steps: dict[str, dict[str, Any]],
    clock: _PlanClock,
    *,
    left_to_a_pass: bool,
    run_id: str,
) -> None:
    """Tell the operators, once per plan, that the clock left steps or items unstarted.

    Args:
        plan: The plan as it ran.
        completed_steps: What it completed, the steps it could not start among them.
        clock: Its time, and what that left unstarted.
        left_to_a_pass: The pass that follows runs them: nothing is lost.
        run_id: Run ID for logging.
    """
    from src.infrastructure.observability.metrics_agents import (
        parallel_execution_global_timeout_total,
    )

    completed = len(completed_steps.keys() - set(clock.unstarted))
    plan_outcome = "partial" if completed else "empty"
    parallel_execution_global_timeout_total.labels(plan_outcome=plan_outcome).inc()
    logger.warning(
        "parallel_execution_global_timeout",
        run_id=run_id,
        plan_id=plan.plan_id,
        overrun_seconds=round(time.time() - clock.deadline, 1),
        timeout_seconds=settings.task_orchestrator_execution_timeout_seconds,
        completed_count=completed,
        total_steps=len(plan.steps),
        unstarted_steps=clock.unstarted,
        left_to_a_pass=left_to_a_pass,
        plan_outcome=plan_outcome,
    )


# ============================================================================
# Single Step Execution
# ============================================================================


# Per-tool-family timeout policy: extracted to `step_timeouts.py` on
# 2026-08-20 (this file is frozen at its size cap; the policy is a
# cohesive, executor-state-free unit). See that module for the full
# floor/ceiling rationale per family.


async def _execute_single_step_async(
    step: ExecutionStep,
    completed_steps: dict[str, dict[str, Any]],
    config: RunnableConfig,
    wave_id: int,
    store: Any,
    context: dict[str, Any] | None = None,
    accumulated_registry: dict[str, Any] | None = None,
    turn_id: int | None = None,
    data_share: int = 1,
    intermediate: bool = False,
) -> StepResult:
    """
    Execute a single step (TOOL or CONDITIONAL) asynchronously.

    Copied/adapted from step_executor_node.step_executor_node().
    BugFix 2025-12-19: Added turn_id for RegistryItem.meta injection.

    Args:
        step: ExecutionStep to execute
        completed_steps: Map of step_id -> result data (for reference resolution)
        config: RunnableConfig with user_id, thread_id
        wave_id: Current wave number (for metrics)
        store: AsyncPostgresStore for tool context management
        context: Conversation context data (optional, for context.X reference resolution)
        accumulated_registry: INTELLIA LocalQueryEngine - registry items for local_query_engine_tool
        turn_id: Current turn ID to inject into RegistryItem.meta (for context resolution)
        data_share: How many results share this step's data budget (a FOR_EACH's items)
        intermediate: Another step consumes this one as a means
            (``ExecutionPlan.consumed_step_ids``): its results never replace the
            list the person was shown (ADR-367).

    Returns:
        StepResult with execution result
    """
    # The step's OWN metadata (a new dict): a shallow copy shared the turn's
    # dict with every step of the wave, so the last to start named the token
    # usage of all of them. The turn travels too — the context list a tool
    # saves is dated by it (ADR-367).
    step_metadata: dict[str, Any] = {
        **(config.get("metadata") or {}),
        FIELD_NODE_NAME: f"parallel_executor:{step.step_id}",
    }
    if turn_id is not None:
        step_metadata[FIELD_TURN_ID] = turn_id
    if intermediate:
        step_metadata[FIELD_INTERMEDIATE_STEP] = True
    enriched_config: RunnableConfig = {**config, "metadata": step_metadata}

    # Per-tool-family timeout policy (sub-agent / browser tunable via Settings).
    # See `step_timeouts.compute_step_timeout` for the full policy.
    timeout_seconds = compute_step_timeout(step.tool_name, step.timeout_seconds)

    logger.info(
        "step_execution_started",
        step_id=step.step_id,
        step_type=step.step_type.value,
        wave_id=wave_id,
        dependencies_count=len(step.depends_on or []),
        timeout_seconds=timeout_seconds,
    )

    start_time = time.time()

    try:
        # Lazy import for catch-all (avoids circular imports)
        from src.domains.agents.registry.catalogue import CatalogueError

        # Route to step type handler with timeout
        if step.step_type == StepType.TOOL:
            # A pure read its tool's own window refused is run again once a slot
            # frees, each attempt under its own timeout (ADR-017 amendment 2026-12-13).
            result = await regulated_call(
                lambda: asyncio.wait_for(
                    _execute_tool_step(
                        step=step,
                        completed_steps=completed_steps,
                        config=enriched_config,
                        wave_id=wave_id,
                        store=store,
                        accumulated_registry=accumulated_registry,
                        context=context,  # Phase 8.5: Pass context for context.X reference resolution
                        turn_id=turn_id,  # BugFix 2025-12-19: For RegistryItem.meta injection
                        data_share=data_share,
                    ),
                    timeout=timeout_seconds,
                ),
                tool_name=step.tool_name,
                payload_of=lambda outcome: outcome.result,
            )
        elif step.step_type == StepType.CONDITIONAL:
            # CONDITIONAL steps are fast - use short timeout
            result = await asyncio.wait_for(
                _execute_conditional_step(
                    step=step,
                    completed_steps=completed_steps,
                    wave_id=wave_id,
                ),
                timeout=settings.http_timeout_conditional_eval,
            )
        else:
            # Unsupported step type
            execution_time_ms = int((time.time() - start_time) * 1000)
            result = StepResult(
                step_id=step.step_id,
                step_type=step.step_type,
                success=False,
                error=f"Unsupported step type: {step.step_type.value}",
                error_code=ToolErrorCode.INVALID_INPUT,
                execution_time_ms=execution_time_ms,
                wave_id=wave_id,
            )

        logger.info(
            "step_execution_completed",
            step_id=step.step_id,
            success=result.success,
            error_code=result.failure_code,
            execution_time_ms=result.execution_time_ms,
            wave_id=wave_id,
        )

        return result

    except TimeoutError:
        # Step timed out
        execution_time_ms = int((time.time() - start_time) * 1000)
        logger.error(
            "step_execution_timeout",
            step_id=step.step_id,
            step_type=step.step_type.value,
            timeout_seconds=timeout_seconds,
            execution_time_ms=execution_time_ms,
            wave_id=wave_id,
        )

        return StepResult(
            step_id=step.step_id,
            step_type=step.step_type,
            tool_name=step.tool_name if step.step_type == StepType.TOOL else None,
            args=step.parameters if step.step_type == StepType.TOOL else None,
            success=False,
            error=f"Step timed out after {timeout_seconds} seconds",
            error_code=ToolErrorCode.TIMEOUT,
            execution_time_ms=execution_time_ms,
            wave_id=wave_id,
        )

    except (
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        CatalogueError,
    ) as e:
        # Catch-all: Step execution failed with unexpected error
        execution_time_ms = int((time.time() - start_time) * 1000)
        logger.error(
            "step_execution_unexpected_error",
            step_id=step.step_id,
            step_type=step.step_type.value,
            error=str(e),
            error_type=type(e).__name__,
            exc_info=True,
        )

        return StepResult(
            step_id=step.step_id,
            step_type=step.step_type,
            success=False,
            error=f"Unexpected error: {e!s}",
            error_code=ToolErrorCode.INTERNAL_ERROR,
            execution_time_ms=execution_time_ms,
            wave_id=wave_id,
        )


# ============================================================================
# Tool Runtime Injection (Session 22)
# ============================================================================


def _build_tool_runtime(
    tool: Any,
    args: dict[str, Any],
    config: RunnableConfig,
    store: Any,
) -> dict[str, Any]:
    """
    Build ToolRuntime and inject into args if tool requires it.

    Args:
        tool: LangChain tool instance
        args: Tool arguments
        config: RunnableConfig with user_id, thread_id
        store: AsyncPostgresStore for context management

    Returns:
        Updated args dict with ToolRuntime injected (if needed)

    Algorithm:
        1. Check tool schema for "runtime" parameter
        2. If found, build ToolRuntime with store injection
        3. Inject runtime into args dict
        4. Return updated args

    Best Practices (2025):
        - LangGraph v1.0 pattern: Store passed explicitly (not from config)
        - NullStreamWriter for non-graph execution
        - Clear separation of runtime injection logic
    """
    from langchain.tools import ToolRuntime
    from langchain_core.tools.base import get_all_basemodel_annotations

    # Check if tool needs ToolRuntime injection
    full_schema = tool.get_input_schema()
    runtime_arg_name = None

    for name, _type in get_all_basemodel_annotations(full_schema).items():
        if name == "runtime":
            runtime_arg_name = name
            break

    # Inject ToolRuntime if needed
    if runtime_arg_name:
        # A temporary diagnostic that logged every `configurable` key to trace
        # __user_message propagation was removed here: the key it watched is now a
        # typed field of the runtime context, so the probe had nothing left to
        # observe (ADR-231).

        # Construct ToolRuntime. The executor runs INSIDE a graph node (behind an
        # asyncio.gather fan-out) but OUTSIDE LangGraph's ToolNode machinery — so
        # graph state is unavailable, the store must be passed explicitly (from
        # execute_plan_parallel() via get_tool_context_store()), and there is no
        # LangGraph-issued tool_call_id.
        runtime = ToolRuntime(
            state=None,  # graph state does not reach a hand-built runtime
            config=config,
            # The run-scoped context crosses the gather boundary via its
            # ContextVar, so no private key has to be smuggled through
            # ``configurable`` (ADR-231). Tolerant of "no run at all" (a direct
            # call from a test or a script) while still refusing a run whose
            # context is missing — only the second is the measured trap.
            context=runtime_context_if_running(),
            store=store,
            stream_writer=NullStreamWriter(),  # Session 22: module-level NullStreamWriter
            tool_call_id=None,
        )

        # Inject into args
        return {**args, runtime_arg_name: runtime}

    return args


# ============================================================================
# Tool Result Parsing (Session 22)
# ============================================================================


def _parse_tool_result(result: Any) -> dict[str, Any]:
    """
    Parse tool result from ToolMessage to standardized dict format.

    Args:
        result: Tool result (ToolMessage, dict, str, or other)

    Returns:
        Standardized dict with success, data, error fields

    Algorithm:
        1. Extract content from ToolMessage (if ToolMessage)
        2. If dict: return as-is
        3. If str: try to parse as JSON
        4. If JSON parse succeeds and is dict: return dict
        5. If JSON parse fails: wrap in success dict with result field
        6. Unknown format: wrap in success dict

    Best Practices (2025):
        - Handle all LangChain tool return formats
        - Parse JSON strings (many tools return ToolResponse.model_dump_json())
        - Graceful fallback for unknown formats
        - Clear separation of parsing logic
    """
    from langchain_core.messages import ToolMessage

    # Extract content from ToolMessage if needed
    if isinstance(result, ToolMessage):
        content = result.content
    else:
        # Fallback for legacy tools that return raw values
        content = result

    # Parse content (can be str or dict)
    if isinstance(content, dict):
        return content
    elif isinstance(content, str):
        # Tool returned string - try to parse as JSON first
        # Many tools in this codebase return ToolResponse.model_dump_json()
        # which needs to be parsed before use
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                # Successfully parsed JSON object - return as-is
                return parsed
            else:
                # Parsed but not a dict (rare) - wrap it
                return {
                    "success": True,
                    "data": {FIELD_RESULT: parsed},
                    "message": content,
                }
        except json.JSONDecodeError, ValueError:
            # Not JSON - treat as plain string (legacy format)
            return {
                "success": True,
                "data": {FIELD_RESULT: content},
                "message": content,
            }
    else:
        # Unknown format
        return {
            "success": True,
            "data": {FIELD_RESULT: content},
        }


# ============================================================================
# Tool Step Execution
# ============================================================================


# ============================================================================
# Step Reference Resolution (Session 22 - Helper #6)
# ============================================================================


def _resolve_step_references(
    step: ExecutionStep,
    completed_steps: dict[str, dict[str, Any]],
    context: dict[str, Any] | None,
    start_time: float,
    wave_id: int,
    registry: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, StepResult | None]:
    """
    Resolve references in step parameters ($steps.X, context.X, and items[N].field).

    Session 22 - Helper #6: Extracted from _execute_tool_step() for clarity.
    BugFix 2025-11-30: Added registry parameter to support items[N].field resolution.

    Args:
        step: ExecutionStep with parameters to resolve
        completed_steps: Map of step_id -> result data
        context: Conversation context data (optional)
        start_time: Step execution start time
        wave_id: Current wave number
        registry: Data registry from state (optional, for items[N].field resolution)

    Returns:
        Tuple of (resolved_args, error_result):
        - If successful: (resolved_args, None)
        - If failed: (None, StepResult with error)

    Algorithm:
        1. Create ReferenceResolver
        2. Call resolve_args() with parameters, completed_steps, context, registry
        3. If ValueError/KeyError: return error StepResult
        4. If success: return resolved args
    """
    resolver = ReferenceResolver()

    try:
        resolved_args = resolver.resolve_args(
            step.parameters or {}, completed_steps, context, registry
        )
        return resolved_args, None
    except (ValueError, KeyError) as e:
        # A failed producer, an empty result, a reference that does not fit: each says so.
        error, error_code = unresolved_input(
            step.step_id, step.tool_name, len(step.parameters or {}), e
        )
        execution_time_ms = int((time.time() - start_time) * 1000)
        error_result = StepResult(
            step_id=step.step_id,
            step_type=StepType.TOOL,
            tool_name=step.tool_name,
            args=step.parameters,
            success=False,
            error=error,
            error_code=error_code,
            execution_time_ms=execution_time_ms,
            wave_id=wave_id,
        )
        return None, error_result


# ============================================================================
# Tool Manifest Lookup (Session 22 - Helper #7)
# ============================================================================


def _get_tool_manifest_for_step(
    step: ExecutionStep,
    resolved_args: dict[str, Any],
    start_time: float,
    wave_id: int,
) -> tuple[ToolManifest | None, StepResult | None]:
    """
    Get tool manifest from registry with error handling.

    Session 22 - Helper #7: Extracted from _execute_tool_step() for clarity.

    Args:
        step: ExecutionStep with tool_name
        resolved_args: Resolved step parameters
        start_time: Step execution start time
        wave_id: Current wave number

    Returns:
        Tuple of (manifest, error_result):
        - If successful: (ToolManifest, None)
        - If failed: (None, StepResult with error)

    Algorithm:
        1. Get global registry
        2. Call get_tool_manifest(tool_name)
        3. If Exception: return error StepResult
        4. If success: return manifest
    """
    try:
        from src.domains.agents.registry import get_global_registry
        from src.domains.agents.registry.catalogue import ToolManifestNotFound

        registry = get_global_registry()
        manifest = registry.get_tool_manifest(step.tool_name)
        return manifest, None
    except (
        KeyError,
        ValueError,
        AttributeError,
        RuntimeError,
        ToolManifestNotFound,
    ) as e:
        # Fallback across the global registry (incl. hallucinated suffix) and the
        # per-request user MCP ContextVar — shared resolver, identical patron to
        # the instance resolution. Adopt the canonical name for display/registry
        # correlation.
        from src.domains.agents.tools.tool_resolution import (
            resolve_tool_manifest_named,
        )

        manifest, canonical = resolve_tool_manifest_named(step.tool_name)
        if manifest is not None:
            if canonical != step.tool_name:
                logger.info(
                    "tool_name_corrected",
                    original=step.tool_name,
                    corrected=canonical,
                    step_id=step.step_id,
                )
                step.tool_name = canonical
            return manifest, None

        logger.error(
            "tool_manifest_not_found",
            step_id=step.step_id,
            tool=step.tool_name,
            error=str(e),
            error_type=type(e).__name__,
        )
        execution_time_ms = int((time.time() - start_time) * 1000)
        error_result = StepResult(
            step_id=step.step_id,
            step_type=StepType.TOOL,
            tool_name=step.tool_name,
            args=resolved_args,
            success=False,
            error=f"Tool manifest not found: {e!s}",
            error_code=ToolErrorCode.NOT_FOUND,
            execution_time_ms=execution_time_ms,
            wave_id=wave_id,
        )
        return None, error_result


# ============================================================================
# TOOL Step Execution
# ============================================================================


def _flatten_dict_values(d: dict[str, object]) -> list[object]:
    """
    Recursively extract all values from nested dict/list structure.
    Used for Jinja2 template detection in parameters.

    Issue #41: Helper function for template detection.

    Args:
        d: Dictionary potentially containing nested dicts/lists

    Returns:
        Flat list of all leaf values

    Example:
        >>> _flatten_dict_values({"a": "{{ x }}", "b": {"c": "{% if y %}"}})
        ["{{ x }}", "{% if y %}"]
    """
    values: list[object] = []
    for v in d.values():
        if isinstance(v, dict):
            values.extend(_flatten_dict_values(v))
        elif isinstance(v, list):
            values.extend(v)
        else:
            values.append(v)
    return values


def _loop_left_whole(
    step: ExecutionStep,
    completed_steps: dict[str, dict[str, object]],
    *,
    start_time: float,
    wave_id: int,
) -> StepResult | None:
    """The failure of a loop whose list could not be read, or of an item read outside a loop.

    Its turn came and it is still whole: run as it stands, its tool would receive the text
    ``$item.id`` as a value.

    Args:
        step: The step about to run.
        completed_steps: Map of step_id -> result data.
        start_time: Step execution start time.
        wave_id: Current wave number.

    Returns:
        The failure, a failed source named as such; None for a step that reads no item.
    """
    parameters = step.parameters or {}
    if not step.for_each and not reads_an_item(parameters):
        return None
    listed = step.model_copy(update={"parameters": {**parameters, "for_each": step.for_each}})
    _, unreadable = _resolve_step_references(listed, completed_steps, None, start_time, wave_id)
    said = "The step reads an item of a list this plan does not iterate over."
    return unreadable or _failure_of(step, said, ToolErrorCode.INVALID_INPUT, wave_id)


def _prepare_step_parameters(
    step: ExecutionStep,
    completed_steps: dict[str, dict[str, object]],
    *,
    native: bool,
    start_time: float,
    wave_id: int,
) -> ExecutionStep | StepResult:
    """Preserve native source values before evaluating intentional text templates."""
    left_whole = _loop_left_whole(step, completed_steps, start_time=start_time, wave_id=wave_id)
    if left_whole is not None:
        return left_whole
    try:
        parameters = parameters_before_interpolation(step.parameters or {}, native=native)
        prepared = step.model_copy(update={"parameters": parameters})
        if not any(
            _jinja_evaluator.contains_jinja_syntax(str(value))
            for value in _flatten_dict_values(parameters)
        ):
            return prepared
        evaluated = _jinja_evaluator.evaluate_parameters(
            parameters=parameters,
            completed_steps=completed_steps,
            step_id=step.step_id,
            required_params=_get_jinja_required_params(step.tool_name),
        )
        prepared.parameters = compact_text_params(parameters=evaluated, tool_name=step.tool_name)
        return prepared
    except SemanticContractError:
        code = ToolErrorCode.INVALID_INPUT
        message = (
            "The selected source reference has no supported path or exceeds structural limits."
        )
    except EmptyResultError:
        code = ToolErrorCode.TEMPLATE_EMPTY_RESULT
        message = "A required template input resolved to an empty value."
    except RecursionError:
        code = ToolErrorCode.TEMPLATE_RECURSION_LIMIT
        message = "Template evaluation exceeded the supported recursion limit."
    except ValueError, KeyError, TypeError, RuntimeError, AttributeError:
        code = ToolErrorCode.TEMPLATE_EVALUATION_FAILED
        message = "The input template could not be evaluated."
    logger.error(
        "step_parameter_preparation_failed",
        step_id=step.step_id,
        tool_name=step.tool_name,
        error_code=code.value,
        argument_count=len(step.parameters or {}),
    )
    return StepResult(
        step_id=step.step_id,
        step_type=StepType.TOOL,
        tool_name=step.tool_name,
        args=step.parameters,
        success=False,
        error=message,
        error_code=code,
        execution_time_ms=int((time.time() - start_time) * 1000),
        wave_id=wave_id,
    )


async def _execute_tool_step(
    step: ExecutionStep,
    completed_steps: dict[str, dict[str, Any]],
    config: RunnableConfig,
    wave_id: int,
    store: Any,
    accumulated_registry: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
    turn_id: int | None = None,
    data_share: int = 1,
) -> StepResult:
    """
    Execute a TOOL step.

    Copied from step_executor_node._execute_tool_step().
    Session 22: Refactored with 2 helpers (125 → ~88 lines, -30%).
    Issue #41: Added Jinja2 template evaluation (Phase 2.5) before $steps resolution.
    INTELLIA LocalQueryEngine: Pass accumulated_registry for local_query_engine_tool injection.
    BugFix 2025-12-19: Added turn_id for RegistryItem.meta injection.

    Execution Order:
        1. Jinja2 template evaluation (Issue #41)
        2. $steps.X reference resolution
        3. Tool execution

    Args:
        step: ExecutionStep with step_type=TOOL
        completed_steps: Map of step_id -> result data
        config: RunnableConfig (enriched with step_id)
        wave_id: Current wave number
        store: AsyncPostgresStore for tool context management
        accumulated_registry: INTELLIA LocalQueryEngine - registry items for local_query_engine_tool
        context: Conversation context data (optional, for context.X reference resolution)
        turn_id: Current turn ID to inject into RegistryItem.meta (for context resolution)
        data_share: How many results share this step's data budget (a FOR_EACH's items)

    Returns:
        StepResult with tool execution result
    """
    start_time = time.time()

    # Keep the selected identity before interpolation replaces reference expressions.
    original_parameters = step.binding_parameters

    # 2. Get tool manifest from registry (Session 22 - Helper #7)
    manifest, error_result = _get_tool_manifest_for_step(
        step=step,
        resolved_args=original_parameters,
        start_time=start_time,
        wave_id=wave_id,
    )
    if error_result:
        # A failed producer remains the cause even if its consumer is no longer offered.
        _, dependency_error = _resolve_step_references(
            step, completed_steps, context, start_time, wave_id, registry=accumulated_registry
        )
        return dependency_error or error_result

    assert manifest is not None  # The lookup returns either a manifest or a typed refusal.
    prepared = _prepare_step_parameters(
        step,
        completed_steps,
        native=manifest.mcp_origin is None,
        start_time=start_time,
        wave_id=wave_id,
    )
    if isinstance(prepared, StepResult):
        return prepared
    step = prepared

    # 1. Resolve references in parameters (Session 22 - Helper #6)
    # BugFix 2025-11-30: Pass accumulated_registry for items[N].field resolution
    resolved_args, error_result = _resolve_step_references(
        step=step,
        completed_steps=completed_steps,
        context=context,
        start_time=start_time,
        wave_id=wave_id,
        registry=accumulated_registry,
    )
    if error_result:
        return error_result
    # The sub-agent's instruction cap (ADR-083) is the TOOL's own check since
    # point 38: it holds in both modes, and here the references are resolved.

    # 3. Type coercion (match tool schema)
    try:
        tool_registry = ToolRegistry.get_instance()
        try:
            tool = tool_registry.get_tool(step.tool_name)
        except KeyError, ValueError:
            # Fallback across the global registry (incl. hallucinated suffix) and
            # the per-request user MCP ContextVar — shared resolver, identical to
            # the ReAct path. Adopt the canonical name so downstream display and
            # registry correlation stay in sync.
            from src.domains.agents.tools.tool_resolution import (
                resolve_tool_instance_named,
            )

            tool, canonical = resolve_tool_instance_named(step.tool_name)
            if tool is None:
                raise
            if canonical != step.tool_name:
                step.tool_name = canonical
        tool_schema = tool.get_input_schema()
        resolved_args = _coerce_args_to_schema(
            resolved_args, tool_schema, native=manifest.mcp_origin is None
        )
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        logger.warning(
            "type_coercion_failed",
            step_id=step.step_id,
            tool=step.tool_name,
            argument_count=len(resolved_args),
            error_type=type(e).__name__,
        )
        # Continue without coercion - let Pydantic validate

    # =========================================================================
    # 3.5 SEMANTIC VALIDATION: Check required params are not empty after Jinja
    # =========================================================================
    # Problem: Jinja templates may evaluate to empty string when:
    # - No data matches the condition ({% if count > 1 %} with count=0)
    # - Referenced step has no items (steps.search.contacts is empty)
    # - GROUP operation returns no groups with count > 1
    #
    # Solution: Fail fast with clear error instead of calling tool with empty param.
    # This prevents confusing errors from tools and helps debug template issues.
    #
    # Architecture (2026-01-02): Supports AND and OR validation modes:
    # - list[str]: AND - all must be present (e.g., send_email: ["to", "subject", "body"])
    # - {"one_of": [...]}: OR - at least one (e.g., get_email_details: message_id OR message_ids)
    # =========================================================================
    is_valid, error_msg = _validate_required_params(step.tool_name, resolved_args)
    if not is_valid:
        logger.error(
            "semantic_validation_failed",
            step_id=step.step_id,
            tool_name=step.tool_name,
            # Facts only (ADR-317): the arguments hold the person's data.
            argument_count=len(resolved_args),
            error_code=ToolErrorCode.INVALID_INPUT.value,
        )
        execution_time_ms = int((time.time() - start_time) * 1000)
        return StepResult(
            step_id=step.step_id,
            step_type=StepType.TOOL,
            tool_name=step.tool_name,
            args=resolved_args,
            result={
                "success": False,
                "error": error_msg,
                FIELD_ERROR_CODE: ToolErrorCode.INVALID_INPUT.value,
            },
            success=False,
            error=error_msg,
            error_code=ToolErrorCode.INVALID_INPUT,
            execution_time_ms=execution_time_ms,
            wave_id=wave_id,
        )

    # 4. Execute tool directly
    # NOTE: HITL for planner should happen at PLAN VALIDATION level, not per-step execution
    # Direct tool calls bypass agent middleware intentionally for planner efficiency
    # TODO Phase 5.3: Implement plan-level HITL approval before execution starts
    # INTELLIA LocalQueryEngine: Pass accumulated_registry for local_query_engine_tool injection
    # BugFix 2025-12-19: Pass turn_id for RegistryItem.meta injection
    # Correlated Display: Pass step_id for RegistryItem.meta injection
    from src.domains.agents.semantic.reference_bindings import config_with_resolved_bindings

    config = config_with_resolved_bindings(
        config,
        tool_name=step.tool_name,
        original_arguments=original_parameters,
        resolved_arguments=resolved_args,
        completed_steps=completed_steps,
        context=context or {},
        registry=accumulated_registry or {},
    )
    with records_in_reach(accumulated_registry):
        tool_execution_result = await _execute_tool(
            tool_name=step.tool_name,
            args=resolved_args,
            config=config,
            store=store,
            accumulated_registry=accumulated_registry,
            turn_id=turn_id,
            step_id=step.step_id,
            manifest=manifest,
            data_share=data_share,
        )

    # Data Registry LOT 5.2: Extract result and registry_updates from ToolExecutionResult
    tool_result = tool_execution_result.result
    registry_updates = tool_execution_result.registry_updates
    # 6. Extract result fields
    success = tool_result.get("success", False)
    error = tool_result.get("error")
    # Normalize error to str (MCP servers may return error as dict e.g. {"message": "...", "type": "..."})
    if isinstance(error, dict):
        error = error.get("message") or str(error)
    elif error is not None and not isinstance(error, str):
        error = str(error)
    error_code = tool_result.get(FIELD_ERROR_CODE)
    # Tools emit free-form codes through UnifiedToolOutput.failure (measured
    # in-tree: TOOL_ERROR, VALIDATION_ERROR, RATE_LIMITED…); StepResult's
    # typed field only accepts ToolErrorCode members — a non-member degrades
    # to None here while the raw string stays in `result` for the response
    # LLM and the logs.
    try:
        typed_error_code = ToolErrorCode(error_code) if error_code else None
    except ValueError:
        typed_error_code = None

    execution_time_ms = int((time.time() - start_time) * 1000)

    return StepResult(
        step_id=step.step_id,
        step_type=StepType.TOOL,
        tool_name=step.tool_name,
        args=resolved_args,
        result=tool_result,
        success=success,
        error=error,
        error_code=typed_error_code,
        execution_time_ms=execution_time_ms,
        wave_id=wave_id,
        # Data Registry LOT 5.2: Propagate registry_updates from registry-enabled tools
        registry_updates=registry_updates,
        # Data Registry LOT 4.3: every draft it asks to confirm, each naming this step
        draft_infos=tool_execution_result.draft_infos,
    )


def _direct_arguments(tool: BaseTool, args: dict[str, object]) -> dict[str, object]:
    """Keep direct Python-call compatibility; MCP validates inside its adapter."""
    coroutine: object = getattr(tool, "coroutine", None)
    if not callable(coroutine):
        return args
    signature = inspect.signature(coroutine)
    if any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    ):
        return args
    unknown = set(args) - signature.parameters.keys()
    if not unknown:
        return args
    logger.warning(
        "tool_hallucinated_params_stripped", tool_name=tool.name, stripped_params=sorted(unknown)
    )
    return {key: value for key, value in args.items() if key not in unknown}


async def _execute_tool(
    tool_name: str,
    args: dict[str, Any],
    config: RunnableConfig,
    store: Any,
    accumulated_registry: dict[str, Any] | None = None,
    turn_id: int | None = None,
    step_id: str | None = None,
    manifest: ToolManifest | None = None,
    data_share: int = 1,
) -> ToolExecutionResult:
    """
    Execute a LangChain tool with ToolRuntime injection.

    Session 22: Refactored with 2 helpers (162 → ~77 lines, -52%).
    Correlated items are re-identified per parent (``step_results.project_tool_result``).
    Data Registry LOT 5.2: Detects StandardToolOutput and extracts registry updates.
    INTELLIA LocalQueryEngine: Injects accumulated_registry for local_query_engine_tool.
    BugFix 2025-12-19: Injects turn_id into RegistryItem.meta for context resolution.
    Correlated Display: Injects step_id and correlated_to into RegistryItem.meta.

    Args:
        tool_name: Tool name
        args: Resolved arguments
        config: RunnableConfig with user_id, thread_id, store
        store: AsyncPostgresStore for context management
        accumulated_registry: INTELLIA LocalQueryEngine - registry items to inject
        turn_id: Current turn ID to inject into RegistryItem.meta (for context resolution)
        step_id: Execution plan step ID to inject into RegistryItem.meta (for correlated display)
        manifest: The tool's manifest, which decides whether its data is projected
        data_share: How many results share this step's data budget (a FOR_EACH's items)

    Returns:
        ToolExecutionResult with result dict and optional registry_updates
    """
    # Get tool from registry
    try:
        tool_registry = ToolRegistry.get_instance()
        tool = tool_registry.get_tool(tool_name)
    except (KeyError, ValueError, AttributeError, RuntimeError) as e:
        # Fallback across the global registry (incl. hallucinated suffix) and the
        # per-request user MCP ContextVar — shared resolver (parity with ReAct and
        # _execute_tool_step). Adopt the canonical name for downstream meta.
        from src.domains.agents.tools.tool_resolution import (
            resolve_tool_instance_named,
        )

        tool, canonical = resolve_tool_instance_named(tool_name)
        if tool is None:
            return ToolExecutionResult(
                result={
                    "success": False,
                    "error": f"Tool '{tool_name}' not found: {e!s}",
                    FIELD_ERROR_CODE: ToolErrorCode.NOT_FOUND.value,
                }
            )
        tool_name = canonical

    # Textual "no value" stand-ins ("null", "none", ...) on optional typed
    # parameters mean "not provided": drop them so the tool applies its own
    # default instead of geocoding a city named "null" (prod 2026-07-23).
    args = strip_placeholder_arguments(tool_name, args)

    # Runtime semantic contract guard (fail-open): a value of the wrong kind —
    # a person name resolved for this turn, or one JEV judges so — must not
    # reach an address/email-typed parameter: the API would geocode/send it
    # arbitrarily and the wrong result may be cached. Recoverable error instead,
    # so the planner/LLM fetches the real value.
    violation = await guard_tool_arguments(
        tool_name,
        args,
        config,
        person_names=person_names_from_config(config),
        request=request_from_config(config),
        execution_mode="pipeline",
    )
    if violation is not None:
        return ToolExecutionResult(
            result={
                "success": False,
                "error": violation.llm_message(),
                FIELD_ERROR_CODE: ToolErrorCode.INVALID_PARAM_VALUE.value,
            }
        )

    # Build ToolRuntime and inject if needed (Session 22 - Helper #4)
    args = _build_tool_runtime(tool, args, config, store)

    # Correlated Display: Extract system parameter before tool execution
    # This is propagated from FOR_EACH expansion in dependency_graph.py
    correlation_parent_id = args.pop(FIELD_CORRELATION_PARENT_ID, None)
    if correlation_parent_id:
        logger.info(
            "correlation_parent_id_received",
            tool_name=tool_name,
            correlation_parent_id=correlation_parent_id,
        )

    if manifest is not None and manifest.mcp_origin is None:
        # A plan cannot re-plan an option its tool never declared (ADR-346): drop it, say it.
        validated = validated_tool_input(tool, args, drop_invented=True)
        if isinstance(validated, UnifiedToolOutput):
            return ToolExecutionResult(
                result={
                    "success": False,
                    "error": validated.message,
                    FIELD_ERROR_CODE: validated.error_code,
                }
            )
        args = validated

    # INTELLIA LocalQueryEngine: Inject accumulated_registry for local_query_engine_tool
    # This allows the tool to query data from previous steps without external API calls
    if tool_name == TOOL_LOCAL_QUERY_ENGINE and accumulated_registry is not None:
        # Convert registry dict values to list for QueryExecutor
        registry_items = list(accumulated_registry.values())
        args["injected_registry_items"] = registry_items
        logger.debug(
            "local_query_engine_registry_injected",
            tool_name=tool_name,
            registry_items_count=len(registry_items),
        )

    # Build ToolCall format for tool.ainvoke()
    from langchain_core.messages import ToolCall

    tool_call = ToolCall(
        name=tool_name,
        args=args,
        id=f"call_{tool_name}",  # Dummy ID
        type="tool_call",
    )

    try:
        # ============================================================================
        # BUGFIX (2025-11-26): Direct coroutine call to preserve StandardToolOutput.
        # LangChain's tool.ainvoke() converts results to ToolMessage(content=str(result)),
        # losing the StandardToolOutput object.
        #
        # Solution: Call tool.coroutine(**args) directly for async tools.
        # This bypasses LangChain's result conversion and preserves StandardToolOutput.
        #
        # 2025-12-29: Added UnifiedToolOutput support (new unified format).
        # UnifiedToolOutput has compatibility properties (summary_for_llm, tool_metadata)
        # so existing code continues to work.
        # ============================================================================
        from src.domains.agents.tools.output import StandardToolOutput

        # Check if tool has async coroutine (StructuredTool from @tool decorator)
        direct = hasattr(tool, "coroutine") and tool.coroutine is not None
        args = _direct_arguments(tool, args)

        # The direct coroutine call preserves StandardToolOutput; ``ainvoke`` is
        # the fallback for sync tools or non-StructuredTool. ADR-263: publish the
        # authority this step runs under. The pipeline confirms AFTER execution
        # through drafts, so nothing is approved here — the gate refuses a
        # ``confirm`` tool rather than running it unconfirmed, which is the defect
        # H2 measured. ADR-367: an effect's label names the shown item an id
        # designates.
        with (
            effect_scope(
                scope_from_config(
                    config, idempotency_key=step_effect_key(config, step_id or tool_name)
                )
            ),
            plan_proof_scope(config) as proof_window,
            publishing_label_items(accumulated_registry),
        ):
            if direct:
                result = await tool.coroutine(**args)
            else:
                result = await tool.ainvoke(tool_call, config)

        logger.debug(
            "tool_direct_coroutine_call" if direct else "tool_ainvoke_fallback",
            tool_name=tool_name,
            result_type=type(result).__name__,
            is_registry_output=isinstance(result, StandardToolOutput | UnifiedToolOutput),
        )

        # Data Registry LOT 5.2: Check if tool returned StandardToolOutput or UnifiedToolOutput
        # Both have registry_updates that need to be propagated
        # UnifiedToolOutput has compatibility properties (summary_for_llm, tool_metadata)
        if isinstance(result, StandardToolOutput | UnifiedToolOutput):
            projected = project_tool_result(
                result,
                tool_name=tool_name,
                step_id=step_id,
                turn_id=turn_id,
                correlation_parent_id=correlation_parent_id,
                manifest=manifest,
                data_share=data_share,
            )
            # Each reading's proof, then its epoch (ADR-022 amendment 2026-12-04).
            projected.registry_updates = file_readings(
                proof_window,
                projected.registry_updates,
                result=result,
                source_ids=projected.registry_source_ids,
            ).registry
            return projected

        # Legacy tool: Parse tool result (Session 22 - Helper #5)
        return ToolExecutionResult(result=_parse_tool_result(result))

    except asyncio.CancelledError:
        # Cancellation (SSE disconnect, task cancel) must PROPAGATE — turning
        # it into a failed ToolExecutionResult kept the remaining steps
        # running after the client was gone (asyncio anti-pattern).
        raise
    except (
        TimeoutError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
    ) as e:
        logger.error(
            "tool_execution_failed",
            tool=tool_name,
            # An exception text may quote a provider answer or an argument (ADR-317):
            # its type and the filtered traceback say what failed.
            argument_count=len(args),
            error_type=type(e).__name__,
            exc_info=True,
        )
        return ToolExecutionResult(
            result={
                "success": False,
                "error": "INTERNAL_ERROR: The tool failed.",
                FIELD_ERROR_CODE: ToolErrorCode.INTERNAL_ERROR.value,
            }
        )


# ============================================================================
# Conditional Step Execution
# ============================================================================


async def _execute_conditional_step(
    step: ExecutionStep,
    completed_steps: dict[str, dict[str, Any]],
    wave_id: int,
) -> StepResult:
    """
    Execute a CONDITIONAL step.

    Copied from step_executor_node._execute_conditional_step().

    Args:
        step: ExecutionStep with step_type=CONDITIONAL
        completed_steps: Map of step_id -> result data
        wave_id: Current wave number

    Returns:
        StepResult with condition_result field
    """
    start_time = time.time()
    evaluator = ConditionEvaluator()

    if not step.condition:
        execution_time_ms = int((time.time() - start_time) * 1000)
        return StepResult(
            step_id=step.step_id,
            step_type=StepType.CONDITIONAL,
            success=False,
            error="CONDITIONAL step missing condition field",
            error_code=ToolErrorCode.INVALID_INPUT,
            execution_time_ms=execution_time_ms,
            wave_id=wave_id,
        )

    try:
        condition_result = evaluator.evaluate(step.condition, completed_steps)

        execution_time_ms = int((time.time() - start_time) * 1000)

        logger.info(
            "conditional_evaluated",
            step_id=step.step_id,
            condition=step.condition,
            result=condition_result,
            on_success=step.on_success,
            on_fail=step.on_fail,
            execution_time_ms=execution_time_ms,
        )

        return StepResult(
            step_id=step.step_id,
            step_type=StepType.CONDITIONAL,
            condition_result=condition_result,
            success=True,
            execution_time_ms=execution_time_ms,
            wave_id=wave_id,
        )

    except (ValueError, KeyError) as e:
        execution_time_ms = int((time.time() - start_time) * 1000)
        logger.error(
            "conditional_evaluation_failed",
            step_id=step.step_id,
            condition=step.condition,
            error=str(e),
            exc_info=True,
        )
        return StepResult(
            step_id=step.step_id,
            step_type=StepType.CONDITIONAL,
            success=False,
            error=f"Condition evaluation failed: {e!s}",
            error_code=ToolErrorCode.INVALID_INPUT,
            execution_time_ms=execution_time_ms,
            wave_id=wave_id,
        )


# ============================================================================
# Result Merging
# ============================================================================


def _merge_single_step_result(
    completed_steps: dict[str, dict[str, Any]],
    step_result: StepResult,
    accumulated_registry: dict[str, Any] | None = None,
    accumulated_drafts: list[dict[str, Any]] | None = None,
    current_turn_touched_ids: set[str] | None = None,
) -> None:
    """
    Merge a single StepResult into completed_steps (in-place).

    Copied/adapted from wave_aggregator_node._merge_step_results().

    Data Registry LOT 5.2: Also accumulates registry_updates from registry-enabled tools.
    Data Registry LOT 4.3: Also collects draft_info from tools requiring confirmation.

    Args:
        completed_steps: Accumulated results (modified in-place)
        step_result: Result to merge
        accumulated_registry: Optional dict to accumulate data registry items (modified in-place)
        accumulated_drafts: Optional list to accumulate draft_info from registry draft tools (modified in-place)
        current_turn_touched_ids: Optional set to track IDs added/updated this turn (modified in-place)

    Note:
        - TOOL steps: Extract result.data
        - CONDITIONAL steps: Store condition_result for routing
        - Failed steps: Store with success=False
        - Registry tools: Accumulate registry_updates in accumulated_registry
        - Draft tools: Accumulate draft_info in accumulated_drafts
    """
    # Data Registry LOT 5.2: Accumulate registry updates if present
    # BugFix 2025-12-01 v2: Track ALL IDs from this step's registry_updates
    # This includes both NEW items and UPDATED items (e.g., get_contact_details enriching search results)
    if accumulated_registry is not None and step_result.registry_updates:
        merge_registry_items_into(accumulated_registry, step_result.registry_updates)
        # Track all IDs from this step (new or updated)
        if current_turn_touched_ids is not None:
            current_turn_touched_ids.update(step_result.registry_updates.keys())
        logger.debug(
            "registry_accumulated",
            step_id=step_result.step_id,
            registry_items_count=len(step_result.registry_updates),
            total_registry_size=len(accumulated_registry),
            touched_ids=list(step_result.registry_updates.keys()),
        )

    # Data Registry LOT 4.3: Accumulate draft info if present
    if accumulated_drafts is not None and step_result.draft_infos:
        accumulated_drafts.extend(step_result.draft_infos)
        logger.info(
            "registry_draft_accumulated",
            step_id=step_result.step_id,
            draft_ids=draft_ids(step_result.draft_infos),
            total_drafts_count=len(accumulated_drafts),
        )

    if step_result.step_type == StepType.TOOL:
        # TOOL step: Extract data from result
        if step_result.success:
            # INTELLIPLANNER B+: Prioritize structured_data for Jinja2 templates
            if step_result.structured_data:
                completed_steps[step_result.step_id] = step_result.structured_data
                logger.debug(
                    "step_merged_with_structured_data",
                    step_id=step_result.step_id,
                    structured_data_keys=list(step_result.structured_data.keys()),
                )
            elif step_result.result:
                # Fallback: Extract data field or use entire result (legacy)
                data = step_result.result.get("data", step_result.result)
                completed_steps[step_result.step_id] = data
                logger.debug(
                    "step_merged_with_result_data_fallback",
                    step_id=step_result.step_id,
                )
            else:
                completed_steps[step_result.step_id] = {"success": True}
        else:
            # Failed TOOL: Store error info
            completed_steps[step_result.step_id] = {
                "success": False,
                "error": step_result.error,
                FIELD_ERROR_CODE: step_result.failure_code,
            }

    elif step_result.step_type == StepType.CONDITIONAL:
        # CONDITIONAL step: Store condition result for routing
        if step_result.success:
            completed_steps[step_result.step_id] = {
                "condition_result": step_result.condition_result,
                "success": True,
            }
        else:
            # Failed CONDITIONAL: Store error
            completed_steps[step_result.step_id] = {
                "success": False,
                "error": step_result.error,
                FIELD_ERROR_CODE: step_result.failure_code,
            }

    else:
        # Unknown step type (should not happen)
        logger.warning(
            "unknown_step_type_in_results",
            step_id=step_result.step_id,
            step_type=step_result.step_type.value,
        )
        completed_steps[step_result.step_id] = {"success": False, "error": "Unknown step type"}


# ============================================================================
# CONDITIONAL Branching Support
# ============================================================================


def _identify_skipped_steps(
    execution_plan: ExecutionPlan,
    completed_steps: dict[str, dict[str, Any]],
) -> set[str]:
    """
    Identify steps that should be skipped due to CONDITIONAL branching.

    Copied from wave_aggregator_node._identify_skipped_steps().

    Args:
        execution_plan: The execution plan being executed
        completed_steps: Steps completed so far (includes CONDITIONAL results)

    Returns:
        Set of step_ids that should be skipped (not required for completion)
    """
    skipped = set()
    steps_by_id = {step.step_id: step for step in execution_plan.steps}

    # Find all CONDITIONAL steps that have been completed
    for step_id, step_data in completed_steps.items():
        step = steps_by_id.get(step_id)

        if not step or step.step_type != StepType.CONDITIONAL:
            continue

        # CONDITIONAL step completed - determine which branch was taken
        condition_result = step_data.get("condition_result")

        if condition_result is True:
            # on_success branch taken → skip on_fail branch
            if step.on_fail:
                skipped.update(_collect_branch_steps(step.on_fail, steps_by_id, completed_steps))
        elif condition_result is False:
            # on_fail branch taken → skip on_success branch
            if step.on_success:
                skipped.update(_collect_branch_steps(step.on_success, steps_by_id, completed_steps))
        else:
            # CONDITIONAL step failed or condition_result not set
            logger.warning(
                "conditional_step_no_result",
                step_id=step_id,
                step_data=step_data,
                message="CONDITIONAL step completed but condition_result not set",
            )

    return skipped


def _collect_branch_steps(
    start_step_id: str,
    steps_by_id: dict[str, Any],
    completed_steps: dict[str, dict[str, Any]],
    visited: set[str] | None = None,
) -> set[str]:
    """
    Recursively collect all steps in a branch starting from start_step_id.

    Copied from wave_aggregator_node._collect_branch_steps().

    Args:
        start_step_id: The first step in the branch to skip
        steps_by_id: Lookup dict of all steps
        completed_steps: Steps completed so far
        visited: Set of already visited step_ids (prevents infinite loops)

    Returns:
        Set of all step_ids in this branch (including nested branches)
    """
    if visited is None:
        visited = set()

    if start_step_id in visited or start_step_id not in steps_by_id:
        return set()

    visited.add(start_step_id)
    branch_steps = {start_step_id}

    # Don't recurse into steps that were actually executed
    if start_step_id in completed_steps:
        return branch_steps

    # Find all steps that depend on this step
    start_step = steps_by_id[start_step_id]

    # If this is a CONDITIONAL, add both branches
    if start_step.step_type == StepType.CONDITIONAL:
        if start_step.on_success:
            branch_steps.update(
                _collect_branch_steps(start_step.on_success, steps_by_id, completed_steps, visited)
            )
        if start_step.on_fail:
            branch_steps.update(
                _collect_branch_steps(start_step.on_fail, steps_by_id, completed_steps, visited)
            )

    # Find steps that explicitly depend on this step
    for step_id, step in steps_by_id.items():
        if start_step_id in step.depends_on:
            branch_steps.update(
                _collect_branch_steps(step_id, steps_by_id, completed_steps, visited)
            )

    return branch_steps


# ============================================================================
# FOR_EACH Execution Support (plan_planner.md Section 6-7)
# ============================================================================


async def _expand_and_execute_for_each_if_ready(
    execution_plan: ExecutionPlan,
    dep_graph: DependencyGraph,
    completed_steps: dict[str, dict[str, Any]],
    excluded_steps: set[str],
    config: RunnableConfig,
    store: Any,
    context: dict[str, Any],
    current_wave_id: int,
    run_id: str,
    accumulated_registry: dict[str, Any],
    accumulated_drafts: list[dict[str, Any]],
    current_turn_touched_ids: set[str],
    turn_id: int | None = None,
    clock: _PlanClock | None = None,
) -> tuple[ExecutionPlan, DependencyGraph, dict[str, ExecutionStep]] | None:
    """
    Unfold the loop whose turn has come, if any, and run its items.

    A loop is a step like any other until then: it waits for every step it depends on, its
    source among them, and stays folded in a branch not taken or behind a pending act. One
    loop at a time: what it did may be what the next one walks.

    Args:
        execution_plan: Current ExecutionPlan
        dep_graph: Current DependencyGraph
        completed_steps: Steps completed so far (modified in place)
        excluded_steps: Steps that must not run (skipped branches, held steps)
        config: RunnableConfig
        store: AsyncPostgresStore
        context: Conversation context
        current_wave_id: Current wave number (for logging)
        run_id: Run ID for logging
        accumulated_registry: Registry accumulator (modified in place)
        accumulated_drafts: Drafts accumulator (modified in place)
        current_turn_touched_ids: Set of IDs touched this turn (modified in place)
        turn_id: Current turn ID
        clock: The time the plan has, None for no bound

    Returns:
        Tuple of (updated_plan, updated_dep_graph, updated_steps_by_id) when a loop was
        unfolded, None when none was ready.
    """
    turn = dep_graph.get_next_wave(completed=set(completed_steps), excluded=excluded_steps)
    loop = next(
        (
            step
            for step in execution_plan.steps
            if step.step_id in turn and is_for_each_ready_for_expansion(step, completed_steps)
        ),
        None,
    )
    if loop is None:
        return None

    steps, expansion = dep_graph.expand_for_each_steps(completed_steps, loops={loop.step_id})
    item_ids = expansion[loop.step_id]
    if item_ids:
        results = await _execute_for_each_wave(
            expanded_steps=[step for step in steps if step.step_id in item_ids],
            original_step=loop,
            completed_steps=completed_steps,
            config=config,
            store=store,
            context=context,
            wave_id=current_wave_id,
            run_id=run_id,
            accumulated_registry=accumulated_registry,
            turn_id=turn_id,
            intermediate=loop.step_id in execution_plan.consumed_step_ids(),
            clock=clock,
        )
        for result in results:
            _merge_single_step_result(
                completed_steps,
                result,
                accumulated_registry,
                accumulated_drafts,
                current_turn_touched_ids,
            )
        # The loop is over: left in the plan, an item it did not run would leave with the
        # next wave, or wait for an answer that brings it nothing. Gone, it holds nothing
        # back: the graph waits for no step the plan does not have.
        never_ran = set(item_ids) - {result.step_id for result in results}
        steps = [step for step in steps if step.step_id not in never_ran]
        # Under the loop's own id, for the steps that read it ($steps.step_2.places).
        aggregate_for_each_results(
            completed_steps=completed_steps,
            original_step_id=loop.step_id,
            expanded_step_ids=item_ids,
            left_out=_left_out(loop, completed_steps, item_ids, results),
        )

    updated_plan = execution_plan.model_copy(update={"steps": steps})
    logger.info(
        "for_each_expansion_completed",
        run_id=run_id,
        wave_id=current_wave_id,
        expansion_map=expansion,
        new_step_count=len(steps),
    )
    return updated_plan, DependencyGraph(updated_plan), {step.step_id: step for step in steps}


def _left_out(
    loop: ExecutionStep,
    completed_steps: dict[str, dict[str, Any]],
    item_ids: list[str],
    results: list[StepResult],
) -> LeftOut | None:
    """What a loop left of its list, and why.

    Args:
        loop: The loop.
        completed_steps: Steps completed so far, its source among them.
        item_ids: The items it unfolded into: its list, up to its cap.
        results: Those that ran, in their order (one at least).

    Returns:
        How many items the list held, how many never ran, and the reason; None when each ran.
    """
    found = len(items_walked(loop.for_each or "", completed_steps) or ())
    left = found - len(results)
    if left <= 0:
        return None
    if len(results) == len(item_ids):
        reason = LIMIT
    elif loop.on_item_error == "stop" and not results[-1].success:
        reason = STOPPED
    else:
        reason = ONE_PER_TURN
    return LeftOut(found=found, left=left, reason=reason)


async def _execute_for_each_wave(
    expanded_steps: list[ExecutionStep],
    original_step: ExecutionStep,
    completed_steps: dict[str, dict[str, Any]],
    config: RunnableConfig,
    store: Any,
    context: dict[str, Any],
    wave_id: int,
    run_id: str,
    accumulated_registry: dict[str, Any] | None = None,
    turn_id: int | None = None,
    intermediate: bool = False,
    clock: _PlanClock | None = None,
) -> list[StepResult]:
    """
    Run a loop's items, side by side or one after the other.

    One after the other when the loop spaces them (``delay_between_items_ms``), when it must
    stop at its first failure (side by side, every item has run by the time one fails: F17,
    2026-07), and when its tool holds a resource two calls cannot share (the conversation's
    one browser page).

    Args:
        expanded_steps: List of expanded steps (step_2_item_0, step_2_item_1, etc.)
        original_step: The original for_each step (for config: delay, on_item_error)
        completed_steps: Steps completed so far (for reference resolution)
        config: RunnableConfig with user_id, thread_id
        store: AsyncPostgresStore for tool context management
        context: Conversation context data
        wave_id: Current wave number
        run_id: Run ID for logging
        accumulated_registry: Optional dict to accumulate data registry items
        turn_id: Current turn ID for RegistryItem.meta injection
        intermediate: Another step consumes what the loop finds (``consumed_step_ids``)
        clock: The time the plan has, None for no bound

    Returns:
        The result of each item that ran, in the order of the items.

    Behavior based on on_item_error:
        - "continue": Execute all items, ignore failures
        - "stop": Stop on first failure
        - "collect_errors": Execute all items, collect all errors for reporting
    """

    def _run(step: ExecutionStep) -> Awaitable[StepResult]:
        return _execute_single_step_async(
            step=step,
            completed_steps=completed_steps,
            config=config,
            wave_id=wave_id,
            store=store,
            context=context,
            accumulated_registry=accumulated_registry,
            turn_id=turn_id,
            # The items share one data budget (ADR-347).
            data_share=len(expanded_steps),
            intermediate=intermediate,
        )

    exclusive = exclusive_scope_of(original_step) is not None
    in_turn = (
        exclusive
        or original_step.delay_between_items_ms > 0
        or (original_step.on_item_error == "stop" and settings.for_each_stop_forces_sequential)
    )
    logger.info(
        "for_each_wave_started",
        run_id=run_id,
        original_step_id=original_step.step_id,
        expanded_count=len(expanded_steps),
        in_turn=in_turn,
        delay_ms=original_step.delay_between_items_ms,
        error_mode=original_step.on_item_error,
        wave_id=wave_id,
    )
    if in_turn:
        results = await _run_in_turn(
            expanded_steps,
            _run,
            wave_id,
            loop=original_step,
            exclusive=exclusive,
            clock=clock,
        )
    else:
        results = await _run_together(expanded_steps, _run, wave_id)

    failed = [result for result in results if not result.success]
    logger.info(
        "for_each_wave_completed",
        run_id=run_id,
        original_step_id=original_step.step_id,
        total_items=len(expanded_steps),
        executed_items=len(results),
        error_count=len(failed),
        # The codes alone: a failure's words may quote what the person wrote (ADR-317).
        error_codes=sorted({result.failure_code or "" for result in failed}),
        wave_id=wave_id,
    )
    return results


async def _run_in_turn(
    steps: Sequence[ExecutionStep],
    run: RunStep,
    wave_id: int,
    *,
    loop: ExecutionStep,
    exclusive: bool,
    clock: _PlanClock | None,
) -> list[StepResult]:
    """Run a loop's items one after the other, until one of them ends it.

    Args:
        steps: The items' steps.
        run: How each is run.
        wave_id: Current wave number.
        loop: The loop: the time it leaves between two items, and what a failure does.
        exclusive: The items hold in turn a resource two calls cannot share.
        clock: The time the plan has (an item it leaves unstarted is added in place),
            None for no bound.

    Returns:
        The results of those that ran. None starts after a failure of a loop that stops on
        one, nor after an item that asked the person while it holds the one resource: what
        they are shown must stay as it is. Once the plan's time is up, each is a failure.
    """
    results: list[StepResult] = []
    for step in steps:
        if clock is not None and clock.is_up:
            clock.unstarted.append(step.step_id)
            result = _out_of_time(step, wave_id)
        else:
            if results and loop.delay_between_items_ms > 0:
                await asyncio.sleep(loop.delay_between_items_ms / 1000.0)
            result = await _run_isolated(step, run, wave_id)
        results.append(result)
        if not result.success and loop.on_item_error == "stop":
            break
        if exclusive and result.draft_infos:
            break
    return results
