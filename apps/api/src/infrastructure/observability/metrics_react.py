"""Prometheus metrics for the ReAct execution loop (ADR-070).

Split out of ``metrics_agents.py``: that module reached its frozen size cap, and
a logical file never grows — it gets a cohesive module extracted instead. These
counters share one subject, the ReAct loop and the guards that bound it, so they
form that cohesive unit rather than an overflow bucket.
"""

from prometheus_client import Counter, Gauge, Histogram

react_agent_duration_seconds = Histogram(
    "react_agent_duration_seconds",
    "ReAct agent REASONING duration: the seconds charged by react_call_model, "
    "which is what the compute budget bounds. It excludes tool execution time "
    "(see agent_tool_duration_seconds) and, by ADR-170's design, the wall clock "
    "a user spends on a HITL approval. Reading it as the turn's total is how a "
    "delegated sub-agent loop came to be invisible in the dashboards (ADR-256)",
    buckets=[1, 2, 5, 10, 30, 60, 120],
)

react_agent_executions_total = Counter(
    "react_agent_executions_total",
    "Total ReAct agent node executions",
    ["status"],  # success, empty, draft (draft-confirmation handoff), error, timeout
)

react_agent_hitl_interrupts_total = Counter(
    "react_agent_hitl_interrupts_total",
    "HITL interrupts triggered in ReAct mode",
    ["tool_name", "decision"],  # decision: approve, reject
)

react_agent_iterations = Histogram(
    "react_agent_iterations",
    "ReAct agent iteration count distribution",
    buckets=[1, 2, 3, 5, 8, 10, 15],
)

react_tool_result_truncated_total = Counter(
    "react_tool_result_truncated_total",
    "Tool results the ReAct projection had to cut at an item boundary (ADR-286). "
    "A steady rate on one tool means the budget is too small for that "
    "deployment's data, or that the tool returns items too large for any budget "
    "— opposite fixes, which is why the tool is a label. Its NAME comes from the "
    "bound catalogue, so its cardinality is bounded (the same choice "
    "react_agent_tools_called_total made)",
    ["tool_name"],
)

react_output_truncated_total = Counter(
    "react_output_truncated_total",
    "ReAct model calls the provider cut at their output budget (ADR-275, amended). "
    "The cut text is refused — never written to the thread, never served — and "
    "the turn ends on what the tools returned. Any non-zero rate deserves a look: "
    "on 2026-09-25 one such output, then kept in the thread, was copied by the "
    "model into later turns of the account (seven routines the next morning) "
    "until the conversation was reset",
)

react_output_refused_total = Counter(
    "react_output_refused_total",
    "ReAct model calls the provider declined to answer (ADR-310 amendment "
    "2026-12-22), by the reason it gives (output_refusal.REFUSAL_REASONS). The reply "
    "is written nowhere and the turn ends on what the tools returned. "
    "``reasoning_extraction`` means a prompt of the loop asks for the model's "
    "reasoning; any other reason is about what the person asked",
    ["reason"],
)

python_sandbox_egress_runs_total = Counter(
    "python_sandbox_egress_runs_total",
    "Network sandbox runs by outcome (ADR-298): allowed (published to the proxy "
    "and run), asked (an unknown host put to the person), refused (invalid or "
    "unpermitted hosts under the strict policy), proxy_unavailable (the run was "
    "refused because the egress proxy could not serve it — the operator's "
    "signal, since the tool then fails closed in silence for the model)",
    ["outcome"],
)

python_sandbox_egress_grants_total = Counter(
    "python_sandbox_egress_grants_total",
    "Answers to the sandbox egress question (ADR-298): with_data, without_data, "
    "refused, one_shot (allowed for this run only because the account's grant "
    "cap is reached)",
    ["decision"],
)

python_sandbox_egress_enabled = Gauge(
    "lia_python_sandbox_egress_enabled",
    "1 when this deployment offers network sandbox runs (ADR-298). Gates the "
    "SandboxEgressProxyDown alert: without the skill-sandbox overlay the proxy "
    "does not exist and its absence is not an incident",
    multiprocess_mode="max",
)

react_agent_tools_called_total = Counter(
    "react_agent_tools_called_total",
    "Tools called by ReAct agent",
    ["tool_name"],
)

# Lot D (2026-09): the loop's iteration count and duration were measured; the
# thing that actually grows — the prompt DELIVERED to the model at each
# iteration — was not. Measured 2026-09-02 with the production windowing:
# 2.3k tokens delivered at iteration 1, 112k at iteration 90 (quadratic
# cumulative growth). These two histograms are the "delivered context" level
# of the working-memory ladder; prefix caching amortises the COST but not the
# window pressure nor the attention dilution they expose.
react_delivered_context_tokens = Histogram(
    "react_delivered_context_tokens",
    "Prompt size (tokens) delivered to the model per ReAct iteration, " "system blocks included",
    buckets=[1_000, 2_000, 5_000, 10_000, 20_000, 40_000, 80_000, 120_000, 200_000],
)

react_context_window_utilization = Histogram(
    "react_context_window_utilization",
    "Delivered ReAct prompt as a fraction of the effective model context "
    "window (llm_models catalogue, ADR-244)",
    buckets=[0.05, 0.10, 0.25, 0.50, 0.70, 0.85, 0.95, 1.0],
)

react_repeated_calls_total = Counter(
    "react_repeated_calls_total",
    "Identical ReAct tool calls (same name AND arguments) refused within a turn. "
    "A non-zero rate on one tool means the model cannot make progress with it — "
    "usually a description or a schema that does not say what it actually needs",
    ["tool_name", "verdict"],  # verdict: block | terminal
)

react_tool_selector_capped_total = Counter(
    "react_tool_selector_capped_total",
    "Turns where the resolved tool count exceeded react_agent_max_tools and "
    "tools had to be dropped. Up to 896 tools can resolve against a cap of 100 "
    "(96 native plus 20 MCP servers of 40 tools), and the selector keeps the "
    "detected domains' tools first — but a non-zero rate means this deployment "
    "is losing capabilities the model can no longer see (ADR-256)",
)

react_cross_turn_cache_fallback_total = Counter(
    "react_cross_turn_cache_fallback_total",
    "Frequent-exchange turns that could not bind every tool and kept the relevance "
    "selection: `model` (more tools than the model's measured ceiling, ADR-404), "
    "`cap` (more than react_agent_max_tools) or `window` (the schemas exceed the "
    "allowed share of the slot's context window). A model that defers tool loading "
    "never falls back. A steady rate means frequent exchanges buy nothing on those "
    "turns (ADR-308)",
    ["reason"],
)

react_tool_binding_total = Counter(
    "react_tool_binding_total",
    "ReAct turns by how they offered their tools: `relevance` (the tools a question "
    "needs, ADR-293), `every` (every tool bound eagerly, frequent exchanges, ADR-308) "
    "or `deferred` (every tool declared, loaded on demand by a model whose vendor "
    "defers tool loading, ADR-404)",
    ["shape"],
)

react_recovery_turns_total = Counter(
    "react_recovery_turns_total",
    "ReAct turns that took at least one recovery pass (ADR-310), by what the passes "
    "achieved: `resolved` (the final answer declares no gap), `partial` (fewer gaps "
    "than first declared), `still_unresolved`, `cut` (a budget ended the loop during "
    "the pass). A high `still_unresolved` share means the ladder finds no source for "
    "those facts; a rising total, that the tools serve less.",
    ["outcome"],
)

react_tools_bound = Histogram(
    "react_tools_bound",
    "Tools actually bound to the ReAct loop for a turn, AFTER the relevance "
    "selection (detected domains, family coverage, semantic top-K — ADR-293) and the "
    "cap. Read against react_tools_resolved: the gap is what relevance spared",
    # Up to the cap's ceiling: with REACT_CROSS_TURN_CACHE_ENABLED a whole
    # catalogue is bound, and the cap may reach 400 (ADR-308).
    buckets=[10, 25, 40, 50, 60, 75, 90, 100, 150, 250, 400],
)

react_bound_tool_tokens = Histogram(
    "react_bound_tool_tokens",
    "Tokens the bound tool schemas add to EVERY model call of a ReAct turn. "
    "Measured 2026-09-17: 26 155 for 80 tools, 95 % of the first call's prompt "
    "— the part the delivered-context histogram never counted (ADR-293)",
    # 400 bound tools weigh about 140 000 tokens at the 354 per schema measured
    # on production's catalogue (ADR-308).
    buckets=[2000, 5000, 10000, 15000, 20000, 30000, 45000, 60000, 100000, 150000, 200000],
)

react_tools_resolved = Histogram(
    "react_tools_resolved",
    "Tools resolved for a ReAct turn BEFORE the max_tools cap is applied. The "
    "cap counter only fires once capabilities are already lost; this "
    "distribution is what shows a deployment creeping towards its ceiling",
    buckets=[10, 25, 50, 75, 90, 100, 150, 250, 500],
)

react_unknown_tool_calls_total = Counter(
    "react_unknown_tool_calls_total",
    "Tool calls the loop could not resolve to a bound tool. `not_selected` "
    "means the tool exists in the catalogue but was not bound to this turn — "
    "the cap or the per-request filtering dropped it, so the cap is too low. "
    "`unknown` means no tool of that name exists at all: the model invented it, "
    "so the catalogue is presented badly. The two need opposite fixes, which is "
    "why one counter would have been useless. The tool NAME is deliberately not "
    "a label — it comes from a model, so its cardinality is unbounded; it "
    "travels in the log event instead (ADR-256)",
    ["reason"],  # not_selected | unknown
)
