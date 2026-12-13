# ADR-062: Agent Initiative Phase + MCP Iterative Sub-Agent

## Status

Implemented — 2026-03-24 (Phase 1 + Phase 2)

Amended — 2026-07-02: the initiative prompt now receives pre-computed semantic
bridges (`<SemanticBridges>`, see [ADR-090](ADR-090-Semantic-Layer-Governance.md))
and the initiative node prefetches the response node's user-context injections
concurrently with its LLM evaluation
([ADR-091](ADR-091-Response-Context-Prefetch.md)).

Amended — 2026-11-08: the JEV gate in front of the evaluator (`initiative_utility`,
ADR-325) is retired; the evaluator runs on every eligible tool turn
([ADR-374](ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)).

Amended — 2026-11-08 (b): the evaluator's prompt gets back the enrichment role this ADR
gave it. The rewrite of 2026-09-15 had let it act only on an immediate operational friction
a person would be annoyed to miss, the weather only on a severe warning, and turned the
follow-up chips from always considered into exceptional; production then saw no action in
89 evaluations over seven days and a follow-up chip on 1 answer in 104, for about 8 € a
month. The evaluator again completes an answer with read-only checks in other domains
whenever a concrete anchor makes one plausibly useful: the weather of a route at its time,
the journey to an appointment asked with its start as the arrival time so the answer can
say when to leave, the calendar of a proposed day. It proposes its chips whether or not it
acts, and treats memory and interests as priorities, never as a prerequisite. What the
prompt publishes, the code keeps: the action budget is enforced (`_validate_read_only`,
rejection reason `over_cap`), and a contract test holds the journey rule to the route
tool's `arrival_time`. Measured before shipping on eleven fictional turns under the
production slot configuration (the previous prompt against this one, two draws): the
expected enrichment on 11 turns in 11 against 7, an action where none was due on 0 turns
in 10 for both, follow-up chips on every enriching turn against 2 in 11, and the
appointment's journey asked with its arrival time. Two corrections came out of it: the
suggestion and the motivation address the person informally in every language (without
French examples they switched between the familiar and the formal form), and an action
that names its tool in `name` is repaired before validation, since an action can only
name its tool (2 decisions in 50 were lost to that slip; production, acting rarely, had
seen none).

## Context

LIA uses a static planner that pre-generates all execution steps and parameters
before execution. This works well for explicit user requests but has two
limitations:

1. **No post-execution reaction**: The assistant cannot react to execution
   results. Example: fetching emails reveals a meeting proposal for Thursday,
   but the assistant cannot proactively check the user's calendar availability.

2. **MCP multi-step interaction**: Some MCP servers require sequential tool
   calls (e.g., Excalidraw: `read_me` first, then `create_view` with correct
   format). The planner pre-generates all parameters at once, producing
   incoherent results for complex tools.

## Decision

### 1. ReactSubAgentRunner (Phase 1 — Implemented)

A generic, reusable runner for LangGraph ReAct agents, factorizing the pattern
shared by `browser_task_tool` and the new `mcp_server_task_tool`:

- Loads LLM by configurable type (admin LLM Config panel)
- Loads and formats versioned prompt
- Creates `create_react_agent` with tools and parent store
- Executes with nested config (isolated thread, propagated callbacks)
- Collects registry items via extensible `registry_collector` hook

### 2. MCP ReAct Sub-Agent (Phase 1 — Implemented)

When an MCP server is configured with `iterative_mode=true`:

- Individual tools stay in ToolRegistry (for the ReAct agent)
- The catalogue shows a single `mcp_server_task_tool` (for the planner)
- The ReAct agent follows native MCP workflow: call `read_me`, understand
  the API, then execute tools iteratively
- `_MCPReActWrapper` converts `UnifiedToolOutput` to string for the ReAct
  LLM while accumulating registry items (MCP App HTML) for propagation

### 3. Initiative Phase (Phase 2 — Implemented)

A new LangGraph node between task execution and response synthesis:

- Evaluates execution results via a prompt-driven LLM call
- Decides if read-only complementary actions would enrich the response
- Uses memory + interests for user-aware decisions
- Structural pre-filter: only triggers if adjacent read-only tools exist
- Can suggest write actions without executing them

## Architecture

```
Phase 1 (MCP ReAct):
  Planner → mcp_server_task_tool → ReactSubAgentRunner
    → ReAct agent: read_me → create_view → result
    → _MCPReActWrapper captures MCP App registry items
    → Propagated to response via UnifiedToolOutput.registry_updates

Phase 2 (Initiative):
  task_orchestrator → initiative_node → response
    ↑ loop (max 1-2 iterations)
```

## Files Changed (Phase 1)

### New
- `src/domains/agents/tools/react_runner.py` — ReactSubAgentRunner
- `src/domains/agents/tools/mcp_react_tools.py` — _MCPReActWrapper + mcp_server_task_tool
- `src/domains/agents/prompts/v1/mcp_react_agent_prompt.txt`
- `tests/unit/domains/agents/tools/test_react_runner.py`
- `tests/unit/domains/agents/tools/test_mcp_react_tools.py`

### Modified
- `src/core/constants.py` — ADR-062 constants
- `src/core/config/agents.py` — initiative_enabled, mcp_react_enabled settings
- `src/infrastructure/llm/factory.py` — LLMType: initiative, mcp_react_agent
- `src/domains/llm_config/constants.py` — Registry + Defaults
- `src/infrastructure/mcp/schemas.py` — MCPServerConfig.iterative_mode
- `src/infrastructure/mcp/registration.py` — Iterative mode registration
- `src/infrastructure/mcp/tool_adapter.py` — Removed _prepare_excalidraw
- `src/infrastructure/mcp/excalidraw/overrides.py` — Removed SPATIAL_SUFFIX
- `src/domains/agents/tools/browser_tools.py` — Refactored to ReactSubAgentRunner
- `src/domains/agents/tools/tool_registry.py` — _import_tool_modules for mcp_react
- `src/domains/agents/services/smart_planner_service.py` — Filter reference_content
- `src/domains/agents/prompts/prompt_loader.py` — PromptName additions
- `src/infrastructure/observability/metrics_agents.py` — MCP ReAct metrics

### Deleted
- `src/infrastructure/mcp/excalidraw/iterative_builder.py`

## Consequences

- MCP servers can opt into iterative mode for multi-step interactions
- Excalidraw diagrams are generated correctly (agent reads docs first)
- ReactSubAgentRunner is reusable for any future ReAct sub-agent
- Feature flags default to `false` — zero impact when disabled
- Browser task tool refactored with zero functional change
- No new database tables, migrations, or API endpoints

## Post-Implementation Fix (v1.11.1)

**Bug**: `initiative_iteration` was not reset between conversation turns. Since LangGraph state is checkpointed to PostgreSQL, after the first turn the counter persisted at `max_iterations`, causing the initiative node to be skipped on all subsequent turns. **Fix**: Added per-turn reset of `initiative_iteration`, `initiative_results`, `initiative_skipped_reason`, and `initiative_suggestion` in `router_node_v3`'s state clearing block (same pattern as `planner_iteration`).

## Amendment: Initiative Skip After HITL Resolution (v1.14.5)

When a HITL (Human-in-the-Loop) interaction has just been resolved, the initiative node now short-circuits immediately instead of making a full LLM evaluation call.

**Problem**: After a user approves or refuses a HITL interaction (e.g., confirming a destructive action, accepting a draft, or disambiguating an entity), the flow re-enters the initiative node. The LLM call to evaluate post-execution enrichment opportunities is wasted in this context — the user has already made an explicit decision and expects the response, not additional proactive actions. This added ~8 seconds of unnecessary latency per HITL resolution.

**Solution**: At step 1b of the initiative node (after the feature flag check, before the iteration budget check), a new guard checks for the presence of any HITL resolution state key:

- `draft_action_result` — user accepted/refused a draft
- `entity_disambiguation_result` — user selected a disambiguated entity
- `tool_confirmation_result` — user confirmed/refused a destructive tool call

If any of these keys is present in state, the node returns immediately with `initiative_skipped_reason: "hitl_just_resolved"`, bypassing the LLM evaluation entirely.

**Why this is reliable**: These state keys are set by `hitl_dispatch_node` when routing the user's HITL response back into the graph, and cleared by `response_node` after the final response is synthesized. Their presence in state at the initiative node therefore reliably indicates that the current graph traversal originates from a HITL resolution, not from a fresh user message or a task orchestrator completion.

### Amendment 2026-04-08: Initiative Eligibility & Cross-Domain Only

**Changes:**

1. **`initiative_eligible` field on ToolManifest** — New `bool | None` field replacing the `is_read_only_tool()` heuristic. Allows per-tool opt-out from initiative phase. Auto-determined from tool category when `None` (search/readonly = eligible, system = not eligible). ~30 manifests annotated with `initiative_eligible=False` (web search, browser, context, structural listing tools).

2. **`is_initiative_eligible()` function** — New function in `catalogue.py` that checks `manifest.initiative_eligible` first (explicit override), then falls back to category-based default. Replaces `is_read_only_tool()` for initiative tool selection.

3. **Cross-domain only filtering** — Initiative node now excludes already-executed domains from adjacent tool search (`target_domains -= executed_set`). The initiative's purpose is to check OTHER domains for implications — re-checking executed domains wastes tokens and produces low-value actions since data is already in `execution_summary`.

4. **Turn ID filtering** — `_format_execution_summary()` now filters `agent_results` by `current_turn_id` to prevent stale data from previous turns leaking into the initiative prompt.

5. **Compact tool format** — Initiative tool formatting uses one-line-per-tool with inline params (~70% token reduction vs full parameter format). Non-obvious parameters keep descriptions; obvious ones listed by name only.

**Files changed:** `initiative_node.py`, `catalogue.py`, all `catalogue_manifests.py` files.

### Amendment 2026-04-08: User MCP ReAct Iterative Mode

**Problem**: `iterative_mode` was only implemented for admin MCP servers (registered at startup via `registration.py`). User MCP servers had the `iterative_mode` field in the database and the UI toggle, but the flag was never read at execution time — tools were always registered individually.

**Solution**: Extended the iterative mode support to user MCP servers via `setup_user_mcp_tools()` in `user_context.py`:

1. **Detection**: `react_enabled and server.iterative_mode` checked per server during per-request setup.
2. **Registration**: Individual tools stored in `ctx.tool_instances` (for ReAct agent), single `mcp_user_{id_prefix}_task` task tool + manifest exposed to planner.
3. **Execution**: New `mcp_user_server_task_tool()` delegates to shared `_run_mcp_react_task()`.
4. **Reference content**: Skipped in planner prompt for user MCP iterative servers (tracked via `ctx.iterative_servers`).

**Refactoring**: Extracted shared `build_mcp_react_task_manifest()` factory and `_run_mcp_react_task()` helper to eliminate duplication between admin and user paths. Centralized `MCP_DISPLAY_EMOJI` and `MCP_ITERATIVE_TASK_SUFFIX` constants.

**Bug fix**: `_server_to_response()` in user MCP router was missing `iterative_mode` in the response, always returning `False`.

**Error recovery**: `_MCPReActWrapper._arun()` now catches all exceptions (including `ExceptionGroup` from anyio/MCP SDK) and returns error strings to the ReAct agent. Previously, MCP tool errors crashed the entire ReAct loop. The agent can now reason about errors and retry with corrected parameters.

**MCP App dedicated LLM**: New LLM type `mcp_app_react_agent` (renamed from dead code `mcp_excalidraw`) auto-selected for MCP servers with interactive widgets (`app_resource_uri`). Detection via `_has_mcp_app_tools()`. Defaults to Opus for complex workflows; regular MCP servers use `mcp_react_agent`. Removed ~80 lines of dead `mcp_excalidraw_llm_*` settings and 8 unused constants.

**Files changed:** `mcp_react_tools.py`, `user_context.py`, `context.py`, `registration.py`, `smart_planner_service.py`, `constants.py`, `router.py`, `config/mcp.py`, `llm_config/constants.py`, `llm/factory.py`.

### Amendment 2026-04-08: MCP ReAct Step Timeout & Registry Protection (v1.15.1)

**Problem 1 — Step timeout**: The parallel executor step timeout for MCP iterative tools defaulted to 60s (either from the planner LLM or from the ExecutionStep default). The legacy `EXCALIDRAW_CREATE_VIEW_NORMALIZED` override in `smart_planner_service.py` only matched the old `mcp_excalidraw_create_view` tool name, not the new `mcp_excalidraw_task` iterative tool. Multi-iteration Opus ReAct agents (read_me + create_view) require ~55-90s, causing systematic `CancelledError` timeouts.

**Solution 1**: Replaced the tool-name-specific override with a generic suffix match: any tool ending with `MCP_ITERATIVE_TASK_SUFFIX` (`"_task"`) gets `max(planner_timeout, mcp_react_step_timeout_seconds)` with a default of 120s. Uses `max()` to ensure the floor is respected even when the planner LLM specifies a lower timeout.

**Problem 2 — Registry filtering**: In `response_node`, the intelligent filtering (`filter_registry_by_relevant_ids()`) dropped MCP App registry items (`type=MCP_APP`) because the response LLM's `<relevant_ids>` tag only referenced search result IDs, not interactive widget IDs. Only initiative-protected items were re-injected after filtering.

**Solution 2**: Extended the protection mechanism to cover items of type `MCP_APP` and `DRAFT` (interactive widgets and HITL confirmation flows). These items are extracted before filtering and unconditionally re-injected after, alongside initiative-protected items. Handles both dict (serialized) and Pydantic RegistryItem object formats.

**Files changed:** `response_node.py`, `smart_planner_service.py`, `llm_config/constants.py`.

### Amendment 2026-05-21: ReAct Nominal-Path Entry (ADR-070 parity)

The Initiative node had two entry points in ReAct mode, but only one was useful:

- **Draft path (incidental)** — `react_execute_tools → draft_critique → initiative` already routed through `initiative_node`, but only when a mutation tool prepared a draft.
- **Nominal path (new)** — `react_finalize → response` bypassed Initiative entirely, so a normal autonomous ReAct answer never received proactive cross-domain enrichment.

The nominal path now optionally routes through Initiative via a new conditional edge `route_from_react_finalize`, gated by `INITIATIVE_REACT_ENABLED` (default `false`, ship dark). The node is **reused almost as-is** — in ReAct its pre-filter reads the same `query_intelligence.domains` (populated by the router), its execution summary reads `current_turn_registry` (populated by `react_execute_tools`), and the per-request tool manifests come from the same ContextVar as the pipeline.

One robustness fix was required: `_format_execution_summary` only handled registry items in `dict` form (their shape in the pipeline after a PostgreSQL checkpoint round-trip), but in ReAct the registry is built in-memory by `react_execute_tools` and the items are live Pydantic `RegistryItem` objects. The function skipped them all (`isinstance(item, dict)` guard), so the summary collapsed to `"No execution results."` and the LLM declined to act (observed live on "mes deux prochains rdv": `should_act=false`, *"sans détails sur les rendez-vous"*). It now normalizes both shapes (mirroring `react_tool_wrapper` and `generate_data_for_filtering`).

Two ReAct-specific adaptations live outside the node:

1. `route_from_initiative` short-circuits to `response` when `execution_mode == "react"` (no orchestrator loop to re-evaluate against — exactly one enrichment pass).
2. `response_node` merges the ReAct answer (`{turn}:react_agent`) with the Initiative entry (`{turn}:initiative`) via `merge_react_synthesis_result` (`orchestration/tool_data_projection.py`) instead of the previous `if not agent_results` gate, which would otherwise have dropped the answer once Initiative wrote its results first.

Findings are woven into the reply via a ReAct-only `<ProactiveFindings>` directive (the data already reaches the response LLM through `data_for_filtering`); the suggestion uses the existing `<InitiativeSuggestion>` injection.

**Files changed:** `routing.py`, `graph.py`, `response_node.py`, `initiative_node.py`, `core/constants.py`, `core/config/agents.py`. See ADR-070 Amendment (2026-05-21).

### Amendment 2026-12-07: The evaluator reads each card by its meaning, and a tool by what it is for

The node worked, but only on a large model. Tested before any change, on a bench of 18 turns with their expected decision (10 to act on, 7 to leave alone, 1 either way), through the node's own structured-output door, on five light models and the large one in use (the bench lives outside the repository).

**Root cause, upstream of any model.** `_format_execution_summary` kept a card's first eight raw payload fields, skipped nested objects and cut every text at 150 characters. A Google event's own fields (`recurringEventId`, `transparency`, `visibility`…) pushed the place and the time the reader appends past the cut; a meeting's end was a skipped object; the date a mail proposes came after its greeting. Even the large model then checked the calendar of the day the mail was RECEIVED.

**Decision.**

1. A card whose producer declares its fields (`meta.tool_name`, `available_manifest`) is read by them (`initiative_prompt_parts.card_fields_by_meaning`): every typed output it holds, nested values included, a value another field already says once (an alias; a long text another holds whole, as a mail's snippet in its body — `INITIATIVE_SUMMARY_CONTAINED_MIN_CHARS`), a text bounded by its kind (`INITIATIVE_SUMMARY_LONG_TEXT_MAX_CHARS` for a mail's body, the label bound otherwise), a list bounded and counted (`INITIATIVE_SUMMARY_LIST_MAX_ITEMS`). The meaning never says LESS than before: it replaces the raw fields only when it says what the card is (a title, a body, a name) or holds at least as many fields — 17 producers declare a single identifier (news, SMS, films and series, reminders, mailbox drafts) and keep their raw fields, as does a card no producer declares (a dynamic MCP card), byte for byte.
2. A tool is said by its first sentence. Every parameter is listed; one anchored on a time or carrying a role keeps its words (« for routes to calendar events, the event's start »), as do the few whose name says too little. The whole descriptions were half the prompt (about 19,000 characters after a calendar turn).

**Measured** (decisions right, every trial):

| | Former node | This node |
|---|---|---|
| qwen4-35b-a3b, claude-haiku-5-5, gpt-6-luna | 91 % (hard turns 68 %) | 97 % (two trials), 99 % on the bench variant |
| deepseek-flash | 74 % (a quarter of its calls refused: [ADR-100](ADR-100-Structured-Output-Prompt-Conflict-Guard.md), amendment 2026-12-07) | 100 % |
| qwen4-max (large) | 94 % (hard turns 75 %) | — |

Input tokens fell from about 8,500 to 5,300 a call. A third variant was tested and not retained: ready-made actions computed by the ontology's admission rule ([ADR-335](ADR-335-Canonical-Semantic-Proofs-And-Constructible-Dependencies.md)) were exact on times and pairings but made models act on a vague place (a room's name): the rule says what may feed a parameter, not which one (a destination or an origin, a start or an end).

**Limits.** A synthetic corpus of 18 turns whose oracle was written before the runs (two over-strict expectations relaxed, and said); two trials per model, a run varying by about six points; the decision alone is measured, not the checks' results nor the final answer. Tests: `test_initiative_meaning_rendering.py`, `test_initiative_prompt_parts.py`.
