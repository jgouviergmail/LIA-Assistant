# Difficult-conversation Theatre implementation plan

**Prepared:** 2026-11-17. **Status:** implementation authorized on 2026-11-17.
The owner's explicit GO authorizes implementation and local qualification of
T0–T8. Work remains inline and without Git operations. Deployment and paid
provider experiments retain their separate authorization boundary. See the
[implementation evidence](2026-11-17-world-theatre-progress.md) for actual progress;
an unchecked item below is not an implemented or verified promise.

**Goal:** provide a private difficult-conversation rehearsal in writing and true
Live, with a dedicated World Theatre, evidenced optional coaching, explicit
checkpoint retries and selected native draft export, without real actions or
personal learning from fiction.

**Architecture:** isolated training lifecycle/evidence plus Theatre-specific
scenario/rubric/model policies; native accounting/quotas/registers; purpose-aware
native Live authority and transports; one native private workspace hosted by
navigation and World. No ordinary conversational graph or fictitious discussion.

**Stack:** current repository FastAPI/SQLAlchemy/PostgreSQL/Redis, native LLM and
Live adapters, Next.js/React, existing World renderer and catalogue pipeline.
Resolve exact installed versions/settings from their owning files at execution.

Read the [complete owner request](../specs/2026-10-29-world-experiences/02-theatre-owner-request.md),
[design](../specs/2026-10-29-world-experiences/02-theatre-design.md),
[source map](../specs/2026-10-29-world-experiences/02-theatre-source-refresh.md),
[technical contracts](../specs/2026-10-29-world-experiences/02-theatre-contracts.md),
[qualification matrix](../specs/2026-10-29-world-experiences/02-theatre-qualification.md),
[critical review](../specs/2026-10-29-world-experiences/02-theatre-critical-review.md)
and [Language contract](../specs/2026-10-29-world-experiences/training-contract.md).
Accepted D01/D03–D07/D09–D11 are not reopened. Detailed technical proposals are
subject to implementation review, not evidence that they already exist.

## Order, dependencies and complexity

### Owner amendments during implementation (2026-11-17)

The owner explicitly extends T2/T4/T5/T6 with the following requirements:

- Explain every preparation field with a short, accessible description.
  The owner requires the order **label/title, explanation, then control**.
  Use Concentration as the direct UI reference for layout, spacing, cards,
  history and actions; do not introduce an independent presentation.
- Allow several freely supplied documents to instruct any chosen situation.
  CVs and cover letters are examples only, never a restriction to interviews.
  Read through the native document reader; show the exact extracted text before
  starting, allow removal and refuse unreadable or oversized input honestly.
  Adopted text belongs to encrypted temporary preparation and its original
  expiry/lineage; no ordinary attachment, chat, knowledge index or memory is created.
- Allow a freely written situation alongside the curated starting points.
- Let the person choose who opens the rehearsal: the person or the actor.
- Offer two independent, opt-in web-research choices: before rehearsal and
  during the exchange (confirmed by the owner). These must use genuine native
  read-only search, preserve source provenance and report failures honestly.
  The former unconditional tool-free actor restriction is narrowed to forbid
  every action and ordinary chat/delegation tool; only the expressly enabled
  private search capability may be introduced and qualified. Neither switch
  authorizes a model/provider experiment by this coding session.
- Extend interlocutor resistance with benevolent and hostile attitudes.
- Put New exercise in the page header; use the application's established
  opening, deletion and confirmation behavior in the current repetition and
  history. Replace the inappropriate Erase wording with native deletion copy.
- Present tokens and euro costs **per repetition**, not only the latest request.
  Preserve the distinction between platform-accounted model usage and personal
  Live-provider estimates or unavailable billing; never invent missing tokens.

These are authorized implementation changes, not completed features. Preparing
or editing still starts no paid work; starting actor-first or opted-in prior
research must be explicit and once-only. The final qualification must include
the added search/privacy/ownership boundaries and the revised native UI.

Complexity is relative engineering/verification difficulty, not a delivery date.
All steps below are sequential batches in this inline workstream; independent
analysis is possible, but this plan grants no parallel-agent work.

| Batch | Deliverable | Depends on | Complexity / dominant risk |
|---|---|---|---|
| T0 | Fresh source baseline and frozen narrow interfaces/qualification scope | New implementation authorization | Medium; source drift and false reuse guarantees |
| T1 | Private state, ownership, retention, receipts and native integration foundations | T0 | High; SQL races, erasure versus execution debt, source revocation |
| T2 | Complete written vertical slice and separate coach/retry UX | T1 | High; model request count, output evidence, once-only spend |
| T3 | Native Live purpose and destination authority | T1, written slice behavior from T2 | Very high; ordinary Live/phone regressions and unknown-worker ownership |
| T4 | Training Live adapters/controller and true voice feasibility | T3 | Very high; vendor wire/configuration and actual audio evidence |
| T5 | Unified native workspace and dedicated World pavilion | T2, T4 for full Live integration | High; native UX, private identity/audio, geometry and mobile rendering |
| T6 | Complete history, saved selection, native draft/export and Language handoff | T1–T5 | High; source expiry/adoption, pagination, lineage and deletion |
| T7 | Full qualification and corrected evidence dossier | T1–T6 | Very high verification; real services, providers and devices |
| T8 | Operator/release/pilot review | T7 | Medium; honest offer matrix, measured bounds and unresolved risks |

No written-only milestone can be labelled the completed first release. An
unsupported provider combination can be explicitly unavailable, but at least one
real qualified Live offering is necessary to meet this request. If none passes,
report an incomplete first release and the reason instead of relabelling scope.

## T0 — Refresh evidence and freeze interfaces

**Existing sources:** the source map; Focus C01–C15 and current implementation
ledger; `Taskfile.yml`; current root/nested instructions; native Live technical
documentation and ADR-299/300/301/329/378; World authored/generated geometry.

- [ ] Reconfirm allowed work. Capture filesystem preimages/hashes and current
  native symbols without Git operations. Preserve concurrent changes; do not
  require Focus to be fully finished or touch its business files for convenience.
- [ ] Verify actual configured native slots/provider offers and shared authorities
  without exposing secrets. Separate source defaults from runtime instance values.
- [ ] Freeze the proposed attempt/evidence/checkpoint/receipt interfaces and the
  native Live purpose migration. Resolve lock order with account, source and
  capability owners; enumerate every writer and reader before adding a field.
- [ ] Confirm the exact native mail composer adoption/save path and Workboard
  context route. Do not expose a picker/export CTA until its real endpoint contract
  is verified. No endpoint inferred from a similar name.
- [ ] Fix the candidate browser/device/provider matrix and define experiment
  records. Choose measured numeric bounds before evaluating outcomes; initial
  D07 retention is accepted, remaining defaults are proposals to validate.
- [ ] Record baseline World route/render/memory characteristics later under the
  expanded authorization, before altering the scene. Preserve existing activities.

**Exit:** a concrete interface/dependency note, all source drift accounted for,
and qualification targets declared. No claim that source inspection proves runtime.

## T1 — Private lifecycle and native foundations

**Proposed modules:** a cohesive training domain for schemas/repository/lifecycle,
evidence/checkpoints/saved selections/receipts, plus Theatre scenario and policy
modules. These are new implementation targets, not existing files. Adapt native
model registry, capability settings/revisions, data map, export invalidation,
source-revocation ports and account deletion where required.

- [ ] Define typed request/response schemas, ownership errors, phase/outcome
  vocabulary, source provenance and immutable lineage; keep encrypted payloads
  separate from content-free execution records.
- [ ] Implement real DB constraints/indexes for current producer ownership,
  command identity/digest and deterministic pagination. Use UTC/DB time after
  locks, typed SQL enum expressions and explicit nullable-FK semantics.
- [ ] Implement create/edit/cancel preparation without any model call; wire fixed
  creation-based expiry. Reads must refuse expired content before cleanup runs.
- [ ] Implement explicit current-source read/digest and reverse invalidation;
  register the training consumer with every native ticket/account/capability
  writer. Verify off/on revision changes, source edits and deletion.
- [ ] Build owned dispatch/publication/cancellation/finalization with durable
  token/fence/worker identity. Close only after the actual owner and finalizers
  join; quarantine unknown executions and document operator recovery.
- [ ] Register native spend/decision/consultation readers, data/export tables,
  Redis families/TTL and observability consumers. No raw transcript traces.
- [ ] Declare transient-table data exclusions for native scheduled/manual backups
  and exact restore-drill expectations before first use; preserve saved and
  operational data, apply expiry/erasure receipts on restore and never restart
  restored unknown paid work. Inspect snapshot/off-site policy separately.
- [ ] Create and replay reviewed migrations on disposable PostgreSQL; verify
  upgrade/downgrade, FK deletes, rollback and concurrent admission. Do not make
  account deletion cascade away an unfinished executor.

**Evidence:** THE-02/05/06/07/10, TR-01/03–07/10/12/14, real two-connection races
and failure injection. Native usage-batch and export mechanisms are reused after
current-source verification, not reimplemented in training.

**Exit:** no paid call can occur without durable authority; privacy/retention and
unknown-owner recovery hold independently of the UI and scheduler timing.

## T2 — Written rehearsal, evidenced coach and checkpoint retry

**Targets:** proposed Theatre versioned templates/rubrics/prompts and slot
registrations; shared training runner; existing `TrackingContext`, usage guard,
frozen batch and decision/consultation APIs; new private native workspace/hooks.

- [ ] Implement one boundary-setting template end to end before broadening the
  curated set. Render an editable preparation and person-first opening; publish
  any actor-first start explicitly.
- [ ] Invoke one actor response through the native factory with immutable slot
  configuration, exact owner, no tools/graph, bounded request and single-dispatch
  transport policy. Reject truncation and invalid results without rescue calls.
- [ ] Persist acknowledged evidence independently from streaming display. Make
  stop/pause/control free, always available and safe during an in-flight call.
- [ ] Implement review with own notes, explicit optional coaching and deterministic
  evidence-reference validation. Unsupported claims must be removed/refused
  locally; missing text never becomes a fabricated quote or diagnosis.
- [ ] Implement checkpoint selection and linked editable retry, inherited prefix
  deadlines/provenance and source withdrawal. Reusing a next step must make zero
  paid calls until Start.
- [ ] Display known/pending/unavailable/not-sent usage honestly; persist native
  spend exactly once across cancellation and lost acknowledgments. Capture
  requests at the actual adapter boundary, not only mock a service method.
- [ ] Add the other curated scenario families and six-language copy after the
  complete slice passes its meaningful behavioral/integration/browser oracles.

**Evidence:** THE-01/02/03/05/06/07/09/11, UX-01/02/03/06/07/08, TR-02/03/04/08.
Real configured-model request/timeout/usage evidence remains separate from mocks.

**Exit:** a complete written exercise with review/retry, correct accounting and
no ordinary conversation/learning. This is an intermediate milestone only.

## T3 — Purpose-aware native Live authority

**Existing owners to adapt:** native `live/binding.py`,
`infrastructure/streaming/live_binding.py`, reservation/contribution models,
`live/session_store.py`, start/service/standby/end paths, setup serialization,
operator recovery and account deletion. Exact current paths are in the source map.

- [ ] Introduce a discriminated immutable ordinary/training destination on a
  common native Live reservation. Retain ordinary conversation protection through
  its current reservation; training names only its attempt, never Main/annex.
- [ ] Migrate existing ordinary bindings and enforce safe startup/drain/downgrade
  policy. Refuse unknown/malformed purpose before legacy Main fallback.
- [ ] Apply purpose/owner/revision/generation checks to every credential, offer,
  remint, renewal, wake, transcript, close and recovery door. Reconcile native
  account exclusivity and instance admission atomically across workers.
- [ ] Separate training setup/transcript/closing destinations. Never enter ordinary
  context assembly, archive/card building, standby relay, direct relay or learning.
- [ ] Refuse training at ordinary graph delegation and direct-tool endpoints
  before target/connector resolution. Exercise forged client/provider requests.
- [ ] Preserve ordinary delegated/direct and telephone semantics; add purpose
  regression cases to their actual boundaries. No global “learning disabled” fix.

**Evidence:** THE-02/03/05/08/10/12, TR-05/06/09/12/15. Inspect real SQL ownership
while Redis disappears and multiple contributors close. No source-scope shortcut
is permitted merely because a training session has no chat row.

**Exit:** native Live can safely admit a training destination and clean it up
without a vendor connection yet proving it speaks correctly. Shared changes have
fresh native regression evidence, not just Theatre tests.

## T4 — Provider adapters, voice controller and feasibility

**Existing owners:** `LiveProvider`/`LiveSetupInputs`, Gemini/OpenAI/ElevenLabs
native adapters, four browser transports, `LiveSessionController`, `LiveStandby`,
`useLiveSession`, shared audio/microphone store and provider billing display.

- [ ] Replace chat-only controller coupling with typed destinations while retaining
  one active controller/audio owner. A training destination has no chat bindings.
- [ ] Add the evidence envelope: stable segment identity, finality basis, partial/
  interrupted/missing status, playback distinction, generation/watermark fencing.
  Preserve OpenAI client-quiet provenance; do not assert provider finality.
- [ ] Implement immediate local Stop/interrupt, sealed transcript finalization,
  manual training pause/resume and fresh credentials without a wake-word listener
  or automatic paid reconnection. Join owning resources on all exits.
- [ ] Qualify Gemini tool-free setup and finality behavior; qualify the native
  OpenAI no-action/delegation behavior; qualify ElevenLabs effective agent isolation
  and both transports without mutating a concurrent ordinary/phone agent.
- [ ] Perform separately authorized bounded native-provider experiments and record
  L01–L12 evidence for candidate combinations. Unsupported cases become coded
  unavailability with an explicit written preparation alternative.
- [ ] Validate personal-provider estimates/bills and separate explicit platform
  coaching. Report unknown vendor closure/billing honestly.

**Evidence:** THE-02/03/06/07/08/09/10/12, UX-09 and all provider-specific gates.
No generic prompt demo or mocked microphone closes this batch.

**Exit:** at least one feasible true Live actor with measured isolation and a
documented verdict for each native family/transport under consideration. If none
is feasible, escalate the concrete conflict with D04; do not silently ship writing
as the complete first release.

## T5 — Full native UX and dedicated World Theatre

**Existing targets:** native page/navigation/World activity catalogue;
`WorldActivityPanel`/`WorldAccountGuard`; `definition.ts`, `house-layout.ts`,
renderer/navigation/minimap/occlusion and the generated server scene catalogue.
The proposed east pavilion is specified in the design with global coordinates.

- [ ] Implement S0–S6 with native components and progressive disclosure; separate
  preparation, rehearsal and review. Reuse the same private workspace in both
  entrances, six-locale text and stable accessible roles/labels.
- [ ] Preserve draft/focus/scroll through same-account refresh; distinguish
  loading/unavailable/error/expired/missing states. Revalidate identity after every
  wait and clear private state/audio on account change.
- [ ] Author the dedicated pavilion, sign, stage and coach bench; connect terrace
  access and preserve all old paths/activities. Keep the public scene static and
  reveal no practice content or listening/join affordance.
- [ ] Regenerate the authoritative catalogue once from the authored scene; verify
  server/client bounds, aperture/radius, route reachability and old destinations.
- [ ] Adapt camera clamps/minimap/interaction labels for the wider world, retaining
  native zoom policy unless measurements justify a change. Inspect occlusion at
  moving-avatar angles and mobile portrait widths.
- [ ] Verify native keyboard/touch entry without avatar movement, modal focus
  return, reduced motion, screen-reader naming and keyboard-visible Stop/input.
  Explicit World exit settles practice; no seamless microphone route transfer claim.

**Evidence:** THE-11, UX-01–10, WORLD-01–07; comparative renderer/navigation/memory
measurements and physical mobile interaction. A static attractive screenshot alone
does not qualify the space.

## T6 — History, retained outcomes, draft export and Language handoff

- [ ] Complete exact server union/pagination of transient attempts and saved
  selections with stable IDs/time+ID ordering; date/exercise views use the same
  records and declare partial groups.
- [ ] Implement individual deletion/selection removal and source-origin erasure,
  preserving siblings/independent selections while invalidating dependent prefixes.
  Use current DB time and immutable lineage, never equal-title matching.
- [ ] Finish selective save and next-step preparation with no automatic model call.
  Saved feedback has no competence-grade or memory side effect.
- [ ] Implement the narrow native mail-composer handoff, source deadline/revision
  checks, no premature autosave, no inherited recipient or delayed Send. Prove an
  explicitly saved actual native draft and its unchanged sending authority.
- [ ] Extend native account export build/publication/finalization/download and
  invalidation; test expiry/revocation at every wait and mixed saved/transient data.
- [ ] Turn documented TR fixtures into applicable executable contract checks, with
  real persistence/ownership boundaries. Keep the shared mechanics independent of
  Theatre's switch; document what Language can actually reuse and what remains unbuilt.

**Evidence:** THE-04/05/09/10, UX-03/04/05/07/08, TR-01/07/10–14.

**Exit:** the whole preparation→practice→review→history→next practice/draft loop
is coherent, and erasure/export do not undermine the short retention promise.

## T7 — Qualification on the final implementation snapshot

- [ ] Run the complete THE/UX/World/provider matrices, real disposable-service
  races and native regressions from the qualification document. Do not reuse
  pre-final code results after shared authority or lifecycle changes.
- [ ] Prove transient-data exclusion and saved/operational-data preservation with
  a disposable native dump/restore; no whole-table drill exemption to hide loss.
- [ ] Run applicable repository gates through `Taskfile.yml`: all static gates,
  backend fast units, frontend units/coverage, hermetic browser journeys and
  migration replay for the actual impact. Add sequential coverage when background
  cancellation/finalizers change. No exhaustive backend run by default.
- [ ] Commands such as `task lint`, `task test:backend:unit:fast`,
  `task test:frontend`, `task test:frontend:coverage`, `task test:e2e` and
  `task db:migrate:replay-check` are future verification candidates, not commands
  executed here. Re-inspect their implementations and the current authorization;
  Git-backed tasks cannot run under the present no-Git restriction.
- [ ] Qualify actual devices/assistive technologies and real native-provider
  combinations, keeping every unmeasured/unsupported offering visible as such.
- [ ] Resolve every failure or retain a scoped blocked offer; no baseline increase,
  weakened oracle, ignored resource warning or unsupported parity statement.
- [ ] Produce a dated evidence ledger and final read-only preservation comparison.
  Record commands/status/counts/warnings/settings and disclose all limits.

**Exit:** evidence supports each offered behavior; unknowns are not renamed
successes. A clean targeted test alone does not satisfy this gate.

## T8 — Operator, architecture and pilot handoff

- [ ] Publish the accepted implementation ADR(s), technical/operator guide and
  recovery procedure, then update impacted architecture/index/maps in all required
  locales. Allocate ADR identities only against the current index; none is reserved
  by this design. Register exact versions/counts through their owning tooling.
- [ ] Document current source/vendor retention boundaries, private data/export
  inventory, feature withdrawal, unresolved-close procedure and provider offer
  restrictions. Exercise recovery on disposable workers before rollout review.
- [ ] Calibrate defaults and pilot thresholds from baselines, separately measuring
  usefulness, clarity, voluntary retries and spatial/native entry friction.
- [ ] Present written and Live evidence, remaining risks and the concrete enablement
  proposal. Deployment/feature enablement still require their own authorization;
  Git operations are left to the owner.
- [ ] Update the shared handoff with actual implemented/qualified status, exact
  source symbols and remaining evidence for Language. Never mark it done from
  documents alone or overwrite concurrent Focus history.

**Completion of this plan means a qualified product plus an honest release
recommendation. Completion of the current framing means only that these documents
are complete, consistent and reviewable.**
