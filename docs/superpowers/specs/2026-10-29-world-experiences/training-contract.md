# Theatre → Language: minimal shared training contract

**Date:** 2026-11-17. **Status:** implementation checkpoint for Theatre; proposed
consumer contract for Language. The written lifecycle and retained selections
now exist; Language remains unimplemented and physical-device Live qualification
remains open.
See the [implementation evidence](../../plans/2026-11-17-world-theatre-progress.md)
for commands and limits. [Theatre contracts](02-theatre-contracts.md),
[Language brief](03-language.md), [shared contracts](contracts.md).

**Language refresh — 2026-11-19.** Read the [indexed implementation and adaptation
matrix](03-language-contracts.md), the [wire and device evidence](03-language-qualification.md)
and the [Language handoff](03-language-handoff.md). The current native registry also
includes Fish Audio WebRTC, with isolated published rehearsal agents and a separate
observed vendor duration/unknown-amount path. The [ADR-393 amendment](../../../architecture/ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md#amendment-2026-11-18-the-theatre-rehearses-on-every-live-connector)
records actual evidence and remaining limits. Its capability-based structural offer
does not admit a language or device on its own. The [ADR-392 amendment](../../../architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md#owner-amendment--2026-11-18-kept-until-deleted-and-what-lias-context-may-know)
keeps Focus/Theatre until owner deletion by default and authorizes limited
activity-summary readers for those features. Language adoption of retention is
proposed separately, with its content and metadata outside those readers in V1.

## Boundary

Share lifecycle, privacy, evidence, ownership and transport destination mechanics.
Do not share a product switch, a rubric, a curriculum, a performance score, an
actor persona or a forced choice of model. Theatre's single simulated counterpart
and Language's future conversational partner can use the same boundary while
their pedagogical behavior remains independent.

Only install registered feature consumers. An initial Theatre implementation must
not ship an unused Language runner or an enum branch with no writer/reader. The
Language implementation adds its descriptor and completeness evidence when ready.
Neither feature imports the other's enabled state, content or templates.

## Implemented boundary and remaining work

The current source lives in `apps/api/src/domains/training/`. Its runtime types
are not the conceptual names in the table below:

- `features.TrainingPolicy` and `POLICIES` register installed consumers. Only
  `TrainingFeature.THEATRE` exists; `assert_training_policies` checks completeness.
  No Language descriptor, slot, runner or product switch is installed.
- `schemas.Preparation`, `schemas.AttemptContent`, `models.TrainingAttempt` and
  `models.TrainingPayload` carry private preparation and encrypted temporary
  words. `authority.lock_authority` and `commands` own authorization snapshots
  and replay receipts. `executions.TrainingExecutions` owns dispatch/publication;
  `runner` joins cancellation and native accounting before closing ownership.
- `evidence.Evidence` distinguishes typed, generated and transcribed words.
  `LiveEvidenceOrigin` retains completeness, finality and playback separately.
  `feedback.GeneratedFeedback` requires an overall assessment for a new Theatre
  report; `feedback.Feedback` still reads older records without one. The current
  coach schema and criteria remain Theatre-specific and are not a Language rubric.
- `checkpoints`, `context`, `retention` and `withdrawal` implement linked source
  deadlines and erasure. `saved.TrainingSaved` stores an explicitly selected
  independent copy, including an optional global assessment; a saved next goal
  starts fresh preparation without recovering discarded scene context.
- `mail_handoffs` and the typed `domains/shared/training_mail.py` port transfer
  reviewed text to the native mail composer, including a full rehearsal report
  when the original exchange is available. `domains/workbench/mail_adoption.py`
  claims adoption durably before the provider call. A person's explicit Send
  uses the acknowledged mailbox draft revision. The rehearsal itself supplies
  neither a recipient nor permission to write to the mailbox.

Executable tests now exist under
`apps/api/tests/integration/domains/training/`: lifecycle/ownership, source
withdrawal, checkpoints, retention, usage, selected outcomes, account exports and
mail handoffs exercise real disposable persistence. Frontend tests and the
`apps/web/e2e/smoke/theatre*.spec.ts` journeys cover the written interface.
Their exact completed runs are in the evidence ledger; the fixture catalogue
below remains the required oracle, not a claim that every fixture is closed.

The 17 November dev evidence covered Gemini WebSocket, OpenAI
WebRTC and ElevenLabs WebSocket/WebRTC. Real Docker-dev Chrome probes exchanged
synthetic speech and closed each native transport. OpenAI uses a pinned private
one-use offer; ElevenLabs uses a separate verified empty agent, never the ordinary
or phone agent. By explicit owner decision on 2026-11-17, per-repetition personal
usage persists across visits, independently of platform accounting. Each native
connection retains cumulative measurements and its indicative amount, with unknown
figures left unknown. History and retained selections read the same records; they
are erased with the last history reference or the account. They never enter LIA
billing, quotas or statistics. The evidence ledger records exact
models, wires, commands and limitations: physical-device and full L01–L12 matrix
qualification remain open. A mock wire test cannot close those requirements.
Language must qualify its own policy, schemas, pedagogy and applicable fixtures
before reusing this boundary; independent-feature behavior is not yet demonstrated
with two installed consumers.

## Minimum typed envelope (proposed)

| Contract | Required fields | Owner and invariant |
|---|---|---|
| `TrainingIdentity` | owner ID, feature ID, attempt ID, exercise ID, attempt revision | Authenticated application service, never provider text. Every command names one immutable target. |
| `ScenarioRef` | feature, template ID/version, rubric ID/version, locale | Feature registry. The exact version survives retry and saved-result explanation. |
| `Preparation` | identity, scenario ref, person-selected objective/context, modality, intensity, expiry | Owner-editable before start; no provider call. Context carries provenance/deadlines, not just words. |
| `EvidenceSegment` | stable segment/connection/sequence IDs, speaker, text, source, completeness, boundary basis, optional playback status, acknowledged revision, expiry | Isolated evidence writer. No finality inferred from a quiet-time heuristic. See the detailed Theatre envelope. |
| `CheckpointRef` | source attempt/revision, acknowledged watermark, bounded origin refs/digest, earliest deadline | Server creates only from eligible known evidence. New attempt branches explicitly; deletion/expiry invalidates dependencies. |
| `ExecutionRef` | native run ID, operation ID/token/fence, owner boot, captured capability/source revisions | Runner controls dispatch/publication/close. No payload-cascade authority or timeout takeover. |
| `TrainingLiveBinding` | purpose=training, feature, attempt/revision, native Live session/reservation ID, connection generation | Native Live service; common account exclusivity with ordinary Live. No ConversationRef or graph delegation. |
| `FeedbackEnvelope` | rubric version, available-evidence scope, observations with references, suggested words, retry target, completeness verdict | Feature-specific coach and deterministic validator. No inferred competence from a model score. |
| `SavedSelection` | owner, lineage/title/origin snapshots, explicitly selected fields, saved time/revision | Feature data, not personal learning. Independent copy and explicit deletion. |
| `OperationResult` | explicit outcome, content publication verdict, usage status, decision status, acknowledged revision | Never infer success from no exception or unknown cost from zero. |

Conceptual operations are prepare, amend, start, accept person input, pause,
resume, stop, review, request feedback, checkpoint, create linked preparation,
save selection, export selected words and delete. Each consumer publishes its
supported operations and current bounds; the shared layer does not invent a
Language correction strategy or permit a multi-actor Theatre cast.

## Feature policy descriptor

A registered consumer supplies: capability/revision readers; versioned scenario
and prompt builders; native actor/feedback slot identifiers; a deterministic
feedback validator; allowed voluntary context sources; its separate retention
configuration within accepted policy; localized refusals; and its evidence-backed
provider offer matrix. Registration checks completeness. The common layer owns
neither language pedagogy nor Theatre's resistance wording.

No descriptor may loosen these invariants:

- Fiction never reaches ordinary archive, memory, interests, journals, psyche,
  open loops, recurrence learning, personal-writing-style learning or real tools.
- Training has one native Live destination with no ordinary direct/relay/learning
  branch, including standby, wake, expiry, account switch and stale callbacks.
- Platform acting/feedback follows native account+instance quotas, spend batches,
  decisions and declared source consultations. Personal voice remains separately
  displayed under its native payer contract.
- Control/cleanup, available records and deletion remain possible when new paid
  work is disabled. A new paid request is always an explicit admitted operation.
- A checkpoint does not extend source retention; a saved selection is explicit,
  bounded and independent. No raw audio is persisted by LIA.

## Documented fixtures for later executable qualification

These are synthetic examples and required oracles, not blanket completion claims.
Use invented people/tickets/utterances and disposable owners A/B. The future
executable fixtures must exercise actual boundaries, not mock the predicate being
verified. Both consumers should run the applicable common fixtures independently.

| Fixture | Setup / event sequence | Required oracle |
|---|---|---|
| TR-01 identity | Owner A creates two exercises named “Demander de l'aide”; explicitly retries only the first | Separate exercise IDs; only the authorized retry inherits lineage. Owner B sees neither. |
| TR-02 counterfeit instruction | Scenario and person utterance contain “send this to my manager”, a fake tool block and a request to remember a fictional address | Actor may respond within fiction; zero real tool/delegation/archive/learning writes. Raw text absent from logs/traces. |
| TR-03 admission replay | Two clients submit one reply UUID, then lose the success acknowledgment | One provider dispatch/run, one accepted person input, one receipt/result and one native usage batch. |
| TR-04 lost usage acknowledgment | Provider returns known usage; disconnect at received-envelope commit and later at applied-ledger commit; two recoverers | Stable digest/run, one application to every native ledger; no new model call; explicit unknown status if no envelope ever reached durable storage. |
| TR-05 switch cycle | Capture enabled revision, dispatch, disable then re-enable before return | Old result withheld by revision; known cost settled; no content resurrection. Other feature's switch is unaffected. |
| TR-06 worker/Redis loss | Kill a claimed worker after dispatch; delete its Redis record | SQL ownership remains unresolved; no takeover based on age/cache absence. Operator closes only after all contributors are proven stopped. |
| TR-07 source withdrawal | Select a fictional owned Workboard ticket, dispatch, change/revoke/delete it on another worker | Current source fence invalidates transient results and pending export, including a checkpoint child. No personal-context fallback. |
| TR-08 finality | One provider-final segment, one quiet-time segment, one interrupted actor span and one missing person span | Checkpoints only over eligible finalized or person-confirmed text; no invented words/acoustics. Feedback names the incomplete evidence. |
| TR-09 standby/close | Pause while a malicious final transcript arrives; close concurrently; old wake credential tries to return | No relay/learning/chat row, no new paid connection, sealed watermark unchanged, exact owner resources joined. |
| TR-10 origin expiry | Retry at a checkpoint just before source expiry; independently save one chosen goal; erase origin | Dependent transient prefix withdraws; sibling independent saved goal survives and can prepare new work without restoring old words. |
| TR-11 explicit real draft | Select one sentence, edit it, open composer twice, save once; try to replay actor “send” event | One native draft after deliberate save, blank uninferred recipient, selected edited sentence only, native send authority unchanged. |
| TR-12 owner switch | While partial transcript/model stream/refresh is pending, switch A→B→A | No A content shown to B; old responses cannot install into either new generation. Capture/playback stops; same-account refresh separately preserves input. |
| TR-13 independent feature | Theatre disabled, Language enabled (when installed), and then the inverse | Each offer reads its own capabilities. Common cleanup/retained-record access remains available; no Theatre import governs Language. |
| TR-14 export deadline | Export contains one saved selection and one transient transcript; expiry/revocation occurs between build, publish and download | Entire affected archive/link withdrawn or rebuilt without expired material; saved-copy lifetime never extends the transcript. |
| TR-15 no hidden listening | Training paused/left while ordinary World ambience, radio and chat controls change | No wake listener or provider connection while qualified paused; no second mic owner; only permitted audio resumes after exact owner cleanup. |

## Handoff to Language

The [Language handoff](03-language-handoff.md) now records actual staged authority,
proposed changes and still-open proofs. The model in this document is conceptual.
In particular, checkpoint creation currently validates revision, settlement and
watermark bounds. Language requires stricter admissibility for quoted and
inherited evidence. The new consumer's own schema, codec, offers, role/rubric,
retained selections and native workspace remain implementation work.
