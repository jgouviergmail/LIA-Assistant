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

Amended — 2026-12-26: the follow-up chips and their motivation leave the evaluation's
blocking call for a call beside the answer; the answer starts 2.0 s earlier at the median.
A ReAct loop for the node was measured against and not retained. See the amendment at the end.

Amended — 2026-12-26 (b): both prompts are judged on the production slot's model. The
decision reasons from what the person will need next and its suggestion asks for an act,
never offers work (right decisions 85 % → 99 %), puts what must be ready before the weather
and reaches a departure before it (80 % → 91 %; on held-out situations 81 % → 89 %, at 0.9 s
more a one-check decision); a chip never creates what the results do not name (22 such chips → 5
in forty turns); a source no provider serves is never checked, and a suggestion whose act needs
one is withheld. See the amendment (b) at the end.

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

### Amendment 2026-12-26: The chips are written beside the answer

The owner asked for the node to bring all its value while adding as little wait as possible,
without losing quality, and asked whether it should become a ReAct loop.

**What production showed** (thirty days, read-only). The node runs on 316 turns: 157 the
person typed, 159 of five routines on two accounts. On the typed turns it acts on 27 % (the
calendar, a route, the weather; two checks at most), and delays the answer by 3.8 to 4.1 s at
the median when it does not act, 7.5 to 8.2 s when it does; its one call takes 5 s at the
median under the slot's present configuration and writes about 900 tokens. The answer's own
call that follows lasts at least 3.1 s even at its tenth percentile. The chips and their
motivation are drawn under the answer from the stream's extras (`pop_turn_extras`): nothing the
answer writes reads them, the suggestion alone enters its prompt.

**Decision.** The evaluation's blocking call decides, plans its read-only checks and writes the
suggestion; the chips and their motivation are written by a second call on the same slot
(`services/streaming/followup_call.py`, `initiative_followups_prompt.txt`, the rules moved word
for word), started as soon as the decision is known and told the checks under way, so that it
runs beside the checks and the answer:

1. The stream settles it once the answer ended, after signalling the voice (a spoken last
   sentence never waits for it) and before it pops the run's extras, waiting at most
   `INITIATIVE_FOLLOWUPS_AWAIT_SECONDS` (2 s). A late call is cancelled, awaited and counted.
2. The turn's `FollowupScope`, entered after the tracker in the stream's scope, closes any call
   left on every other exit (failure, cancellation, interruption) before the tracker files.
3. The call is filed with the turn through its own `TokenTrackingCallback` (`current_tracker`),
   never through the graph's callbacks: the node that started it has ended, and the graph's
   stream may have ended with it. It answers to the account's ceilings (`user_id`).
4. Each call ends with one outcome, `initiative_followup_calls_total{outcome}` (rendered,
   empty, late, failed, discarded), read by dashboard 13: what a late or discarded call cost is
   a count there, never a zero row in a ledger. The provenance rule is unchanged: a motivation
   stands only beside chips or the suggestion.

The decision schema loses `followup_suggestions` and `motivation`; the state key
`initiative_followups`, written and read by nobody but the debug panel's index, is gone.

**Measured before any code** (dev instance, production's slot configuration, four fictional
turns, six alternated pairs each, about 0.1 €, outside the ledgers): the blocking call took
5.96 → 4.13 s on mails, 8.06 → 6.92 s on events, 2.58 → 1.31 s on tasks, 3.86 → 1.30 s on the
weather; the paired gain is 2.0 s at the median (−0.8 to +3.3 s). Every act-or-not decision was
the same in the 24 pairs, the checks too. The chips appeared on 23 turns in 24 in both arms;
told the checks under way, the call stopped proposing them again (« show me my agenda that day »
beside a calendar check); one chip in 18 on the tasks turn rested on nothing in the results. The
suggestion appeared 1 time in 24 against 3, too few to read. The second call costs about 900
input tokens and saves as many output tokens as it adds. It took 5.0 s at most, inside the
answer it runs beside.

**Not retained.**

- **A ReAct loop.** It adds at least one call (about 5 s) to every turn where the node acts, for
  a chaining the node almost never needs today (two checks at most). ADR-431 had set it aside the
  same morning for the same reason: the person waits.
- **No evaluation on a turn that brought nothing back.** The amendment (b) of 2026-11-08 requires
  the evaluator on every eligible tool turn, for its chips.
- **No initiative on routines.** Proposed on the measured fact that nobody waits for them; the
  owner chose to keep it, since 80 % of the routine answers carry its chips and 18 % a check.
- **A speculative answer started before the decision**, a memory removed from the prompt, the
  tool list moved into the cached prefix: tokens spent for nothing on half the turns, or a risk on
  quality nobody measured.

The slot's reasoning depth stays the owner's lever (measured on 2026-12-24 on the decision alone:
2.3 to 3.7 s at medium, 1.6 to 2.2 s without reasoning; its effect on quality is not established).
Tests: `test_followup_call.py`, `test_followup_wiring.py`,
`test_initiative_runs_on_every_tool_turn.py`, `test_initiative_prompt_contract.py`.

### Amendment 2026-12-26 (b): The prompts are judged on the production slot's model

The owner asked whether the prompts could make the initiatives more useful, after what the
heartbeat's work taught (ADR-431). On seeing a stronger model do better, unevenly, he set the
rule this amendment follows: a prompt that needs a stronger model than the slot's is not
optimal, and it is reworked until the slot's own model does the work.

**How it was measured.** On the dev instance, the production slot's configuration pinned in the
bench's process (the dev row had moved to another model during a first run, whose results are
set aside), fictional data, outside the ledgers. The corpus: the eighteen situations of
2026-12-07 with their oracle (two expectations relaxed: an arrival up to 15 minutes early, the
weather where a trip starts), and seven new ones where the useful check is not a journey or the
weather, or where nothing is due; then nine written after the texts were frozen (held-out, below).
Each change was compared in alternated rounds against what it replaced, and the texts shipped are
the ones measured, byte for byte. Cost: about 1.54 USD and one real turn, and 1.08 USD for the
run set aside.

**The decision prompt.**

1. The reasoning frame of the heartbeat's work replaces the four examples that steered the
   evaluation: what the person will need to know, decide or have ready next, what could go
   wrong, which listed tool can check it from a concrete anchor, « directions, not a list ».
   Beyond the journey and the weather, it names the latest exchange with a meeting's people, the
   document a request is about, the agenda of the day something is proposed or due. A virtual
   meeting no longer stops every check, only the journey and the weather it does not need.
2. A plain lookup calls for no check: one fact asked (a forecast, an address, a phone number),
   nothing in the results it bears on.
3. The suggestion asks for ONE act only the person can approve, named with its details so that
   one word accepts it; a check is never a suggestion, and it never offers to look, check,
   search, compare, draft or prepare.
4. What the person must read or have ready (a document, the latest exchange) and a conflict come
   before the journey, and the weather counts when they will be outdoors (an outdoor event, a
   trip on foot or by bike): the frame alone had added it to indoor meetings.
5. A departure the person must not miss (a train, a coach, a flight) is reached before it, with
   the margin it needs, never at the departure time itself.

Points 1 to 3, in their last round (93 scored decisions per arm, alternated): right decisions
85 % → 99 % (the new situations 69 % → 98 %), a useful check made 77 % → 98 %, no check where
none is due 100 % in both; the suggestions went from 4 offers of work and 2 acts to 7 acts. At
an equal number of checks the decision takes the same time (none: 1.66 → 1.37 s at the median;
one: 4.67 → 4.58 s; two: 6.28 → 6.40 s); it decides a check more often (63 decisions in 96
against 53) and two checks more often (the weather of a bike commute, the exchanges with a
lunch's guest), which is the gain measured above.

Points 4 and 5, measured inside a variant that also listed the domains where the turn can act,
against the text of points 1 to 3 (18 situations of which 4 held-out, 54 scored decisions per
arm, alternated): right decisions 80 % → 91 %, departures reached in time 1 → 9 out of 9 (a
train, a flight, a coach), weather checks 28 → 14, a committee's working document, sent by a
colleague, read 1 → 3 times out of 3, wrong checks 10 → 3. Without the list (what ships), the
same 90 % as with it on 7 situations; the list cost 156 output tokens and 0.67 s a decision. The
time of points 4 and 5 against points 1 to 3 alone was not measured in one round.

**A source nothing serves is never checked.** The turn's catalogue keeps a category tool no
provider of the account serves, marked `unserved_category`, so that a request for that source is
answered « no provider is connected » (ADR-390 qualification). With the calendar and the tasks
unserved, the evaluation planned a check of the calendar in 5 decisions out of 6, a check that
could only say that. `_get_adjacent_read_only_manifests` now leaves such a tool out: 0 out of 6,
and the decision 1.0 s quicker on those turns (3.43 s against 4.45 s on average).

**The chips prompt.** A second check closes the rules: what a chip would add (the item put on a
list, the task, the appointment, what a reminder or a message is about) must be named in the
results, the memories or the interests, and no chip adds what the results already hold, « you
cannot know what the person would add, and one tap would create it ». Over forty alternated
turns per arm, the chips creating what nobody named or what exists already went from 22 to 5
(« add butter to my shopping list » under a list holding none: 12 → 0; « add a task: call the
doctor tomorrow »: 10 → 5), the useful acts (a reply, a reminder of the meeting) from 38 to 35,
two chips on most turns. The check makes the model reason: about 430 output tokens instead of
110, and the call takes 2.8 s instead of 1.25 s at the bench's median, beside the answer and
under `INITIATIVE_FOLLOWUPS_AWAIT_SECONDS`; `initiative_followup_calls_total{outcome="late"}`
is how production says whether that holds.

**Held-out situations.** Nine situations were written after these texts were frozen, with their
oracle (Spanish, English, German, a contact, a list, a coach to catch, a committee). A first
round compared the decision prompt with ITSELF (the bench read its baseline from the repository,
which already carried the new text): it is set aside, and the baselines are frozen in files whose
length is checked. The round on the true baselines (36 scored decisions per arm, alternated):
right decisions 81 % → 89 %, the whole gain on the coach to catch (0 → 4 out of 4); on the seven
situations no rule was written for, 25 against 24 out of 28, a draw. The predecessor offered work
in its 3 suggestions (« want me to check whether Wednesday at 11:00 is free? »), the text shipped
asked for an act in its 2 (« shall I reply to Tom to confirm? »); the committee's document, sent
by a colleague, was read 3 times out of 4 against never. It costs time: at an equal number of
checks the decision takes 0.9 s more with one check (4.46 → 5.37 s at the median), 0.14 s more
with none; points 4 and 5 make the model reason (the text of points 1 to 3 had cost nothing).
The owner chose that price: « the quality a little longer rather than the speed with less
quality » (2026-12-26); a shorter form that saved time lost the corrections (Not retained).
The chips, on four of these situations (24 turns per arm): one true duplicate (« add a task to
send the claim form » under that very task) and three hollow chips (« add a new task to my home
list ») against none.

**A suggestion whose source nothing serves is withheld.** With the calendar and the tasks
unserved, the evaluation offered « shall I add it to your agenda? » in 8 suggestions out of 9: a
promise the next turn cannot keep. In a turn whose catalogue marks some category unserved, the
decision's schema gains `suggestion_category` and its dynamic context one question
(`initiative_suggestion_category.txt`): the provider category the act needs, among all of them,
never which one is missing. Told which one was missing, the model had named another to keep its
suggestion (1 in 7, with a list of the domains where the turn can act); asked the category alone,
it named it honestly every time (16 in 16), and the node withheld the 9 agenda suggestions out of
9, counted by `initiative_suggestions_withheld_total{category}` (dashboard 13). The question costs
the call about a second (0.8 to 1.1 s when always asked, measured), so a turn with every provider
served asks nothing: its prompt and its schema are, byte for byte, the ones measured without it.

**Played for real.** One chat turn of the dev proof account, through the stream the chat uses
(« find me a bakery open near the place Bellecour in Lyon »): 16.2 s in all, the evaluation
decided no check, the chips' call ended `rendered` beside the answer, and the archived answer
carries its two chips (« show me the way to the bakery », « look for another one open near
Bellecour ») and their motivation.

**Open.** The chips have no such check: a chip can still ask for an act whose source nothing
serves (« add it to my tasks » with no tasks connected), and a block naming the unserved sources
was measured on too few turns to ship.

**Not retained.**

- **The portrait of the person in the decision** (what the response context prefetches): 87 %
  against 96 % for the same frame without it; given the person's habits, the slot's model let
  them override the results.
- **The frame without the suggestion's rule**: 92 %, and 7 offers of work in 9 suggestions.
- **A rule that only states the grounding** (« built on a date that appeared », « never invent
  a task »): 8 such chips against 11, and 13 against 13. The list and « tomorrow » appeared,
  so the chips passed it; a check judged on what the chip creates is what the model applies.
- **A WRONG example for the chips' check** (from a domain none of the bench's situations
  shows): 2 such chips against 3, no gain worth its words.
- **A shorter form of points 4 and 5** (the departure inside the target-time rule, the priority
  as an order), to win back their time: on nine situations (36 decisions per arm, alternated)
  94 % against 97 %, the coach reached in time 2 times out of 4 instead of 4, weather checks 29
  against 7 (an indoor meeting and the committee every time), 2.1 checks a decision against
  1.4, for 0.2 s less on the decision alone: more checks to run and to tell cost more than that.

Tests: `test_initiative_prompt_contract.py` holds each measured rule (the suggestion's act, the
plain lookup, what must be ready before the weather, a departure's margin, the chips' check and
what grounds it, no context the prompt is not given, the category asked without naming what is
missing); `test_initiative_node.py` holds that an unserved source is never offered to the
evaluation and that the category question reads the same whatever is unserved;
`test_initiative_runs_on_every_tool_turn.py` that a suggestion whose category is unserved never
reaches the state nor the chips, that a served one does, and that a turn with every provider
served keeps the measured prompt and schema.
