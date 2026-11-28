# Accompanied Focus Lounge Implementation Plan

**Implementation authorized on 2026-11-16:** the owner's subsequent GO supersedes
the original documentation-only scope below. Progress and actual qualification
are tracked in the [implementation ledger](2026-11-16-world-focus-lounge-progress.md).
Inline execution and the prohibition on Git operations remain in force.

> **Execution:** implementation is authorized. Work inline; do not delegate,
> spawn subagents, create another chat/worktree or perform Git operations.
> Preserve concurrent work and record actual proof in the progress ledger.
> An unchecked item remains unproven or incomplete; local tests do not authorize
> external provider probes, a deployed pilot or release.

**Goal:** deliver a useful deterministic focus interval, optional consented shared
rhythm and bounded private requested coaching, with native authority and records.

**Architecture:** a small focus domain owns SQL interval/membership state; World
and a native page open the same private interface. Redis supplies expiring hints
and throttles. A narrow infrastructure runner composes native model, accounting
and register services behind an explicit owned attempt; Workboard stays authoritative.

**Tech stack:** existing FastAPI/Pydantic/SQLAlchemy, PostgreSQL/Redis, Next.js/React,
native i18n, pytest and Playwright. Read versions from the manifests; no new engine,
provider, billing library or dependency is proposed.

**Spec:** [detailed design](../specs/2026-10-29-world-experiences/01-focus-design.md),
[source refresh](../specs/2026-10-29-world-experiences/01-focus-source-refresh.md),
[FOC-01–FOC-10](../specs/2026-10-29-world-experiences/01-focus.md#acceptance-criteria).

**Reviewed:** [critical review and corrections, 2026-11-16](../specs/2026-10-29-world-experiences/01-focus-critical-review.md).
The mandatory native extensions below are implementation dependencies. The
subsequent GO authorizes their implementation; qualification remains evidence-based.

## Global constraints

- D01–D11 were accepted on 2026-11-03; do not reopen them. P1–P9 and numeric
  proposals are the 2026-11-16 design recommendations, not owner acceptances.
- Deterministic work emits no model request, usage, fictional decision or effect.
  Every paid request is private, explicit and attributed to its requester.
- No automatic monitoring, coaching, retry after uncertain dispatch, training
  feature, voice room, new task model or monetary reservation system.
- D07's accepted default is 24 hours for transient resume content. The proposed
  terminal-time anchor, saved outcomes and native accounting lifetimes are distinct.
- Preserve native quotas, permissions, HITL, retained records and failure meanings.
  A deadline reached never completes a ticket; World exit never erases a deadline.
- No ordinary chat archive or personal-learning path receives focus content.
- Current root/frontend instructions, shrink-only gates, typed interfaces,
  six-language parity, async ownership and facts-only logging apply.
- All paths marked **new** below are planned locations, not present source links.
  Recheck their names and existing interfaces at implementation start.

## Review focus

| Failure likely to be missed | Owning task and required oracle |
|---|---|
| Deleted content returns through a successful late paid reply or a ready account export | B1/B4: content generation/expiry denies publication; old export download invalidated; known usage remains in native receipts. |
| A new user cookie receives an earlier account's success, focus restoration or sound | B2/B5: change identity during delayed read/save/coach; no portal, text, navigation or sound crosses owners. |
| A block or connection removal commits between peer-policy check and shared join | B3: real SQL actors and barriers; lock native connection rows as well as canonical account fences, preserve silent blocking and fail closed on revocation failure. |
| Timeout frees a paid slot while the old worker still executes | B4: old boot still active, missing heartbeat, attempted successor; no dispatch until proven closure, and old token cannot publish after revocation. |
| Database failure after provider success masquerades as a zero bill or triggers a second call | B4/B6: controlled wire count, native ledger inspection and usage-state assertion across commit acknowledgment loss. |
| A capability/account goes off and on while a model waits | B1/B4: monotonic native setting revisions and committed account revocation prevent old publication; retained owner records remain readable. |
| Erasing an attempt frees the capacity of a worker that still runs | B4: separate payload from content-free execution; purge removes the first and retains the second until proven closure. |

## Deliverable order and complexity

Complexity estimates describe coordination and proof burden, not elapsed dates.
Small = localized deterministic extension; medium = several interfaces with one
authority; high = concurrent persistence/cross-account or paid-outcome recovery.

```mermaid
flowchart LR
  B0["B0: refresh and contracts"] --> B1["B1: private interval and lifecycle"]
  B1 --> B2["B2: native and World solo journey"]
  B1 --> B3["B3: invitations and shared rhythm"]
  B3 --> B4["B4: native accounting and private paid attempts"]
  B2 --> B5["B5: complete shared/coaching UX"]
  B3 --> B5
  B4 --> B5
  B5 --> B6["B6: qualification and pilot decision"]
```

Execute inline in that order; B4 consumes B3's reviewed revocation/lock contracts.
A deterministic slice may be reviewed after B2;
it is not the entire accepted first release. Do not declare G1 passed until shared
work and offered optional coaching are also qualified.

## B0 — Refresh the implementation baseline and freeze concrete interfaces

**Complexity:** small analysis; prerequisite to all mutations.

**Read:** current `CLAUDE.md`, `apps/web/CLAUDE.md`, `Taskfile.yml`, source-refresh
matrix and changed owning modules. Inventory the relevant files and capture their
content/checksums through the filesystem; the no-Git constraint still applies.
The November baseline is evidence for this design only.

**Produces:** reviewed implementation contract for the P choices, actual effective
slot/default candidates, source-backed proof targets, and an edit ownership list.

- [x] Verify authorization now includes implementation; preserve all concurrent
  files and perform no Git operation unless separately requested.
- [x] Re-read native quota, capability, accounting, peer, export and World doors.
  Resolve drift in the source-refresh document before designing around an old symbol.
- [x] Inventory every writer of capability settings, account activation, peer
  connection state and Workboard visibility. Draw their real lock order, including
  callbacks and export invalidation; inspect more than the inviting/reading path.
  Do not assume `remove_connection` takes the same account fence as `block_peer`.
- [x] Freeze the seven focus record responsibilities, purpose/state matrix,
  current/history recovery DTO, silent-block behavior, cross-worker cancellation
  and new native settings/accounting contracts. Record both authority linearization
  points and what an already-dispatched provider request cannot recall.
- [ ] Confirm the proposed duration/cohort/rate/retention envelope as candidates
  for measurement. Do not label unmeasured numbers approved. Exact monetary
  reservation remains out of scope even if a candidate is tightened.
- [x] Map dependencies with the existing import-cycle audit. Check that focus
  domain code cannot import agents through accounting or prompt loading; specify
  the one coaching port and atomic lifecycle callback integration.
- [x] Name planned artifacts and their FOC oracle. Use a new ADR only after the
  concrete architecture is accepted; discover its number then and update living
  maps in all languages. This design reserves no ADR number.

**Exit:** source matches the concrete plan, unresolved release questions have an
owner/evidence task, and implementation scope is authorized. No runtime success
is inferred from this step.

## B1 — Complete private interval authority, retention and recovery

**Complexity:** high; dependencies: B0. Delivers FOC-01/02/10 server contracts.

**New files (planned):**

- `apps/api/src/domains/focus/{__init__,constants,models,schemas,policy,repository,service,router,lifecycle}.py`.
- Planned `apps/api/src/core/config/focus.py` and one migration in
  `apps/api/alembic/versions/` with its actual revision chosen at implementation.
- Planned `apps/api/tests/unit/domains/focus/test_interval_policy.py` and
  planned `apps/api/tests/integration/domains/focus/test_interval_lifecycle.py`.

**Existing integration owners:** `core/config/__init__.py`, `core/constants.py`,
`api/v1/routes.py`, `infrastructure/database/registry.py`, native feature/system
setting registries and capability publication, `domains/users/user_data_map.py`,
`account_deletion_service.py`, native account activation and system-settings writes,
`domains/account_export/{builder,invalidation,publication,executor,downloads,gateway}.py`,
`infrastructure/startup/schedulers.py`, environment templates and living maps.
Read the [matrix](../specs/2026-10-29-world-experiences/01-focus-source-refresh.md#reuse-adaptation-and-proof-matrix)
for their current source links.

**Interfaces (proposed, typed in documentation):**

```text
settle_interval(state: IntervalState, command: IntervalCommand,
                now: datetime, limits: FocusLimits) -> IntervalTransition
FocusService.create(owner: UUID, request: CreateInterval) -> OwnerView
FocusService.command(owner: UUID, interval_id: UUID,
                     request: FocusCommand) -> CommandResult
FocusService.read(owner: UUID, interval_id: UUID) -> OwnerView
FocusService.save_outcome(owner: UUID, interval_id: UUID,
                         request: SaveOutcome) -> OutcomeView
FocusService.erase_content(owner: UUID, interval_id: UUID,
                          request: FocusCommand) -> CommandResult
expire_focus_content(now: datetime, batch_size: int) -> CleanupProgress
```

`FocusLimits`, enums, typed requests and response shapes live in the focus
constants/schemas modules. `IntervalTransition` carries next state, original
deadline, effective terminal time and expiry; it contains no I/O. Service methods
open/close their SQL unit of work; repositories do not commit. OwnerView exposes
only the authenticated owner, current server time and permitted actions.

- [ ] Specify behavioral cases first: `test_start_requires_explicit_command`,
  `test_deadline_wins_at_boundary`, `test_stop_keeps_original_elapsed_receipt`,
  `test_finish_is_not_ticket_completion`, `test_preparation_expires_without_work`,
  `test_content_expiry_never_slides`. Assertions use settings-relative values.
- [x] Add typed models/migration for interval, outcome and command receipt.
  Enforce one unfinished interval per owner, deduplication and safe FKs. Keep
  encrypted prose out of receipts; use a keyed request digest.
- [x] Implement a signed account/resource-kind-bound creation grant from the offer;
  server nonce/issued-at/expiry are checked and consumed with the creation receipt.
  The signature gives a bounded validity window, not ownership. Replaying after
  receipt expiry cannot create anything. Receipt lookup precedes grant expiry
  validation for a known command. Existing-resource mutations never upsert.
- [x] Implement short transactions and canonical lock order. Settle an expired
  current interval before assessing the partial uniqueness constraint. Compare
  revisions, accept identical replay, reject changed input under the same ID.
- [ ] Read `clock_timestamp()` after locks; test a transaction that began before
  the deadline and acquired its lock after it. Bound grant consumption, successful
  creations and edit receipts in SQL; deletion does not reset these limits and
  reserved lifecycle operations remain possible when editing/creation is refused.
- [x] Extend native setting metadata with monotonic capability revisions and one
  atomic writer/read fence, including absent defaults and simultaneous initial
  writes. Deactivation invokes a typed SQL focus revocation before its native
  commit; reactivation restores no old membership or publication generation.
  Retain lifecycle handlers when new creation is disabled. Do not reuse the
  account extraction revision or introduce another enabled/disabled authority.
- [x] Mount retained-record/read/stop/delete/export routes independently from
  the creation capability. Add native `FOCUS` settings and effective availability,
  with constants and templates aligned; no automatic default enablement is implied.
- [ ] Implement deterministic recap/save/delete, fixed D07 expiry anchor,
  generation fencing, paginated saved records and proposed capacity refusal.
- [x] Add paginated recent interval history and CurrentFocusView, including a
  terminal recap and an unclosed execution reference. Define CAS edits and the
  save/deletion replay contract; an old save cannot recreate a deleted outcome.
- [ ] Wire account export/decryption, selective purge and existing export
  invalidation; cap a hosted export at the earliest transient source expiry.
  Invalidate it on early erasure/source revocation and refuse stale downloads.
  Clear transient ticket reference at expiry, keep explicitly saved
  outcomes independent, leave native billing retention untouched.
- [ ] Carry the earliest included transient deadline through native export build,
  publication and `_finish_job`; generic finalization must not overwrite it.
  Filter/allowlist focus export fields, preserve step-up on creation and test both
  native gateway and HTTP download. Invalidate in-progress builds as well as ready
  files. Document that bytes authorized before revocation cannot be recalled.
- [x] Register a bounded leader cleanup job with native jitter, indexed batches,
  short transactions and visible lag/backlog. It must never import a model client.
- [ ] Prove on disposable PostgreSQL: duplicate creates with two workers, stop/end
  race, save/delete race, account soft deletion, FK ticket deletion, SQL rollback,
  late expiry sweep, export after expiry and stale creation grant replay.
- [ ] Also prove same-grant/different-command replay, rolling-limit/delete races,
  off/on and deactivate/reactivate, save/delete/replayed-save, late recap discovery,
  and disabled creation with retained-record access. FKs do not replace the
  explicit soft-account-deletion purge.
- [ ] Run relevant static gates and unit/integration checks; replay migrations on
  an empty disposable database and confirm a single head without altering a live DB.

**Exit:** deterministic API is complete with retention and account lifecycle;
no model call can be reached by start/end/cleanup. The feature remains disabled
for rollout until later qualification.

## B2 — One solo interface in native navigation and World

**Complexity:** medium; dependencies: B1. Delivers FOC-01/02/08/09 solo journey.

**New files (planned):** `apps/web/src/types/focus.ts`, `hooks/useFocus.ts`,
`features/focus/{FocusWorkspace,FocusPreparation,FocusActive,FocusRecap}.tsx`,
`features/focus/{state,clock}.ts`, `lib/focus/availability.ts`, and
`app/[lng]/dashboard/focus/page.tsx`. Tests mirror these responsibilities;
Planned browser oracle: `apps/web/e2e/smoke/focus-solo.spec.ts`.

**Modify:** World activity catalogue/entry/native workspace host, offered
destinations and navigation inventory, `WorkboardPage`/ticket detail only where
an explicit focus launch/reference is warranted, six locale JSONs. Reuse
`WorldActivityPanel`, `useApplicationAccountLifetime`, typed API hooks and native
return routes. Do not duplicate Workboard or extend a removed settings entry.

**Consumes:** OwnerView, FocusCommand and CommandResult from B1.
**Produces:** the same `FocusWorkspace({ownerId, lng, initialTicketId?})` for both
hosts; `useFocus(ownerId)` owns account-keyed fetching/command state; pure
`remainingSeconds(anchor, monotonicNow)` derives the display clock.

- [ ] First pin the visible behaviors: entry does not start, failed preparation
  preserves typed words, one explicit start, close panel keeps time, native route
  resumes the same ID, expiry is visible, and saving is separate from closing.
- [ ] Implement source-authoritative clock anchoring and stale/offline labels.
  On focus/visibility return re-read; do not mount a new interval. Pending command
  recovery uses its original ID. Keep server and unsaved local revisions distinct.
- [x] Add recent intervals/saved-results navigation even when creation is off.
  On reload after expiry, restore the unexpired recap rather than an empty form;
  surface an occupied unclosed execution even after payload deletion.
- [ ] Add owner generation checks to every async result, portal and focus return.
  Same-owner background refresh keeps the subtree mounted. Changed/failed identity
  withdraws it and no old request can publish into the new account.
- [x] Use private no-store responses and exclude focus data from SW/offline caches,
  URLs and persistent browser storage. Reset retained mutation data on owner loss;
  an older successful read may not override a newer refusal. Native identity
  failure withdraws private content; offline mode must not bypass that guard.
- [x] Select a visible Workboard ticket through existing native reads. Keep its
  ID private and status authoritative; recheck before return. Time/report/save
  never invokes a ticket mutation. Disabled Workboard leaves focus usable.
- [ ] Implement responsive DOM controls, translated programmatic names,
  meaningful status announcements, deterministic focus and reduced motion.
  No exact avatar hit, drag, hover, per-second live-region announcement or mic.
- [ ] Add controlled browser journeys for refresh/two tabs, lost start response,
  account change, keyboard-open mobile layout, stop/finish/save and ticket
  reassignment. Assert requests, state and focus rather than CSS alone.
- [ ] Run native frontend lint/type/i18n/behavior and coverage tasks, plus the
  changed hermetic browser journeys. Record browsers and actual viewport/device
  coverage; emulation is not a physical keyboard/audio qualification.

**Exit:** an ordinary person can start, work, end, save and return to a ticket
through either entry with all LLM traffic blocked by the test harness.

## B3 — Explicit peer invitations and independent shared rhythm

**Complexity:** high; dependencies: B1, UI integration after B2. Delivers FOC-03/07.

**New files (planned):** `domains/focus/{sharing,shared_repository,projections}.py`,
typed rhythm/membership schemas in the domain, migration for those records,
`tests/integration/domains/focus/test_shared_rhythm.py`, and
planned `apps/web/e2e/smoke/focus-shared.spec.ts` with controlled per-account traffic.

**Modify:** native peers/account lifecycle through a narrow shared callback
contract, startup composition, account export/purge classification, Redis family
declaration only for connection hints. No modification to the meaning of World
presence consent or peer-domain grants.

**Interfaces:**

```text
FocusSharing.create(owner: UUID, request: CreateRhythm) -> RhythmOwnerView
FocusSharing.invite(owner: UUID, rhythm_id: UUID,
                    request: InvitePeers) -> CommandResult
FocusSharing.admit(owner: UUID, rhythm_id: UUID,
                   request: AcceptMembership) -> SharedView
FocusSharing.participate(owner: UUID, rhythm_id: UUID,
                         request: StartParticipation) -> OwnerView
FocusSharing.leave(owner: UUID, rhythm_id: UUID,
                   request: FocusCommand) -> CommandResult
project_shared(reader: UUID, snapshot: AuthorizedRhythm) -> SharedView
revoke_focus_pair(db: AsyncSession, first: UUID, second: UUID) -> None
```

`AuthorizedRhythm` is server-only, assembled from current native policy; no
client can construct it. `revoke_focus_pair` joins its caller's existing peer
transaction via the installed shared port and performs SQL only. It is not a
post-commit best-effort privacy guard.

- [ ] Pin invitation semantics, explicit present/future admission consent, no
  disclosure of pending invitees, pairwise accepted-peer checks before invitation
  preview as well as join, and neutral errors. Protect rhythm creation with B1's
  resource-specific creation-grant/receipt contract.
- [x] Implement lobby/start/late participation with one frozen shared deadline
  and distinct individual start. No paid call is reachable. Host leave before
  and after start follow different explicit rules.
- [x] Add canonical user/pair fences, bounded capacity, uniqueness and revision
  checks; never extend a locked account set out of order. The revocation callback
  must fit its caller's existing locks. Prove join/block, simultaneous joins and
  purge/admit ordering on real SQL.
- [x] Lock accepted peer-connection rows too: the native remover does not acquire
  the blocker's account fence. Enforce one joined rhythm per account, one open
  lobby per preparation, incoming/outgoing invitation caps and organizer-only
  invitations; close future invitations on organizer departure. Test join versus
  remove, two simultaneous lobbies and solo start from a joined lobby.
- [x] Charge invitation changes/rejoins to the bounded rhythm edit budget; reserve
  one leave/revocation receipt per admitted membership revision. Exhausting that
  budget never prevents withdrawal, and decline/resend cannot grow receipts
  indefinitely or reset the invitation's original lifetime.
- [x] Integrate blocking/removal/deactivation/capability loss without reverse
  domain imports. Pair conflicts detach the affected memberships to solo at the
  same deadline; no block reason or third-party private state is emitted.
- [x] Use a typed fail-closed revocation seam, not the existing best-effort
  peer-release sink. A block sends no targeted focus event, even content-free;
  test all notification/invalidation collectors, not only message wording.
  Membership snapshots include native policy revisions so off/on cannot reattach.
- [x] Implement allowlisted participant-only projections and short-lived presence
  hints. Fresh reads enforce ACL even if an invalidation was lost. Redis failure
  hides connection certainty and never becomes interval authority.
- [x] Expire shared-view freshness independently of content retention; drop older
  successes after a newer refusal. Per-tab hint tokens compare on deletion, and
  hints/lease cardinality are bounded. Publish the observed stale-display bound;
  do not promise erasure of names already delivered to a browser.
- [ ] Add content-free owner-channel invalidations only after inspecting its
  fanout/after-commit ownership. Use visible-only polling if that seam cannot
  guarantee recipient privacy; both paths re-read SQL and never dispatch work.
- [ ] Verify native export contains only the requester's own participation, and
  one deleted host cannot cascade to another member's interval or saved outcome.
- [ ] Run SQL/Redis race tests and hermetic multi-account browser cases including
  late arrivals, host absence, rejoin, guessed IDs and stale membership responses.

**Exit:** co-presence adds a common timing commitment without exposing work or
making the host an authority over anyone else's interval/result.

## B4 — Owned private coaching with native accounting and records

**Complexity:** high; dependencies: B1, B3 and the native boundary review in B0.
Delivers FOC-04/05/06 and the late-write portion of FOC-10.

**New files (planned):** `domains/focus/{attempts,attempt_repository,ports,context}.py`,
`infrastructure/focus/{__init__,coaching,records}.py`, migrations for separate
erasable attempt payloads and content-free execution fences,
one versioned prompt `agents/prompts/v1/focus_coach_prompt.txt`, and focused unit/
integration modules `test_coaching_contract.py`, `test_attempt_races.py`,
`test_coaching_accounting.py` under the corresponding focus test directories.

**Modify:** LLM slot/default registry, prompt-name/type/version reader,
`LLM_SPEND_ROADS`, `LLM_CHOKEPOINTS` if the runner invokes a model outside an already
declared checked door, decision filers, consultation surface/reader registries,
native feature/system settings for `FOCUS_COACHING`, native accounting persistence
(`domains/chat/{service,repository,models}.py` and its receipt/migration contracts),
config composition/templates,
startup/shutdown ownership, user data/export maps and observability consumers.

**Interfaces:**

```text
FocusAttempts.reserve(owner: UUID, interval_id: UUID,
                      request: RequestCoaching) -> AttemptReservation
FocusAttempts.claim_dispatch(reservation: AttemptReservation) -> CoachDispatch
FocusCoachPort.run(dispatch: CoachDispatch) -> CoachOutcome
FocusAttempts.publish(dispatch: CoachDispatch, outcome: CoachOutcome) -> AttemptView
FocusAttempts.cancel(owner: UUID, attempt_id: UUID) -> AttemptView
```

`AttemptReservation` owns immutable attempt/run/token/boot IDs and distinct
submitted-input/source-snapshot digests. A replay reads its receipt before source
re-acquisition; current ACL and expiry still gate retained-result visibility.
`CoachDispatch` additionally carries the current content generation, exact
selected context, effective slot snapshot and bounded validity. It is constructed
only after native authority and quota checks. `CoachOutcome` separates useful
answer, execution outcome and native usage availability. Publish is conditional;
it never writes a bill or starts a call. The infrastructure runner alone owns
accounting and decision/consultation finalization.

**B4a — mandatory native prerequisite, before offering any paid request:**

- [x] Add a stable native persistence-batch receipt, atomically committed with
  detailed logs, summary, account statistics and instance ledger. Keep the same
  batch identity and digest through lost acknowledgment/retry; duplicate ingestion
  changes no amount. Preserve incremental/multimodal callers and register the
  new native table's retention/export semantics. No focus monetary table.
- [x] Prove real PostgreSQL rollback, commit that lands but whose acknowledgment
  is lost, subsequent `commit`/`__aexit__`, concurrent closers, restart with the
  same received usage envelope, and mismatched duplicate payload refusal.
  A per-process lock or unique summary run_id is insufficient evidence.
- [ ] Keep the paid capability unavailable until this prerequisite passes.
  Unreceived usage, or a crash before its first durable local acceptance, remains
  explicitly unavailable. A retained recoverable usage batch cannot be discarded
  as an acceptable substitute for FOC-04; these are different failure windows.

**B4b — isolated invocation and ownership:**

- [ ] First pin zero dispatch on missing consent, quota/capability/rate refusal,
  invalid context, expired window and a duplicate command. Pin unknown transport
  outcomes separately from a provider-declared failure and malformed output.
- [x] Implement durable reserve/dispatch/settle fences with no queue, one producer
  per account/interval and bounded instance capacity. Count/reserve atomically
  under the native transaction advisory lock for INSTANCE_OWNER, in the design's
  documented order; never lock another owner's attempt to count it. Retain unclosed worker
  claims using `WORKER_BOOT_ID`; expiry never authorizes a takeover. Add the
  operator-attested closure path and shutdown join behavior without pretending
  a focus request is a ConversationRef/graph execution.
- [x] Make FocusExecution the sole dispatch/capacity authority. Classify its
  content-free rows OPERATIONAL_RETAINED and payload rows USER_PURGED; neither
  payload erasure nor soft account deletion frees an unclosed execution.
  Its ID is the public attempt ID; the payload has that shared primary key.
  Implement owner discovery/cancellation after the payload disappears, without
  joining through the deleted payload or interval.
- [x] Authenticate both route and limiter through the detached-session door.
  No request-wide DB dependency may remain during provider/rate/network waits.
  Preserve native session, origin/CSRF, body bounds and structured errors.
- [x] Add the explicit context preview/selection, and the fresh optional Workboard
  read with a named consultation. No selected source means none is opened. Refuse
  changed/revoked or oversized selection before the provider; never truncate it
  invisibly. Pasted content remains untrusted data.
- [x] Enforce purpose by interval state and generation. Start/edit/end invalidates
  stale preparation/help. Store explicit source provenance independent of nullable
  FKs; wire native Workboard reassignment, release, delete and source-account purge
  into transient-answer/export invalidation. A revoked source cannot be copied by
  replaying a stale save; already saved authorized personal copies remain separate.
- [x] Resolve one native `focus_coach` slot and versioned prompt; publish bounds.
  Derive output/window/reasoning/timeout from native helpers. Validate effective
  offered models rather than assuming the checked-in default is deployed.
- [ ] Freeze effective slot/model/reasoning/window/output/timeout/prompt/pricing
  references once for the attempt. Check the actual adapter supports the native
  one-attempt helper. Use one raw `ainvoke` and local strict response validation;
  do not use a structured-output path that may issue a second request or tools.
  Declare/gate this direct innermost paid door explicitly in LLM_CHOKEPOINTS.
- [x] Require known native tariff/unit before dispatch and preserve the callback's
  pricing snapshot. Test a declared zero tariff separately from missing pricing
  and an unknown returned model alias; a native zero fallback is unavailable cost,
  not a free call. Display accounted tariff cost without claiming vendor invoice
  reconciliation or a guaranteed price ceiling.
- [x] Implement ACCOUNTED invocation using native tracking/callback and a stable
  attempt-derived run with no conversation association and the same identity in
  RunnableConfig metadata. Use the single-attempt
  client lender, disable content tracing, bind no tools and open no DB transaction
  during the provider call. Keep each borrowed resource on its owning event loop.
- [ ] Disable implicit content tracing and clear native process-local run records
  after finalization. File the decision from the actual retained result; verify
  native decision persistence separately from spend and show unavailable honestly.
- [ ] File USER decision once, actual selected-source consultations, and all
  known usage on success/failure/cancellation. Register the caller/filer/reader.
  `FocusExecution` retains native run identity and usage availability, not a second
  monetary total. No effect record for a suggestion or timer edit.
- [x] Gate answer publication on account/capability/content generation/expiry;
  stop/delete/revocation suppress late content without suppressing incurred usage.
  Closing a browser recovers by reading a receipt, never by relaunching.
- [x] Implement cancellation across workers: durable SQL revocation, bounded
  owning-worker watch plus optional boot-addressed hint, cancellation and join.
  Client disconnect cancels/joins the owned invocation. A stop/delete response
  says revocation acknowledged and closure pending until proven. Publish the
  effective HTTP wait bound and inspect every proxy/client timeout on that path.
- [ ] Fault-inject persistence failure and lost commit acknowledgment. Use native
  ingestion receipt/readback; assert unavailable/pending usage and no duplicate
  increment or second generation. If B4a's recovery oracle fails, B4 is incomplete
  and the paid offer remains disabled; a documentation caveat cannot pass it.
  Irrecoverable missing provider usage remains honestly unavailable, never zero.
- [x] Add small facts-only counters and a real panel/rule consumer for refusals,
  uncertain attempts, publication fences and metering gaps. No private text or
  high-cardinality account/ticket IDs in labels; no provider body in errors.
- [ ] Run targeted unit tests, real SQL/Redis concurrency/failure tests and a
  local deterministic provider-wire simulation. Inspect `pg_stat_activity` while
  a simulated provider waits. Count sends and join tasks through cancellation.

**Exit:** one authorized request has one durable identity, native usage/records
with honest availability, and no replay or publication after retirement. An
unknown local executor has a reviewable recovery path rather than a timeout bypass.

## B5 — Complete shared/coaching UX and audio integration

**Complexity:** medium; dependencies: B2/B3/B4.

**New files (planned):** `features/focus/{FocusSharing,FocusCoach}.tsx`, focused
state/reply helpers, tests mirroring those components, and
planned `apps/web/e2e/smoke/focus-coaching.spec.ts`. Add a native-backend qualification
scenario under `apps/web/e2e/native/` after configuring an isolated fixture.

**Modify:** same shared FocusWorkspace/hooks/types from B2; native capability
availability and all six locales; audio priority helper only if a shared extraction
from `useWorldSound` is actually necessary. No new Live, radio or meeting session.

**Consumes:** SharedView, AttemptView and availability/reason/limit contracts.
**Produces:** one full solo/shared private journey with explicit paid submission
and state-aware recovery in both native and World hosts.

- [ ] Apply the purpose/state matrix to preparation/help/recap controls, with
  server enforcement as the oracle. Reject late results after input edits,
  start/end, source withdrawal and policy off/on without hiding retained answers.
- [x] Use the server-published paid-request timeout, retain its command/attempt
  identity through ambiguous HTTP failure and offer receipt lookup. Never translate
  abort, client timeout or panel closure into proof of no spend or a new attempt.
- [ ] Render model strings as inert text or the existing sanitized Markdown
  surface; no raw HTML, executable controls, new source fetch or automatic link
  action. Test malicious selected/model text and six-language Unicode limits.

- [ ] Render invitations, exact common end time, late-arrival remaining time,
  consent and private departure controls without disclosing work or pending peers.
- [x] Implement explicit coach context review and cost notice, pending/read-only
  reattachment, refusal/uncertain/no-usage states and deliberate new paid attempt.
  A failed request never disables timer/stop/recap. No auto-debrief on expiry.
- [ ] Keep result adoption and saving separate from generation and from actual
  ticket writes. Return to native Workboard using the live permission result.
- [ ] Add a silent-by-default optional local cue that yields to the native audio
  priority. Test radio, Live, dictation, capture and speech already in progress;
  hidden/account-changed/disposed views produce no delayed sound or microphone use.
- [ ] Verify keyboard/focus, reduced motion, mobile visual viewport, zoom/reflow,
  six locales including Chinese, and state preservation through same-owner refresh.
  Clear old-account state and ignore every late callback on identity changes.
- [ ] Run targeted hermetic journeys on the supported browser engines, then the
  appropriate broader frontend coverage/E2E gates for shared routing changes.

**Exit:** users can always distinguish ending time, reporting progress, saving a
private result and changing real work, including when optional services fail.

### Owner UX correction — 2026-11-17

- [x] Start the session tab with **Prepare a new session** when no session is
  unfinished; make preparation a separate screen with cancellation.
- [x] Edit duration before Start, without changing a running deadline.
- [x] Resume from History into a new preparation seeded by the next step; provide
  **Complete recap** for an unkept completed session.
- [x] Show saved recap timestamps and next steps; connect the next step to resume.
- [x] Put deletion in History with a native confirmation naming the associated
  saved recap and one atomic server command; remove the privacy/deletion block.
- [x] Reuse the native Workboard ticket route and show retry on read failure.
- [x] Remove the extra paid-consent checkbox and proposal history. Ask LIA is an
  explicit request; adopting its next step preserves the person's own notes.
- [x] Keep one History with day/session grouping, assessment badges, kept-recap
  dialogs and next-step preparation; remove the separate recaps tab.
- [x] Preserve the original session title through explicit owner-validated
  continuation, with each step's own title and individual erasure. Equal titles
  never establish lineage; legacy unlinked records remain independent.
- [x] Page retained and transient entries together with exact totals and no
  duplicate recap on later pages; keep backward navigation after last-entry deletion.

The implementation ledger records browser, SQL and static evidence. The remaining
unchecked qualification items below are not implied by these UX corrections.

## B6 — Qualification, operator handoff and bounded pilot

Owner amendment, 2026-11-17: Interrupt is a durable pause without a recap;
Resume continues the exact remaining time in the same session. Only a running
deadline or explicit finish opens the recap. History resumes paused work in one
click; preparation and active entries have distinct navigation labels. The
presentation separates title, dated metadata/assessment, next step and actions,
using native components and icons. The latest ledger entry supersedes earlier
stop/recap qualification evidence for this amended journey.

**Complexity:** high verification; dependencies: B1–B5.

**Documentation artifacts:** a dated qualification ledger, any accepted ADR,
the focus technical/operator guide and impacted indexes/maps/architecture
references. Update this plan and the dossier handoff with actual evidence.

- [ ] Run the FOC matrix below on the final snapshot; record commands, exit codes,
  test counts, warnings, effective settings, fixture identity and limits.
- [ ] Validate every proposed numeric bound from usage, lock/fanout/load and
  usability measurements. Set slot defaults from measured supported-model behavior;
  do not encode provider prices in feature code or claim a strict euro limit.
- [x] Run applicable native browser routes against disposable PostgreSQL and
  dedicated Redis. Never run the existing World production task as an accidental
  substitute for a hermetic scenario.
- [ ] Separately authorize real provider probes: explicit account, provider/model,
  bounded request count and maximum operational scope. Record real usage,
  cancellation behavior, structured-output and timeout limits per offered family.
  A mock-only result does not qualify those offerings.
- [ ] Qualify actual Android/iOS devices or native shells for keyboard, background,
  identity/audio return and screen readers. State untested combinations as such.
- [ ] Resolve metering/recovery gaps or clearly withhold the affected coaching
  offer. Prove account and peer erasure across shared rows and export downloads.
- [ ] Verify the central capability writer/revision and native accounting changes
  through their full relevant gates, not focus-only mocks. Include ordinary chat,
  other accounted callers, cache-write/reasoning usage and cancellation regression
  scenarios. None of their native failure/retention semantics may be weakened.
- [x] Publish the operator recovery procedure for a boot-attested unknown executor,
  retained-record access while disabled, and deployment-ceiling withdrawal before
  rolling replacement. Exercise it on disposable workers; no age-based takeover.

- [ ] Agree pilot sample/period and baseline-based outcome thresholds before
  examining results; keep events content-free. Native versus spatial entry and
  solo versus voluntary co-presence answer different product questions.
- [ ] Present the complete evidence and remaining operational constraints for
  rollout review. Enabling on a deployed instance is separately authorized;
  no stage/commit/push/deployment is a step implicitly granted by this plan.

Local evidence added on 2026-11-17: the native three-engine browser journey,
SQL/account-export checks, exact-boot operator process exercise, Redis restart
and parent migration cycle are recorded in the implementation ledger. The
operator's deployment sequence is documented; no deployed rolling replacement
was performed. Full-matrix, model/device, calibration and pilot boxes remain
open where their external evidence is still absent.

**Exit:** an accurate release/pilot recommendation. Only runtime evidence can
mark G1 passed; completing documents or a subset of tests cannot.

## Validation matrix — evidence to collect, not tests run here

| Criterion | Observable oracle | Planned evidence and owning batch |
|---|---|---|
| FOC-01 | Start, work, end and deterministic recap/save with all LLM routes denied; zero outbound provider requests and zero model/register rows for timer/rendering. | B1 pure/API tests; B2 hermetic browser requests; B6 native SQL inspection with provider calls trapped. |
| FOC-02 | One server deadline after reload, sleep, two tabs and duplicate IDs; exactly one terminal receipt. Wall-clock/DST changes do not extend it. | B1 actual PostgreSQL two-connection race and lost-commit-ack cases; B2 controlled clock/browser background/resume; B6 physical device sleep. |
| FOC-03 | Peer and unrelated account cannot retrieve private intention/ticket/coach/recap/usage through every HTTP ID, event and shared projection; unauthorized counts do not reveal hidden members. | B3 cross-account SQL/service/API tests and allowlist serialization; B5 multi-account browser fixtures; inspect World/public channel payloads. |
| FOC-04 | One explicit request joins the authenticated requester, attempt/run, native tokens/summary/statistics/instance ledger and USER decision; only selected source reads create consultations. Replays add nothing. | B4 PostgreSQL accounting tests with known input/cache/reasoning/output usage, cancellation/finalizer races and native registry guards; B6 bounded separately authorized provider receipt comparison. Unknown usage is recorded as unavailable, not invented. |
| FOC-05 | Account or instance refusal prevents dispatch, including per-account flag off; rate/concurrency/input/output/time bounds hold; deterministic stop/recap still work when authenticated persistence is available. | B4 native quota fixtures plus real Redis Lua/restart and SQL multi-worker claims; B5 refusal UX; explicit DB/session-unavailable behavior rather than a fake stop acknowledgment. |
| FOC-06 | Timeout/lost answer after dispatch is uncertain; refresh/GET/duplicate POST sends no second request. A known closed local executor and explicit consent precede a new attempt. | B4 local wire server counts actual sends, SQL phase/token assertions and worker-boot recovery; B6 provider probes for offered families, no claim from a mocked SDK alone. |
| FOC-07 | Scene exit preserves individual time; leaving sharing, peer block, host departure, capability/account changes revoke only appropriate sharing/interactions; another user's result survives. | B3 SQL barriers for block/join/purge and Redis lease takeover; B5 browser identity/late-reply fixtures; B6 real account revocation on disposable services. |
| FOC-08 | End, early finish, self-report and save issue no native ticket write. Only an explicit existing Workboard action changes its state, under its current permissions/HITL path. | B2/B5 browser network oracle; native Workboard PostgreSQL state checks; reassignment/deletion/stale selection and disabled capability tests. |
| FOC-09 | All core controls work by keyboard/touch and at narrow width/zoom, motion disabled; focus returns deterministically and no lower-priority audio steals a device or microphone. | B2/B5 semantic-role/focus browser tests on Chromium, Firefox, WebKit; B6 actual iOS/Android, NVDA/VoiceOver, keyboard-open and existing-audio scenarios. |
| FOC-10 | Transient expiry uses the original terminal instant; reads/export refuse expired words; saved copies and native billing follow separate rules; late output cannot recreate deleted content. | B1/B4 real PostgreSQL deletion/expiry/export/download and cancellation races; real Redis exact-runtime-reset isolation; B6 account purge and restart/outage backlog, no raw audio/content trace. |

Test commands must come from the current Taskfile. The current intended gates
are `task lint`, backend `task test:backend:unit:fast`, relevant real integration
tests with disposable PostgreSQL and explicit disposable `TEST_REDIS_URL` on /15,
`task db:migrate:replay-check`, `task test:frontend`,
`task test:frontend:coverage`, and relevant hermetic `task test:e2e` /
`task test:e2e:browsers`. Accounting/background-lifetime changes also require
the sequential backend coverage gate in addition to xdist. Use native World
qualification tasks only after inspecting their fixture/database scope. No
exhaustive backend suite by default; no production probe by implication.

## Shared-foundations handoff

The next consumer may reuse proven command identity, receipt uncertainty,
generation-fenced publication, content-expiry/export patterns, account-bound
panels and audio arbitration. Its own domain must own its facts. Theatre still
needs a training purpose, source selection, written/Live attempts and complete
isolation of ordinary voice archive/relay/learning; language then reuses that
qualified training contract. Camps reference native tickets and explicit outcomes.

The framing and critical-review phases made no runtime changes. The subsequent
authorized implementation and its actual test results are recorded in the
[implementation ledger](2026-11-16-world-focus-lounge-progress.md); unchecked
qualification items remain open. Initial framing evidence belongs in
the [dossier handoff](../specs/2026-10-29-world-experiences/handoff.md#critical-review-update--2026-11-16).
