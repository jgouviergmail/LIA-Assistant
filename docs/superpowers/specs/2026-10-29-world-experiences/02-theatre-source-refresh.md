# Theatre — Current-source integration map

**Inspected:** 2026-11-17. **Status:** source evidence for a documentation-only
design; no Theatre implementation, runtime probe or test result is claimed.

[Brief](02-theatre.md) · [Design](02-theatre-design.md) ·
[Technical contracts](02-theatre-contracts.md) · [Qualification](02-theatre-qualification.md)

## Evidence vocabulary and scope

- **A — Accepted:** owner decisions D01, D03–D07, D09–D11 and the
  [complete supplemental request](02-theatre-owner-request.md).
- **V — Verified source:** the named current symbol was inspected. This proves
  what the source declares, not successful deployment, concurrency or vendor behavior.
- **P — Proposed:** a new Theatre contract or adaptation requiring implementation.
- **E — External evidence missing:** provider, database, browser, physical-device,
  load or pilot evidence to collect later under separate authorization.

The current Focus source and its [implementation ledger](../../plans/2026-11-16-world-focus-lounge-progress.md)
supersede earlier statements that Focus has no implementation. They do not make
Focus fully qualified. Its [plan](../../plans/2026-11-16-world-focus-lounge.md)
still separates local evidence from provider/device/pilot qualification. The
Focus chat `01a1e599-a7de-7fd0-b17f-c0232e41ebeb` was read without sending it work.
Its latest unified-history correction and service-recovery reports are historical
evidence from that chat, not tests of this Theatre snapshot. No Focus business
file was changed for this framing.

Source paths below are repository-root relative. Symbols are exact existing
identifiers unless a cell explicitly says **P**. Proposed names are not claims
that a file, endpoint or capability already exists.

## Focus C01–C15: what can actually be reused

| Review | Current owning source / symbol (V) | Theatre consequence (P) and proof still owed (E) |
|---|---|---|
| C01, recoverable state | `apps/api/src/domains/focus/continuation.py::creation_session`; `apps/web/src/lib/focus/history.ts::{historyEntries,sessionGroups,preparationFrom}` | Copy the explicit owner/revision-checked lineage pattern, not Focus assessment or retention. Equal titles never link exercises; expired text cannot seed a retry. Prove preparation, stopped-but-unsaved recovery and deletion across pages. |
| C02, bounded state | `apps/api/src/domains/focus/models.py`; `repository.py::FocusRepository` in that domain | Training admission, pages and payload sizes need their own settings and SQL constraints. Focus bounds are not measured Theatre defaults. |
| C03, source authority | `apps/api/src/domains/focus/context.py::selected_ticket`; `attempt_repository.py::lock_attempt_authority`; `apps/api/src/domains/shared/focus_lifecycle.py::FocusLifecycle` | Reuse the native Workboard read/lock and offered-lifecycle port pattern. Add training to actual source revocation writers, not a call from the Theatre UI alone. No peer membership or pair state is needed. |
| C04, short sessions | `apps/api/src/domains/focus/runner.py::serve_coach`; `coach.py::invoke_coach` | Detached authenticated identity; query/commit, external wait, fresh transaction for publication. No dependency-scoped DB session around a stream/provider call. |
| C05, authoritative time | `apps/api/src/domains/focus/repository.py::database_now` | Sample `clock_timestamp()` after locks; use aware UTC instants and the account display zone. A transaction's start time cannot decide expiry after waiting. |
| C06, switch revisions | `apps/api/src/domains/system_settings/models.py::SystemSetting.revision`; `service.py` setting lock/update path | Native monotonic revisions now exist. Capture and compare them on admission, dispatch and publication; an off/on cycle invalidates old work. Do not propose a second settings-revision system. Verify every native writer and invalidation path in implementation. |
| C07, durable ownership | `apps/api/src/domains/focus/attempt_models.py::{FocusExecution,FocusAttempt}` | Execution identity and worker/token survive deletion of encrypted content. Training needs its own equivalent; never bind execution lifetime to a cascading payload FK. Retained identifiers are still governed account data, not anonymous data. |
| C08, cancellation | `apps/api/src/domains/focus/runner.py::{_watch,_run,_join_finalizer}`; `attempts.py::FocusAttempts`; `recovery.py::close_stopped_worker` | Persist withdrawal, notify the owner, join cancellation/finalizers, reject late publication. No age-based takeover. A source inspection is not a two-worker failure proof. |
| C09, one provider dispatch | `apps/api/src/domains/focus/coach.py::invoke_coach`; `coach_config.py::{coach_config,http_wait_seconds}` | Reuse immutable slot config, `single_async_attempt`, slot-bound timeout, no tool binding, bounded messages and local output validation. No structured-output rescue call after a spent response. Real SDK request counts still need measurement per configured family. |
| C10, accounting acknowledgments | `apps/api/src/domains/chat/tracking_persistence.py::{freeze_usage,persist_tracker,acknowledge_usage}`; `batch_repository.py::UsageBatchRepository.accept`; `apps/api/src/infrastructure/scheduler/usage_batch_recovery.py::{recover_received_usage,recover_usage_batch}` | A stable frozen usage batch is received durably, then applied once to native ledgers; digest/owner/run collisions are refused. Recovery retries accounting, never the model call. This mechanism exists now; it is not proof that an unknown provider answer can be reconstructed. |
| C11, provenance | `FocusAttempt.source_kind`; `apps/api/src/domains/focus/attempt_repository.py::authority_matches`; `attempts.py::{claim_dispatch,publish,cancel}` | Provenance must survive `SET NULL`; every reader checks it. One optional selected ticket, explicit preview and digest; revocation invalidates transient input, result and pending export. Explicitly saved independent copies are a separate policy. |
| C12, export expiry | `apps/api/src/domains/focus/export.py::focus_export_query`; `apps/api/src/domains/account_export/publication.py::publish_archive`; `executor.py` finalization | Native account export now carries Focus expiry/publication guards. Training must be declared in its table/projection/invalidation sets, carry the earliest included expiry and recheck at build, publication, finalization and download. A new table is not automatically covered. |
| C13, identity | `apps/web/src/hooks/useFocus.ts`; `apps/web/src/features/world/WorldAccountGuard.tsx::{WorldAccountGuard,WorldPrivateActivity}` | Preserve mounted content through same-account refresh, but clear private state and reject old responses when identity changes or fails. Reuse request-generation guards; no private content in localStorage or a service-worker cache. |
| C14, prerequisites | All native authorities above, plus the Live path below | No dependency on “Focus complete.” Depend on verified individual native contracts, and qualify any changed shared contract with its existing callers. |
| C15, unknown cost | `apps/api/src/domains/focus/coach.py::{invoke_coach,_read_answer}`; `runner.py::_finish` | A verified zero tariff is zero; absent tariff, missing usage or an unanswered call is unknown/unavailable. Persist status explicitly, never display zero from an empty counter. |

`persist_tracker` commits a received envelope before applying the ledgers, and
uses the same batch on retry. `UsageBatchRepository.accept` locks the stored
batch and verifies its identity/digest. The application transaction includes
token logs, message/run summary, user counters and the instance budget. A lost
commit acknowledgment therefore calls for readback/recovery of that batch, not
another actor reply. E still includes failure injection before/after each commit,
two recoverers, cancellation, all modalities and native caller regressions.

## Native Live: existing path and required training branch

Read with [Live mode](../../../technical/LIVE_MODE.md),
[telephony](../../../technical/TELEPHONY.md), ADR-299/300/301/329/378 and the
current implementation. “Direct” is not an isolation policy.

| Stage | Current owner / behavior (V) | Required change (P) / evidence (E) |
|---|---|---|
| Request | `apps/api/src/domains/live/schemas.py::LiveSessionStartRequest` carries conversation selection and delegated/direct mode | Add a server-validated training purpose/binding; no client-supplied safety flags. Ordinary modes retain their meaning. |
| Admission | `live/session_start.py::start_session`; `live/binding.py::opening_work` resolves a target with `create_primary=True` and admits `ExecutionKind.LIVE` | Training cannot enter `opening_work` unchanged: it would bind Main. A purpose-aware native Live reservation is a prerequisite, not a fictitious conversation. |
| Durable binding | `apps/api/src/infrastructure/streaming/live_binding.py::{bind_record,delegated_target,prepare_live_retirement}` | Legacy records may bind to Main. Dispatch by validated stored purpose BEFORE this fallback. Malformed/unknown training records fail closed. |
| SQL parent/children | `apps/api/src/domains/conversations/execution_models.py::ConversationExecution`; `reservation_models.py::ConversationReservationWork` and `reservation_repository.py::ConversationReservationRepository` in that domain | The parent requires discussion/runtime identity and uniquely occupies an active owner/kind slot; child work holds worker/token/phase and can carry an ordinary standby recap. Do not copy that content into a supposedly content-free training execution. Session purpose is distinct from the existing opening/request/closing/relay work purpose. |
| Redis ownership | `apps/api/src/domains/live/session_store.py::LiveSessionStore`; `session_scripts.py` | Reuse owner-token claim/rewrite/release, one account Live slot and active/standby registries. SQL retains unresolved work when Redis disappears. The separate active count and registration must be tested for concurrent instance admission; a count check alone is not an atomic capacity proof. |
| Context | `live/setup_render.py::render_setup_inputs`; `direct_mandate.py::build_direct_setup_inputs`; `mandate.py`; `session_start.py` personality/psyche reads | Ordinary setup includes owner context and the journal user model. Training renders only versioned scenario + volunteered, bounded context + locale/voice settings. It must never call those ordinary builders and then try to subtract data. |
| Credentials / offer | `live/service.py` renewal/remint/offer paths; `live/session_start.py::_open_session`; native provider `mint`/`exchange_offer` | Validate purpose, owner, revision and connection generation on every start/wake/renew. One-use credentials stay one-use. Commit before vendor calls; quarantine unknown calls, do not replay. |
| Delegation | `apps/web/src/lib/live/session-controller.ts::LiveSessionController`; `apps/api/src/infrastructure/streaming/live_binding.py::delegated_target` | Training controller receives no `LiveChatBindings`; server refuses training on ordinary delegation before resolving a conversation. An unsolicited vendor delegation event receives a bounded refusal, never chat execution. |
| Direct tools | `apps/api/src/domains/live/tool_door.py::run_session_tool` | Refuse training before tool lookup, not merely before mutations. Do not offer even read-only personal tools. |
| Audio | `apps/web/src/lib/live/{mic-capture,pcm-player,transport}.ts`; `stores/liveStore.ts::useLiveHoldsMicrophone`; `hooks/useLiveSession.ts` | Share native transport/audio ownership, but adapt the chat-coupled controller through a typed purpose destination. Never create two competing mounted Live controllers. Real microphone/background evidence missing. |
| Transcript | `apps/api/src/domains/live/service.py::archive_turn`; `apps/web/src/lib/live/transport.ts::LiveTransportEvents` | Delegated mode archives ordinary rows; direct mode keeps transcript for later relay. Training needs a separate encrypted transcript writer, evidence status, event identity and revision fencing. Existing `onTranscript`/`onTurnComplete` alone is not an exactly-once finalized-evidence contract. |
| Standby/wake | `apps/api/src/domains/live/standby.py::{enter_standby,wake}`; `apps/web/src/lib/live/standby.ts::LiveStandby` | Ordinary direct standby relays kept words; wake rebuilds ordinary setup. Training closes its provider connection, seals only known evidence, never relays, and wakes explicitly with fresh training setup. No paid automatic fallback/restart. |
| End | `apps/api/src/domains/live/session_end.py`; `apps/api/src/infrastructure/scheduler/voice_session_closing.py::close_voice_session` | Ordinary closing builds a chat card and runs learning or a direct relay. Training closes through a separate purpose handler; common transport cleanup/accounting facts may be reused, ordinary close must not receive the transcript. |
| Learning | `voice_session_closing.py::{_learn,schedule_voice_learning}`; `voice_relay.py::_drive`; `apps/api/src/domains/agents/nodes/post_response_extractions.py` | Voice-only closing can extract memories/interests; a relayed `spoken_by_person` turn reaches six graph extractions. Disabling memory leaves other paths. Exclude the graph and all closing/standby relays structurally; also exclude tracing, summaries and source-cache writers. |
| Page ownership | `apps/web/src/hooks/useLiveSession.ts::useLiveSession` ends on unmount; visibility calls `pageHidden` | Current code does not promise Live survives route transfer. First release stops/settles on surface exit; a later explicit resume creates a new connection generation. The same private component can be hosted in World or native navigation, not concurrently. |

### Provider and transport distinctions

| Existing family | Current code seam (V) | Training constraint / missing measurement (P/E) |
|---|---|---|
| Gemini | `apps/api/src/domains/live/providers/gemini.py`; native token, tool wire, tariff billing; `apps/web/src/lib/live/transports/gemini-ws.ts` WebSocket/PCM | Offer no tools. ADR-299 measured that token constraints do not cryptographically bind the system instruction; role obedience is not an authorization boundary. Verify actual transcript finalization, interruption and token scope. LIA server refusals remain decisive. |
| OpenAI | `apps/api/src/domains/live/providers/openai_live.py::OpenAiLiveProvider.build_setup`; native offer/WebRTC path; `apps/web/src/lib/live/transports/openai-webrtc.ts` | Current setup always includes `delegation: {type: client}`. An empty tool list is not a no-delegation configuration. Measure the native training wire or explicitly withhold this offer. Do not substitute an OpenAI-compatible shim or a different API. |
| OpenAI transcript | `apps/web/src/lib/live/request-composer.ts::RequestComposer`; native `session.*` events in `openai-webrtc.ts` | Output quiet-time closure is a client heuristic, not provider-final or playback-complete evidence. Preserve that provenance; user review can confirm text but cannot prove audio was heard. |
| ElevenLabs WebSocket | `apps/api/src/domains/live/providers/elevenlabs_live.py`; signed URL; `apps/web/src/lib/live/transports/elevenlabs-ws.ts` | Agent tools are attached to the workspace agent, not accepted in a per-conversation override. A prompt-only training override is insufficient. |
| ElevenLabs WebRTC | Same provider; `apps/web/src/lib/live/transports/elevenlabs-webrtc.ts` and native adapter | Qualify LiveKit audio/interrupt/end separately from WebSocket. Vendor billing is displayed from the vendor, never inserted into platform spend. |
| ElevenLabs setup | `sync_agent` in the provider; `apps/api/src/domains/telephony/workspace_tools.py` | Start/wake/reconnect reconcile agent-wide tool sets and expression permissions. Training must not detach tools from an ordinary/phone agent still in use. Prove safely isolated per-session configuration, or require a distinct owner-selected training agent verified free of tools, webhooks and unapproved knowledge sources; otherwise unavailable. |

Paths in braces above denote sibling files, not a generated module. The
qualification matrix records exact provider/model/voice/agent/settings later.
No vendor claim in this document is a fresh API or retention measurement.

## Cross-cutting integration matrix

| Concern | Existing owner (V) | Theatre integration (P) |
|---|---|---|
| Platform model configuration | `apps/api/src/domains/llm_config/constants.py::LLM_TYPES_REGISTRY`; native `get_llm_config_for_agent`, `get_llm`, output-cap/reasoning/timeout seams | Separate Theatre actor and feedback slots; immutable snapshot per paid execution. Language owns its slots and rubrics. Prompts versioned and placeholders produced. |
| Payer | `apps/api/src/domains/usage_limits/cost_bearers.py::COST_FAMILIES` (`llm` instance; `live` user) | Written actor and coach consume platform limits; personal Live voice does not. No sum of these two into a fabricated invoice or platform quota. |
| Quotas | `apps/api/src/infrastructure/llm/usage_guard.py::enforce_usage_limit` and native instance/account enforcement | Explicit authenticated owner before every platform call, including after a Live stop. D09 is bounded exposure, not an exact euro reservation. |
| Accounting | `apps/api/src/domains/chat/service.py::TrackingContext`; frozen-batch path above | One stable run/usage batch per actor reply or feedback; `conversation_id=None`. Persist known usage after cancellation/failure. Never attach to Main to satisfy accounting. |
| Registers | `apps/api/src/domains/focus/coach_register.py::file_coach`; `apps/api/src/domains/shared/consultation_surfaces.py`; native spend/decision/direct-reader registries | Declare training caller/accountant/decision filer. Record a consultation only when selected native context is actually read by a model; a picker click is not a consultation. A proposed phrase is not an external effect. |
| Real drafts / HITL | `apps/api/src/domains/workbench/mail_compose_router.py`; `apps/web/src/components/workbench/mail/useComposer.ts`; `DraftType.MAILBOX_DRAFT_SEND` for assistant sending | Stage only selected edited words in native composition. Actual draft save/send follows the native person-operated route or assistant HITL route as appropriate. `DraftService.create_draft` returns an assistant registry item; it is not a standalone draft persistence API. |
| Permissions | `check_resource_ownership`; native Workboard `read_visible` and `lock_mutation_ticket`; account fence | Private resource lookups hide existence. One optional selected ticket, never a guessed context endpoint or automatic mailbox/contact/history preload. |
| Rate / concurrency | `create_user_rate_limiter`; native account locks; Live claims; Focus execution pattern | Layer rate limits with durable paid-operation admission. Rate-limiter outage behavior is not the SQL ownership guarantee. No session/transaction across a network wait. |
| Deletion/export | `apps/api/src/domains/users/user_data_map.py`; native account export projection/publication/invalidation; Focus payload split | Declare every new table and Redis family. Purge transient/saved content on account deletion; retain only native operational/billing evidence under native policy. Training reset/delete and ordinary conversation reset are different acts. |
| Backup/restore | `docker-compose.prod.yml` and `docker-compose.dev.yml`, `postgres-backup` service / `POSTGRES_EXTRA_OPTS`; `infrastructure/docker/backup/verify-backup.sh`; [backup runbook](../../../runbooks/DATABASE_BACKUP_RESTORE.md) | Current defaults dump the full database with longer backup rotation. New transient training tables must not silently enter those archives. Define mandatory data exclusions and restore-time expiry/withdrawal, including archive copies; verify a disposable dump/restore. No current backup exclusion for training is claimed. |
| UI / World | `WorldActivityPanel`, `WorldPrivateActivity`, `WorldAccountGuard`; native `SectionHeader`, `RowActions`, `TimelineDayGroup`, `TimelineGroup`, `projectLocalDays` | Same private workspace in native route and Theatre pavilion. History by local day or explicit exercise identity; one entry point; no public practice content. |
| Geometry / rendering | `apps/web/src/features/world/{definition,house-layout,navigation,geometry,renderer,prop-index,occlusion,minimap-geometry}.ts`; `apps/api/src/domains/world/collision.py::FloorCatalogue`; `scripts/world-catalogue.cjs` | One authored scene and generated authoritative geometry. Proposed east extension needs route/collision/camera/occlusion/performance evidence; no asset or map changed here. |

## Read-only baseline and preservation limits

The framing used filesystem reads, not Git commands or Git-backed audit tasks.
The local evidence directory is `.tmp/theatre-framing-20261117/` (temporary,
not a public design dependency). Its baseline contains file metadata/SHA-256,
shared-document preimages and raw metadata hashes for HEAD, the main reference,
index and packed references. At baseline, HEAD named `refs/heads/main`, whose
reference file held `bde4c921c447884ac6411f660598dac0b7f38d53`.

The inventory recorded 33,782 readable files, 523 excluded directories and 18
read errors. Dependencies, common generated/output/cache directories, the nested
`LIA` checkout, symlinks and protected configuration directories were excluded;
some differently named caches were included. Denied files were not altered or
retried with escalated access. This is not a Git status, staged/unstaged census,
transactional snapshot, or proof that the checkout was clean. Concurrent edits
can be identified as filesystem deltas but not attributed to an author from hashes.

Final checks and scoped preimage comparisons are recorded in the
[critical review](02-theatre-critical-review.md). New implementation, runtime
tests, provider probes, migrations, assets, Git actions and service changes remain
outside this framing authorization.
