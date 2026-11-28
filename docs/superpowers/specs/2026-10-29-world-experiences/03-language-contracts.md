# Language immersion quarter — Technical contracts and reuse

**19 November 2026 · Source inspection and proposed contracts.** Source paths in the
matrix refer to the inspected Git index. Runtime reads the working files.
[Product](03-language-design.md) · [World](03-language-world.md) ·
[Shared boundary and TR fixtures](training-contract.md) · [Handoff](03-language-handoff.md).

## Delivery baseline

[`core/training.TrainingFeature`](../../../../apps/api/src/core/training.py) has one
value, `THEATRE`. [`features.POLICIES`](../../../../apps/api/src/domains/training/features.py)
installs one `TrainingPolicy`. The current written and Live execution lifecycles,
usage paths, saved copies and private UI are implemented for Theatre. The [Theatre
ledger](../../plans/2026-11-17-world-theatre-progress.md) and [ADR-393
amendment](../../../architecture/ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md#amendment-2026-11-18-the-theatre-rehearses-on-every-live-connector)
document particular executed cases. Provider parity, full Theatre gates and an
independent second consumer cannot be inferred from the source. Language has no
registered policy, content, route, slots, catalogue entry or runtime evidence.

The second consumer uses the same private training aggregate and producer paths.
Feature dispatch comes from the stored row or explicit server-owned birth route.
Register content, validation and role configuration at this boundary. Native Live
gets a `TrainingLiveTarget` through the existing typed port, and it imports
neither learning rules nor Theatre. World and dashboard carry a public venue seed
and the private entry UI. Neither owns domain state. Actor text, captions and coach
output are untrusted practice content everywhere.

## Reuse and adaptation matrix

| Contract | Implemented writer → reader | Language work and proof obligation |
|---|---|---|
| Availability, permissions and physical identity | [`lock_authority`](../../../../apps/api/src/domains/training/authority.py) uses owner/account/source locks and `require_capability_fresh`, with a recorded setting revision and DB time. [`TrainingRepository.owned/payload`](../../../../apps/api/src/domains/training/repository.py) scopes owner and deadline. [`read_workspace`](../../../../apps/api/src/domains/training/workspace.py) publishes current offers. The [router](../../../../apps/api/src/domains/training/router.py) stays mounted for private reads and closure. | Add independent `PlatformCapability.LANGUAGE` and env/admin ceiling, setting key/revision, public features and private offer. Offer and admission share one rule. Tests cover all switch combinations, off/on during dispatch, replaced connector and stale UI. Cleanup and authorized history/export/delete remain accessible with new work off. |
| Admission, replay and recovery | [`TrainingControls.apply/_can_start`](../../../../apps/api/src/domains/training/controls.py), [`commands.replay/record`](../../../../apps/api/src/domains/training/commands.py), [`TrainingExecutions.reserve/dispatch`](../../../../apps/api/src/domains/training/executions.py) and [`admit_capacity`](../../../../apps/api/src/domains/training/execution_store.py) commit receipt, producer and send mark in short transactions. [`runner.serve/_watch/_finish`](../../../../apps/api/src/domains/training/runner.py) owns work, cross-worker revocation checks and accounting; [`close_stopped_worker`](../../../../apps/api/src/domains/training/recovery.py) needs exact stopped boot attestation. | Keep UUID+digest replay binding with feature and immutable subject, SQL fencing on publication, and shared limits. A successful receipt may mean a durable learner line and a pending reply. A replay reads it, and never acquires a second send token. Prove lost ack, concurrent tabs/owners, Redis/DB outage, cancellation during dispatch/accounting and late/unknown writes. |
| Platform pricing and records | [`invoke.configuration_refusal/invoke`](../../../../apps/api/src/domains/training/invoke.py) checks a native configured slot, usable tariff, supported single-attempt adapter, native usage gate and timeout. [`runner._finish`](../../../../apps/api/src/domains/training/runner.py) uses `TrackingContext` with the execution run. [`freeze_usage`](../../../../apps/api/src/domains/chat/tracking_persistence.py) and [native recovery](../../../../apps/api/src/infrastructure/scheduler/usage_batch_recovery.py) own durable batches. [`read_run_usage/read_attempt_usage`](../../../../apps/api/src/domains/training/usage.py) project status and amounts. | Native batches apply once to logs, summary, statistics and applicable instance ledger. Known usage is counted even when publication is fenced or cancelled after send. Preserve `pending` and `unavailable`, with zero only from known matching units/tariff. Test rolled-back writes, commit-ack loss, overlapping recovery workers and unpriced/mismatched returned model. |
| Ceilings and retry | [`enforce_usage_limit`](../../../../apps/api/src/infrastructure/llm/usage_guard.py) asks the native [usage service](../../../../apps/api/src/domains/usage_limits/service.py) for the account and instance rules. [`cost_bearers`](../../../../apps/api/src/domains/usage_limits/cost_bearers.py) identifies platform LLM and user Live. Provider [retry policy](../../../../apps/api/src/infrastructure/llm/providers/retry_policy.py) and [single-attempt seam](../../../../apps/api/src/infrastructure/llm/single_attempt.py) distinguish uncertainty. | Check before every new platform reply/help/feedback. Respect the native account fallback and the configured instance unavailable refusal. Bound input, usable context, outputs, per-attempt turns, help runs, provider waits and HTTP timeout. Use SQL producer/receipt limits alongside the native route limiter. Price/allowance is an estimate under concurrent activity as accepted in D09. Closure/read/delete bypass paid gates. |
| Personal-key Live and evidence | [`open_connection`](../../../../apps/api/src/domains/training/live_runtime.py) mints through native Live under shared admission. [`NativeTrainingAuthority`](../../../../apps/api/src/domains/training/live_ownership.py) binds feature/attempt/generation and capability/source revisions. [`acknowledge`](../../../../apps/api/src/domains/training/live_evidence.py) stores deduplicated reports; [`close_connection`](../../../../apps/api/src/domains/training/live_closing.py) settles that generation. | Add language/pack/profile compatibility to admission and recheck exact configuration through setup and private SDP. No provider-name switch in rehearsal. No acoustic feedback from these fields. Test each offered target, recognition/speaking setting, finality, playback, reconnect and closing. See [wire matrix](03-language-qualification.md#live-provider-and-device-qualification). |
| Personal-key Live amounts | [`TrainingLiveUsage`](../../../../apps/api/src/domains/training/live_usage_models.py) has independent cumulative connection observations; [`record_observation/read_personal_usage/purge_unreferenced_usage`](../../../../apps/api/src/domains/training/live_usage.py) reconcile the meter and retained references. [`with_personal_usage`](../../../../apps/api/src/domains/training/live_usage_closing.py) settles reported vendor details or the captured tariff. | Same retained indicative read in active/review/history. Retried and out-of-order observations cannot double-count. Add earlier connection durations once and mark partial coverage where applicable. Missing data or vendor amounts remain unknown, including after reload. Verify no insertion into platform quotas/statistics/batches. |
| Decisions, effects, consultations | [`file_decision`](../../../../apps/api/src/domains/training/decision.py) files the owner’s isolated native run. [`decision_filers`](../../../../apps/api/src/domains/agents/effects/decision_filers.py), [`spend_roads`](../../../../apps/api/src/infrastructure/llm/spend_roads.py) and [consultation surfaces](../../../../apps/api/src/domains/shared/consultation_surfaces.py) declare author/reader paths. Theatre's [source context](../../../../apps/api/src/domains/training/context.py) owns selected authorized Workboard reads. | Same accounted runner and explicit purpose/decision per platform run. Authored content, self-typed words and cache hits do not fabricate external consultations. For explicit reuse of a saved target outside a tool, declare the source/read path and record applicable consultation under the actual run. External draft/reminder actions belong to the native click executor, with its native action/register rule. Evidence/advice never creates an effect. |
| Data, lineage and expiry | [attempt/payload/checkpoint/saved models](../../../../apps/api/src/domains/training/models.py), [`TrainingCheckpoints`](../../../../apps/api/src/domains/training/checkpoints.py), [lineage](../../../../apps/api/src/domains/training/lineage.py), [rehydration](../../../../apps/api/src/domains/training/service.py) and [`TrainingSaved`](../../../../apps/api/src/domains/training/saved.py) separate encrypted words, inherited deadline and selected copy. [Withdrawal and retention](../../../../apps/api/src/domains/training/withdrawal.py) and the [retention job](../../../../apps/api/src/infrastructure/scheduler/training_cleanup.py) revoke/purge. | Keep the common identity/erasure model. Supply a Language evidence-eligibility rule at the one checkpoint door, plus saved selection/version validation. Positive TTL stays frozen and no child extends it. Saved targets survive source purge and keep only chosen words. Test ancestry races, same-title identification and account scope. |
| Export, deactivation and erased account | [`training_export_query`](../../../../apps/api/src/domains/training/export.py) checks source/live lifetime for eligible rows. [native account exports](../../../../apps/api/src/infrastructure/account_exports.py), [training table rules](../../../../apps/api/src/domains/users/user_data_map_training.py), [account deletion](../../../../apps/api/src/domains/users/account_deletion_service.py) and [`NativeTrainingLifecycle`](../../../../apps/api/src/domains/training/lifecycle.py) fence and purge content. | Allowlist Language fields and saved history, decrypt only at native export assembly, enforce earliest included deadline through ready publication and both authorized download doors. Test explicit account erase/restore runbook and late writes with an active Live lease or paid model. Join even after payload deletion. Keep permitted operational/billing receipts. |
| Privacy/learning and summaries | [`private_sessions`](../../../../apps/api/src/domains/shared/private_sessions.py) offers a typed read over two installed kinds. [Theatre reader](../../../../apps/api/src/domains/training/session_reader.py) selects the Theatre feature and renders titles from encrypted authorized extant records. Native Live's purpose guard owns graph/transcription separation. | Install Language as a training feature only. Restrict content and progress to explicit private feature operations and account data export. No private-sessions reader, portrait input, biography/habit/open-loop extraction, ordinary archive, radio, notification content or provider tools. See [metadata policy](#retention-and-context-policy). |
| Configuration and composition | [`TrainingPolicy`](../../../../apps/api/src/domains/training/features.py), [LLM types/defaults](../../../../apps/api/src/domains/llm_config/constants.py), [installation contract](../../../../apps/api/src/domains/llm_config/install_contract.py), [training config](../../../../apps/api/src/core/config/training.py), [boot registry](../../../../apps/api/src/infrastructure/startup/registries.py) and [database registry](../../../../apps/api/src/infrastructure/database/registry.py) are the current doors. | Add installed policy plus two independently configurable native slots (proposed `language_partner` and `language_coach`, help and debrief share the latter). Use the native admin metadata, versioned prompts, effective context/output/timeout, reasoning seam and adapter eligibility. Require boot/prompt/slot/error/i18n completeness, no hardcoded provider in venue policy and no import of one consumer by the other. |
| Frontend entry, private state and logs | [`WorldAccountGuard`](../../../../apps/web/src/features/world/WorldAccountGuard.tsx), [workspace host](../../../../apps/web/src/features/world/WorldWorkspacePanel.tsx), [`useTheatre`](../../../../apps/web/src/hooks/useTheatre.ts) and [training types](../../../../apps/web/src/types/training.ts) provide the working seams. [ADR-317](../../../technical/PII_LOGGING_SECURITY.md) names the log boundary. | Same typed app hooks, private no-store responses, generation checks, native BFF session and locale catalogs. Emit content-free error/refusal and operation-level signals with bounded labels. Verify no payload/URL/title/transcript in diagnostic traces, public scene or cross-account cache. Add a metric only with native operator evidence (panel/rule/alert). |

## Theatre-shaped seams to change

1. [`schemas.Preparation`](../../../../apps/api/src/domains/training/schemas.py)
   currently accepts Theatre's boundary/help/feedback/disagreement/custom values, its
   resistance scale, situation, exchange language, opener, documents and research
   toggles. `CreateAttempt`, `UpdatePreparation`, `AttemptContent` and `AttemptView`
   reference it directly. Introduce a feature-selected preparation codec and typed
   view at these doors. Legacy Theatre inputs and encrypted records without a tag decode
   as Theatre only when the persisted owner row says Theatre. New Language input is
   a tagged, strictly validated envelope. Route, grant, edit and checkpoints bind
   their feature. Never accept a foreign tag or infer it from a title. Keep the
   existing Theatre wire shape and defaulting for its clients.
2. [`TrainingService`](../../../../apps/api/src/domains/training/service.py) defaults to
   Theatre for creation. It derives source kind via Theatre preparation fields and
   consumes saved goal/checkpoint. [`issue_grant`](../../../../apps/api/src/domains/training/grants.py)
   binds owner/resource, with no feature claim in the current shape. Add feature binding
   for Language births, receipt digests and retained target reads. Validate the source,
   grant, requested modality and inherited config before writing. Keep current short-lived
   Theatre grant compatibility. Dispatch consumers of encrypted content through the
   selected codec, including active context, workspace, export, checkpoints and readers.
   Declare authored scenes, the person's volunteered fictional text and explicitly
   selected owner-saved targets as the Language input surface. Reject documents,
   real tickets, external research requests and arbitrary source locators at admission.
3. [`theatre.slot_for/messages_for/live_prompt`](../../../../apps/api/src/domains/training/theatre.py)
   renders the current Theatre scenario, resistance and actor exchange language.
   Theatre stores an optional canonical exchange code. The actor reads that code
   or the resolved account language, while its coach uses the resolved account
   language. Language needs two explicit pack tags in addition to the UI locale.
   [`RunRequest`](../../../../apps/api/src/domains/training/run_schemas.py),
   `TrainingExecutions._phase_allows/_admit_role` and `TrainingControls` embed Theatre
   opening/research rules. Supply per-purpose bounded preparation/evidence validation
   and declared purposes in the policy. Language permits partner, requested line help
   and debrief. Theatre alone keeps research purposes. Move the current requirements
   into its concrete policy seam where the common admission consults them. Shared
   lifecycle, budgets, producer, model call, accounting and error envelope stay common.
4. [`invoke.read_answer`](../../../../apps/api/src/domains/training/invoke.py) currently
   validates `ActorReply`, `GeneratedFeedback` or a research schema. [`feedback.Feedback`](../../../../apps/api/src/domains/training/feedback.py)
   and `validate_feedback` enforce Theatre's overall assessment/quotes/alternative.
   Add policy-selected result schema and evidence admission for Language. Keep actor
   reply as one bounded plain-text counterpart. Coach output is a distinct typed
   record with rubric revision, per-objective verdict and evidence references. Retain
   older Theatre feedback without an overall assessment, plus notes and existing
   feedback/mail formatting. A model output can neither admit its own evidence nor
   decide a durable state transition.
5. `TrainingCheckpoint` has a `resistance` column and `TrainingCheckpoints.create`
   commits an acknowledged contiguous prefix subject to revision and settlement.
   The current implementation checks the watermark against list length, with no
   rejection based on caption finality at this door. `Evidence.can_quote` checks
   speaker and completeness and does not require provider finality. Language needs
   an explicit, stricter evidence and checkpoint policy. Freeze scenario/rubric pack,
   goal, target and difficulty in its identity. Preserve Theatre's legacy column
   and branch semantics. Add only the nullable/typed version fields or constraint
   changes needed to represent valid Language rows. Do not write dummy resistance.
6. [`SavedContent`](../../../../apps/api/src/domains/training/saved_schemas.py) and
   `saved._selected_content` are shaped around Theatre's
   feedback and next goal, with a unique saved copy per origin. Keep that cardinality
   and identity. Add a bounded Language selection envelope with identified practice
   targets and revisioned due state inside it. Reuse the native saved-row cap and
   delete/export authority. `TrainingWorkspace` and the Theatre TypeScript view still
   assume Theatre actor/feedback/research fields. Give Language a typed view of common
   statuses/usage plus its own options/outcomes. Do not generalize Theatre form, review
   and report rendering to a cross-feature universal form.

A deployable migration must work forward from existing Theatre history, including older
payload shapes and saved results, checkpoints with resistance, absent personal usage,
and kept/finite deadlines. Prefer additive shape change with discriminator from the
authoritative existing feature. Decode words in the native encrypted path and avoid an
unnecessary full-data rewrite. Register any new model in the one database registry.
Prove one Alembic head, historical fixtures, migration/rollback on disposable SQL,
conservation, and clear downgrade handling when Language data is present. A downgrade
that cannot read Language records must refuse gracefully or preserve them for re-upgrade,
rather than guessing that they are Theatre or silently deleting words. Document the
deployment order and rolling incompatibilities before enabling its feature.

## Data, state and API proposal

| Record/identity | Required Language data and writer |
|---|---|
| Authored scene pack | Stable `venue_id` and `scenario_id/version`, allowed target and explanation tags, controlled difficulty goals, canonical fictional constraints, partner role, cue/gloss and rubric ID/version. Versioned content and prompts, opened by a public venue seed. The server chooses and validates the pack. Old versions remain interpretable for history and exact retry. |
| Exercise and repetition | Native exercise/attempt UUID, owner and feature, immutable modality after start, current revision and deadline, preparation and optional bounded fictional text. Pack, target, goal/variant and difficulty freeze at admission. Explanation may be chosen in preparation; a change for a subsequent coach request must be explicit and tagged on that result. |
| Evidence and help | Existing acknowledged evidence IDs and order, role, provenance, Live generation/sequence/extent/finality/playback. Coach/help is a separate record with purpose and contributing evidence IDs, never an actor input. Draft text and interim captions are visibly provisional. |
| Checkpoint and lineage | Source attempt/revision, eligible watermark/IDs and digest, retained language/goal/pack identity and earliest source deadline. A passage retry cuts at the acknowledged boundary before the selected response. A linked child inherits that version and read authorization. A duplicate uses current editable validated settings and a fresh exercise without prefix. A new goal copies selected pedagogical content only into its new preparation. |
| Retained practice targets | One independent encrypted `TrainingSavedOutcome` per source, containing up to the published small number of explicitly selected target IDs, canonical words or user-edited short exemplar, pedagogical intent, language/pack context and dates. Each target carries due local date/timezone, last voluntary review and explicit remembered/useful or needs-review status. Parent deletion can clear its pointer while keeping authorized selected words. Deleting a target removes it from due and export immediately. Deleting the last target retires the saved copy and any usage with no remaining authorized reference. |
| Executions, links and costs | `command_id` + semantic digest for replay, server `run_id` per platform operation, exact worker-boot ownership token, persisted dispatch/revocation/closure/usage state. `connection_id` + generation for personal usage and evidence. Native Quota, billing and decision receipts keep their own lifetime. No practice words in these control rows. |

Proposed `GET /training/language` publishes the authorized workspace, exact history
totals, authored public packs, limits and effective owner-specific offers. `POST
/training/language/grants` and `POST /training/language/attempts` create a scoped
empty or seeded preparation. Existing `/training/attempts/{id}`, `preparation`,
`controls`, `runs`, `checkpoints`, Live open/reports/close and `/training/runs/{id}`
or `/commands/{id}/run` share the authenticated owner/resource door, then route on the
stored feature. Add typed target-selection/review updates through the common saved
door and use the existing native bulk erasure (attempt or saved entry). All writes
name the resource revision and fresh command UUID or replay the same payload. Preserve
owner-only access to reviewed reports when paid work and Theatre are disabled.

Transitions use `preparing → practising ↔ paused → review → closed` and the existing
terminal/delete outcomes. A free Start prepares the written learner opening. Live's
button requests admission and the matching connection in one user intent. An unexpected
transport end pauses. Explicit Finish commits review. The producer may still be
joining, exposed via a content-free busy/closing state. Offer paid written partner replies
only in practising, line help at a safe stable boundary in coached mode (Live paused
and joined), and debrief in settled review. Free recap, save, explicit control and
deletion work without an LLM. Corrections never autonomously generate from a caption.

The current `uq_training_practising_owner` and `TrainingControls._can_start` treat
both practising and paused as the account's one rehearsal. Keep this common limit
for the first Language release. A second, independent preparation can be drafted.
A start that conflicts with the other workspace shows a private path to resume or
finish the occupying repetition (even when its feature is disabled), and waits for
unresolved producer closure. No implicit interruption, erasure or feature-switch
dependency. Focus's working-tree evolution to an open clock with paused items is an
additional product precedent, not the staged training contract. Do not move its
clock/index rules into training in this release.

**Events and stale state.** Use revisioned command responses, owner-scoped reads and
existing sync/invalidation conventions. The evidence event is a private bounded batch
with session/generation, segment UUID/sequence, observed extent, finality and playback.
Each merge verifies authorization, contiguous/deduplicated sequence and stable contents.
Return only the acknowledged revision plus typed result/usage state. Use no new World
channel for training. State revisions may advance during a fixed Live generation.
A response with wrong owner/account mount, attempt, revision, command intent or expired
source cannot overwrite newer client selection or publish server content. When the
browser lost a response, read the receipt/run and reconcile acknowledged payload.
Retain the original unsent input for an explicit recovery where safe, without replaying
a possibly sent paid operation.

## Native Live isolation and evidence

The common [provider protocol](../../../../apps/api/src/domains/live/providers/protocol.py)
separates token and offer connection, delegation wire and billing. [`rehearses_privately`](../../../../apps/api/src/domains/training/live_offers.py)
requires capability for the declared wire and the isolated-agent port for agent-bound
providers. Its label `qualified` is a structural offer. Keep Theatre's
capability-driven coverage from [ADR-393](../../../architecture/ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md).
Language adds a claim about a supported target/recognition/speaking/profile/browser
cell. Represent that in declared evidence-backed capabilities, without an allow/deny
list baked into common training. Share the same native provider routing. Unsupported
or stale profile/wire/cell shows a typed reason and the explicit written option.
A profile changed outside LIA must pass current compatibility and empty-agent proof
again. Fail closed for unverifiable language/agent capability or stale credentials.

1. **Admission.** Check account, feature and Live revisions, approved preparation,
   connector choice, declared wire, effective bounds and price where required, against
   the exact native [binding](../../../../apps/api/src/domains/live/training_binding.py)
   and SQL reservation. That binding has no conversation reference. Fresh generation
   captures owner, attempt and setup digest. [`private_inputs`](../../../../apps/api/src/domains/training/live_inputs.py)
   is where target-aware prompt and allowed setup options enter. Verify the same digest
   and connector at [private offer exchange](../../../../apps/api/src/domains/training/live_offer_exchange.py).
2. **Connection.** Use [`TrainingVoiceSession`](../../../../apps/web/src/lib/live/training-session.ts)
   and the [native controller](../../../../apps/web/src/lib/live/session-controller.ts).
   Token/wire setup and one-use offer nonce stay single-use. For agent-backed wires,
   [`prepare_rehearsal_agent`](../../../../apps/api/src/domains/training/live_agent.py)
   commits the vendor marker before creation, verifies an empty private agent on each
   admission and quarantines unknown outcomes. Never fall back to the user's ordinary
   agent or copy a remote model endpoint, retrieval, tools, webhook, memory or recording.
   A confirmed gone agent can be rebuilt under the existing native claim. Drift is refused.
3. **Playing and reporting.** Only the private destination may receive these
   transcripts. Sandbox all actor/learner words as external input. No import of chat
   graph, memory, speech-to-chat delegation, native tools or phone callbacks.
   Verify native ordinary [tool door](../../../../apps/api/src/domains/live/tool_door.py),
   [standby](../../../../apps/api/src/domains/live/standby.py) and
   [close](../../../../apps/api/src/domains/live/session_end.py) refuse the private purpose.
   A Live transcript is a browser observation. A provider turn-complete and a complete
   person span can support a text quote with provenance. A quiet, incomplete,
   interrupted, missing or suspected echoed input can be inspected but not used as
   confirmed evidence. When a wire cannot supply adequate finality, let the person
   confirm or correct a displayed span explicitly after pause/stop. Store the resulting
   text as a linked learner-confirmed authored fact and retain the original provenance.
   A quiet caption never upgrades itself. For evidence that the learner understood a
   reply, use their confirmation/repair words and known scenario context. Unknown playback
   cannot establish audibility. An acknowledged eligible checkpoint seals a deterministic
   prefix with gaps clearly marked and excluded from quoted/model evidence.
4. **Pause/end.** Disarm the controller, join mic and playback, seal the known
   watermark, and settle under the exact reservation/generation. No wake listener,
   hidden standby, relay, synthesized reply, ordinary chat append or personal learning.
   Unexpected close invokes Pause and retry needs a new connection. Prefer last
   acknowledged evidence on reconnect. A stale end/delegation/usage frame cannot mint
   credentials or settle a newer attempt. Review, stop and cleanup keep their native
   outage behavior. Independent personal cost may settle even when content publication
   is withdrawn. No compensation call just because the result is unknown.

[A native usage bill](../../../../apps/api/src/domains/live/vendor_bill.py) can contain
duration or provider facts without any known amount. Keep units, observation basis and
estimate state. Show known cost in the right payer bucket. Transport slots, voice
duration, configured Live ceiling and concurrency are independent of typed actor/
coach quotas. Use the effective native duration/session budget with a finite
per-repetition training bound when the user's vendor duration is unlimited. Use
server-observed reservation time and authoritative close to allocate remaining time
at each new admission. Prove bounded provider credential/connection lifetime and
actual mic/playback closure after the final deadline. The client's countdown only
expresses the boundary. Measure startup and drain exposure and publish and enforce
the effective offer across reconnect. Do not place a DB transaction around any
vendor/provider wait. Current structural admission is not evidence that a language can
be heard, spoken or accurately represented on every wire.

## Retention and context policy

- **Inherited runtime fact.** [ADR-392's 18 November amendment](../../../architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md#owner-amendment--2026-11-18-kept-until-deleted-and-what-lias-context-may-know)
  and [migration a3c7e5f91b24](../../../../apps/api/alembic/versions/2026_11_18_1600-a3c7e5f91b24_keep_private_sessions_until_deleted.py)
  apply to Focus and Theatre. Current TRAINING retention maps zero to
  [`KEPT_UNTIL_DELETED`](../../../../apps/api/src/core/retention.py) and publishes a null
  deadline. A configured positive duration is sampled at attempt creation.
  Inheritance takes the earlier eligible source deadline. Delete or withdraw
  immediately revokes pending writes/exports and linked
  descendants; expiry is read-gated even before cleanup. Shared execution/usage receipts
  are separately classified. A kept copy does not restore an erased transcript.
- **Language recommendation.** Inherit the effective shared training setting,
  kept until owner deletion by default, with its same positive-duration contract and
  explicit individual/bulk deletion. The default for Language is open for owner scope
  confirmation because the later recorded decision named Focus and Theatre and the
  original D07 included Language. Exercise creation and restart do not extend source
  access. Activity and cost stay reviewable within their actual retained lifetimes.
  UI explains what is saved and the effective deadline. Record the confirmed decision
  before making it a released policy.
- **Content and backups.** Use the existing encryption boundary for preparation,
  evidence, notes, feedback and selected copies. Personal Live observations follow the
  last authorized owner repetition/selection reference. Revocation cannot recall bytes
  already downloaded or vendor data. Native purge removes content and invalidates any
  in-flight or ready account export. Chat reset leaves training data. Account erasure
  withdraws capacity authority before content purge and late worker joins. The current
  backup policy includes training payloads since they are durable. Prove restore of an
  old backup under the native erasure/retention process before reopening access. If a
  restored backup can surface erased rows, keep it isolated and make replay of deletion
  obligations a release prerequisite. Confirm provider-side retention and portal removal
  separately. LIA stores no raw audio and only ephemeral Live setup material, apart from
  native encrypted agent/connector identity metadata.
- **Narrow context.** `SESSION_KINDS` is Focus and Theatre only. The shared type offers
  title, instant and duration for a bounded week, with grouped counts, declared
  used/empty/disabled/unavailable, and native consultation registration. [Heartbeat
  source](../../../../apps/api/src/domains/heartbeat/context_sources.py) includes Focus
  titles and withholds Theatre titles. [Proactive discussions](../../../../apps/api/src/infrastructure/proactive/private_session_discussion.py)
  apply separate source consent and withhold Theatre titles on push-facing paths.
  [Radio reader](../../../../apps/api/src/domains/radio/readers/private_sessions.py)
  treats Theatre title context as sensitive. [Briefing practice context](../../../../apps/api/src/domains/briefing/practice_context.py)
  and [owner voice context](../../../../apps/api/src/domains/telephony/self_call_context.py)
  have their existing scoped reads. No portrait feed. Keep Language outside this
  registry for V1. A future bounded, separately agreed activity-count reader would
  need a specific scope, consultation record, surface and consent rules. Existing
  permission for Theatre titles does not authorize exposing a Language level or goal.

## Explicit boundary for reminders and exports

Due dates and progress are plain deterministic reads of authorized retained rows. For
V1, the user confirms or edits a suggested next calendar day in their account timezone.
“Revoir plus tard” updates that date. “Expression réutilisée” marks an explicit
completed revisit and can set a next chosen date. A next-day suggestion is one civil
day, not 24 elapsed hours, with tests around timezone/DST. Sort by due date then stable
target identity, keep counts exact over the bounded saved-row set and return a paginated
presentation. Use current account timezone to evaluate today's date and tell the person
if a changed zone moves the view. No predictor or background LLM. Scale the projection
only after measuring the bounded saved set.

A separate optional “Me le rappeler” opens a native reminder editor for a one-shot,
explicit date/time and a generic title. Practice saves never register a notification
or send text to a channel. [`ReminderService`](../../../../apps/api/src/domains/reminders/service.py)
and the [native router/occurrence flow](../../../../apps/api/src/domains/reminders/router.py)
own validation, timezone, explicit creation and delivery status. Use its permissions
and native click/action register behavior. No model assistance in the reminder path.
When the generic reminder rings, History resolves any current saved target privately.
It can still be cancelled through its native record. Deletion of a practice target
removes the private association and never leaves a target ID or expression in a push.

An explicit selection of a single short permitted phrase creates a reviewable native
draft through the [training mail port](../../../../apps/api/src/domains/shared/training_mail.py),
[handoff](../../../../apps/api/src/domains/training/mail_handoffs.py) and native
[adoption](../../../../apps/api/src/domains/workbench/mail_adoption.py). Gate Language to
selected eligible text only. Theatre's full-report mail is independent and remains
supported. The person reviews/edits plain text, chooses the recipient and separately
uses the native save/send authority. Source permissions/revision and earliest deadline
are checked at build and draft adoption. A forged utterance or provider request is
inert. Native mailbox review/HITL and acknowledgement/retry rules remain in charge of
every real write. Account export of one's own records is a distinct native privacy
operation, with step-up and a bounded download window.
