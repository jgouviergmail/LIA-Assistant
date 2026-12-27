# ReAct Execution Mode

| Version | Date | ADR |
|---------|------|-----|
| 1.0 | 2026-04-09 | [ADR-070](../architecture/ADR-070-ReAct-Execution-Mode.md) |
| 1.1 | 2026-07-28 | [ADR-169](../architecture/ADR-169-React-System-Blocks-Are-State.md), [ADR-170](../architecture/ADR-170-React-Compute-Budget-And-Loop-Guard.md) |
| 1.2 | 2026-08-29 | [ADR-248](../architecture/ADR-248-React-Memory-Parity-And-Progress-Earned-Budget.md), [ADR-249](../architecture/ADR-249-Ephemeral-Python-In-The-Existing-Sandbox.md) |
| 1.3 | 2026-09-18 | [ADR-298](../architecture/ADR-298-Sandbox-Egress-Toolbox.md) |
| 1.4 | 2026-09-23 | [ADR-308](../architecture/ADR-308-ReAct-Cross-Turn-Prompt-Cache.md) |
| 1.5 | 2026-09-24 | [ADR-310](../architecture/ADR-310-ReAct-Turn-Judged-On-Its-Result.md) |
| 1.6 | 2026-09-24 | [ADR-311](../architecture/ADR-311-Exchange-Rhythm-Is-The-Persons-Choice.md), [ADR-309](../architecture/ADR-309-One-Prompt-Layout-For-Every-Cache-Mechanism.md) amendment |
| 1.8 | 2026-10-22 | [ADR-362](../architecture/ADR-362-Claude-Cross-Turn-Cache-History-Read-Point-Hour-Lifetime-And-Prior-Thinking.md) |
| 1.9 | 2026-11-15 | [ADR-390](../architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md) |
| 1.7 | 2026-10-12 | [ADR-336](../architecture/ADR-336-Requested-Outcomes-Checked-Against-Canonical-Observations.md), [ADR-337](../architecture/ADR-337-Checkpointed-ReAct-Read-Segments-And-Turn-Local-Reuse.md), [ADR-338](../architecture/ADR-338-Live-MCP-Contracts-And-Exact-Callable-Identity.md) |

## Table of Contents

1. [Overview](#overview)
2. [Pipeline vs ReAct](#pipeline-vs-react)
   - [The automatic mode](#the-automatic-mode-adr-390)
3. [Architecture](#architecture)
4. [Graph Wiring](#graph-wiring)
5. [Nodes](#nodes)
6. [Tool System](#tool-system)
7. [HITL in ReAct](#hitl-in-react)
8. [A note the person adds while the loop works](#a-note-the-person-adds-while-the-loop-works-adr-385)
9. [Response Synthesis](#response-synthesis)
10. [Initiative enrichment on the nominal path](#initiative-enrichment-on-the-nominal-path-adr-070--adr-062)
11. [Turn isolation & data-precision guidance](#turn-isolation--data-precision-guidance-2026-07)
12. [Token Tracking](#token-tracking)
13. [Skills Integration](#skills-integration)
14. [Sandboxed Python](#sandboxed-python-adr-249)
15. [Configuration](#configuration)
16. [Streaming Step Visibility](#streaming-step-visibility-v1162)
17. [Key Files](#key-files)

---

## Overview

ReAct (Reasoning + Acting, Yao et al. 2022) is an alternative execution mode to the pipeline. Instead of planning all steps upfront then executing them, the LLM iteratively reasons about each tool result and decides the next action autonomously.

The person chooses in the chat header's menu — Pipeline, ReAct or Automatic — and the choice is persisted in `users.execution_mode` (`pipeline`, `react` or `auto`); a ticket and a routine carry their own. In the automatic mode the router picks the engine for each request ([The automatic mode](#the-automatic-mode-adr-390)). A turn's ENGINE — what actually runs — is read through ONE door, `executed_mode_of(context)`, never from the stored choice.

## Pipeline vs ReAct

| Aspect | Pipeline | ReAct |
|--------|----------|-------|
| **Flow** | Router → Planner → Orchestrator → Agents → Response | Router → ReAct Loop → Response |
| **Planning** | Upfront (ExecutionPlan DSL) | None — LLM decides step by step |
| **Adaptability** | Rigid — follows plan | Adaptive — pivots on tool results |
| **Tool selection** | Planner selects by domain | LLM chooses from all available tools |
| **Token cost** | Lower (1 planner + 1 response LLM call) | Higher (1 LLM call per iteration) |
| **Best for** | Well-structured requests, multi-domain | Exploratory, research, ambiguous queries |
| **HITL** | Plan-level approval + draft confirmation | Tool-level interrupt + draft confirmation (shared flow) |
| **Initiative** | Dedicated `initiative_node` (post-execution LLM evaluation) | Same `initiative_node` on the nominal path when `INITIATIVE_REACT_ENABLED` (ADR-070 amendment 2026-05-21), in addition to the in-loop CROSS-CHECK step |

### The automatic mode (ADR-390)

« auto » is a MODE, never an engine: the router settles the turn's engine once (`TurnEngine.settle`, first writer wins; a resumed turn keeps the engine it started in) through the pure rule `services/engine_resolution.resolve_engine`:

1. the loop switched off on the instance → the pipeline (`loop_disabled`);
2. a shape the router's analysis reads that one plan cannot finish → the loop: an act (`act`), something to do for each item (`item_wise`), a skill (`skill`), a reference to what an earlier turn showed (`reference`), a calculation over another domain (`calculation`), a needed source whose answer no declaration describes (`undescribed_answer`), something built on the person's documents, which are chosen once they are listed (`built_on_documents`, ADR-428);
3. otherwise the request's shape is judged by the native JEV usage `execution_mode` — a figure to work out (`computed`), results to cross-check (`cross_check`), open-ended work (`open_ended`), someone or something only an item's written text names (`named_in_text`: a plan's `$steps` reference passes a field, never a name read in a description) — and the pipeline plans the turn only when all four are JUDGED ABSENT (`direct`); a property present or no judgement at all (`no_decision`) → the loop. A number that only limits what a lookup returns is no figure to work out, and all the details or a summary of ONE named item, like what LIA knows of one named person, is a lookup, not open-ended work (amendment 2026-12-15).

The judgement starts beside the analysis and is cancelled when the analysis already decided; it never raises. What « auto » does on an instance is published (`auto_resolution`: `decided`, `always_react` without a decision provider, `always_pipeline` without the loop), the turn's choice is recorded (`agent_decisions.requested_mode`, `resolution_reason`) and counted (`execution_mode_resolutions_total`), and an automatic answer names its engine under the bubble (`execution_engine`). Completion reads the retained turn record explicitly after its recording scope closes, keeping the live badge equal to the archived one. A confirmed resumption reads the original choice and reason from that turn's register row on a short session, checked against its account and discussion; the checkpoint still owns the engine. Missing evidence leaves the original choice unknown rather than borrowing the person's current preference. A purely conversational answer names no engine. The graph's recursion bound is the loop's whenever « auto » may run it (`recursion_limit_for`). Qualification and its open gap: [ADR-390](../architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md).

## Architecture

Custom ReAct loop as **5 nodes in the parent LangGraph graph** (not a `create_react_agent` subgraph — avoided due to LangGraph bugs with dynamic tool interrupts, GitHub #5863/#4796):

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│                           ReAct Execution Loop                                   │
│                                                                                  │
│ router ──(react)──► react_setup ──► react_call_model ◄───────────────────┬────┐  │
│                                            │                             │    │  │
│                   ┌────────────────────────┼───────────────────┐         │    │  │
│        tool_calls │           no gap       │      gap found    │         │    │  │
│                   ▼                        ▼      a pass left  ▼         │    │  │
│          react_execute_tools        react_finalize      react_recovery ──┘    │  │
│                   │                        │           (draft removed,        │  │
│           draft? ─┤                        │            pass recorded)        │  │
│      no (loop) ───┼────────────────────────┼──────────────────────────────────┘  │
│            yes    │                        │                                     │
│                   ▼                        │                                     │
│    hitl_dispatch ─► initiative             │                                     │
│    (draft_critique)      │                 │                                     │
│                          ▼                 ▼                                     │
│                         response_node ──► [END]                                  │
└──────────────────────────────────────────────────────────────────────────────────┘
```

Each node benefits from the parent graph's PostgreSQL checkpointer, so `interrupt()` works natively in `react_execute_tools` (and in the shared `hitl_dispatch` node reached for draft confirmation) — see [HITL in ReAct](#hitl-in-react).

## Graph Wiring

```python
# graph.py — ReAct edges
graph.add_edge(NODE_REACT_SETUP, NODE_REACT_CALL_MODEL)
graph.add_conditional_edges(
    NODE_REACT_CALL_MODEL,
    route_from_react_call_model,  # → execute_tools, finalize, or recovery (ADR-310)
    {
        NODE_REACT_EXECUTE_TOOLS: NODE_REACT_EXECUTE_TOOLS,
        NODE_REACT_FINALIZE: NODE_REACT_FINALIZE,
        NODE_REACT_RECOVERY: NODE_REACT_RECOVERY,
    },
)
graph.add_edge(NODE_REACT_RECOVERY, NODE_REACT_CALL_MODEL)
graph.add_conditional_edges(
    NODE_REACT_EXECUTE_TOOLS,
    route_from_react_execute_tools,
    {
        NODE_REACT_CALL_MODEL: NODE_REACT_CALL_MODEL,  # Loop back (no draft)
        NODE_DRAFT_CRITIQUE: NODE_DRAFT_CRITIQUE,  # Draft → shared HITL dispatch
        NODE_REACT_EXECUTE_TOOLS: NODE_REACT_EXECUTE_TOOLS,  # Next checkpointed segment
        NODE_REACT_FINALIZE: NODE_REACT_FINALIZE,  # Budget/stop predicate
    },
)
graph.add_conditional_edges(
    NODE_REACT_FINALIZE,
    route_from_react_finalize,  # optionally via the initiative (INITIATIVE_REACT_ENABLED)
    {NODE_INITIATIVE: NODE_INITIATIVE, NODE_RESPONSE: NODE_RESPONSE},
)
```

Routing from router: when the turn's engine is the loop (the person chose ReAct, or the automatic mode resolved to it — `execution_mode == "react"` in the turn's state) and the router classifies the query as actionable, it routes to `NODE_REACT_SETUP` instead of `NODE_PLANNER`.

## Nodes

### react_setup

Prepares tools, system prompt, and context for the ReAct loop:
- Binds the tools the turn needs via `ReactToolSelector` (filtered by active connectors, composed by relevance — ADR-293, see « Tool System » below)
- Builds system prompt from `react_agent_prompt.txt`
- Injects the **same memory context as the pipeline** (ADR-248), built by
  `src/domains/agents/nodes/react_context.py`: memory profile block, resolved references,
  psychological portrait, journal excerpts, active skills — and the degraded-capability
  advisor. Before ADR-248 the two modes read different subsets, so a directive the user had
  stored took effect in one mode and silently did nothing in the other. `react_context.py`
  and the pipeline builder now consume the same services; a parity test pins the block set.
  Since 2026-09-17 (ADR-248 amendment, ADR-291) the loop also receives the person's
  **knowledge spaces** — the same `<UserDocuments>` block as the response node, read from
  the prefetched bundle without consuming it — and `search_user_documents_tool` survives
  the tool cap whatever the detected domains (`CAP_SURVIVORS` in the selector).
  Since ADR-367 the loop also reads the **item the turn designates** among those shown (« the
  second one », « Marc's e-mail », the option chosen when asked): `<DesignatedItems>`, the
  planner's own rendering (`ResolvedContext.to_llm_context`) under the directive of
  `react_context_lines.txt`, quoted as external content and read from the SMS-guarded state —
  only on a turn that designates an item. Before, the loop never received the turn's resolved
  items and searched again.
- Injects active skills catalogue (L1, filtered by `active_skills_ctx`)
- Sets `react_start_time` (kept for observability; the deadline itself runs on compute — see below)
- Stores tool names and HITL map in state (JSON-serializable)
- **Publishes the turn's system blocks to `react_system_blocks`, not to `messages`** (ADR-169)

> **Why the blocks are state and not messages.** `get_windowed_messages(include_system=True)`
> hoists every `SystemMessage` to the front with no window limit, so appending them to the
> history meant every past copy was re-sent on every call: `react_agent_prompt.txt` is
> **840 tokens**, so 3 turns cost 2 520 tokens of duplicated prompt *per LLM call of every
> iteration*, the provider prefix cache could never hit (the prefix grew each turn), and
> Anthropic rejected the sequence from the second turn — a `SystemMessage` cannot sit in
> the middle of a history. The blocks now live in their own state key and are recomposed
> leading at each call. The state schema is **1.4**; the 1.3 → 1.4 migration is additive
> and idempotent.

### react_call_model

Calls the ReAct LLM with bound tools:
- Recreates LLM and tool bindings each iteration (~1-2ms)
- Recomposes `react_system_blocks` as leading `SystemMessage`s (stable prefix)
- Applies message windowing (preserves current turn, windows history; legacy `SystemMessage`s
  in the history are dropped, except the compaction summary)
- Accumulates the node's own wall time into `react_elapsed_seconds` (the compute budget)
- Returns AIMessage with or without `tool_calls`

### react_execute_tools

Executes one bounded segment from the last AIMessage:
- HITL: tools flagged `hitl_required` trigger `interrupt()` for pre-execution approval; draft-preparing mutation tools (`requires_confirmation`) instead hand off to the shared draft-confirmation flow (see [HITL in ReAct](#hitl-in-react))
- Idempotence: on re-execution after interrupt resume, already-resolved tool calls are skipped
- **No-progress guard** (ADR-170): after the idempotence skip, each executed call is digested and counted
- ToolRuntime injection via `_build_tool_runtime()` (same pattern as pipeline)
- **Per-tool timeout** (ADR-256): every call is wrapped in the `compute_step_timeout` policy —
  the same per-family bounds the pipeline applies, read from a second caller rather than a
  second copy. An overrun becomes a recoverable `ToolMessage`, never an exception that kills
  the node and discards the results that did come back
- Accumulates the time spent inside tools into `react_tool_seconds` (ADR-256)
- Registry items accumulated across iterations via `current_turn_registry` merge

### Checkpointed read segments and turn reuse (ADR-337)

[Segment execution](../../apps/api/src/domains/agents/nodes/react_execution.py)
returns completed tool messages, canonical registry observations and accounting to
graph state before the next segment runs. The
[routing predicate](../../apps/api/src/domains/agents/nodes/routing.py)
checks the stop condition between segments, returns to tool execution while calls
remain pending, and then returns to the model. A later HITL interruption therefore
resumes from the persisted calls, including in a new graph instance. Calls abandoned
by a budget exit still receive their explicit closing ToolMessages.

Concurrency requires an available manifest declaring `concurrency_safe`, no
exclusive scope, a read-only operation, no delegation and no pre-execution HITL.
Only independent calls with distinct exact signatures share a segment; other calls
run alone. The concurrency bound belongs to the implementation. A tool-name prefix
or a read label alone is not an independence contract.

[Read reuse](../../apps/api/src/domains/agents/nodes/react_read_reuse.py) requires an
explicit positive manifest TTL and a successful, obtained, nonempty, nonpartial
observation. Its keyed signature includes normalized arguments, public and semantic
schema, MCP owner identity, account/thread and the runtime timezone, language and
browser context. A reused result retains its original registry provenance and gets
a ToolMessage paired with the new call. Expiry, schema/context changes and explicit
refresh prevent reuse; failed, empty and incomplete results are not negative caches
(« incomplete » is read by `core/tool_outcome.declared_completeness`, the one reading
shared with the judge of a requested result).

`react_read_results`, `react_read_observations` and `requested_outcome_evidence` are
JSON-compatible checkpoint state declared in
[MessagesState](../../apps/api/src/domains/agents/models.py). The result cache has
entry and serialized-byte bounds owned by the read-reuse implementation. These
values reset at turn start through
[`react_turn_reset()`](../../apps/api/src/domains/agents/utils/react_budget.py).
Attempted mutations and opaque delegations invalidate reusable reads and semantic
proof before invocation and again on completion, including failure, under
[ADR-335](../architecture/ADR-335-Canonical-Semantic-Proofs-And-Constructible-Dependencies.md).

A hard crash before a segment reaches its checkpoint can still replay its reads.
This mechanism does not establish exactly-once remote writes, cross-turn result
caching, global provider consistency or safe sharing of a database session between
concurrent calls. See
[ADR-337](../architecture/ADR-337-Checkpointed-ReAct-Read-Segments-And-Turn-Local-Reuse.md)
for the decision and qualification boundary.

### The two time budgets (ADR-170, ADR-256)

A turn has **two** time budgets, counted apart, and one predicate reads both.

| Key | What it counts | Setting | Charged by |
|-----|----------------|---------|------------|
| `react_elapsed_seconds` | The model's own REASONING | `react_agent_timeout_seconds` | `react_call_model` |
| `react_tool_seconds` | Time spent INSIDE tools | `react_tool_budget_seconds` | `react_execute_tools` |

They are separate because a delegating tool opens its own LLM loop behind a single `tool_call`:
20 iterations for a sub-agent (ADR-083), 50 for an iterative MCP task or a browser run. Before
ADR-256 that work charged **nothing anywhere** — `react_elapsed_seconds` was written by one node
out of four, and it is the node that only thinks — so a turn whose model reasoned 10 s while its
tools ran for three hours returned `react_exit_reason() is None`. Measured upper bound for one
turn, on the real constants: **~30 h**.

Summing the two was measured and rejected: one delegation at its pipeline bound (300 s) equals
100 % of the reasoning budget, so turns that complete today would start being cut. The reasoning
threshold is therefore unchanged, and `react_exit_reason` gained a third answer, `tool_budget`,
named apart — reporting delegated time as `compute_budget` would tell the user the model thought
too long when in fact a sub-agent did.

Both exclude the wall clock a user spends on a HITL approval, for the structural reason below.

**Both restart at zero on every turn, from ONE declaration** — `react_turn_reset()` in
`utils/react_budget.py`, spread by `router_node_v3` at turn start and by `create_initial_state`.
Every accumulator of the loop (`react_iteration`, both time counters, `react_productive_iterations`,
`react_call_digests`) is charged as `previous + spent` and restored by the checkpoint, so one the
router does not reset is a debt that runs for the life of the thread. Measured on production
(2026-09-11, ADR-256 amendment): `react_tool_seconds` was missing from the router's hand-maintained
list, one conversation accumulated 913.8 s over six days, and every later ReAct turn of that thread
stopped at iteration 1 with its tool calls abandoned — no error, three identical « ko ». The thread
is the account's ONE conversation (`get_or_create_conversation`): the chat, the voice relays, every
routine and every ticket share it, so all of them hit the same wall.
`test_react_turn_reset_guard.py` reads by AST every `state.get("react_…")` of the stop predicate and
of the routing edge, and refuses a key the declaration does not name; `react_max_iterations_effective`
is the one exemption, because its start value is COMPUTED by `react_setup_node` from the domain span.

`react_agent_timeout_seconds` is compared against **compute time**, not wall
clock. The reason is structural: `interrupt()` raises, so the node never returns, no state
update is persisted and no timestamp is refreshed; the resume re-enters the interrupted node,
and the router — where the reset lived — does not replay. Verified on a real LangGraph graph:
*router re-ran on resume?* **no**, *start_time refreshed?* **no**, **2.01 s of wall clock for
0.0102 s of compute**. The consequence was concrete: any approval taking longer than the budget
cut the resumed turn at the next routing decision, leaving the last `AIMessage` carrying tool
calls and no content, so the answer was re-synthesised by a second LLM call and the multi-step
work was lost.

The `uncharged_wall_seconds` field keeps the gap between wall clock and compute **visible**
rather than merely unbilled. (The counter `react_tool_executions_before_interrupt_total`, declared
beside it, had no writer and was removed on 2026-12-03.)

The no-progress guard tracks up to 64 call digests per turn:

| Setting | Default | Effect |
|---------|---------|--------|
| `REACT_REPEATED_CALL_BLOCK_THRESHOLD` | 4 | Nth identical call is refused; the model is told to change approach |
| `REACT_REPEATED_CALL_TERMINAL_THRESHOLD` | 5 | Nth identical call ends the turn |

The digest is an HMAC keyed on the application secret, so it survives an HITL resume on another
worker, and **only the digest and a counter are stored** — neither the tool name nor its
arguments reach the PostgreSQL checkpoint. A validator refuses a terminal threshold at or below
the block threshold.

### A model output cut at its budget (ADR-275, amended)

A reply the provider cut — at its output budget, with the context window full, by interrupting it,
or by ending it on a word LIA does not know (ADR-275 amendment 2026-12-23 (b): a stop word nobody
sorted ends no answer) (`is_output_truncated`, the one reading of the provider's verdict) — is
neither an answer nor a plan,
and it **never reaches `messages`**:
`nodes/react_output_guard.py::model_call_update` writes the flag `react_output_truncated` instead
(reset by `react_turn_reset()`), `react_exit_reason` returns `output_truncated` — first, ahead of the
budgets — and `react_finalize_node` publishes an empty final message with
`truncation.reason = output_truncated`, so the answer is synthesised from the tool results that came
back (a recovery pass's draft is handed back). The call stays charged; nothing retries it; it is
counted by `react_output_truncated_total` (dashboard 20, expected 0) and recorded as the turn's
`stop_reason`. Measured 2026-09-25: one cut reply kept in the thread was copied verbatim by the model
into later turns of the account — seven routines out of seven the next morning.

A reply the provider **declined** takes the same road (ADR-310 amendment 2026-12-22): flag
`react_output_refused`, exit `output_refused`, count `react_output_refused_total{reason}`. None of its
calls runs, even a whole one, and the person is told the search was interrupted. The reason
`reasoning_extraction` points at a prompt of the loop; any other is about what was asked.

A complete reply may hold a call whose arguments did not read (`invalid_tool_calls`).
`utils/unreadable_calls.py` answers it where it is written: the call never ran, the answer says so,
and the model writes it again within its budget.

### Progress-earned iterations (ADR-248)

The iteration ceiling is not a flat constant. `react_iteration_budget()` starts from the
domain span the router detected (ADR-238's adaptive budget, shared with the pipeline), and
`REACT_PROGRESS_EXTENSION_ENABLED` (default `true`) lets the loop buy extra iterations —
but **only against productive ones**. `is_productive_result()`
(`nodes/react_result_reading.py`) is the predicate: a tool
result that carries data extends the budget, a refusal, an empty result or an error does
not. Each block reached with productive iterations adds `REACT_ITERATIONS_PROGRESS_EXTENSION`
iterations, never beyond the hard ceiling `REACT_AGENT_MAX_ITERATIONS`.

The rule exists because the two failure modes are opposite and both were live: a fixed low
ceiling cut multi-step work that was going *well*, and a fixed high ceiling let a loop that
was going nowhere burn fifteen calls before saying so. Every stop is named by ONE predicate,
`react_exit_reason()` (`utils/react_budget.py`): `output_refused`, `output_truncated`, `max_iterations`,
`compute_budget` (the model's own reasoning time, `REACT_AGENT_TIMEOUT_SECONDS`) or
`tool_budget` (the time spent inside tools, `REACT_TOOL_BUDGET_SECONDS`, ADR-256) — and the
reason travels to the response node, so the answer can state what happened instead of
inventing a diagnosis.

### react_recovery (ADR-310)

The loop used to end the moment the model called no tool, so a fact it could not get ended the
turn as a stated gap however many sources it still had (measured 2026-09-23: a forecast served
for the wrong day, answered « I could not get it » after 4 iterations of the 70 its budget
allowed, a web search never tried). A turn is now judged on its result
([ADR-310](../architecture/ADR-310-ReAct-Turn-Judged-On-Its-Result.md)):

- **The protocol.** Every fact the loop set out to obtain — what the person asked for, and
  each cross-check it started — ends obtained or declared, never dropped in silence. The final
  message closes with an `<unresolved>` block, one line per such fact still missing after the
  ladder, with the rungs tried, and carries no block when nothing is missing. A detail nobody
  asked for and nobody looked up is not a gap, nor is a fact obtained from another source: it
  carries that source (`Source: … (fallback)`). The mark says what the loop did: the fact came
  from another source once the tool called for it did not deliver it (the ladder's second rung,
  or the sandbox's rung when `run_python_tool` is bound and the capability on); a fact the tool
  called for it delivered, a web search included, carries its source unmarked (ADR-310
  amendment 2026-11-14: a first web search marked « fallback, aucune autre source
  disponible » reached the person as a limit the turn never had). The prompt forbids no
  sentence about the other sources: the one tried was measured to change nothing and was
  withdrawn. `declared_unresolved` reads every block — from
  the LAST opening before each closing, because a model that names the tag in its reasoning
  opens nothing — case-insensitively, and ignores an empty one, the `...` placeholder, a lone
  « none » or a sentence saying that nothing is missing, in six languages (ADR-310 amendment
  2026-12-25); in doubt, a line stays a gap.
- **One predicate.** `should_recover` (`nodes/react_recovery.py`) is true when the last message
  is a final answer with a declared or canonically observed gap — a requested goal left missing, failed, or partial when the request demanded completeness, or a started read that FAILED on a code that leaves the turn a chance and that no read of the same tool from a later model message answered (`FAILED_READ_LEAVES_A_CHANCE`, ADR-336 amendment 2026-12-12: a limiter window, a refused access or a switched-off capability forces no pass — the model can still declare the gap); never a page the tool cut at its cap (`truncated`, a next page), which answered what it was asked and whose cut ADR-286 states to the model (ADR-336 amendment 2026-10-12: counted as a gap, it forced a fruitless pass on every agenda or mail question whose list outgrew the cap) —, fewer passes were taken than `REACT_RECOVERY_PASSES_MAX`
  (`0` switches the pass off), and `react_exit_reason` — which it CALLS — lets the loop go on.
  The router reads it in its « no tool calls » branch.
- **The node calls no model.** It removes the draft from the thread at once (`RemoveMessage`) —
  so every exit of the loop, the draft hand-off to the HITL dispatch included, leaves one answer
  — and appends `{anchor_id, draft, unresolved}` to `react_recovery_passes` (reset by
  `react_turn_reset()`, guarded); its log line counts the declared and the observed gaps apart
  (`declared_count`, `observed_count`), and the directive names the facts without putting an observed one in the model's mouth.
- **What the model is shown is transient.** `with_recovery_directives` puts, on every later call
  of the turn, the draft and a directive (`react_recovery_directive.txt`) right after the
  draft's place — after the system messages glued to it, so the turn's context stays after its
  question (ADR-308). Neither is written to `messages`: no later turn reads the directive as
  something the person said, the roles alternate on every provider, and the prefix before the
  anchor stays the same for the provider's cache. Passes sharing an anchor are shown together,
  in the order they were taken. The final message after a pass REPLACES the draft, so the
  directive asks for it complete — every finding restated, updated — and says that the person
  never sees the draft: the answer speaks of neither (amendment 2026-12-25).
- **The outcome.** `react_finalize` merges `react_agent_result["recovery"]` (`passes`,
  `outcome`: `resolved`, `partial`, `still_unresolved`, `cut`) and counts it once per turn that
  took a pass (`react_recovery_turns_total{outcome}`, dashboard 20); the debug panel's ReAct
  section draws it as « Recovery ». A pass that ends with no usable answer — an empty reply, or
  a budget that stops it with calls pending — hands the last draft back as the final message,
  since the draft left the thread at the pass. A fact still unresolved reaches the response node
  inside the final message, which says it is missing, with what was tried — never an estimate.
- **The reasoning stays in the loop** (ADR-310 amendment 2026-11-24). The final message wraps
  its reasoning in `<thought>` blocks where the prompt asks for it: a model that may decline such
  a request is not asked, unless its slot turned its thinking off (`prompts/scratchpad.py`,
  amendment 2026-12-22). `react_finalize` hands the synthesis
  the answer without them and repairs the turn's messages by id, a draft hand-off does the same,
  and the router's turn start mends what an older checkpoint holds (`nodes/react_final_message.py`).
  Read back as earlier assistant turns, those blocks made Claude refuse the whole conversation
  (`stop_reason: refusal`, `reasoning_extraction`). The `<unresolved>` declarations they held are
  kept, a recovery pass shows its draft without them, and each message the turn start mends counts
  on `langgraph_history_repairs_total{shape="reasoning_scratchpad"}`.

#### Canonical requested outcomes (ADR-336)

The [requested-outcome coverage](../../apps/api/src/domains/agents/nodes/react_observed_gaps.py)
uses literal anchors validated against the current query and canonical tool evidence
recorded before projection to the model. Turn-local date/timezone anchors remain
stable through checkpoint and resume. Supported exact field, date, count and same-item
constraints distinguish satisfied, missing, failed, partial, pending confirmation and
unknown outcomes. A pending approval or an opaque delegation does not prove a completed
effect; an omitted or misunderstood analyzer obligation cannot be certified.

Missing, failed or partial requested results, and a started read that failed on a
code the turn can still act on, unanswered by a later message's read of its tool, can trigger the
existing bounded recovery even when the model omitted its `<unresolved>` block. The pass records the union of declared and observed gaps.
Recovery remains read-only: it cannot replay a mutation or opaque delegation to prove
an effect. The directive says so in the refusal's own words (`RECOVERY_READ_ONLY_RULE`),
and both ask for an act's state as the person sees it, never the mechanism (ADR-336
amendment 2026-12-11: a refused browsing task reached an answer as « this pass only allows
reading the site »). Pending and unknown retain their distinct meaning, and the usual pass and
budget limits remain authoritative. Removing a textual gap is not evidence that the
canonical result recovered.

The verified coverage also reaches final synthesis. A known requested gap suppresses
the model's completion claim so the response can synthesize from the actual tool
results and their limits — which it receives: `tool_data_projection.react_handover`
hands it the turn's registry and the reads the loop made, as the loop read them
(failures, acts and calls that never ran apart), through the data section the
pipeline's response already reads; a budget exit takes the same path (ADR-336
amendment 2026-11-16). The evidence is compact checkpoint state rather than a
duplicate payload registry. Unverified totals across pages do not prove a requested
minimum. See
[ADR-336](../architecture/ADR-336-Requested-Outcomes-Checked-Against-Canonical-Observations.md)
for supported constraints, extraction limits and the outcome ledger.

The doctrine behind the protocol lives in the prompt's static part: a result counts only if it
answers what was asked — a wrong day, place or entity, or a list the tool says it cut, is an
obstacle exactly like an error — and every obstacle climbs the RECOVERY LADDER: the loop's own
call corrected, then another source (a sibling tool, then, for public facts, the web search or
page fetch tools of the turn's list), then the declaration, never repeating a call that already
failed with the same arguments. The sandbox rung lives in the `<Computation>` block, rendered
only when `run_python_tool` is bound (ADR-284). Relative dates are resolved to ISO 8601 against
the `<Context>` date and timezone before any tool parameter; the pipeline planner and the
initiative carry the same line.

The first rung needs to know which call would work. A draft the effect gate refuses because
nobody can confirm it (a routine) names the tool that declared itself its stand-in
(`ToolManifest.stands_in_unattended_for` — `send_email_to_me_tool` for `send_email_tool` when the
recipient is the user themselves), conditionally on that tool being among the loop's tools; only
a ReAct turn is told, since the pipeline has no loop to act on it
([ADR-314, amended](../architecture/ADR-314-An-E-Mail-To-Oneself-Needs-No-Confirmation.md)).

`task react:recovery:measure` runs deterministic obstacles and a clean control through the loop's
own functions on real models, with deterministic stub tools, and compares a doctrine with its
predecessor (`--baseline-prompt FILE`); the figures are in ADR-310, and the stand-in's in ADR-314
(its `stand_in_*` scenarios open on the refused draft).

### react_finalize

Collects iteration count and prepares metadata for the response node:
- Records Prometheus metrics (iterations, duration, executions)
- Sets `react_agent_result` for the response node passthrough
- **Refuses to hand over mid-thought content** (ADR-248): when the loop ends on an
  `AIMessage` that carries tool calls and no usable text, the turn does not ship the
  model's last "let me look into your emails…" as the answer. That sentence was the
  measured production defect: an announcement, then silence, because a budget exhaustion
  had ended the turn on a message that was never meant to be final.
- After a recovery pass, merges `react_agent_result["recovery"]` (`passes`, `outcome`) and
  counts it once (ADR-310, see [react_recovery](#react_recovery-adr-310)).
- Reads WHY the last message is not an answer through `loop_cut_reason` — the stop predicate's
  finalize reader: pending tool calls, a model output the provider cut or declined (see
  [the section above](#a-model-output-cut-at-its-budget-adr-275-amended)), or results a budget
  kept the model from reading (ADR-248 amendment 2026-12-22).

## Tool System

The ReAct agent binds tools **by relevance** ([ADR-293](../architecture/ADR-293-React-Tools-Bound-By-Relevance.md)), never by registration order:
- Filtered by active connectors (`get_request_tool_manifests()`), then composed by `ReactToolSelector.select` from the turn's **global ranking** — every available manifest ordered by the router's semantic scorer from the ONE query embedding it already pays for (`router_tool_scoring.score_tools_for_turn`, `tool_selection_result["global_ranking"]`, user MCP tools ranked through their per-request vectors): the detected domains' tools first (all of them), then every OTHER family's `CATALOGUE_DOMAIN_COVERAGE_TOP_N` best-ranked tools (the planner catalogue's own coverage constant, so a family the router did not name stays reachable), then the first `REACT_TOOL_SEMANTIC_TOP_K` of the ranking; the rest is dropped by relevance (`react_tool_selector_relevance`, names at debug). No tool name is written anywhere in this rule. An iterative user MCP server's individual tools rank through their per-request vectors and carry server-owned reactive manifests admitted through the offered task identity and its delegation door (`_task`) is kept beside the family's coverage, ranked as the best tool behind it; an actionable turn with no detected domain is ranked all the same. A **binding unit** (`ToolManifest.binding_unit` — the four skills tools declare `SKILLS_BINDING_UNIT`, and the settings catalogue declares one unit per section, forty of them) is bound whole or not at all: it ranks as its best member and the cap never cuts inside it (ADR-293 amendment 2026-09-20 — measured: the ranking bound `activate_skill_tool` and dropped `run_skill_script`, so the loop activated a skill it could not run). **A binding unit binds through its domain** (amendment 2026-10-12): a unit never rides the tail; a family holding at most one unit keeps the 2026-09-20 rule (`N` seats, its unit one of them — the skills); a family of several units — the settings catalogue — counts its coverage seats in TOOLS (the tail counts tools too) and is reachable through its domain: no section wider than the count on a turn the router did not route to `setting`, its loose tools and its best-ranked sections under `K` tools when it did. The `<ApplicationSettings>` block of the prompt is rendered only when a settings tool is bound (`react_settings_prompt.txt`, the `<Computation>` contract — ADR-284). Measured on three real rankings: an agenda turn fell from 140 bound tools to 67, a `setting` turn from 243 (every settings section) to 103. The log states the composition (`priority_count`, `coverage_count`, `tail_count`, `unit_count`, `unit_tool_count`) and the rhythm the setup bound on (`exchange_rhythm` on `react_setup_complete`).
- Without a ranking, or with `REACT_TOOL_SEMANTIC_TOP_K=0`, every available tool is bound in registration order — the behaviour before ADR-293.
- Capped by `REACT_AGENT_MAX_TOOLS` (default: 100) as the safety net — measured on the **resolved** tool count, after iterative expansion, by a stable sort on tiers: the detected domains' tools, then one coverage per family, then the rest; every dropped tool is named in a `react_tool_selector_capped` warning. A blind positional truncation here used to silently drop e.g. calendar tools on a calendar query once user-MCP expansion pushed the count over the cap (2026-07-08 incident: hallucinated appointments); and before ADR-293 the same tools fell off on every turn of any account with more tools than the cap, whatever the question.
- Measured: `react_tools_bound` (after selection and cap) against `react_tools_resolved`, and `react_bound_tool_tokens` — the schema tokens every model call of the turn carries, which the delivered-context histogram never counted (dashboard 20). `task react:selection:measure -- --turns turns.json` replays an operator's own turns against the policy.
- Wrapped in `ReactToolWrapper` for string conversion + registry collection
- HITL map built from the in-hand tool manifests (`permissions.hitl_required`)

Tools are NOT stored in state (non-serializable). Tool names and HITL map are stored instead, and tools are rebuilt in each node that needs them.

### Cross-turn prompt cache (ADR-308, ADR-311)

« Frequent exchanges » make a turn's prompt prefix the previous turn's, so the provider's prompt cache is read across turns ([ADR-308](../architecture/ADR-308-ReAct-Cross-Turn-Prompt-Cache.md)). It is the PERSON's choice, in Settings › Usage preferences ([ADR-311](../architecture/ADR-311-Exchange-Rhythm-Is-The-Persons-Choice.md)); `REACT_CROSS_TURN_CACHE_ENABLED` (off by default) is only the rhythm of an account that never chose. For « occasional exchanges », nothing above changes, save tool loading where the model defers it (below). For frequent ones, three things change together:

- **Every available tool is bound, in registration order** — `ReactToolSelector.select` ignores the ranking and `REACT_TOOL_SEMANTIC_TOP_K`, so the tools are the same bytes on every turn. When they cannot all be bound the turn keeps the relevance selection and the fallback is counted by reason (`react_cross_turn_cache_fallback_total`, dashboard 20): `cap` when the account holds more tools than `REACT_AGENT_MAX_TOOLS` (bound 500 since 2026-10-12 — set it to the account's whole catalogue; 400 tools weigh about 140K tokens of schemas, a load for a model with a 1M window), `window` when the schemas exceed `REACT_CROSS_TURN_CACHE_MAX_WINDOW_FRACTION` of the `react_agent` slot's window.
- **Where the model defers tool loading, every tool is DECLARED, not bound** ([ADR-404](../architecture/ADR-404-Deferred-Tool-Loading-And-The-Tool-Ceiling-Are-Declared-Per-Model.md)) — on every turn, whatever its rhythm (amendment 2026-12-12: occasional turns bound about a hundred tools by relevance, the rest out of reach for the whole turn): `llm_models.supports_deferred_tools`, read through `core/tool_capacity.slot_tool_capacity`, and a mechanism for the slot's provider (`infrastructure/llm/tool_deferral.py`). OpenAI gets one namespace per group (`lia_<group>`, a bare name may be reserved) and the hosted `tool_search`; Anthropic the BM25 search tool, every tool deferred with its group's label, and the groups listed in a `ToolGroups` section at the end of the prompt's STATIC part. A group is a LIA domain (`DOMAIN_REGISTRY`), one per binding unit of a domain that declares several (`nodes/react_tool_binding.tool_groups`). What the model reads of a group before it searches is ONE text for both providers (`tool_deferral.group_announcement`): its words, then the names of its tools unless those words are made of each tool's purpose and stand whole, because a tool left out is never searched (ADR-404 amendment 2026-12-25); in a namespace, whose text is bounded, the words are cut before a name is (`DEFERRED_TOOLS_GROUP_DESCRIPTION_MIN_CHARS`), and a domain's words say each of its tools (`test_domain_says_its_tools_guard.py`, amendment (b)). The model loads what it searches; the vendors append the loaded tools at the end of the context, so the prefix still repeats. Neither the cap nor the window bounds a deferred turn. Elsewhere the model's declared ceiling (`llm_models.max_tools`) lowers `REACT_AGENT_MAX_TOOLS` for every eager binding, and a third fallback reason says it: `model`. How each turn offered its tools is counted (`react_tool_binding_total{shape}`). The search is execution traffic: an earlier turn reaches the model as what it SAID (`filter_conversational_messages` keeps the words and the reasoning that led to them, never a tool's use or result), because a vendor may return a search's result at the head of the next reply and the half left in a dropped message wedged every later turn (ADR-404 amendment (b)); and a reply the vendor paused (`pause_turn`) is sent back to the model, bounded by the budgets.
- **The turn's context follows the question** (`nodes/react_turn_layout.py`, called by `react_call_model_node`). The leading system message is the static prompt ending on its `DYNAMIC CONTEXT` line — where the payload shapers cut their breakpoint and the OpenAI cache key stops (ADR-306) — and the context (that line, the prompt's dynamic part, then every context block) comes right after the question, before the loop's own messages. Its shape is declared per provider in `CONTEXT_PLACEMENT`, checked at boot: a system message after the question for OpenAI, DeepSeek and Qwen; the context appended to the question's own message, as text, for Anthropic (a system message that is not first is refused), Gemini (its client folds a later system message back into the system instruction), Ollama and Perplexity. Nothing of it reaches the checkpoint.
- **The history drops by blocks**, anchored on the turn counter (below, ADR-309).

Each message of the person reads with the moment it was written, in their zone
(`[Tue 10 Nov 2026, 09:12] …`, `react_history.window_messages_for_react` through
`message_view.with_written_at`, [ADR-381](../architecture/ADR-381-A-Model-Reads-When-Each-Message-Was-Written.md)) —
the current question too: the next turn reads this one back through its question, so
its bytes are the same while it is asked and once it is earlier. The static prompt says
what a stamp is, and resolves a relative expression against the moment it was said.

For a turn a person waits for, a fourth follows ([ADR-362](../architecture/ADR-362-Claude-Cross-Turn-Cache-History-Read-Point-Hour-Lifetime-And-Prior-Thinking.md)): on Claude the two points the next turn reads back — the static prefix and the history's end, which the payload policy marks inside a tool loop — are written for the provider's extended lifetime (one hour, a write billed 2x instead of 1.25x), because the next turn comes within the hour four times in five and within five minutes about half the time; the loop's rolling breakpoint keeps five minutes. A routine, a ticket or a relay keeps the default (`latency_sli.a_person_is_waiting`), and `PROMPT_CACHE_EXTENDED_TTL_ENABLED` withdraws the hour.

Measured on real turns (2026-09-23), weighted by production's gaps between ReAct turns: −18 % per turn on Claude Sonnet 5, −34 % on gpt-5.6-luna, −42 % on deepseek-flash, −18 % on qwen3.7-plus; +18 % on qwen3.5-plus, which has no prompt cache at all on the Frankfurt endpoint. Binding every tool WITHOUT moving the context cost 44 % more on DeepSeek, whose cached prefix puts the system prompt before the tools — which is why the rhythm does both, and why the history blocks below travel with them: measured, the context after the question pays only when the tools before it stay the same, and the blocks only when the history is read again (ADR-311).

The person decides whether their turns run this way (ADR-311, Settings › Usage preferences): « frequent exchanges » bind every tool, place the context after the question and drop the history by blocks; « occasional exchanges » keep the relevance selection, unless the model defers tool loading, which declares every tool whatever the rhythm. Frequent exchanges are offered only while the `react_agent` slot's model can take every tool — deferred, or the instance's whole catalogue within the eager ceiling a turn applies (`REACT_AGENT_MAX_TOOLS` lowered to the model's) and its window ([ADR-404](../architecture/ADR-404-Deferred-Tool-Loading-And-The-Tool-Ceiling-Are-Declared-Per-Model.md)): otherwise the effective rhythm is occasional, the stored choice is kept, the API refuses « frequent » and the settings say why. The rhythm is read once per turn — the router publishes it into the turn's state (`exchange_rhythm`), the setup and every call read the state (`react_turn_layout.frequent_exchanges`) — and `REACT_CROSS_TURN_CACHE_ENABLED` is the default of an account that never chose. For frequent exchanges, the loop's history drops its oldest turns by BLOCKS ([ADR-309](../architecture/ADR-309-One-Prompt-Layout-For-Every-Cache-Mechanism.md)): it keeps between N and N + block − 1 turns, the block being `REACT_CROSS_TURN_HISTORY_BLOCK_FRACTION` of the window, so each turn's history extends the previous one and a provider reads it again. How many is a function of the conversation's turn counter (`current_turn_id`) alone, taken from the END, and a turn is kept whole from its question (`get_block_windowed_messages`): the messages reducer trims the thread's head on every tool result of a long turn, and blocks aligned on the thread's length moved in the middle of a turn — measured on the first production morning, three calls of one routine run re-billed after the tools (amended 2026-09-24). When the reducer has trimmed into the block, the loop keeps the window proper: it holds within the turn, and slides by one turn from one turn to the next, as before ADR-309. For frequent exchanges, `message_windowing_complete` states `turns_wanted`, `turns_available` and `turns_kept`, so that case can be read in the logs. A history shorter than the window is kept whole. The compaction summary is read first wherever compaction appended it, so the head trim that takes it moves the view once. For occasional exchanges the loop slides one turn at a time as before. The response node always slides: it receives the conversation once, as its messages, after the turn's own context (the query, the date, the results), which no cache reads — blocks there would only add tokens.

### Tool results (ADR-286)

What a tool returns reaches the model through `ReactToolWrapper._process_result` → `compose_tool_message`: the tool's `message`, then a `Data:` block, then — only when something was left out — a budget note. The block is a **per-item projection** (`render_data_block`): the heaviest list of dicts in `structured_data` (or the registry payloads grouped by type) is paged at item boundaries under a **token** budget, `min(REACT_TOOL_RESULT_MAX_TOKENS, window × REACT_TOOL_RESULT_WINDOW_FRACTION)` where the window is the `react_agent` slot's own (ADR-278). An admitted item is complete and the block stays valid JSON; scalars (`count`, `query`…) travel whole, `<key>_shown` says how many items made it, at least one item always does. The note (`tool_result_budget_note`) goes **after** the `</external_content>` tag — it is ours, never third-party text — and names the count shown, the total, the budget and the way to the rest; every cut increments `react_tool_result_truncated_total{tool_name}` (dashboard 20, "Tool Result Budget Cuts").

Measured before (2026-09-15): the block was a JSON dump cut at 8 000 **characters**, spent on the first Gmail message's SMTP headers and base64 body (85-98 % of a `format=full` item, tokenised at 1.45 characters per token) — the model read no subject, id or date of any e-mail, ran eleven iterations and answered wrong. The raw provider tree now never leaves `build_emails_output`.

The pipeline reads the same block ([ADR-347](../architecture/ADR-347-Read-Tool-Data-Reaches-The-Pipeline-Answer-A-Declared-Failure-Is-Never-A-Success.md)): the executor projects what a READ tool's `structured_data` carries beyond its registry items through these same functions (surface `pipeline`), under the `response` slot's budget, and the response reads it after the turn's summary. The budget has one computation for every reader, `slot_tool_result_budget(slot)` (`utils/react_budget.py`). The note says the omitted items are complete in the registry only when the result filed registry items — a registry-less tool's omitted items are nowhere else.

### Reading a mail attachment (ADR-296)

`get_emails` lists a message's attachments and stops there; `get_email_attachment_tool` ([ADR-296](../architecture/ADR-296-Mail-Attachments-Read-By-Text-Or-Vision.md)) reads ONE of them, in both execution modes. The account's own mail client downloads it (`download_attachment`, one shape on Gmail, Graph and IMAP), the bytes decide the route (`agents/emails/attachment_content.py`): a document's text goes through the knowledge spaces' extractor and is served in PARTS under `EMAILS_BODY_PART_TOKENS` like a body (ADR-287); an image, or a PDF without a text layer, is rendered to a bounded set of pages (`EMAIL_ATTACHMENT_VISION_MAX_PAGES`, `EMAIL_ATTACHMENT_IMAGE_MAX_EDGE`) and read by the `vision_analysis` slot — the turn's spend, `skipped_quota` under a ceiling, a truncated answer a refusal. The text reaches the model wrapped as **external content** on both paths. A Gmail attachment handle can expire between two reads of a message (measured on a real mailbox): the tool resolves a stale handle by the file name, then by uniqueness, else answers `DISAMBIGUATION_REQUIRED` with the current handles — the manifest tells the model to prefer the file name. The size bound (`EMAIL_ATTACHMENT_MAX_MB`) is published and stated in the refusal; every reading is counted (`email_attachment_reads_total{route,outcome}`, dashboard 10).

### Tool resolution (shared with the pipeline)

Both `ReactToolSelector` (binding) and `_rebuild_wrapped_tools` (execution) use the
shared [tool resolver](../../apps/api/src/domains/agents/tools/tool_resolution.py),
as does the pipeline executor. In a bound request, its offered manifest selects
the global or user callable store and the exact MCP owner. An explicitly empty,
absent, ambiguous or mismatched contract is unavailable; another registry cannot
restore it. Supported suffix removal recovers only an unambiguous offered alias.
Iterative individuals require their offered task's exact origin/server identity.
Outside a bound request, diagnostic callers retain global exact/suffix lookup and
then user exact/fuzzy compatibility. See
[ADR-338](../architecture/ADR-338-Live-MCP-Contracts-And-Exact-Callable-Identity.md)
and the [MCP integration guide](MCP_INTEGRATION.md#offered-contracts-and-callable-identity).

### Iterative MCP expansion

An MCP server configured `iterative_mode=true` — the person's or the administrator's — exposes a single opaque task manifest to the planner (it delegates to a ReAct sub-agent — ADR-062). Since the ReAct loop is *itself* iterative, that indirection only hides the descriptive individual tools, so the LLM falls back to generic web search. `ReactToolSelector._expand_iterative_mcp` therefore binds the server's individual tools — the person's from the request (`UserMCPToolsContext.reactive_tool_manifests`), the administrator's from the process store (`registry/reactive_manifests.py`) — beside the task tool, letting the model pick them by description. Each individual is asked on its OWN manifest through the gate's predicate (`registry/confirmation_rule.requires_confirmation`), so a destructive tool is asked even when the server's confirmation is off (ADR-263 amendment 2026-10-30 (b)). **Exception:** MCP App servers (a tool with `app_resource_uri`) keep the task tool, because they need the dedicated MCP-app prompt and the more capable `mcp_app_react_agent` model. Gated by `REACT_MCP_EXPAND_ITERATIVE_ENABLED` (default `true`); when `false`, the task tool is kept (instant rollback) and still resolves correctly via the shared resolver. The pipeline keeps the task-tool path: its sub-loop hands every confirmation it queued up to the turn, with a record the code writes.

> Optional MCP parameters left unset are materialised as `None` by the args schema; both MCP adapters drop `None`-valued arguments (`drop_none_values`) before the server call, so strictly-typed (e.g. Go-based) servers don't reject them as `null`.

## HITL in ReAct

ReAct has two HITL paths, both reusing existing infrastructure (no ReAct-specific HITL machinery):

1. **Pre-execution confirmation** — tools flagged `hitl_required` in their manifest (genuinely **non-draft** mutations only: `delegate_to_sub_agent_tool` and user MCP mutation tools) raise a **shared `tool_confirmation` interrupt** from `react_execute_tools` ([ADR-106](../architecture/ADR-106-HITL-Contract-Coherence.md)): the same `action_requests`-typed payload the pipeline uses, rendered by `ToolConfirmationInteraction` and persisted in Redis, then resumed through `_parse_approval_decision` → `{"action": "confirm"|"cancel"}`. The gate executes **only on an explicit confirm** (safe default: any non-approval declines). On resume, LangGraph replays the node; the idempotence pattern skips tool calls that already have a `ToolMessage` in state (matched by `tool_call_id`). *(The legacy bare `react_tool_approval` value carried no `action_requests`, so it never rendered — a silent hang, fixed by ADR-106. Draft-based delete/cancel tools are `hitl_required=False` and go through path 2 below; the `hitl_required` set is locked by `test_hitl_required_consistency.py`.)*

2. **Draft confirmation** — draft-preparing mutation tools (`create_event_tool`, `send_email_tool`, `update_*`, `delete_*`, …) return `requires_confirmation=True` and prepare a **draft** instead of executing. `react_execute_tools` extracts the draft and sets `pending_draft_critique`; the hand-off goes to `hitl_dispatch` (the shared `draft_critique` node) — the path pipeline mode uses. Because confirmation happens in a node **downstream** of `react_execute_tools`, resume re-enters `hitl_dispatch` only — the draft tool is never re-run (no duplicate drafts).

   **The model's MESSAGE is honoured whole** ([ADR-288 amendment 2026-12-12](../architecture/ADR-288-Independent-Drafts-Reviewed-One-At-A-Time.md), `nodes/react_message_handoff.py`). A draft no longer ends the loop by itself: while the message's drafts await, a call that prepares another draft joins the same one-at-a-time sequence, a pure read runs, and every other call (an act, a confirmation of its own, a journey, a delegation) **waits** for the answers. The hand-off happens once the message has nothing else that may run, or when a budget stops the loop (the calls left then get the « not run » answer of any cut). ONE predicate, `react_execution.message_goes_on`, decides both the node's hand-off and the router's route.
   - **Drafts alone** (the dominant case): `initiative` → `response_node`, which executes the decisions (`execute_draft_if_confirmed`) and answers with the cards. Counted at the hand-off (`react_agent_executions_total{status="draft"}`).
   - **A message that carried anything else, or a turn whose request asks to be told something** (an ADR-336 `read` requirement, whatever message its reads ran in — `MessageHandoff.tells`), or whose requested act no call of the turn touched while it named more acts than the turn's acting calls (`react_observed_gaps.unprepared_actions`: « create the routine, then rename it » prepares the routine alone, and the answer says the rename remains — counted by `react_handoff_unprepared_acts`), comes back to `react_execute_tools` once the person answered (`react_call_resume.answer_resumes_loop`, the journey door generalized): the decisions run once, through the same door; the calls that waited run next, whatever the answer (spec D7); then `react_finalize` — **without** another model call (`message_concluded`) — and the response WRITES the answer from the turn's reads and the acts' records (`executed_drafts`). Counted once, by the finalize node, as `draft`. A journey of that message that asks in turn keeps its rule: the loop goes on once it ends.

> Tools that execute directly without a draft (e.g. `create_reminder_tool`) are not draft-gated and behave identically in both modes.

## A note the person adds while the loop works (ADR-385)

What the person writes while LIA works waits for its turn ([ADR-384](../architecture/ADR-384-A-Message-Written-While-LIA-Works-Waits-Its-Turn.md)). In a ReAct turn a person waits for, the waiting message can instead **join the answer being written**: the loop reads it at its next model call and goes on with it. The whole mechanism, with its limits, is in [WAITING_MESSAGES.md](WAITING_MESSAGES.md); what the loop does:

1. **Open, read, close** — `react_call_model_node` calls `take_turn_notes` before composing its messages: the door (`agents/api/turn_notes`) opens the run's notes at the first call (`conversation_executions.accepts_notes`, only when `a_person_is_waiting()`), then deletes and archives in ONE transaction the notes that joined (`turn_note: true`). The finalize node and the draft hand-off of `react_execute_tools` call `settle_turn_notes`, which closes them. Each step is a short transaction; none is held across a model call.
2. **Shown in place, never written** — a note read becomes a record of the turn (`react_turn_notes`: the archived id, the words, when they were written, the id of the last message the loop had, the recovery passes already taken), reset at the turn's start. Every later call shows it as the person's message right after that message, stamped (ADR-381) and framed by `react_turn_note_lines`, beside the recovery passes it is ordered with (`nodes/react_shown`). Written into `messages`, it would be the turn's question for every reader that takes the last human message as such.
3. **Nothing before it moves** — the note is inserted after the loop's existing messages, so a generation that binds its thinking to the conversation ([ADR-306](../architecture/ADR-306-Claude-Request-Surface-And-Billed-Prompt-Cache.md)) reads its loop unchanged, and the cached prefix holds up to the note.
4. **Folded at the exit** — `settle_turn_notes` folds the notes after the turn's question (the same message, by its id, never a synthetic HITL scaffold), and the response node's `{user_query}` is completed the same way (`with_turn_notes`): the response, the extractions and the later turns read the request as the person completed it.

The pipeline mode takes no note: its plan is decided before anything runs.

## Response Synthesis

The ReAct loop never streams its own tokens to the user. `react_finalize` stores the loop's final answer in `react_agent_result.final_message`, and `response_node` delivers it — preserving all post-processing (personality, display mode, voice, registry cards, memory/journal extraction). Four invariants keep that hand-off clean:

1. **Authoritative answer** — `response_node` injects the final answer as `agent_results[…]["data"]["react_synthesis"]`. `_format_status_messages()` (in `formatters/agent_results.py`) surfaces it verbatim as the authoritative current-turn data the response LLM reformulates. Writer and reader use the same `FIELD_REACT_SYNTHESIS` constant, so the contract cannot drift (a missing/renamed key previously dropped the answer into a `"Statut inconnu"` status message, forcing the response LLM to reconstruct one).

2. **No reasoning leak** — `react_setup` injects the `react_agent_prompt` (with its PLAN/ACT/OBSERVE/CROSS-CHECK `<Workflow>` and tool-calling role) as `SystemMessage`s that accumulate in `state["messages"]`. `filter_for_llm_context()` (in `utils/message_filters.py`) **excludes every internal-scaffolding `SystemMessage`** from the response LLM's conversational context, allowlisting only the compaction summary (matched via `COMPACTION_SUMMARY_MARKER`, the message that carries compacted history). Without this, the response LLM mimics the agent's reasoning structure (`PLAN … OBSERVATION … CROSS-CHECK …`) or impersonates its role instead of answering.

3. **What the turn DID is the model's own act** (ADR-263 §23) — the response LLM never sees a tool result, so the pipeline's per-tool confirmation (« Image generated successfully and will be displayed automatically ») has no ReAct counterpart. `build_performed_actions_block` (`services/performed_actions_directive.py`, the sibling of the failures directive) reads the run's SUCCEEDED effects from the register (minus those whose manifest declares `REASON_INTERNAL_CONTEXT` — a skill activated is plumbing, not an answer), and `_build_response_chain` states them in their own system block (`response_directive_performed_actions.txt`) between the directives and the data: done with the model's own tools, an image or document among them already displayed. Never as data lines beside the answer — measured, a bare « Image générée : … » there read as somebody else's caption (a denial the person saw) or as a second image (3 answers out of 100); the directive: 0 out of 100 for both, including a caption-only answer.

4. **Single, de-duplicated stream** — LangGraph `stream_mode="messages"` emits **both** the response LLM's token deltas (`AIMessageChunk`) and the complete post-processed `AIMessage` the node returns to the `messages` channel. `StreamingService._process_messages_chunk()` streams the deltas only and skips the complete message once deltas have been seen (with a non-streaming fallback that emits it when no delta occurred), so the reply is never shown twice. The canonical post-processed content (HTML cards, psyche-tag cleanup) is still delivered by the `content_replacement` chunk after the stream loop.

## Initiative enrichment on the nominal path (ADR-070 / ADR-062)

When `INITIATIVE_ENABLED` **and** `INITIATIVE_REACT_ENABLED` are set, the nominal ReAct path routes `react_finalize → initiative → response` instead of `react_finalize → response`. The conditional edge `route_from_react_finalize` (in `nodes/routing.py`) gates this; the **draft** path (`react_execute_tools → draft_critique → initiative`) is wired independently and is never gated by the flag, so default-off (the default) is byte-identical to the pre-amendment behaviour.

The existing pipeline `initiative_node` is reused almost as-is — its pre-filter reads `query_intelligence.domains`, its execution summary reads `current_turn_registry`, and the per-request tool manifests are all already populated in ReAct. Two ReAct-specific adaptations live outside the node:

- `route_from_initiative` short-circuits to `response` in ReAct (`execution_mode == "react"`): there is no orchestrator loop to re-evaluate against, so exactly one enrichment pass runs.
- `response_node` **merges** the ReAct answer (`{turn}:react_agent`) with any Initiative entry (`{turn}:initiative`) via `merge_react_synthesis_result` (`orchestration/tool_data_projection.py`, idempotent on the react key) instead of the previous `if not agent_results` gate, which would otherwise have dropped the answer once Initiative wrote its results first. A ReAct-only `<ProactiveFindings>` prompt directive invites the response LLM to weave the proactive findings (already present via `data_for_filtering`) into the reply; the suggestion uses the existing `<InitiativeSuggestion>` injection.

One node-level fix made this work in ReAct: `_format_execution_summary` now normalizes registry items in both `dict` form (pipeline, after a checkpoint round-trip) and live Pydantic `RegistryItem` form (ReAct, built in-memory by `react_execute_tools`). It previously skipped the latter, so the summary collapsed to `"No execution results."` and the Initiative LLM declined to act.

## Turn isolation & data-precision guidance (2026-07)

Two field bugs fixed on the ReAct path (see [ADR-090](../architecture/ADR-090-Semantic-Layer-Governance.md) §4 for the second):

1. **Cross-turn `current_turn_registry` leak** — nothing purged the per-turn registry at the start of a ReAct turn, so the value restored from the previous turn's checkpoint seeded `react_execute_tools`' intra-turn accumulation, and the response node re-displayed last turn's data (e.g. the previous "4 upcoming events" answer inside a route reply — through BOTH the synthesis text and the SSE data cards). Fixes:
   - `react_setup_node` returns `current_turn_registry: {}` — per-turn purge, mirroring the pipeline where `task_orchestrator` overwrites it ("no merge for display", 2025-12-31 bugfix that had never been ported to ReAct). HITL draft resumes re-enter AFTER setup, so mid-turn items are never dropped; the cross-turn `registry` (merge reducer) is untouched for context resolution.
   - The response node's ReAct passthrough no longer falls back to the cross-turn `registry` when `current_turn_registry` is empty — that fallback tagged EVERY historical item as a registry_update of the current turn, bypassing `_filter_registry_by_current_turn`. A tool-less ReAct turn now legitimately yields no data cards (REFERENCE turns keep their dedicated `resolved_context` path).

2. **Approximate values instead of exact lookups** — the ReAct system prompt now carries a generic PRECISION rule ("memory context tells you WHO, tools give exact values — retrieve the exact value with the lookup tool BEFORE calling the consumer tool") and a `<CrossDomainDataTypes>` section fed by `generate_semantic_dependencies_for_prompt()` (the same ontology ∪ manifests links the pipeline planner receives), so e.g. a route destination is fetched from the contact's exact address rather than a city name recalled from memory.

## Token Tracking

Token tracking works for all providers through the `TokenTrackingCallback`:
- The `node_breakdown` in tracking summary aggregates tokens by node name (sum across iterations)
- Usage is read by ONE reader for every provider (`infrastructure/llm/usage_metadata.py`); OpenAI
  models run on the native Responses API (`providers/responses_adapter.py`), Chat Completions
  being only the fallback when the Responses API is unavailable

Safety limits, all read through `react_exit_reason()` (see « Progress-earned iterations »):
- **Iterations**: the adaptive starting budget (`REACT_ITERATIONS_BASE`,
  `REACT_ITERATIONS_PER_EXTRA_DOMAIN`), extended by production, under the ceiling
  `REACT_AGENT_MAX_ITERATIONS`
- **Reasoning time**: `REACT_AGENT_TIMEOUT_SECONDS` bounds the time charged by
  `react_call_model`, never the wall clock of the turn (ADR-170)
- **Tool time**: `REACT_TOOL_BUDGET_SECONDS` bounds the time spent inside tools (ADR-256)

## Skills Integration

Skills are available to the ReAct agent through the same mechanism as the pipeline:
- The filtered L1 skills catalogue is injected as a `SystemMessage` in `react_setup`
- The 4 skill tools (`activate_skill_tool`, `run_skill_script`, `read_skill_resource`, `import_user_skill` — ADR-118) are in the tool catalogue and available to the ReAct agent
- Active skill filtering uses `active_skills_ctx` (same per-request context as pipeline)

## Sandboxed Python (ADR-249)

The ReAct agent can write a short Python script and run it, to answer questions a language
model answers *plausibly* rather than correctly: arithmetic over many rows, joins by key,
timezone-aware durations, deduplication.

**No new sandbox was built.** `run_python_tool`
(`src/domains/agents/tools/python_sandbox_tools.py`) calls
`SkillExecutor.execute_source()`, which shares `_run_source_in_container()` with the rich
skills path — one implementation, therefore one set of isolation flags: throwaway container,
no Docker socket, `--network none`, read-only rootfs, uid 65534, all capabilities dropped
(SEC-001). The **legacy in-process sandbox mode is refused** for model-written code: it only
isolates when the API runs as root, an acceptable trade-off for a skill a user installed
deliberately, not for code a model wrote after reading an e-mail. Fail closed, never a
fallback.

**ReAct only, enforced twice.** The manifest
(`src/domains/agents/python_sandbox/catalogue_manifests.py`) declares
`execution_modes=frozenset({EXECUTION_MODE_REACT})` and **every** reader of the catalogue
applies `manifests_for_mode`, so the planner never sees the tool: a planner that saw it
would schedule a step execution then refuses — a dead end invented for the user. The tool
then re-reads `execution_mode` from the typed runtime context (ADR-231) at call time. One
enforcement would have been a trap; two are a contract.

**Everything enforced is published** (ADR-184): the manifest and the `<Computation>` block
state the four jobs (calculate, diagnose, fill a gap, transform), the absence of database and
writable filesystem beyond `/tmp`, the library list rendered from ONE table
(`python_sandbox/libraries.py` — every distribution pinned directly in `requirements.txt`,
imported by the CI on the lockfile and by `task sandbox:libraries:check` inside the built
image), every bound from the setting that enforces it — and say explicitly when *not* to use
the tool.

**The turn's data travels on stdin**, never copied into the source: copying would pay for
those tokens twice and truncate exactly the large cases that justify the feature. The
per-turn run budget lives in **graph state**, seeded into a ContextVar at the start of each
node execution and drained back at the end — a `ContextVar.set()` inside one asyncio task is
invisible to a sibling task, and a graph executor may run each node in its own (measured:
same task 42, separate tasks 0).

**Output is untrusted, code is auditable.** Results carry
`structured_data={"content_trust": "untrusted", ...}` exactly like an e-mail body; the
source and its stated purpose are surfaced to **administrators only**, in the debug panel's
ReAct section — for THIS turn: `react_scripts` joined `react_turn_reset()` (the thread is the
conversation, and the list used to grow for its whole life). Hiding the code would buy no
security — the model wrote it, it is already in context — and would cost all verifiability.

### Network runs (ADR-298)

A run that declares `hosts` joins the `lia-sandbox` internal Docker network, whose only routed
member is the iron-proxy sibling container: HTTPS only, through the proxy, to the declared
hosts — a raw socket, a DNS query, an undeclared host or a private address has nowhere to go.
Every declared host has one of five statuses (`egress/hosts.py`): `connector` (a host of the
person's own active API-key connectors, derived from the client classes), `operator`
(`PYTHON_SANDBOX_EGRESS_HOSTS`), `grant` (what the person allowed before), `skill_key` (the
host of a key the person typed for the skill whose command runs — permitted for that run,
without the turn's data; ADR-298 amendment 2026-12-04) or `unknown`.

- **A credential never enters the container.** The script reads a per-run token from
  `os.environ["LIA_KEY_<CONNECTOR>"]` and puts it in the carrier the client class declares
  (header or query parameter); the proxy swaps it for the person's real key on that host
  alone. The ruleset is rendered from a Redis registry of live runs (`egress/registry.py`,
  `egress/publisher.py`) and reloaded through the management API before the container
  starts; a reload the proxy refuses is a run that never starts (fail closed, counted as
  `proxy_unavailable`). Measured on dev: `task sandbox:egress:probe`.
- **Nor does it come back out.** A service may quote the key it received; the run's real
  keys are removed from what the script prints, and from a skill command's output and files
  (masked in place), as written and URL-encoded (`egress/scrub.py`, ADR-298 amendment
  2026-10-13 b).
- **An unknown host is asked, with three answers** — allow with the turn's data, allow
  without it (stdin then carries no items), refuse — through a `SANDBOX_EGRESS` card
  (`egress/draft.py`). The question is settled IN the loop (`nodes/react_egress_question.py`):
  the node raises the interrupt like a mutation tool's confirmation, and on resume re-invokes
  the SAME call with the answer bound to it (`tool_path.approved_for_call`), so the model goes
  on with its plan — a dispatched draft would have answered from the run's result and dropped
  every later step (measured 2026-09-18). A question costs none of the turn's runs. The answer
  becomes a grant (`sandbox_egress_grants`); past `PYTHON_SANDBOX_MAX_GRANTS_PER_USER` it holds
  for its run alone. The person reviews and revokes grants from *Settings › Skill permissions*
  — one by one, or all at once after a confirmation (`DELETE /sandbox/egress-grants/all`, one
  statement, the exact count said back) — and allows a host there by hand (ADR-327 lot 3). The question is settled for ANY sandbox
  tool that declares hosts — `run_python_tool` and a skill's `run_skill_command` alike, the
  card's purpose then being the skill and its command — and ONLY here: outside the loop (the skill runner in the response
  node, a pipeline step) and inside a loop nobody watches (a routine — the predicate of the
  ADR-263 amendment 2026-10-13) nothing could answer the card, so
  `tool_path.question_settleable()` is false and the tool refuses, naming that setting.
- **The prompt offers what the account may reach** (`react_prompt.network_available`): the
  network section of `<Computation>` is rendered only when the egress capability is on (and
  `<ApplicationSettings>` only when a tool of the settings catalogue is bound — ADR-293
  amendment 2026-10-12), and
  lists the reachable hosts with their token variable and carrier. Measured 2026-09-18: told
  « `LIA_KEY_X` in the header », the model sent the variable's NAME as the value; the line now
  spells `os.environ[...]` and the next turn reached Brave with the swapped key.
- **A network run is an action** claimed before the container starts and closed from the
  result (`effects/in_turn_effects.py`, capability `python_sandbox_network`); a run without
  hosts stays pass-through, as ADR-249 made it.

## Configuration

What each key bounds. Its default lives in `apps/api/src/core/constants.py`, the value the
templates document (and production runs) in `.env.example` / `.env.prod.example`, next to the key:
this page restates neither, so it cannot drift from them.

| Key | What it governs |
|---|---|
| `REACT_AGENT_ENABLED` | The loop exists on the instance (off: every turn plans in the pipeline) |
| `REACT_ITERATIONS_BASE`, `REACT_ITERATIONS_PER_EXTRA_DOMAIN` | The iterations a turn STARTS with, from the domains it spans (ADR-238) |
| `REACT_PROGRESS_EXTENSION_ENABLED`, `REACT_ITERATIONS_PROGRESS_EXTENSION` | Productive iterations buy more, block by block (ADR-248) |
| `REACT_AGENT_MAX_ITERATIONS` | The hard ceiling no extension passes |
| `REACT_AGENT_TIMEOUT_SECONDS` | The loop's own reasoning time, charged by `react_call_model` (ADR-170) |
| `REACT_TOOL_BUDGET_SECONDS` | The time spent inside tools (ADR-256) |
| `REACT_AGENT_MAX_TOOLS` | Safety-net cap on bound tools (resolved count, post-expansion) |
| `REACT_TOOL_SEMANTIC_TOP_K` | Semantic slice of the global ranking bound beside domains and family coverage (0 = every tool, the cap alone) — ADR-293 |
| `REACT_CROSS_TURN_CACHE_ENABLED` | The exchange rhythm of an account that never chose (true = frequent) — ADR-308, ADR-311 |
| `REACT_CROSS_TURN_CACHE_MAX_WINDOW_FRACTION` | Beyond this share of the slot's window, a frequent turn keeps the relevance selection |
| `REACT_CROSS_TURN_HISTORY_BLOCK_FRACTION` | For frequent exchanges, the loop's history drops by blocks of this share of its window — ADR-309 |
| `PROMPT_CACHE_EXTENDED_TTL_ENABLED` | A frequent turn a person waits for keeps its cache read points for the provider's extended lifetime — ADR-362 |
| `REACT_AGENT_HISTORY_WINDOW_TURNS` | Conversation history window |
| `REACT_RECOVERY_PASSES_MAX` | Recovery passes a gap buys per turn (0 = off) — ADR-310 |
| `REACT_MCP_EXPAND_ITERATIVE_ENABLED` | Iterative MCP servers expanded into their tools (MCP App servers always keep their task tool) |
| `INITIATIVE_REACT_ENABLED` | The Initiative phase on the loop's nominal path (the pipeline reads `INITIATIVE_ENABLED`) |
| `PYTHON_SANDBOX_TOOL_ENABLED`, `PYTHON_SANDBOX_MAX_RUNS_PER_TURN`, `PYTHON_SANDBOX_RATE_LIMIT_CALLS`, `PYTHON_SANDBOX_RATE_LIMIT_WINDOW` | Ephemeral Python (ADR-249), in the container skills sandbox |
| `PYTHON_SANDBOX_EGRESS_ENABLED`, `PYTHON_SANDBOX_EGRESS_ASK_ENABLED`, `PYTHON_SANDBOX_EGRESS_HOSTS`, `PYTHON_SANDBOX_MAX_HOSTS_PER_RUN`, `PYTHON_SANDBOX_MAX_GRANTS_PER_USER`, `PYTHON_SANDBOX_NETWORK_TIMEOUT_SECONDS` | Network runs (ADR-298), through the compose file's `egress` service |

LLM type: `react_agent` — configurable in admin LLM config panel.
Default: the `react_agent` entry of `LLM_DEFAULTS` (`apps/api/src/domains/llm_config/constants.py`); a deployment's own configuration lives in `llm_config_overrides`.

## Streaming Step Visibility (v1.16.2)

During ReAct execution, the frontend displays accumulated execution steps in real time:

1. **Node-level steps**: Each ReAct node transition (`react_setup` → `react_call_model` → `react_execute_tools` → `react_finalize`) emits an `execution_step` SSE event via the "updates" stream mode.

2. **Per-tool steps**: When `react_call_model` produces an AIMessage with `tool_calls`, the streaming service inspects the state delta and emits individual `execution_step` events for each tool (e.g., "Retrieving contacts...", "Retrieving events..."), using the tool catalogue's `DisplayMetadata` for emoji and i18n_key.

3. **No reasoning is shown**: the node step carries its emoji and label only. `react_call_model` asks its model one request, in one piece, whose failure is the turn's. The live reasoning channel was retired on 2026-12-23 (ADR-087 amendment of that day), the post-hoc `detail` snippet with its extractor before it (ADR-323).

4. **Frontend accumulation**: Steps are accumulated in a multi-line progress message (not replaced). All steps remain visible until the first response token arrives. Deduplication by `i18n_key` prevents duplicates.

## Key Files

| File | Purpose |
|------|---------|
| `src/domains/agents/nodes/react_nodes.py` | 4 node functions, iteration budget, exit reasons |
| `src/domains/agents/nodes/react_output_guard.py` | What a model call writes: a reply cut at its budget or declined never reaches the thread (ADR-275, ADR-310, amended) |
| `src/domains/agents/utils/unreadable_calls.py` | A call whose arguments did not read is answered where it was written, in the loop and in the sub-loops |
| `src/domains/agents/prompts/scratchpad.py` | The written reasoning, asked only of a model that may be asked (ADR-310, amended) |
| `src/domains/agents/utils/react_budget.py` | The ONE stop predicate, its finalize reader, the turn-start reset |
| `src/domains/agents/nodes/react_context.py` | Memory/context blocks, at pipeline parity (ADR-248) |
| `src/domains/agents/nodes/react_recovery.py` | The recovery protocol: the declaration's reader, the predicate, the node, the transient directive, the outcome (ADR-310) |
| `src/domains/agents/nodes/react_shown.py` | What a call is shown beside the thread, never written to it: recovery passes and notes, ordered by when they happened (ADR-310, ADR-385) |
| `src/domains/agents/nodes/react_turn_notes.py` | The person's notes in a turn: recorded, shown in place, folded into the question at the exit (ADR-385) |
| `src/domains/agents/api/turn_notes.py` | The door: open the notes, read and archive what joined, close them (ADR-385) |
| `src/domains/agents/tools/python_sandbox_tools.py` | `run_python_tool` + per-turn run budget (ADR-249) |
| `src/domains/agents/python_sandbox/catalogue_manifests.py` | Manifest: ReAct-only, published bounds |
| `src/domains/agents/tools/react_tool_wrapper.py` | Tool wrapper: per-item projection under a token budget, stated cut, registry collection (ADR-286) |
| `src/domains/agents/services/react_tool_selector.py` | Tool selection by relevance: detected domains, family coverage, semantic slice, stable-sort cap (ADR-293) |
| `src/domains/agents/services/performed_actions_directive.py` | The turn's succeeded acts, from the register, stated to the response model as its own (ADR-263 §23) |
| `src/domains/agents/prompts/v1/react_agent_prompt.txt` | System prompt |
| `src/domains/agents/prompts/v1/react_recovery_directive.txt` | What a recovery pass tells the model (ADR-310) |
| `src/domains/agents/prompts/v1/react_turn_note_lines.txt` | The line that frames the person's note (ADR-385) |
| `src/domains/agents/nodes/routing.py` | `route_from_react_call_model()` |
| `src/domains/agents/graph.py` | Graph wiring (edges + conditional) |
| `src/domains/agents/models.py` | State fields (react_*, schema 1.2) |
| `src/domains/agents/utils/execution_metadata.py` | Debug panel display metadata |
| `docs/architecture/ADR-070-ReAct-Execution-Mode.md` | Architecture decision record |
| `docs/architecture/ADR-248-React-Memory-Parity-And-Progress-Earned-Budget.md` | Memory parity, truncation honesty, earned budget |
| `docs/architecture/ADR-249-Ephemeral-Python-In-The-Existing-Sandbox.md` | Sandboxed scripts |
| `docs/architecture/ADR-310-ReAct-Turn-Judged-On-Its-Result.md` | The recovery pass, the ladder, absolute dates |
| `docs/architecture/ADR-385-A-Note-Joins-The-Answer-Being-Written.md` | The person's note read by the loop at its next call |
| `docs/architecture/ADR-275-Truncated-Structured-Output-Is-A-Refusal.md` | A cut output is a refusal — structured doors, and the loop (2026-09-27 amendment) |
