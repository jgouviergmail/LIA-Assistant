# ADR-107: Dead-Code Remediation (S7) — Removal of the v3 Autonomy Engines, Plan-Level Approval Framework, and Ghost HITL Orchestrator

**Status**: ✅ IMPLEMENTED (2026-07-07)
**Author**: Claude Code (Opus 4.8)
**Related**: [ADR-070](ADR-070-ReAct-Execution-Mode.md) (execution modes), [ADR-092](ADR-092-Replay-Safe-HITL-Interrupts.md) (replay-safe interrupts), [ADR-106](ADR-106-HITL-Contract-Coherence.md) (HITL contract — documented `approval_gate` as pass-through)

## Context

The 2026-07 full-codebase audit flagged ~5,800 lines of dead code (finding S7).
Cluster-by-cluster investigation confirmed the finding and **grew it**: several
"live-looking" subsystems were only reachable from other dead code, and one
service was instantiated at startup but never called afterwards (a *ghost
service*). Dead code here was not inert: it dragged along inert settings,
orphaned Prometheus metric definitions, Grafana panels that could never show
data, phantom tests that faked coverage, and docstrings describing behavior the
code no longer had.

Evidence method (each cluster, before deletion): all-scopes grep → AST
import-graph startup-closure analysis → runtime *simulated deletion* (an import
hook making the modules invisible while importing `src.main` and running the
full test suite) → per-cluster green-baseline / delete / green-suite /
fresh-Docker-boot cycle.

## Decision

Remove the dead code in five validated clusters; keep every element proven
live. Roughly **−13,600 lines** total (prod + phantom tests + observability).

**Removed:**

1. **`manifest_builder.py`** (fluent `ToolManifestBuilder`, 717 L) + 2 phantom
   test files. `ToolManifest` itself lives in `registry/catalogue.py`; the one
   TYPE_CHECKING import in `smart_catalogue_service` was repointed there.
2. **`state_keys.py`** (258 L) + its test — a parallel, unused copy of the
   state-key constants (the live ones are in `agents/constants.py`).
3. **Contacts v2** (`contacts_models.py` + `contacts_validators.py`, 737 L) +
   2 phantom tests + a stale debug script. The live contact tools never
   imported them.
4. **v3 autonomy engines**: `autonomous_executor.py`, `feedback_loop.py`,
   `relevance_engine.py`, the `agents/v3/` barrel (2,095 L), their inert
   config (`V3ExecutorConfig`/`V3RelevanceConfig`/`V3FeedbackLoopConfig`/
   `V3PromptConfig` + factories), 9 settings fields, 9 constants, 9 env vars
   in both templates, the 3 dead sections of `get_debug_thresholds()`, and
   the 3 dead test classes of `test_v3_architecture.py`.
5. **Plan-level approval framework + ghost HITL orchestrator**:
   `plan_editor.py` (766 L), the `services/approval/` package (evaluator +
   strategies, 452 L), the 4 dead helpers of `approval_gate_node.py`
   (626 → 130 L), the dead schema classes (`PlanApprovalRequest`,
   `PlanModification`, `PlanApprovalDecision`, `ApprovalEvaluation`,
   `PlanApprovalAudit`), the never-written `approval_evaluation` state field,
   **`hitl_orchestrator.py` (987 L — instantiated in `graph_management` but
   its instance was never accessed; proven by running the full suite with the
   module blocked)** and its `hitl/policies/` package (785 L, imported only by
   the ghost), 18 orphaned Prometheus metric definitions, 7 phantom test files
   (including `test_hitl_flows_e2e.py`, which patched a module deleted long
   before this work).

**Follow-up debt also cleaned in the same change:**

- `i18n_v3.py`: the 7 `V3Messages` methods + 11 translation dicts only the
  removed engines consumed (−381 L); module docstring updated.
- Observability sync: 11 recording rules and 7 alert rules over now-absent
  metrics removed (`promtool check rules` green, 86 rules left); 23 dead
  panels removed from Grafana dashboards `07-agents-pipeline` and `08-hitl`
  (they already rendered "no data": the removed metrics were labeled and thus
  never emitted series).

**Kept (proven live — do not re-remove):**

- `approval_gate_node` itself: still wired in the graph as an explicit
  pass-through (plan-level HITL is superseded by tool-level HITL, see
  ADR-106). Re-enabling plan-level approval means restoring an `interrupt()`
  in this node — no graph rewiring needed.
- `PlanSummary` / `StepSummary` and `PlanApprovalInteraction`: the HITL
  interaction registry **falls back to `PLAN_APPROVAL`** for unknown
  `action_type` values, so this path is the live safety net of the streaming
  HITL dispatch.
- `i18n_v3.V3Messages` (display cards), `V3RoutingConfig` (query analyzer via
  the `get_routing_thresholds` alias), `V3DisplayConfig`, all `for_each_*` and
  `hitl_plan_approval_question_duration` metrics, and the
  `hitl_classifier` / `hitl_question_generator` attributes of
  `GraphManagementMixin`.

## Consequences

- **Positive**: ~13,600 fewer lines to maintain; no more phantom tests faking
  coverage (removed tests covered only removed code, so live-code coverage is
  unchanged); honest docstrings; `/metrics` and dashboards no longer advertise
  series that can never exist; the "settings + code + tests + metrics + panels"
  cost of every future change shrinks accordingly.
- **Neutral / watch**: the `alert_rules.yml*` family is itself unloaded
  configuration (Prometheus `rule_files` only loads `recording_rules.yml` and
  alerting is disabled) — the live file was synced anyway, the 4 archive
  variants were left as historical snapshots; candidates for a future cleanup.
- **Rollback**: plain git history; every cluster is a self-contained deletion.

## Verification

Per cluster: green baseline → deletion → full suite green with **zero new
failures** (pass-count deltas exactly equal to the removed phantom tests) →
fresh Docker boot to `healthy` (`Application startup complete`, scheduler up).
Final audit pass: 10,982 tests collected with 0 import errors; previously
uncovered test dirs executed (411 green); ruff/black green repo-wide; mypy
green on all 848 source files; `/health` 200; `/metrics` checked for kept
(present) and removed (absent) metric names; every kept boundary exercised at
runtime in the container (including the registry fallback
`unknown action_type → PlanApprovalInteraction`).

## Amendment 2026-12-04 — the planner's former surface, and what only it read

The dashboard audit of 2026-12-03 (ADR-333) had stopped at six methods that hosted
instrumentation nothing could reach. Followed to the end, the thread held about 2,000 lines
of production code and 590 of tests.

**Evidence method.** Every name was searched as syntax (attribute, bare name, import,
short string) over `apps/api/src`, `apps/api/scripts`, `scripts` and `alembic`; a mention in
prose never counted as a caller. A removal was made only once no production caller
remained, its tests were re-pointed first where they proved something live, and each step
was followed by its own suites.

**Removed.**

1. **`AgentRegistry`'s catalogue exports** — `export_for_prompt`,
   `export_for_prompt_filtered`, `export_catalogue`, their two caches and TTL constants,
   and the readers nothing called (`get_agent_manifest`, `rebuild_agent`, `is_registered`,
   `is_built`, `clear_cache`, `get_tools_requiring_hitl`, four semantic-type lookups). The
   planner's catalogue is built by `SmartCatalogueService` from the turn catalogue. With
   them: `catalogue.requires_user_approval`, `ASKING_POLICIES`, `AgentManifestNotFound`.
2. **`PlanValidator.validate_plan`** and its two helpers, the entry for a plan written as a
   dictionary. The planner calls `validate_execution_plan`. The suite that tested the old
   entry was ported onto the live one through a small adapter: its 31 tests passed
   unchanged, which is the proof both entries shared their rules.
3. **`DraftService.process_draft_action`** and its four helpers, with
   `drafts/action_models.py`. A confirmed draft is executed by
   `services/draft_executor.py`; fifteen docstrings named the dead method as their caller.
4. **`OrchestrationService.execute_graph`** and `GraphChunk`.
5. **The progressive catalogue fallback of `TokenCounterService`** — six methods,
   `FallbackLevel`, `clear_cache`, `reset_token_counter`. The service keeps counting.
6. **`RedisRateLimiter.get_current_usage`.** The integration suite that used it as its
   oracle reads the window in Redis itself.
7. **Six settings left without a reader**, with their constants, their lines in the two
   templates that carried them and in the two live environment files (backed up; Compose
   resolved the same configuration, the six keys apart): `TOKEN_THRESHOLD_SAFE`, `_WARNING`,
   `_CRITICAL`, `_MAX`, `PLANNER_MAX_STEPS`, `PLANNER_MAX_COST_USD`.
8. **Two deployment scripts** (`scripts/monitoring/deploy_hitl_metrics.{sh,ps1}`) that
   validated a rule file and a dashboard that no longer exist.

**What the removal showed — three facts that were true before it.**

- **No setting bounds a plan's step count or its estimated cost.** `PLANNER_MAX_STEPS` and
  `PLANNER_MAX_COST_USD` were read by the two exports alone. No commit of this repository
  shows a node handing them to the validator (`ValidationContext.max_steps`, `budget_usd`) —
  only `docs/technical/PLANNER.md` does, in excerpts of an earlier node — and a verdict is not
  a failure anyway (ADR-184).
  The validator can still judge both when a context carries them. A plan is bounded today by
  what the catalogue offers, by `for_each_max`, and by the account's and the instance's
  ceilings (ADR-272). Restoring a real bound is a decision of its own: a setting, the context,
  a sentence of the planner prompt (ADR-184: enforced means published) and a guard.
- **The planner was never told which tools ask for confirmation.** ADR-263 corrected
  `requires_approval` so that it told the truth — on `export_for_prompt`, which nothing
  called. The live catalogue has never carried it, and the confirmation never depended on
  it: the tool's own gate asks (`mutation_policy`, `registry/confirmation_rule`). The flag
  and its guard left with the export.
- **The domain index is written and no longer read.** `_domain_to_agents` and
  `_domain_to_tools` served the filtered export. The pass that builds them stays: it is
  called at boot and still warns about an agent whose domain the taxonomy does not know.

**Left as they are, named.** `Draft.mark_executed`, `mark_failed` and `mark_cancelled`
(`drafts/models.py`) have no caller, and `mark_modified` only tests: the draft's lifecycle
moved to the executor. Forty-nine other settings fields had no reader before this change —
measured by name, not verified one by one.

**Verification.** Ruff, Black and MyPy on every touched file; the unit suites of the touched
areas, the registry smoke test and the boot step with every gate open included; the
`tests/agents` suite CI runs; the rate limiter's integration suite against a real Redis.

## Amendment 2026-12-04 (b) — forty-nine settings with no reader, verified one by one

The morning's amendment named forty-nine settings fields no code named — a count by name,
not a verdict. Each was then traced through the whole repository (Python, compose files,
shell scripts, the web app, the templates), and its default and its concept were followed
to whatever does the job today.

**Four are live.** `health_metrics_{heart_rate,steps}_{min,max}` are read by a computed name,
`getattr(settings, f"health_metrics_{spec.kind}_min", …)` (`health_metrics/kinds.py`), which
a count by name cannot see.

**Forty-five are removed** — fields, the thirty-six defaults only they read, the two
templates and the two live environment files (34 keys; every live value equalled the code's
default, so no deployment loses a choice, and Compose resolves the same configuration for
every service and profile, those names apart). None had a function to drive:

| Settings | Why nothing reads them |
|---|---|
| `apple_smtp_daily_limit`, `apple_smtp_max_recipients`, `apple_smtp_max_size_mb` | Apple's own limits. The size is checked before sending by `APPLE_MAIL_MESSAGE_MAX_BYTES`; the other two are Apple's refusal, reported as such |
| `approval_cost_threshold_usd`, `approval_auto_approve_roles`, `approval_sensitive_classifications` | The plan-level approval gate is a pass-through: confirmation is asked by the tool's own gate |
| `browser_max_pages_per_session`, `browser_rate_limit_expensive_{calls,window}` | A browser session keeps one page (popups are closed); no browser tool is of the expensive category — screenshots travel with each action |
| `channel_rate_limit_global_per_second` | Only the per-user inbound limit exists |
| `default_item_confidence`, `format_truncate_subject_length`, `tool_approval_cleanup_days`, `image_generation_max_images_per_request` | No code applies them: no default item confidence, no subject truncation, no approval cleanup job, one image per call |
| `diagnostics_failure_context_max_entries` | `failure_context.MAX_FAILURES` holds the bound (the same 10) |
| `evaluator_pipeline_send_to_langfuse` | Named only in a docstring example: the scores go to a Prometheus histogram |
| `fcm_default_ttl`, `fcm_token_cleanup_days` | No message sets a TTL (the vendor's default applies); the token cleanup had no caller and left with them |
| `habits_presence_client_throttle_minutes` | The web app throttles on its own build variable (`NEXT_PUBLIC_PRESENCE_THROTTLE_MINUTES`) |
| `hitl_ambiguous_confidence_threshold`, `hitl_low_confidence_threshold`, `hitl_max_wait_seconds` | The classifier applies no such threshold; a pending question already ends with its Redis record (`HITL_PENDING_DATA_TTL_SECONDS`) — the timeout registry's pending decision is closed |
| `interest_content_max_length` | Nothing truncates the notification's content to it (its twin constant was unread too) |
| `mcp_description_llm_*` (nine), `memory_extraction_{max_tokens,top_p,frequency_penalty,presence_penalty}` | A model call takes its configuration from its slot (`mcp_description`, `memory_extraction`: code defaults, then the administrator's overrides) |
| `mcp_health_check_interval_seconds` | No periodic MCP health check runs |
| `psyche_self_efficacy_prior_weight` | Its only consumer, `PsycheEngine.update_self_efficacy`, had no caller since ADR-348 and left with it |
| `query_engine_similarity_threshold`, `semantic_domain_{hard,soft}_threshold`, `v3_domain_{score_delta_min,secondary_threshold,min_range_for_discrimination}` | The engines read values of their own; the domain selection these thresholds described no longer exists |
| `use_html_rendering` (a field of `V3DisplayConfig`, no setting) | Always passed `True`, read by nothing |

**Nothing was wired blind.** Wiring a setting whose value differs from what the code applies
changes behaviour, so three differences were measured, then decided the same day:

- **The local query engine keeps 0.85.** Replayed offline on the corpus of
  `scripts/test_similarity_thresholds.py` (19 pairs, the engine's own `SequenceMatcher`
  ratio), 0.85 finds 13 of the 14 duplicates and typos the corpus says to detect and none of
  its 5 unrelated pairs; 0.93 finds 10. The 0.93 « calibration » of 2026-04-09 counted the
  typos as noise, against the corpus's own label. The value is now a named constant
  (`LOCAL_QUERY_SIMILARITY_THRESHOLD_DEFAULT`) carrying that measurement.
- **The semantic tool selector applied neither pair.** It has selected by calibrated
  probability, with no absolute threshold, since ADR-242: the module's 0.70/0.60 were as dead
  as the settings' 0.75/0.65, kept « for backwards compatibility » and exported for nobody.
  They are deleted, and `SEMANTIC_ROUTER.md`, which showed them and an `initialize()`
  signature taking them that does not exist, now shows the three values the selector reads.
- **A push now lives a day.** With no lifetime, Firebase keeps a push four weeks for an
  offline device, and a phone switched on after a weekend shows reminders of moments already
  past; past the lifetime Firebase drops the push, and what LIA archived in the app stays.
  `FCM_MESSAGE_TTL_SECONDS` (24 hours by default, bounded by Firebase's own four weeks) is set
  on every push in the form each platform reads (`delivery_payload.push_lifetime`), the
  administrator's broadcast included, which built its message by hand.

**Also found, then removed the same day.** `scripts/validate_config.py` still checked the six
settings this morning removed: they left it with these. Two pieces of code had no production
caller, and the owner asked for both to go:

- **The LLM-as-judge `EvaluationPipeline`** (`infrastructure/llm/evaluation_pipeline.py`, 535
  lines). Production's ledger holds no call of it, ever. It left with everything that existed
  for it alone: its eight `evaluator_*` settings and their constants, the `EVALUATOR_*` keys of
  the templates and of the live files (two template sections went empty and left too), its
  `evaluator` model slot (registry, defaults, display rubric, install contract, the factory's
  vocabulary, the reference seed's row, the admin screen's label in six languages), its spend
  road and the one gate exemption the table held, its output-bound entries, the
  `langfuse_evaluation_score` histogram only it observed, and the panel of dashboard 15 that
  read it — a panel that could never show anything. Production keeps one override row for the
  slot, set from the seed: it is inert (the override cache loads it, no reader asks for it), and
  no migration removes it, to keep today's lot off the revision chain other lots are extending.
- **`MCPClientManager.health_check`**, an on-demand probe only tests called, with the
  `MCPServerStatus` model it alone built. A server's health remains the `mcp_server_health`
  gauge its connection and its shutdown set.

**Verification.** Ruff, Black and MyPy (the whole source tree); the unit suite; the template
parity guard; the Compose proof on the live files (dev and production, every profile).

## Amendment 2026-12-22 — three call variants nobody calls

Owner's decision the same day, after a census of every reference: « oui supprimer ce qui
n'est vraiment plus utilisé ». The census read the syntax tree of the 6,404 Python files
under `apps/api/src`, `apps/api/scripts`, `apps/api/alembic`, `scripts` and `infrastructure`,
comments and docstrings aside: a definition, a re-export, a call, a value handed over, or a
string that could name the function for a dynamic lookup.

**Removed**, each with no caller outside its own tests:

- **`invoke_sync_with_instrumentation`** (`infrastructure/llm/invoke_helpers.py`), the
  synchronous twin of `invoke_with_instrumentation`, re-exported by the package and called by
  nothing. A synchronous model call has no place on an async path either.
- **`HitlQuestionGenerator.generate_confirmation_question`** and
  **`generate_plan_approval_question`** (`agents/services/hitl/question_generator.py`), the
  non-streamed twins of the two `*_stream` methods the interactions call. Their tests went with
  them where they tested nothing else; the prompt they shared with the streamed methods stays
  covered directly (`test_question_generator_prompt.py`). Two classes of the paid end-to-end
  suite `tests/agents/test_hitl_cache_integration.py` called the first one to time « a cache »
  no code places around that call: they left too.

**Kept, on purpose.** `create_agent_wrapper_node` has no production caller either, but it is
one link of a chain: the compiled `query_agent` graph, registered at boot and asked for by
nothing, its model slot, three sub-graph metrics and the panels that read them. Whether that
graph is activated or removed is one decision about the whole chain, taken apart.

**Verification.** Ruff, Black and MyPy; the unit and agents suites; the answer-text door
guard, which named the first function as « returns the reply, to no caller today ».

## Amendment 2026-12-22 (b) — the weekly psyche narrative, and the compiled agent nothing ran

Owner's decision the same evening, on the two questions the morning's amendment left open:
« ok, retire les deux ».

**The weekly psyche narrative.** Every Sunday at 03:00 UTC a job wrote, for each account with
the psyche on, a first-person text into `psyche_states.narrative_identity`. Its owner took it
for what the psyche settings show; that text is another one, written when the page opens
(`GET /psyche/summary`). The narrative had no reader (no screen, no prompt, no route), and its
model call opened no accounting: twelve Sundays of production hold no ledger row for it, while
the job logged three narratives on the last one. Removed: the job (`psyche_dream_cycle`) and
its module, `PsycheService.generate_and_save_narrative`, the prompt `psyche_narrative_prompt`,
the column (migration `74b41eebf34f`), the job's agenda label in six languages, and the word
« narrative » in the full reset's description and card note. The eight narratives production
holds are dropped with the column.

**The compiled agent chain.** `build_generic_agent` compiled LangChain agents by domain. Since
[ADR-371](ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md) it compiled one, `query_agent`,
registered at boot and asked for by nothing (`AgentRegistry.get_agent` had no caller). Measured
before deciding:

- no model call on its slot in a year of production (157,718 calls) nor in development
  (131,321);
- no sample of its three sub-graph series in production's Prometheus, while panels read them;
- its one tool, `local_query_engine_tool`, receives its data through an argument only the
  pipeline executor injects, so this loop could not have fed it: the register holds 58 calls of
  that tool in ReAct mode on two days of September, all failed, before it was restricted to the
  pipeline, and none in pipeline mode since (305 pipeline turns).

Activating it was studied and rejected. LIA has ONE agent loop of its own for a sub-task,
`ReactSubAgentRunner` (browser, MCP, skills, research sub-agents), with the invariants its
failures paid for; this was a second one without them, and the need it named (analysing what a
turn fetched) is served in ReAct mode by `run_python_tool`.

Removed: the `agents/graphs` package (the generic builder, the query agent's builder,
`create_agent_wrapper_node`), the boot registration, the registry's compiled-agent half
(`register_agent`, `get_agent`, `list_agents`, three exceptions), `DynamicDatetimeMiddleware`,
the prompt `query_agent_prompt`, the model slot `query_agent` (registry, defaults, install
contract, the screen's label in six languages, and its override row by the same migration), the
series `langgraph_subgraph_invocations_total`, `langgraph_subgraph_duration_seconds`,
`langgraph_subgraph_tool_calls_total` and `llm_agent_unmapped_total` with their four panels,
one dashboard variable and one recording rule, and the builder's MyPy exemption (the exemption
surface goes from 76 pairs to 72, the baseline lowered with it).

**Kept.**

- The NAME `query_agent`: it is the domain the local query tool and the skills file under.
- `LLMConfig`, the mapping form of a slot override the HITL classifier still builds: it moved
  to `core/llm_agent_config.py`, beside `LLMAgentConfig`.
- The proofs of `SmsModelBoundary` (every provider call of a loop holding SMS evidence
  revalidates consent). They stood on a test-only agent the builder compiled; they were moved
  onto LangChain's own loop, where the consent test failed once the boundary was unmounted
  (checked by mutation). Amendment (c) removed the boundary and those proofs with it.

**Left for a lot of its own**, each anchored outside this removal, in the environment templates
or in a configuration module another lot is editing. Checked the same evening by syntax tree
over the repository's Python: none has a production caller, and none had a running one at the
previous commit, where the builder that mounted all three compiled only the agent nothing ran.

- `create_agent_middleware_stack` (`infrastructure/llm/middleware_config.py`), the two modules
  only it uses (`slot_summarization.py`, `fallback_policy.py`) and the fifteen settings it
  applied. One function of that module is still called, `parse_tool_call_run_limits`, by the
  boot validation of `TOOL_CALL_RUN_LIMITS`. Three of those settings announce a protection no
  call receives: the per-run ceilings on paid tools, the model-call limits and the failover
  chain (`FALLBACK_MODELS`, which ADR-221 already records as not mounted). Production's
  register since 2026-09-05 holds runs past the announced ceilings (an image generated six
  times in one turn for a ceiling of two, one search tool called 41 times for a ceiling of
  six): wired as written they would refuse work production does, so each is the owner's to
  wire on the loops that run, with real figures, or to retire.
- `MessageHistoryMiddleware`, its setting `AGENT_HISTORY_KEEP_LAST` and its bench.
  Both decided the same evening: amendment (d).
- `agents/sms/model_middleware.py`: no loop of the application mounts the boundary. The
  graph's own nodes guard SMS through `guard_sms_state`, and the four sub-loops cannot hold SMS
  evidence: measured on the real registry, a research sub-agent is refused the SMS read tools
  under its default whitelist, under an empty one and when they are named, and the browser,
  MCP and skill loops bind fixed toolsets. That refusal rests on the SMS read tools declaring
  no mutation policy, which nothing states or holds: to declare and guard it, or to mount the
  boundary on `ReactSubAgentRunner`, is a decision about SMS, not about dead code. Decided
  the same evening: amendment (c).

**Verification.** The migration replayed from an empty database (`task db:migrate:replay-check`)
and its downgrade run on the development database; the psyche and SMS integration tests on real
PostgreSQL; the observability lint (every series a panel or a rule reads has a producer); the
unit and agents suites; a test holding the registry's removed half gone
(`tests/agents/test_agent_registry.py`).

## Amendment 2026-12-22 (c) — the SMS model boundary no loop mounted

Owner's decision on the point amendment (b) left open, asked whether to mount the boundary on
the sub-loops or to remove it: « retire ».

`SmsModelBoundary` revalidated, before every model call of a LangChain agent loop, the SMS
copies that loop held against the person's live authority; `SmsSafeSummarization` kept them
out of a history summary. The generic agent builder alone mounted them: on no running loop
since the compiled domain agents left (ADR-371), on none at all since amendment (b).

Measured before deciding, on the real tool registry:

- the graph's own nodes revalidate SMS themselves, through `guard_sms_state` (router, planner,
  the ReAct loop's context and call, response, initiative);
- no sub-loop can hold SMS evidence. A research sub-agent is refused the three SMS read tools
  and the person overview under its default whitelist, under an empty one and when an
  operator names them; the browser, MCP and skill loops bind fixed toolsets that hold none;
  and what the context readers return in a sub-loop is what that sub-loop saved, in a scope
  of its own.

Mounted on `ReactSubAgentRunner`, the boundary would have run on every model call of every
sub-loop for a case that cannot occur. But the refusal that makes it impossible was written
nowhere: it follows from the SMS read tools declaring no mutation policy, while a research
sub-agent admits declared readers only.

**Removed.** `agents/sms/model_middleware.py`, the two functions only it called
(`state_policy.guard_sms_messages`, `message_policy.normalize_sms_messages`), the boundary's
and the summarizer's tests, and the test agent that mounted it.

**Kept.** The proof that the real SMS read tool hands its literal text to the model reading
it, under a LangChain tool node and a real database
(`tests/integration/test_sms_agent_model_flow.py`, which now builds its loop itself), and the
wrapper's own test (`test_model_output.py`).

**Added.** `tests/unit/domains/agents/sms/test_sub_loops_hold_no_sms_guard.py`: every module
that starts a sub-loop is declared with the reason it cannot hold SMS, and a fifth is refused
until declared; every tool the SMS policy knows is placed, a carrier or a reader of the
loop's own space; a research sub-agent is refused every carrier under the three whitelists
above, on the real catalogue; and the failing case is shown on the real chain, an SMS read
manifest declaring `read` being bound. Whoever sees it fail decides to keep SMS out of that
loop or to revalidate inside it.

**Verification.** The guard before and after the removal; the SMS, sub-agent, context,
middleware and model suites; the integration test on real PostgreSQL; Ruff, Black and MyPy;
a syntax-tree census of the repository's Python finding no reference left.

## Amendment 2026-12-22 (d) — the agent middleware stack nothing mounted

Owner's decision on the first point amendment (b) left open, asked whether to remove the dead
stack with its settings and to leave the failover chain for a design proposal of its own:
« oui mais assure toi de faire un travail propre sans effet de bord ».

**What it was.** `create_agent_middleware_stack` assembled seven LangChain agent middlewares
(model-call limits, per-tool call limits, model retry, failover, tool retry, history
summarization on the compaction slot, context editing), and `MessageHistoryMiddleware`
filtered a compiled agent's history. The generic agent builder alone mounted them, on agents
no turn ran; since amendment (b) nothing mounted them at all. Fifteen settings existed for
them alone, validated and documented, three of them announcing a protection no call received.

**Removed.** `infrastructure/llm/middleware_config.py`, `infrastructure/llm/slot_summarization.py`
and `agents/middleware/message_history.py`; the boot validation of the per-tool ceilings
(`validate_tool_call_run_limits`); the settings `SUMMARIZATION_TRIGGER_FRACTION`,
`SUMMARIZATION_KEEP_MESSAGES`, `RETRY_MAX_ATTEMPTS`, `RETRY_BACKOFF_FACTOR`,
`RETRY_INITIAL_DELAY`, `RETRY_MAX_DELAY`, `RETRY_JITTER`, `TOOL_RETRY_MAX_ATTEMPTS`,
`TOOL_RETRY_BACKOFF_FACTOR`, `MODEL_CALL_THREAD_LIMIT`, `MODEL_CALL_RUN_LIMIT`,
`TOOL_CALL_RUN_LIMITS`, `CONTEXT_EDIT_CLEAR_TRIGGER_TOKENS`,
`CONTEXT_EDIT_CLEAR_KEEP_TOOL_RESULTS` and `AGENT_HISTORY_KEEP_LAST`, with their defaults,
their lines in the two environment templates and their ranges in `scripts/validate_config.py`;
their tests; the history bench, its test and its task (`agents:history-tokens:measure`); the
summarizer's two registry declarations (spend road, identity road).

**What bounds a run without them.** Nothing changes for a turn, since none met these
middlewares. A loop is bounded by its iteration budget, a model call by the one retry policy
(`providers/retry_policy.py`), a paid tool by its `@rate_limit`, and spend by the account's and
the instance's ceilings (ADR-272). The conversation is compacted by the compaction node under
its own settings (`COMPACTION_*`), which this removal does not touch.

**Kept: the failover chain.** `FALLBACK_MODELS`, the boot assert that announces the chain
(`failover.assert_failover_chain`), the catalogue preflight that protects its models, the policy
(`KnownOutcomeFallbackMiddleware`) and the function that builds the chain, which moved beside
the policy (`fallback_policy.create_fallback_middleware`). No call enters the chain, as before:
where the calls that run should enter it is the owner's decision, to be proposed as a design
of its own ([ADR-221](ADR-221-Timeout-Par-Emplacement-Applique.md)).

**Left that evening.** `utils/message_filters.enforce_tool_message_pairing`, which the history
middleware alone called, kept no caller. It left the following night, with what hung on it
settled: the amendment of 2026-12-23 below.

**Verification.** A syntax-tree census of the repository's Python finding no reference left to
a removed name; Ruff, Black and MyPy on the whole of `src`; the unit and agents suites; the
environment template parity guard; the development server booting without the removed
validation.

## Amendment 2026-12-23 — the pairing helper leaves, and a history repair is said where it is counted

Owner's decision of 2026-12-22 (23:46), carried out in the night, asked whether to remove
`enforce_tool_message_pairing` and `_repaired_carrier` with their ten tests and to have the
« History repaired » label produced by the repairs that run: « ok. Mais sois un peu rigoureux.
Les erreurs et imprécisions n'ont pas leur place sur ce projet ».

**What it was.** The two functions (`utils/message_filters.py`) enforced the provider's
tool-pairing contract on a list about to be sent. Git holds one caller in their whole history,
the history middleware of amendment (d), mounted on agents no turn ran: at run time they held
nothing.

**What holds the contract.** An orphan tool result is dropped by the state reducer
(`add_messages_with_truncate`, through `remove_orphan_tool_messages`). An unanswered call is
answered by the ReAct finalize when a turn stops mid-flight, and mended at the next turn start
after a kill (`sanitize_stale_dangling_tool_calls`), in both shapes of a call. Where one of a
message's `tool_calls` was unanswered the removed helper dropped the whole message; the
turn-start repair keeps its text and its answered calls. Each of the nine situations the
helper's tests held, and the count of a repair, has its test on these paths.

**Measured on 2026-12-22, read-only.** Production, over the seven days Prometheus keeps: three
repairs, all of the `empty_answer` shape, which the helper never handled; no series for
`tool_calls` nor for `call_block`.

**What hung on it.** `_repaired_carrier` was the only producer of the `history_repaired` debug
verdict (`core/turn_verdicts.py`, labelled in six languages). The four sites of the turn-start
repair wrote the counter and noted nothing: nothing could tell the debug panel of a repair,
those three included. No test held a declared kind to a producer, so the helper removed alone
would have left the kind declared and produced by nothing.

**Decision.** A history repair is counted and said through ONE door,
`message_filters.record_history_repair(shape, action)`: it increments
`langgraph_history_repairs_total` and notes `history_repaired` with the same shape and action.
The four sites call it; `shape` and `action` are closed vocabularies MyPy checks. A discussion
nobody watches is told nothing, and its repair is counted all the same.

**Guards**, both read from syntax trees and proven on sources that break the rule.
`test_history_repair_door_guard.py`: nothing else under `src` reads the counter or notes that
verdict, and the door does both. `test_turn_verdict_kinds_guard.py`: a `note_verdict` kind is a
literal and a declared one; every declared kind has a producer and its label on the panel.

**Removed.** The two functions (114 lines), their ten tests (two classes, and one test of the
metric's class), the four log events they alone emitted, and the clause of two comments
(`nodes/react_history.py`, its test) that named the helper as silently dropping a message from
the ReAct window: no pairing net runs on that window — the one that is left,
`remove_orphan_tool_messages`, is called by the state reducer alone — so the provider refuses
the request.

**Not proven.** The label on a real debug panel: it needs a thread whose history is broken at a
turn start. The proof is the observation port's own probe
(`tests/helpers/debug_observation.py`) through the function the router calls.

**Verification.** Five new tests of the verdict and the door, red before the change and green
after; a syntax-tree census of the repository's Python (11,962 files) and a text search of the
whole tree leaving the two names in records alone; Ruff, Black and MyPy on the whole of `src`,
MyPy strict on the two guards; the whole unit suite, 82,017 passed, 29 skipped and 5 failed,
the five being the guards that read the git index (files not yet staged); the agents suite,
1,073 passed; the complexity, cycle, hygiene, typing-debt, observability and marker gates; the
development server reloading without an import error.
