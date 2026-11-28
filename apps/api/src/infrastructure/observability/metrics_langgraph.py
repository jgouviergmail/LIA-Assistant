"""
Prometheus metrics for LangGraph framework-level observability.

Implements comprehensive LangGraph-specific metrics beyond node-level tracking:
- Graph execution lifecycle (start, completion, errors)
- Node transitions and conditional routing decisions
- State management (updates, payload sizes)
- SubGraph invocations (browser_agent)
- Streaming event distribution

Complements existing metrics_agents.py (node-level) with framework-level insights.

Phase: PHASE 2.5 - LangGraph Observability
Created: 2025-11-22
"""

from prometheus_client import Counter, Histogram

# ============================================================================
# GRAPH EXECUTION METRICS
# ============================================================================

langgraph_graph_executions_total = Counter(
    "langgraph_graph_executions_total",
    "Total graph executions (conversations)",
    ["status"],  # status: success/error/interrupted
    # Track graph-level execution outcomes
    # Different from agent_node_executions_total (node-level)
)

langgraph_graph_duration_seconds = Histogram(
    "langgraph_graph_duration_seconds",
    "End-to-end graph execution duration (from entry to END)",
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 60.0, 120.0],
    # Optimized for full conversation latency
    # Includes router + planner + agents + response
    # P50: ~2-5s simple queries, P95: ~10-30s complex multi-agent
)

langgraph_graph_errors_total = Counter(
    "langgraph_graph_errors_total",
    "Graph-level errors (unhandled exceptions)",
    ["error_type"],  # GraphRecursionError, GraphInterrupt, StateValidationError, etc.
    # Track framework-level failures
    # Different from agent_node_executions_total{status="error"} (node-level)
)

langgraph_stage_duration_seconds = Histogram(
    "langgraph_stage_duration_seconds",
    "Wall-clock duration of each graph stage (node) segmented by execution mode "
    "and turn kind, measured between consecutive 'updates' stream events at the "
    "SSE chokepoint — includes checkpoint writes and inter-node overhead, unlike "
    "agent_node_duration_seconds which times the node body only",
    ["stage", "execution_mode", "turn_kind"],
    # stage: node name (compaction/router/planner/.../react_call_model/response)
    # execution_mode: pipeline | react (ADR-070)
    # turn_kind: conversation | action | hitl_resume | unknown
    # Latency lot (2026-07): this is the "where do the seconds go" histogram —
    # upper range sized for the RPi5 production reality (TTFT 16-57s).
    buckets=[0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 60.0, 120.0],
)

# ============================================================================
# NODE TRANSITION METRICS
# ============================================================================

langgraph_node_transitions_total = Counter(
    "langgraph_node_transitions_total",
    "Node transitions (edges traversed)",
    ["from_node", "to_node"],
    # Track graph flow: router → planner → task_orchestrator → response
    # Useful for identifying common paths and bottlenecks
    # Cardinality: ~20 node pairs (manageable)
)

langgraph_conditional_edges_total = Counter(
    "langgraph_conditional_edges_total",
    "Conditional edge routing decisions",
    ["edge_name", "decision"],
    # edge_name: route_from_router, route_from_planner, route_from_orchestrator
    # decision: planner/response/task_orchestrator/browser_agent
    # Track routing logic: high confidence vs fallbacks
)

# ADR-390: the engine the router settles for a planned turn, by what was asked
# (pipeline | react | auto | other) and why (EngineReason, a closed vocabulary).
execution_mode_resolutions_total = Counter(
    "execution_mode_resolutions_total",
    "Engines settled for planned turns, by requested mode and reason",
    ["requested", "engine", "reason"],
)

# ============================================================================
# STATE MANAGEMENT METRICS
# ============================================================================

langgraph_state_updates_total = Counter(
    "langgraph_state_updates_total",
    "State modifications by node",
    ["node_name", "key"],
    # key: messages/routing_history/agent_results/execution_plan
    # Track which nodes modify which state keys
    # Useful for debugging state pollution
)

response_answer_not_produced_total = Counter(
    "response_answer_not_produced_total",
    "Turns whose answering model gave no answer, by why",
    ["reason"],
)
"""A turn whose answering model gave no answer, said instead (ADR-303 amendment 2026-11-24).

``reason`` is the provider's refusal (``output_refusal.REFUSAL_REASONS``: its
category when the vendor names one), ``empty`` for a reply with no text, or the
response node's own ``timeout`` or ``error``. Each one is said to the person in
their language and read by a routine as a failure. Zero is the healthy value; a
refusal category that keeps returning names what to fix.
"""

langgraph_history_repairs_total = Counter(
    "langgraph_history_repairs_total",
    "Checkpointed messages repaired because a provider would refuse the history they are in",
    ["shape", "action"],
)
"""Repairs applied to a poisoned conversation history, counted per MESSAGE.

One increment is one message made valid again, not one dead call: a message
carrying three unanswered calls is one repair. Counting calls would let a
single pathological turn dwarf the rate that matters — how often a history
reaches a provider broken.

``shape`` says WHAT poisoned the message — an unanswered call in ``tool_calls``
(the parsed list) or in a ``call_block`` (a typed block inside list-shaped
content, the Responses API / Anthropic form), or a ``reasoning_scratchpad``: a
loop answer carrying the model's reasoning as visible ``<thought>`` text, which
Claude refuses to read back (``reasoning_extraction``, ADR-310 amendment
2026-11-24), or an ``empty_answer``: an assistant turn no model wrote — no text,
no call — kept from before the response node said why instead (ADR-303
amendment 2026-11-24). ``action`` says what it cost: ``replacement`` kept the
message minus what poisoned it, ``removal`` dropped a message that had nothing
left to say.

A ``reasoning_scratchpad`` rate that does not fall to zero after a deploy means a
writer still leaves the loop's reasoning in the thread: the loop's exit removes it,
the turn start only mends what an earlier version left.

A steady ``call_block`` rate means turns keep ending with work in flight —
a budget too tight, not a bug. A spike after a deploy means a history shape
changed under us: on 2026-09-02 that exact condition ran unseen for hours
because the only trace was a log line no panel reads.
"""


langgraph_state_size_bytes = Histogram(
    "langgraph_state_size_bytes",
    "State payload size after node execution",
    ["node_name"],
    buckets=[1000, 5000, 10000, 50000, 100000, 500000, 1000000, 5000000],
    # Track state growth: router adds routing_history, planner adds execution_plan
    # Alert if state >1MB (checkpoint save performance degradation)
)

# ============================================================================
# SUBGRAPH INVOCATION METRICS
# ============================================================================

langgraph_subgraph_invocations_total = Counter(
    "langgraph_subgraph_invocations_total",
    "SubGraph invocations (browser_agent)",
    ["agent_name", "status"],  # agent_name: browser_agent, status: success/error
    # Track specialized agent usage
    # Different from agent_node_executions_total (includes non-subgraph nodes like router)
)

langgraph_subgraph_duration_seconds = Histogram(
    "langgraph_subgraph_duration_seconds",
    "SubGraph execution duration (ReAct loop)",
    ["agent_name"],
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 60.0],
    # Optimized for agent ReAct loops
)

langgraph_subgraph_tool_calls_total = Counter(
    "langgraph_subgraph_tool_calls_total",
    "Tool calls within subgraphs (ReAct loop iterations)",
    ["agent_name", "tool_name"],
    # agent_name: browser_agent
    # Track ReAct loop behavior: average iterations before success
)

# ============================================================================
# STREAMING EVENT METRICS (SSE)
# ============================================================================

langgraph_streaming_chunks_total = Counter(
    "langgraph_streaming_chunks_total",
    "SSE streaming chunks emitted to client",
    ["event_type"],
    # event_type: STREAM_START/STREAM_TOKEN/STREAM_COMPLETE/STREAM_ERROR/STREAM_INTERRUPT
    # Track streaming lifecycle
    # Complement sse_streaming_duration_seconds (total duration)
)

langgraph_streaming_events_total = Counter(
    "langgraph_streaming_events_total",
    "LangGraph streaming events (astream_events)",
    ["event_name"],
    # event_name: on_chain_start/on_chain_end/on_llm_start/on_llm_stream/on_llm_end/on_tool_start/on_tool_end
    # Track LangChain event distribution
    # Useful for debugging streaming pipeline
)

llm_reasoning_stream_double_call_total = Counter(
    "llm_reasoning_stream_double_call_total",
    "Buffered structured-output reasoning streams that yielded no terminal "
    "output and forced a SECOND full LLM call (silent double cost). The "
    "(provider, model, path) combination is negative-cached after the first "
    "occurrence, so this should fire at most once per combination per worker.",
    ["provider", "model", "path"],
    # path: native_structured / json_mode
    # Alert if >0: a provider/model/path combination buffers astream_events —
    # live reasoning should be disabled for it (the cache does so automatically)
)

# ============================================================================
# GRAPH RECURSION & INTERRUPTS
# ============================================================================

langgraph_graph_recursion_limit_exceeded_total = Counter(
    "langgraph_graph_recursion_limit_exceeded_total",
    "Graph executions that exceeded recursion limit",
    ["max_recursion_limit"],
    # Track infinite loop detection
    # max_recursion_limit: typically 25-50 (configured in service.py)
    # Alert if >0: indicates graph design issue or malicious input
)

langgraph_graph_interrupts_total = Counter(
    "langgraph_graph_interrupts_total",
    "Graph interrupts (HITL approval gates)",
    ["interrupt_type"],
    # interrupt_type: plan_approval/tool_approval
    # Track HITL intervention points
)


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================


def extract_node_name_from_config(config: dict) -> str:
    """
    Extract node_name from LangGraph RunnableConfig.

    Args:
        config: RunnableConfig dict with metadata

    Returns:
        node_name or "unknown"

    Example:
        >>> config = {"configurable": {"node_name": "router"}}
        >>> extract_node_name_from_config(config)
        'router'
    """
    configurable = config.get("configurable", {})
    node_name = configurable.get("node_name", "unknown")
    # Type narrowing: ensure we always return str
    return str(node_name) if node_name != "unknown" else "unknown"


def calculate_state_size(state: dict) -> int:
    """
    Calculate approximate state size in bytes.

    Uses JSON serialization length as proxy for state size.
    Not exact (doesn't include Python object overhead) but consistent for tracking growth.

    Args:
        state: LangGraph MessagesState dict

    Returns:
        Approximate size in bytes

    Example:
        >>> state = {"messages": [HumanMessage(content="test")]}
        >>> size = calculate_state_size(state)
        >>> size > 0
        True
    """
    import json

    try:
        # Convert state to JSON (approximation)
        # MessagesState contains BaseMessage objects which aren't JSON serializable directly
        # We use str() as fallback for non-serializable objects
        json_str = json.dumps(state, default=str)
        return len(json_str.encode("utf-8"))
    except Exception:
        # Fallback: rough estimate based on dict keys
        return sum(len(str(k)) + len(str(v)) for k, v in state.items())
