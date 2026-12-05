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
