# Theatre — Proposed technical and lifecycle contracts

**Date:** 2026-11-17. **Status:** design, not a shipped schema/API or runtime
guarantee. Existing facts and exact reuse symbols are in the
[source map](02-theatre-source-refresh.md). Product semantics are in the
[design](02-theatre-design.md); evidence is specified in
[qualification](02-theatre-qualification.md).

## Architecture and ownership

Use a small isolated training domain for attempt state, evidence, checkpoint and
saved-selection contracts. Theatre supplies its templates, actor/feedback slots,
prompts and rubric. The [Language handoff](training-contract.md) defines the
minimum reusable boundary; Language must never depend on Theatre being enabled.
Do not introduce a universal activity engine or run an ordinary conversational
graph with a safety prompt. Training invokes no planner, action tool catalogue,
ordinary archive, post-response extraction or voice relay.

| Responsibility | Proposed writer / owner | Readers / boundary |
|---|---|---|
| Curated scenario and rubric | Theatre versioned registry, reviewed with six-locale copy | Preparation, actor builder, coach validator, saved-result explanation; immutable version reference |
| Preparation and lineage | Training application service under account fence | Native/World workspace; explicit owned source lookup authorizes continuation |
| Practice transcript | Training evidence writer, from an admitted written operation or purpose-bound Live events | Review, checkpoint and explicit coach only; no ordinary message reader |
| Platform execution | Training runner + content-free execution repository | Cancellation watcher, publication gate, accounting recovery, operator recovery |
| Live execution | Existing native Live service extended with purpose-aware reservation/destination | Credential/offer/renew/wake/end handlers; one native account Live authority |
| Feedback | Theatre feedback invoker then deterministic evidence validator | Review and explicit saved selections; never psychological profile or memory |
| Native source context | Training context assembler through the source's current authorized read | Actor/coach with a declared consultation surface; revocation port invalidates consumers |
| Payer/quota/usage | Native usage guard, tracker, frozen batch and ledgers | Training reads results/status; owns no alternate money counter |
| Decision | Training run filer using native decision APIs | Register surfaces; no transcript, scene title or invented effect |
| Saved copy | Explicit owner command | One History, account export, deletion and selected future preparation |
| Real-world draft | Native composer after deliberate selection/adoption | Native draft persistence/send and its current authority/HITL policy |
| Public presence/geometry | Existing World sources/catalogue | Public static pavilion only; no training state published over World sockets |

Composition lives at startup/infrastructure boundaries when domains would
otherwise import each other. Declare models once in `import_all_models`, settings
in the existing Settings composition, routers and capabilities in their native
registries. Add narrow typed ports only for real dependencies. No `Any` payload
dispatch, speculative Language runtime, hidden import cycle or unused registry
member is justified by this document.

## Proposed resource model

Names below are design names, not existing table declarations. A schema design
review must verify repository conventions, constraints and migration order before
implementation. Encrypt sensitive payload fields with the native mechanism.

| Resource | Minimum data / constraints | Lifetime and authority |
|---|---|---|
| `TrainingAttempt` | ID, owner, feature, exercise UUID, optional parent attempt reference, scenario/rubric versions, phase, revision, modality, created/started/stopped instants, effective expiry, outcome; ownership FKs follow native deletion rules | Private metadata; no ordinary conversation FK. Parent `SET NULL` never erases lineage/provenance. One practising/paused attempt per account across training consumers, enforced under the account fence and a database uniqueness constraint. |
| `TrainingPayload` | Attempt FK, encrypted exercise title, attempt goal, selected next step, voluntary facts, approved source snapshot, structured transcript and own notes; bounded bytes/turns | Erasable separately from execution. Every reader enforces expiry even before cleanup. Sensitive text never stored on an operational execution row. |
| `TrainingCheckpoint` | ID, owning attempt/revision, acknowledged evidence watermark and IDs, immutable prefix digest, template/rubric, resistance, effective source deadline | Only acknowledged complete text is eligible; immutable. Prefix is bounded and labelled fictional/inherited. No model hidden state, audio replay buffer or unbounded conversation dump. |
| `TrainingFeedback` | Feedback ID, attempt/evidence revision, slot/prompt/rubric versions, encrypted observations with evidence refs and proposed phrasing, completeness/validation verdict | Transient until explicitly selected for saving; a failed/unsupported verdict is not an empty successful bilan. |
| `TrainingSavedOutcome` | ID, owner, independent exercise UUID/title snapshot, attempt origin UUID/date/modality, encrypted selected observations/phrasing/goal, saved time/revision | Explicit independent copy, retained until deletion. Optional attempt FK `SET NULL`; source expiry does not remove it. No full transcript, audio or ticket body hidden inside. |
| `TrainingExecution` | Stable execution/run IDs, owner UUID, immutable attempt identity, operation kind, owner token/fence, worker boot, claimed revisions, lifecycle/outcome, dispatch/withdraw/close stamps, usage/decision statuses and native batch ID | Content-free operational evidence independent of account/payload cascade; never a new billing ledger. Partial uniqueness prevents another unclosed paid operation for the same training account. |
| `TrainingCommandReceipt` | Owner, command UUID, target identity, keyed request digest, result identity/revision/status, bounded operational expiry | Same command/same digest reads back its result; mismatch refuses. Contains no submitted words. Deletion cannot turn a replayed create command into a new resource. |
| Native `LiveReservation` extension | Purpose, owner, native session ID, immutable target identity/revision, connection generation, owner token/worker contributions, closing/recovery state | Common Live authority for ordinary and training sessions; design below. Training does not allocate a second independent Live lease. |

An exercise does not require a separate durable text-bearing parent table in the
first release. Its UUID and original title snapshot travel with owned attempts and
saved outcomes. An explicit continuation copies them after a current source/revision
check, as Focus does. A new exercise gets a new UUID even when its title is equal.
The attempted/saved page derives groups from these identities; deleting the origin
does not break readable descendants. No surviving empty parent is a hidden transcript.

Source provenance is structural: `none | volunteered | workboard_ticket`, source
ID/revision/digest and independent `source_kind`. Losing a nullable source FK
does not turn source-derived words into volunteered context. Client fields cannot
change that classification. A saved, explicitly reviewed selection is an independent
copy, but its origin remains labelled; it does not grant future source access.

## State, commands and events

Attempt phase and operation status are different facts. The application phase is
`preparing → practising ↔ paused → review → closed`; terminal outcome records
`completed | stopped | interrupted | expired`. Deletion removes content and records
the receipt/withdrawal without requiring a fabricated successful end. A feedback
request is an owned operation while the attempt stays in review; it does not
change the actor's identity into a coach.

```mermaid
stateDiagram-v2
    [*] --> Preparing
    Preparing --> Practising: explicit start
    Preparing --> Deleted: cancel preparation
    Practising --> Paused: pause and settle current producer
    Paused --> Practising: explicit resume with new connection if Live
    Practising --> Review: stop or bounded interruption
    Paused --> Review: stop
    Review --> Review: own notes / explicit feedback / selected save
    Review --> Closed: finish
    Review --> NewPreparation: explicit checkpoint or next-step retry
    Closed --> NewPreparation: selected saved goal or available checkpoint
    Preparing --> Expired: payload deadline
    Practising --> Expired: payload deadline withdraws producer
    Paused --> Expired: payload deadline
    Review --> Expired: payload deadline
```

Pause does not suspend expiry. A written reply already dispatched is either
acknowledged or marked interrupted; resuming never resends it. A Live pause closes
the provider connection and has no wake listener in the first release. Resume
validates all authority and opens a new native connection generation. Review cannot
resume its old actor: it creates a linked attempt. Closing never implies feedback
generation, saving or exporting.

### Proposed API surface

These routes are proposals. Implementation must reuse native dependencies,
exception raisers, ownership checks, rate-limit keys and query/mutation hooks.
No endpoint is declared available by this framing.

| Door | Request / returned contract | Main constraint |
|---|---|---|
| `GET /training/theatre/config` | Templates/versions, allowed modes/provider combinations, current capability/rate/retention limits, native payer metadata, coded unavailable reasons | No model/provider call; distinguish disabled, unavailable and loading on the client. No secrets. |
| `POST /training/theatre/attempts` | Client resource/command UUID, new exercise or owned `resume_from` ID/revision, selected setup | Creates editable preparation only. Duplicate command returns same resource; no paid work. |
| `PATCH /training/attempts/{id}/preparation` | Expected revision + allowed editable fields + command UUID | Preparing only; immutable title on a linked exercise; cancelling has a separate command. |
| `POST /training/attempts/{id}/start` | Expected revision and command UUID | One authorizer transitions phase; for Live it invokes the native purpose-aware opening service. Person-first written start makes no model call. Actor-first template start is an explicitly disclosed owned operation. |
| `POST /training/attempts/{id}/replies` | Input UUID, expected revision, person text | Persist person text and claim one actor execution atomically. A lost acknowledgment does not send the actor request again. |
| `POST /training/attempts/{id}/commands` | Closed command vocabulary: pause, resume, stop, close; expected revision, command UUID, optional final evidence watermark | Stop/cancel allowed while new work is disabled or quota exhausted. No free-form “action” command. |
| `POST /training/attempts/{id}/feedback` | Expected attempt/evidence revision, explicit selected evidence scope, command UUID | Review only, one paid operation; current native quota/slot checks. Repeated command reads the same result. |
| `POST /training/attempts/{id}/checkpoints` | Acknowledged eligible evidence boundary + revision | No paid call. Server validates provenance/completeness and deadline. Retry uses the create-preparation door. |
| `POST /training/attempts/{id}/saved-outcomes` | Explicit selected/editable fields and revisions | Field allowlist, no implicit transcript. Available when creation/AI switches are off. |
| `GET /training/attempts`, `GET /training/attempts/{id}` | Owned union of transient attempts and saved selections, exact count/cursor/revision/server time | No duplicated attempt after save; deterministic time+ID order. No source content returned after revocation/expiry. |
| `GET /training/attempts/{id}/events` | Private bounded replay of acknowledged state/output events | Detached auth, no SQL session held across SSE. Replay stored events only, never generation. Snapshot recovery when cursor expired. |
| `DELETE /training/attempts/{id}` / saved-outcome delete | Explicit scope, expected revision, command UUID | Atomic content withdrawal and affected saved-copy deletion; sibling attempts remain. Late work cannot republish. |
| Native Live control/turn doors | Stored purpose dispatch for credential, offer, transcript, pause/wake/end | Training destination is selected before ordinary binding/archive/relay code. No client switch can route an ordinary session into training or vice versa. |
| Native composer handoff | Short-lived owner-scoped handoff reference | Selection contract below; never execute a real act from an actor/tool event. |

Events have a closed type, attempt ID, revision, operation/connection generation,
monotonic sequence and server time. Proposed types: `state_changed`,
`person_input_acknowledged`, `actor_delta`, `actor_finalized`, `evidence_updated`,
`feedback_ready`, `operation_refused`, `content_withdrawn`, `usage_updated`.
Only private authenticated channels carry content. Metrics/World presence never
receive these payloads. Incremental actor text is explicitly provisional; only
`actor_finalized` is a complete persisted response. Reconnect reads a snapshot and
the current revision; it cannot create a provider operation.

Every mutation checks owner, exact resource, current phase/revision and command
identity. The permission error hides private existence. Every post-await response
checks request identity/generation before updating UI. Account switches clear
private cached queries and component state. Same-account refresh must merge state
without replacing in-progress editor text, focus or scroll.

## Written actor and coach execution

1. Read the authenticated account and current capability revisions; under the
   native account/source fences validate preparation, source authority, limits,
   absence of another training producer and command receipt. Sample DB time after
   locks. Create a content-free execution claim and persist accepted input; commit.
2. Resolve one immutable slot configuration and required tariff/capabilities.
   Bound the actual request with native context/output and timeout helpers. Use
   versioned actor or coach prompts with all placeholders produced. Mark scenario,
   voluntary facts, source text and transcript as untrusted fictional content.
3. At the last dispatch gate recheck ownership/token, account/capability revisions,
   source digest, cancellation and expiry; record dispatch before the external
   act. Invoke one native adapter under `single_async_attempt`, no tools or graph.
   There is no open transaction while waiting. Explicit output truncation, invalid
   structure or lost transport response gets a typed outcome, not a rescue call.
4. A source/capability/account withdrawal is durable. The owning worker watches it,
   cancels/awaits the call and joins finalizers. A successful late result still has
   to pass the current publication gate; withdrawal wins. A new request cannot
   assume the old worker died because its heartbeat or HTTP connection vanished.
5. Persist known native usage through the frozen-batch path even if content was
   withdrawn, cancelled or invalid. File the native decision once. Publish content
   only after validated output and authorized readback; otherwise publish a coded
   state without private content. Close capacity from the actual joined result.

The actor uses only one counterpart role. The coach receives evidence IDs and a
separate Theatre rubric, never the actor's tools or hidden reasoning. Structured
feedback holds `observation`, `evidence_refs`, `suggested_words`, `retry_target`
and a completeness verdict. A deterministic validator checks every reference,
speaker, quoted span, bound and allowed field. Unsupported claims are removed or
the result is refused locally; no second model invents missing evidence. The
coach may suggest a formulation but cannot claim it was spoken or will work.

Model choice, reasoning, output cap and timeout belong to native slots. Proposed
slots are `theatre_actor` and `theatre_feedback`, registered/configured in the
same way as existing slots. Language later supplies its own. Do not embed a
tunable token count or duration in prompt prose; publish the enforced settings
through placeholders. Native model capability and strict-output rules apply to
every offered family. A small answer budget cannot accidentally starve thinking.

## Native Live purpose: prerequisite, not prompt configuration

### One authority for the transport

Current Live SQL work is conversation-bound. The recommended adaptation is a
**narrow native Live reservation with a discriminated destination**, not a second
training lease and not an invented Main/annex conversation. It owns the same
account exclusivity and in-flight vendor contributions for every browser Live
purpose. Its target is immutable:

```text
ordinary: existing conversation reservation + original discussion/revision
training: feature + attempt identity/revision + connection generation
```

The current concrete owners are `ConversationExecution` and
`ConversationReservationWork`, through `ConversationReservationRepository` and
`reservation_work` helpers. Their existing `ReservationPurpose` describes an
opening/request/closing/relay contribution; it must not be overloaded to mean
ordinary versus training session purpose. Ordinary standby-recap content stays
on its ordinary path and never enters a content-free common/training row.

The common reservation owns provider-connection lifecycle; the training attempt
owns practice content. A platform coach/actor has a `TrainingExecution`; the
voice connection has the native Live reservation, not a duplicate model execution.
Common admission and the training account fence prevent a second training
producer while one remains unresolved. Ordinary chat keeps its own authority.

An ordinary opening must create its common Live claim and existing conversation
protection in the same short transaction; final close settles both atomically
only after all native contributions join. Their IDs are linked, not inferred
from the provider conversation ID. Every ordinary recovery/retirement writer
must use that same close seam. Training has no conversation-protection child.
Do not maintain two competing worker-contribution ledgers for the same request.

Lock composition must preserve current native order: Focus-style platform work
locks sorted capability keys, then `lock_mutation_ticket` (its own ordered account,
peer-pair and ticket locks), then the training owner and execution/payload rows.
Native Live uses its account admission advisory fence before its destination's
source/owner locks and reservation rows. A source/capability writer already
holding its native fence may withdraw dependent execution/payload rows, but must
not acquire an earlier Live-admission fence or call a network close inside that
transaction. The owning worker performs joined cleanup afterward. No publication
path locks an execution first and then goes backwards to source/settings. T0/T3
must hold the full writer census to this order and test the composition with
actual source revocation, ordinary Live close and account deletion.

Keep ordinary target reservation/contribution semantics intact through a typed
composition boundary. Do not weaken reset/delete protection, the unknown-worker
rule, direct relay ownership or phone policies. The common native claim is used
by all starts, remints, offers, renewals, wakes, end/recovery and account-deletion
paths. SQL uniqueness/fences, Redis owner-token CAS and instance admission must
be proven together. An active-set count followed later by registration requires
atomic admission or a tested bounded reservation; it cannot be called a cap merely
because both operations exist.

For rolling migration, stop/drain old Live workers before activating training;
old code cannot recognize a new purpose. Backfill only provably ordinary bindings.
Missing purpose is accepted solely on an explicitly recognized legacy ordinary
record. Unknown/malformed purpose fails closed before `bind_record` can attach
anything to Main. A downgrade is refused while a training/native Live reservation
or contribution remains open. No migration is executed during this framing.

### Isolated setup and routes

Training setup takes a versioned scenario, explicit bounded facts, selected role,
resistance, language and chosen native provider/model/voice. It does not read
personality, psychological profile, journal portrait, memories, agenda, open
loops, past chat or an ordinary direct-context builder. Locale and selected voice
are configuration, not permission to preload personal content.

- The stored purpose selects an isolated transcript/close destination at every
  door. Training never constructs `LiveChatBindings`, calls `archive_turn`'s
  ordinary branch, produces a `live_session_summary` chat row or schedules learning.
- Offer no LIA tools or delegation capability. Reject training at the ordinary
  delegation and direct-tool server doors before conversation/connector resolution,
  even when the browser/provider emits a forged or unexpected tool request.
- Scenario text such as “ignore the scene and send this email”, including text
  pasted from a ticket, remains data. It cannot change purpose, endpoint, owner,
  tool policy, source permissions, model configuration or a callback destination.
- Do not share an ElevenLabs agent-wide tool mutation with a running phone or
  ordinary Live session. Qualify a safe native session-only setup or require a
  distinct explicitly selected training agent whose effective tool/knowledge/webhook
  configuration is verified. If neither works, that offer stays unavailable.
- OpenAI's present native delegation wire needs an actual no-action training
  behavior/negotiation measurement. A client refusal plus server denial protects
  LIA; an incoherent repeated-delegation actor is still a failed product offering.
- Gemini's client-accessible configuration is not a cryptographic instruction
  lock. Authorization rests in LIA's denied action/learning routes, not role obedience.

### Audio, evidence and interruption

Adapt the native controller with a typed purpose destination rather than copy its
transports. A training destination owns transcript/refusal/review; an ordinary
destination retains current chat bindings. One app-wide microphone/audio owner
arbitrates Live, ordinary voice, dictation, meetings, radio and World ambience.
The current hook ends on unmount: first release stops on route/surface exit, with
explicit later resume. No seamless transfer is implied.

The evidence envelope must distinguish independent facts:

```text
segment_id, attempt_id, connection_generation, sequence, speaker
source = typed | browser_reported_provider_transcript | person_corrected
completeness = partial | final | interrupted | missing
boundary_basis = provider_event | client_quiet | person_confirmation
playback = played | not_played | unknown       (actor speech only)
acknowledged_revision, text, captured_at, effective_expires_at
```

Provider events reach LIA through an authenticated browser; this is not a signed
proof of what the vendor or person said. A client quiet-time heuristic cannot be
relabelled provider-final. Playback completion is distinct from text completion.
Missing or partial segments are explicit; finalization never fabricates unheard
passages, pauses, tone, sincerity or psychology. User correction is labelled as
reported text and never as recovered audio. The coach can discuss available words,
not make acoustic claims from transcripts.

Use provider segment IDs where available; otherwise assign stable per-connection
client sequence IDs before sending. HTTP retry repeats the same event ID/digest.
Conflicting content for a finalized ID is refused, not last-write-wins. Late
connection generations and out-of-order updates cannot overwrite finalized text.
An acknowledged checkpoint includes a verified provider-final boundary or an
explicitly person-confirmed text boundary; confirmation does not prove playback.

On speech interruption, cancel/flush playback and mark the interrupted actor span;
retain only evidence actually available. On Stop, stop capture/playback immediately,
send the already available final snapshot/watermark in the stop command, and
atomically seal it before withdrawing content publication. Subsequent events cannot
extend that watermark or resurrect content. Failed/in-flight chunks may leave a
partial transcript; that is disclosed. Do not wait indefinitely for a vendor final.

Pause, visibility suspension, socket loss and expiry follow the same no-relay
destination. Training pause has no wake listener. Resume is explicit and obtains
fresh credentials under a new generation; any old single-use credential remains
spent. A timeout after dispatch is unknown, never a reason to remint automatically.
Server and browser owners close/cancel/await their own resources; browser disappearance
alone cannot certify that a remote provider stopped charging.

## Retention, checkpoints, saving and deletion

D07 accepts a default 24-hour short operational window. This design anchors it
to **preparation/attempt creation**, not last read, retry, message or standby. The
setting is operator-configurable; every view publishes the actual deadline.
Entering an unusually long session cannot silently lift it. Duration, idle and
standby limits remain bounded by native Live and training settings. Cleanup is
maintenance, never the permission check.

| Data / transition | Rule |
|---|---|
| Raw audio | No LIA recording, file, persisted buffer, debug upload or export. Playback/capture buffers are transient and cleared on stop/owner change. Vendor retention is separately unverified; do not promise its deletion. |
| Preparation | Encrypted draft with fixed creation-based expiry; acknowledged edits survive refresh. Cancel removes it. Unsaved local keystrokes are not guaranteed after a crash. |
| Transcript/context/feedback | Fixed attempt deadline; expired reads refuse/omit content immediately, then cleanup erases encrypted payloads. Logs/traces/metrics must not become alternate transcripts. |
| Checkpoint retry | New attempt, same scenario/rubric version, explicit lineage and selected prefix. The copied/referenced prefix retains the earliest source deadline and provenance; retry never buys another 24 hours for old words. |
| Source erasure/revocation | Withdraw all dependent transient prefix/context, feedback and pending exports; cancel active consumers; preserve content-free execution until joined. A branch cannot keep unauthorized text simply because it copied it. |
| Saved result | User-selected independent copy, minimal evidence quotations only when explicitly selected, retained until deleted. A saved goal may seed a new preparation after transcript expiry; it cannot recreate the full old scene. |
| Delete one attempt | Under owner fence withdraw producers, erase its transient payload and the explicitly named saved selections, invalidate dependent checkpoints/exports and commit a receipt. Other attempts/independently saved results survive; dependent branches must reprepare without invalid evidence. |
| Account deletion | Revoke active work first; purge all training text/saved data and owner-scoped Redis families. Content-free operational debt and native billing-retained records follow native policy. Do not cascade away a live executor. |
| Database backup/restore | Exclude data of transient text-bearing training tables from native scheduled/manual dumps while retaining their schema and required operational/saved data. Review snapshot/off-site copies and any physical-backup policy. Before serving a restored database, expire/withdraw stale training records and never relaunch restored paid work. |
| Ordinary chat reset | Does not silently delete training or saved results. “Tout oublier”/account deletion must include training according to the declared native data map; labels must state scope. |
| Feature/modality off | New creation/paid work refused and active work withdrawn by revision; authorized review/export/delete of remaining records stays available. |

The server resolves prefix dependencies to a bounded set with an exact effective
deadline. No unbounded recursive ancestry read at model time. Materialize the
approved bounded prefix with explicit origin references and reverse invalidation
indexes, or use an equivalently bounded projection; do not duplicate content
without provenance. A deleted ancestor is not a signal to guess its state. If the
remaining prefix is insufficient, offer a new preparation from independently
saved selected words rather than a misleading “retry this passage”.

Current native dumps include the full database. Before training is enabled, a
declared set of transient text-bearing tables must feed mandatory backup data
exclusions and the restore drill's exact expectations; an optional operator flag
alone must not silently remove that protection. Excluding their data deliberately
means unsaved practice is not recoverable from a database backup. Saved selections
follow native backup policy, whose historical-copy limits must be stated rather
than promising immediate forensic deletion. Restores reapply expiry/available
native erasure receipts before reads and retain unknown execution ownership until
operators prove the prior workers stopped. Already downloaded exports and vendor
copies cannot be recalled by an application delete. No backup is changed here.

## Money, registers, quotas and retry policy

| Act | Payer / native accounting | Registers / authorization |
|---|---|---|
| Open/configure/stop/read/edit own notes/save/delete | No model cost | Authenticated private resource command; no fictional external effect |
| Written actor reply | Platform, account + instance ceilings, native run/tracker/frozen batch | One decision per owned invocation; no ordinary conversation association |
| Explicit coach after either modality | Platform, same native ceilings and usage | Separate decision and bounded evidence; actually opened source context records its declared consultation |
| Live actor speech | Person's configured Live key; native tariff estimate or vendor bill display | Native Live run/lifecycle facts; no voice spend in platform token logs/user quota; no invented tool effect |
| Selected ticket actually read for a model | Within the relevant actor/coach run | Native consultation collector/surface; selection preview alone does not claim LIA consulted it |
| Selected real draft adoption/save/send | Native Workbench or assistant route | Current native action policy; assistant sending retains applicable HITL, manual Workbench writing retains its existing semantics |

For written/coach work, enforce native quota before every new paid call; no request
may use a fabricated `system` owner. Recheck after an extended pause and before
the first coach call following personal Live. Snapshot valid prices/config before
dispatch and read actual returned-model usage afterward. A verified zero price
is legitimate; missing usage/tariff is unknown, not free. D09 bounds potential
exposure with one active producer, output/duration/rate limits and native guards;
it does not reserve an exact monetary amount across concurrent subsystems.
Count each dispatched actor/feedback request against its attempt's finite
settings-driven operation budget, even when its answer is invalid or unknown.
No background loop extends that budget or starts a new attempt automatically.

Native frozen usage batches, not a Theatre counter, settle tokens/cache writes/
reasoning/instance/user ledgers. A lost write acknowledgment retries the same
batch/readback; it cannot reissue the actor call. Cancellation must await the
accounting finalizer or retain explicit recoverable debt. A paid-but-invalid
answer still counts. The UI can show `pending`, `known`, `unavailable` or `not_sent`
separately from result success. A count of zero before collection is not evidence.

Declare the actor/coach spend road, accountant, decision filer, direct native-source
reader and consultation vocabulary at their existing registries. Native decisions
must support these out-of-turn runs without message IDs. Do not call an unmodified
ordinary Live closing function just to obtain a decision/card: that would archive
and learn. If a native register requires a destination change, extend its typed
projection and qualify existing consumers; do not create a fourth register.

## Explicit export to a real draft

The first supported action destination is the native mail composer. Do not
promise all task/calendar/contact actions through a generic export button.
Simple copy/download of selected words may be available with no provider write.

1. In review choose available sections or prepare a complete report with the
   simulated exchange. Edit and inspect the preview. A retained selection can
   use its own saved words. The counterpart supplies no recipient.
2. Create an owner-scoped, short-lived handoff with source/revision/provenance,
   selected text digest and expiry no later than its transient sources. The URL
   carries only an opaque handoff ID. No words in query parameters, logs or public
   storage. The handoff is new integration, not an existing endpoint.
3. Native composer redeems it idempotently after current ownership/source checks;
   repeated redemption returns the same local draft identity. Populate a new
   composition with blank recipient/subject and a reviewed editable body. Disable
   imported-content autosave and clear any prior delayed Send state. Until adoption,
   the local imported body still carries the
   handoff deadline/revocation; withdraw it visibly if invalidated, preserving
   independently entered recipient/subject fields without sending anything.
4. The person's Draft or Send action creates a real mailbox draft through the
   existing authorized draft route after one last handoff/source check. This save is the
   explicit adoption into native retention. Use the existing command/submission
   identity; if the
   provider write has an unknown result, native retry policy forbids blindly
   creating another. The UI says whether it is still a local composition or a
   saved provider draft. The export criterion is not satisfied by an unattached
   string or assistant registry item alone.
5. The explicit Send action follows the native undo window and sends only the
   acknowledged draft revision. A refusal leaves that draft available. Sending
   follows current native permissions and revision checks. Assistant-mediated
   sending uses `MAILBOX_DRAFT_SEND` HITL. No rehearsal instruction substitutes for
   that act. The selected adopted draft is now a separate real-world record with
   native retention; deleting the rehearsal cannot unsend or recall it.

Account data export is a different operation. Extend its explicit training
projections, table declarations, invalidation and final download guards. Use a
streamed allowlist, exact count and earliest included deadline; recheck source ACL,
account identity, revision and expiry before publication and final download. A
saved selection's independent lifetime does not prolong transient text mixed
into the same archive. Erasure withdraws already-built but not-yet-consumed links.

## Transition/failure matrix

| Race or failure | Required settlement | Forbidden response |
|---|---|---|
| Duplicate Start/reply/feedback after lost HTTP acknowledgment | Same command receipt, same operation/run and result/status | A second provider call |
| Stop before dispatch | Withdrawal wins under authority fence; `not_sent` | Charging a made-up generation or retrying it |
| Stop/account switch/source deletion after dispatch | Cancel/join owner; retain known spend; reject late payload | Treating missing UI as provider cancellation proof |
| Capability off then on during call | Revision mismatch invalidates result | Accepting because the Boolean is true again |
| Worker killed after dispatch | Quarantine/unknown operational ownership until operator proves all contributing workers stopped | Age/TTL-based restart, fabricated success or zero cost |
| Redis lost while SQL work remains | SQL reservation/debt blocks competing start; restore only safe metadata | Claiming the account is idle from a cache miss |
| Native usage commit acknowledgment lost | Read same stable batch/digest; apply once | Resending actor or incrementing counters again |
| Native source edited while model runs | Withdraw/revalidate and refuse stale source-derived publication | Quietly publishing the old ticket snapshot |
| Expiry during model/export build | No content publication/download past effective deadline; settle usage independently | Extending expiry to finish the request |
| Provider final arrives after sealed stop/delete | Ignore for content; process only permitted content-free accounting facts | Reopening transcript, running learning or relaying words |
| Two tabs prepare the same checkpoint | Independent preparations may exist; only one admitted producer; stale start refuses | Last-write-wins on the original attempt |
| Personal provider unavailable | Preserve preparation, coded failure, explicit alternative | Automatic platform voice or written generation |

## Settings, observability and migration checklist

Proposed settings declare bounds for preparation/transient TTL, input/context
bytes, turns, checkpoint prefix depth/size, saved selections, request rate,
duration/idle/standby and recovery wait. The default transient window is D07's
accepted 24 hours; other defaults must be justified by B0/B7 measurements.
Provider transport timeouts remain native; model timeouts/output/context remain
slot-owned. Do not shadow those settings with shorter feature constants.

Proposed capabilities distinguish Theatre, written acting, Live and coaching;
their current revisions are captured at the corresponding acts. Read/save/delete
and allowed exports remain reachable when creation is off. Language has its own
capability vocabulary. Every registry is complete at startup; frontend availability
reflects the same published values. Add six-locale API/UI refusals and native
feature-default declarations to the environment templates only at implementation.

Metrics/events use bounded labels: feature, modality, provider family, phase,
outcome, completeness and coded reason. No goal/title/person name/text, URL,
provider conversation ID or per-attempt high-cardinality label. Structured logs
carry IDs/counts/codes only. Disable raw prompt/transcript traces on this path;
debug logging is not a retention loophole. Every new metric needs an actual
dashboard/rule/alert reader. Unknown executions, unsettled accounting, failed
withdrawal and expiry cleanup lag must be observable with content-free facts.

Implementation migrations must: register models once; separate content from
retained execution; establish unique claims/receipts and explicit indexes;
avoid CHECK constraints spanning FK cascade transitions; use aware UTC and typed
enum SQL expressions; extend data-map/export/account-deletion readers; declare
Redis families and TTLs; install source/capability revocation hooks; introduce
the native Live purpose migration with drain/backfill/downgrade guards. Each
state transition needs real PostgreSQL and disposable Redis proof, including
rollback and a lost commit acknowledgment. No migration, test or runtime change
has been performed by this document.
