# Theatre implementation evidence

## Authorization and preservation

On 2026-11-17 the owner authorized implementation according to T0–T8, with no
Git operations. Work remains inline. The previous framing-only restriction on
business code and tests is superseded by this explicit GO. No deployment or paid
provider experiment is inferred from it.

The initial filesystem census contains 10,430 SHA-256 entries in
`.tmp/theatre-implementation-20261117/baseline.json`. Exact preimages and an edit
ledger accompany changes in that directory. No Git command or Git-backed task is
used. Focus business modules, its disposable services and its ongoing closeout
are outside this implementation's write scope.

## Current status

- T0: current-source refresh in progress; native Live is conversation-bound and
  must gain the approved purpose authority before training can use it. Focus's
  current migration head and usage-batch recovery contracts have changed since
  its original framing; reuse is checked against current sources.
- T1: private preparation/lifecycle foundations in progress, with behavioral
  tests first. This does not yet admit any paid operation or real Live session.
- T2: written actor/coach server path in progress, using native accounting and
  simulated provider HTTP. Checkpoint/retry, notes and the native client remain.
- T3/T4: private native purpose, evidence and closing now admit every registered
  Live family on Docker dev. Real synthetic-audio provider/transport evidence is
  recorded in the final Live section below; physical-device qualification remains.
- T5–T8: incomplete. World geometry, physical microphone/device and release-wide
  qualification are not closed by the bounded browser results below.

The implementation follows the [approved T0–T8 plan](2026-11-17-world-theatre.md).
Fresh commands, results and material limits are added below as work completes.

## T1 preparation foundation — 2026-11-17

Implemented an isolated `training` domain with separately encrypted preparation
payloads, creation-anchored expiry, owner/revision fences, keyed command digests
and content-free bounded receipts. Preparing, editing, reading and deleting call
no model. A deleted resource cannot be recreated by replaying its acknowledged
creation. Short-lived signed creation grants prevent replay after receipt expiry;
this adds a no-spend `/training/theatre/grants` door to the proposed API.

Native integration now covers model registration, the opt-in Theatre capability,
its six translated operator labels, account purge, lifetime-filtered account
exports, archive invalidation and an unconditional retention job. The capability
defaults off. No user-facing rehearsal workspace or paid runner is delivered by
this foundation.

Migration `e5c71a9d2046` extends the inspected single head `c7d29e4a6b81`.
Disposable PostgreSQL proved full-chain replay, explicit downgrade to its parent,
upgrade, structural schema equality and `alembic check` (exit 0). This did not
migrate the development or production database.

Fresh evidence:

- Policy test red: absent module; preparation integration collection red: absent
  models. Implementations followed those failures.
- `pytest tests/unit/domains/training/test_policy.py -q --no-cov`: 9 passed.
- `pytest tests/integration/domains/training/test_preparations.py -q --no-cov`:
  6 passed on a fresh Testcontainers PostgreSQL and task-owned Redis `/15`.
- Broadened native capability/data-map, environment, file-size, log-content and
  scheduler-jitter guards plus all training tests: **336 passed**, exit 0, no
  warnings in the summary. Full command and JUnit report are in
  `.tmp/theatre-implementation-20261117/foundations-final.log` and
  `foundations.xml`.
- Non-incremental strict MyPy on the initial 21 new source/test files: exit 0.
  It reported pre-existing unused override sections for `feedparser.*` and
  `geoip2.*`; no override was added or broadened.

Windows sandbox execution blocked CPython's internal asyncio socket pair before
the first test; a faulthandler trace proved the location. The same tests succeeded
with authorized local execution outside that sandbox. Black's process sockets had
the same restriction. No test/guard was weakened to get a green result.

The native backup options unconditionally exclude declared transient payload data
while preserving schema. The disposable native `pg_dump`/restore now proves empty
`training_payloads` with account, attempt and receipt retained. This is a database
backup proof, not proof of deletion from external snapshots or already downloaded
copies. It passed again after the explicit Workboard source fields were added.

Workboard context now requires an exact preview digest. Native word edits,
reassignment, deletion and peer release withdraw dependent private copies in the
same transaction, including export invalidation. Real SQL verifies rollback,
expired previews and stranger refusal. The wider regression suite reported
**685 passed, 1 skipped**, exit 0 (`source-regression.log` / `.xml`). Its initial
failures exposed an isolated-unit-test dependency on whichever Focus lifecycle
adapter happened to be imported; the Workboard fixture now isolates the SQL
withdrawal port, whose real implementation remains covered by integration tests.
The source service stays below its logical-SLOC cap through one withdrawal door.

Free start/pause/resume/stop/close controls are wired without a model call.
Concurrent start and stop-while-disabled are proven on PostgreSQL; the integration
suite at that point reported **14 passed**, exit 0 (`controls-green.log`).

Durable execution admission/dispatch/publication is being implemented next. Its
first ownership tests and the prior training suite reported **31 passed**, exit 0
(`executions-green.log`). Model execution, native spend/decision filing, operator
recovery qualification, native Live purpose, client journeys and World geometry
remain outstanding. **T1 as a whole is not complete.**

## Written execution and native accounting — 2026-11-17

Added content-free `training_executions`, with one unfinished producer per
account, immutable owner token/worker boot, captured capability revisions and
one dispatch mark. Pausing, deleting, source withdrawal and expiry revoke
publication without pretending the producer has joined. A stopped worker requires
an exact operator attestation; the inspection/recovery CLI never retries a model.
Migration `f31b8c7e2a90` follows the preparation migration. Full-chain replay,
head downgrade/upgrade, structural equality and native dump/restore passed; a
subsequent bounded refusal-code column requires the next fresh migration proof.

The actor and feedback have separate native LLM slots. They receive versioned
Theatre instructions, explicitly selected source/preparation and acknowledged
evidence only. The native single-attempt transport owns the HTTP call. The person
opens; actor and coach have distinct typed results. Coach quotations are checked
against personal evidence and unsupported observations removed locally; an empty
validated result is a refusal, with no rescue generation. The scenario/rubric
prompt version is frozen with the preparation.

Native usage guards, `TrackingContext`, usage batches and decisions are wired;
source consultation uses the existing declared-surface recorder. No ordinary
conversation is created. The initiating HTTP request owns cancellation and
finalizers, including repeated cancellation and shutdown. Usage unavailability
remains absent cost, never zero. Configuration, quota, invalid-output and provider
refusals have bounded machine codes, without raw exception text.

Evidence and limits:

- `written-journey.log`: **2 passed**, exit 0. Real PostgreSQL and native usage /
  decision persistence, with only provider HTTP simulated. Actor then coach
  produced two usage records and two decisions, zero conversations. During a
  blocked provider request, `pg_stat_activity` showed zero other idle-in-transaction
  sessions; erasure cancelled/joined the transport before capacity closed.
- `written-guards.log` / `.xml`: **846 passed**, exit 0, covering the then-current
  training suite plus spend, chokepoint, decision, consultation, prompt, size,
  cycle, wall-clock and content-logging guards. Later refusal-code and ownership
  tests are covered by the next item, not retroactively by this run.
- `written-current.log` / `.xml`: **49 passed**, exit 0, on the latest training
  source. Includes actual local TCP loss/timeout and native SDK HTTP responses,
  account/instance quota refusal before provider construction, and repeated
  request cancellation. No external provider request or payment was made.
- Non-incremental strict MyPy: **42 files**, exit 0 before the last refusal-code
  additions; inherited unused override notes remain. Fresh verification continues.

At that checkpoint the written backend was a partial vertical slice. Subsequent
work and its separate evidence follow below.

## Checkpoints, private workspace and written UI

Explicit checkpoints now freeze an acknowledged prefix by IDs and keyed digest.
Linked preparations retain the exercise UUID, scenario, selected native source
and earliest ancestor deadline; objective and resistance remain editable. A
closure table retains dependency authority even after a parent row is removed.
The single withdrawal door removes descendant payloads and invalidates native
account exports in the same transaction. Reads and exports reject missing or
expired ancestor payloads before the cleanup job runs.

Installed training consumers now declare a policy registry, capability, slots,
versioned prompts, validator and permitted sources. Only Theatre is installed;
this is not a completed Language implementation or handoff. Private exact history
pages, current configuration feasibility, bounds and read-only synchronization
are exposed by `/training/theatre`. Native configuration inspection verifies a
credential, tariff and borrowable single-attempt adapter without invoking it.
This is not a claim of real-provider qualification.

The native `/[lng]/dashboard/theatre` client uses the shared UI and six locales.
It provides explicit preparation/source preview, written practice, pause/resume/
stop, separate coaching and checkpoint preparation. Reads preserve the edited
form and reply. An uncertain paid POST is recovered only by GET; account changes
abort the owning request and prevent a late cross-account continuation. Personal
review notes have a free revisioned write under the original lifetime, excluded
from both model inputs. Coach records identify their evidence, revision, slot and
frozen policy version; native usage records remain the accounting authority.

Fresh evidence (all under `.tmp/theatre-implementation-20261117/`):

- `checkpoints-current.log`: **66 passed**, exit 0, including real SQL lineage,
  erasure/rollback, missing ancestor, checkpoint boundaries and size/cycle gates.
- `migration-checkpoints.log`: full native migration replay, head round trip,
  structural comparison and dump/restore passed after the three new migrations.
  The development database has not been migrated by this task.
- `workspace-current.log`: **58 passed**, exit 0, before the subsequent notes and
  configuration-offer additions. Exact counts include empty-offset pages.
- `written-ui-backend.log` / `.xml`: **61 passed**, exit 0, after notes, source
  policy enforcement and native offer inspection. Provider HTTP remains inert;
  no paid request was sent. The preceding run exposed fixtures without an inert
  credential and a default expiring SQL session; those fixtures now follow the
  native contracts instead of bypassing the new validation.
- `written-complete-mypy.log`: strict MyPy, **39 source files**, exit 0; inherited
  unused-module override notes remain.
- Native HTTP-hook suite: **3 passed**, exit 0. Uncertain submission, lost status
  after acknowledgment and account-unmount cancellation exercise the real hooks.
- Frontend static first run: ESLint and accessibility passed; hooks ratchet held
  with **23 inherited violations across 19 files**. Complexity identified two new
  large renderers; their cohesive editor/source-preview views were separated.
  Targeted ESLint with a stricter **14** complexity limit now passes. A fresh full
  frontend gate remains required after the remaining UI work.
- `frontend-types.log`: non-incremental TypeScript passed before notes UI.
- `web-build.log`: isolated production build passed (separate
  `.next-theatre-20261117` directory). Its two generated TypeScript configuration
  changes were compared with their preimages and restored exactly.
- `theatre-browser-ready.log`: **3 Chromium journeys passed**, exit 0, against
  that production build on HTTP port 3017: free preparation with focused edits
  through refresh; pause during an actor request preserving a newer draft on
  resume; withdrawn content never restored by rereads. The preparation page also
  passes the unmodified axe scan. The screenshot was visually inspected. Earlier
  bench failures were HTTPS-versus-HTTP and startup readiness, preserved in the
  earlier logs. The later notes UI is not covered by this earlier build.

The written UI is still an intermediate slice. Saved selections/draft export,
Live authority and providers, World pavilion, full browser/device matrix and
operator/pilot dossier remain outstanding. No T0–T8 completion is claimed.

## Native Live authority and private evidence (in progress)

The native voice reservation now has an ordinary or training destination. The
common operational parent retains unknown workers without an account/attempt
foreign-key cascade; ordinary transcript recaps remain in their own encrypted
child. Private bindings never resolve Main, and ordinary credential, offer,
renewal, transcript, tool, standby, wake and end doors refuse training purpose.
The account, capability and source fences also bind each connection generation.

Instance capacity is claimed atomically in PostgreSQL before provider effects.
The last joined contribution releases it; Redis expiry and a paused browser do
not prove an unknown worker stopped. Standby/wake use the same native capacity
authority. The unapplied `b7d04e92a316` migration includes populated ordinary
bindings, retained recaps, private coordinates and capacity ownership. Its safe
downgrade refuses unfinished native Live, including pre-existing ordinary rows.

Private start, status, evidence and close routes are implemented. Caption
observations retain segment identity, generation, actual finality signal,
extent and playback separately. A free close can withdraw and drain an opening
or an erased attempt without reading its words; unknown work remains quarantined.
No private close enters ordinary relay or produces a chat message. Browser
controller integration is under implementation, using the native audio owner.

Fresh intermediate evidence, under the same temporary proof directory:

- `live-common-regression.log`: **474 passed**, exit 0, before capacity additions.
- `live-capacity-current.log`: **465 passed**, exit 0, including two-account
  capacity races and joined standby/wake ownership. Its selection differs from
  the preceding run; these counts are not cumulative.
- `live-private-doors.log`: **538 passed, 1 failed**, exit 1. The startup test
  depended on another test installing a registry; it now explicitly installs
  the genuine lifecycle and Live authority before testing the missing port.
- `live-evidence-close.log`: **61 passed**, exit 0, including that correction,
  real SQL private close during opening, erasure, quarantine, duplicate caption
  acknowledgment, generation sealing, rewrite and sequence-gap refusals.
- `live-evidence-types.log`: strict MyPy passed on **52 source files**, exit 0;
  inherited unused override notes remain. Subsequent frontend/provider changes
  require fresh verification.

Every real voice offering is still refused as pending qualification or unsupported.
No real microphone or paid provider was used. The controller, full private start
wire test, latest migration replay, World, saved selections, mail handoff, full
gates, device/provider evidence and operator dossier remain outstanding. Earlier
successes do not qualify this evolving snapshot, and T3/T4 are not marked complete.

## Private Live client integration and development recovery

The same native browser controller now accepts a private training destination.
It exposes no ordinary chat/tool/archive/relay door, does not reconnect or wake
automatically, and joins pending microphone acquisition and transport closure.
A failed local close stays unresolved and cannot be bypassed by a status read.
Private words never enter the global chat caption store or its Live banner.
The rehearsal uses the native PCM player directly; played evidence reads actual
render-thread audio activity, not queued PCM. Playback overlapping an earlier
sealed turn remains unknown until the queue drains.

The private UI has explicit connection, mute, pause, stop and recovery controls,
the personal-connector payer line, separate written coaching and six-language
caption provenance. Every real offer remains unavailable pending qualification.
Transient polling errors preserve the editor; an explicit ownership/source
refusal withdraws the attempt, and new paid work requires a current verified read.
Browser integration and departure scenarios still require fresh E2E evidence.

- `live-native-wire.log`: **69 passed**, including real SQL/Redis/native SDK with
  only its HTTP answer and pending qualification verdict replaced. The request
  carries no tool or session-resumption offer; `pg_stat_activity` proves no held
  transaction during that HTTP call. Repeated opening never mints again.
- `live-ui-server.log`: **100 passed**, exit 0, on the latest workspace offer and
  coaching-evidence eligibility changes. Both runs report one upstream SDK
  `ExperimentalWarning` about token creation; no resource warning is reported.
- `live-ui-mypy.log`: **48 training source files** pass strict MyPy; inherited
  `feedparser.*` / `geoip2.*` unused-override notes remain.
- `live-ui-audio-current.log`: **157 passed across 7 frontend files**, exit 0,
  including ordinary Live/avatar regression, actual worklet behavior, delayed
  socket close/timeout/retry, private HTTP acknowledgment and unknown opening.
  The first delayed-socket test failed because its helper selected the first
  socket for a second connection; the corrected fixture preserves the oracle.
- Full `task lint:frontend`: exit 0, including non-incremental TypeScript and the
  generated World catalogue check. Accessibility: zero violations. Inherited
  baselines remain 23 hook violations, 33 complex functions and 108 double casts;
  no baseline was raised. `live-ui-frontend-gate.log` records the exact gates.

During implementation the owner reported a blocked Main reset on Docker dev.
Read-only SQL identified an old graph and an ordinary Live opening retained as
unknown after a provider timeout. Docker dev had meanwhile applied the Theatre
migrations during its restart: `b7d04e92a316` is now an applied revision and must
not be rewritten. This task did not run an upgrade on that development database.

The two exact activities were quarantined through the native recovery functions.
The sole deployment API was stopped and Docker proved `running=false`, PID 0 and
exit 0. An isolated one-off environment then closed only those proven stopped
boots through the graph and Live recovery services, preserving unresolved
provider outcomes. An initial one-off import-name error preceded every mutation
and the API was restarted; the corrected recovery succeeded without another stop.
The native reset occupancy check passes, both activities are closed, no unfinished
Live worker remains, and the message count is unchanged at 51. The API returned
healthy. No reset, provider replay, Git operation or production action was run.
Proof: `dev-reset-stop.log`, `dev-reset-recovery2.log`; the temporary recovery
container was removed automatically. The owner was told they could retry reset.

## Owner amendments, documents and UI coordination — 2026-11-17

The owner requires descriptions directly after labels/titles and BEFORE controls,
and Concentration as a concrete reference, not a separately invented Theatre UI.
The owner also authorizes freely supplied documents for ANY chosen situation:
CVs and cover letters are examples only. The implementation plan now states this.

Ruling: adopt extracted document text inside the existing encrypted preparation,
rather than creating ordinary attachments or knowledge documents — this preserves
fiction isolation, the creation-anchored deadline and existing lineage erasure.
The native byte detector and knowledge-space reader are reused, off-loop. The
request joins its extraction and closes/removes its temporary files even through
cancellation. No model, external fetch, conversation or index is created by upload.
The upload returns an exact text preview; empty, unreadable and oversized text is
refused instead of silently truncated. Bounds are owned by constants and published
through TrainingBounds. Source documents apply to arbitrary roles and situations
in both the written and Live prompts. A linked retry cannot replace inherited
source documents; preparing an independent exercise can.

Latest implementation surfaces:
- Native usage is aggregated per attempt from MessageTokenSummary, including paid
  unsuccessful requests and pending/unavailable subtotals. Cache tokens are not
  added twice. Personal Live billing remains outstanding.
- Free custom situations, benevolent/hostile resistance and explicit person/actor
  openings are wired. Actor opening is admitted once without inventing a person's
  first message. Native Live start signal is separate from transcript evidence.
- World v18 adds the Theatre outside the previous coordinates; routes and capability
  navigation are covered. The previous renderer benchmark is comparative headless
  CPU evidence, not real-device FPS qualification.
- Native departure retains a failed close owner so a later explicit retry can join it.
- Documents: training/document_schemas.py and documents.py, preview route, bounded
  Preparation.documents, encrypted lifetime, source provenance and model context.
  Frontend: TheatreDocuments/useTrainingDocuments with previews/removal and editor
  lifetime cancellation. All six locales were updated.

Fresh evidence (under .tmp/theatre-implementation-20261117/):
- usage-green.log: 4 passed, real SQL aggregation and native written journey.
- preparation-usage-current.log: 50 passed before the document amendment.
- opening-green.log: 47 passed, after the once-only opening's observed failing test.
- amendments-web-tests.log: 885 passed in 164 files before the document amendment.
- documents-api-current.log: 48 passed in 9.98 s (training units, document lifecycle,
  written actor/coach HTTP with provider simulation, workspace). The simulated
  provider request explicitly contains the stored document text; ordinary chat is
  still absent. First combined collection failed on duplicate test basenames;
  integration test is now test_document_lifecycle.py, not a weakened discovery gate.
- documents-mypy.log: 52 source files pass strict cold MyPy. Existing unused
  feedparser/geoip2 overrides remain. Scoped Ruff passes; Black runs with one worker.
- documents-web-tests.log: 71 passed across 4 files, including multipart document
  uploads, partial failure, removal, combined limits and unmount cancellation.
- documents-types.log: cold TypeScript exit 0 before concurrent UI work.
- documents-frontend-gate.log: ESLint passes, a11y zero, hooks ratchet holds at 23
  inherited violations; CC fails at TheatreAttemptPanel (17). Baseline untouched.
  This finding was handed to the UI owner. Earlier TheatrePractice hotspot was
  removed by a cohesive WrittenTurn editor, kept mounted during pause so its draft
  survives (return null internally).
- documents-web-build.log: Docker Next production build exit 0. This is NOT a visual
  validation of subsequent UI edits. Only this build's generated tsconfig/next-env
  entries were removed afterwards. No new E2E proof is claimed yet.

Frontend coordination: the user opened chat 01a1e9ae-2380-7600-9a66-327d1420e3f1,
"Harmoniser Theatre et Concentration", and explicitly authorized coordination.
The human message was read in that chat. Frontend ownership was handed over:
components/theatre and focus, pages, UI tests/locales, plus preservation of the new
file-upload behavior. This implementation chat stopped editing those surfaces.
The other chat was told every owner requirement, active build/gate and limitation.
Backend, private lifecycle, World and business qualification remain here. No agent
was spawned and no Git operation was performed.

Still incomplete: independent before/during web research, saved selections/export
and full history, per-repetition personal Live billing, real Live/device qualification,
complete final static/coverage/integration gates, operator docs and final preservation
inventory. No T0–T8 completion or usable native Live offer is claimed.

## Independent research and document-reader qualification — 2026-11-17

The two research options are implemented as distinct native execution purposes,
`research_before` and `research_during`, both off by default. The dedicated
`theatre_research` slot plans a topical query; the person's Brave key wins, otherwise
the instance's SearXNG is called through its existing door. No fallback on a failed
provider, no ordinary graph/tools and no automatic paid retry are introduced.
The native consultation and decision registries and per-attempt usage own these
runs. A paid query followed by a failed search remains billed and explicitly failed.

Research results keep actual queries/links, bounded excerpts and the explicit
used/empty/unavailable/not_needed vocabulary. Before-research is required before
start when opted in. During-research is bound server-side to the acknowledged
dialogue and exact draft; the draft remains research context, never dialogue evidence.
Only an actor request acknowledges the person's words. A preparatory edit clears
old research. Live during-research remains unavailable and is refused server-side.
Before-research can inform the existing private Live prompt, but Live itself is
still unqualified. No real paid provider experiment was run.

UI ownership was split explicitly with the harmonisation chat: this implementation
chat owns types/training.ts, useTheatre/useTrainingRun and useTheatreSequence plus
their tests during wiring; the other chat owns components, locales and browser
proof. start/send/opening now chain only acknowledged results and refreshed revisions.
Failure/uncertainty stops the chain and preserves the draft. Recovery reads only;
a later explicit click can reuse an unchanged draft's acquired research. Pause/Stop
remain reachable during a sequence, and a changed phase prevents a later actor send.

The real Word reader was found to omit every table. A failing document test showed
missing lease-condition text. The shared reader now preserves body/table order,
nested cell text and one reading per merged cell. Native Word tests now build actual
DOCX files instead of replacing the document tree with mocks. This applies to any
document subject, not a special interview workflow.

Fresh evidence under .tmp/theatre-implementation-20261117/:
- research-lifecycle.log: 51 passed, including real PostgreSQL once-only research,
  phase/draft binding and native SearXNG transport success/failure.
- documents-research-current.log: 121 passed in 17.48 s, document-reader regression,
  training units and private SQL document/research/written journeys.
- research-wire.log: 2 passed in 12.87 s, real native query/model/search pipeline with
  inert HTTP transports; source text reaches the actor, costs accumulate per attempt,
  and a failed public read still preserves the paid query's usage and failed outcome.
- research-guards.log: 731 passed in 421.54 s, cycles, log-content, direct-client
  declarations, consultation surfaces, prompt producers and model spend roads.
- research-mypy-final.log: strict cold MyPy passes 55 training files; docx-mypy.log
  passes the shared reader. Existing unused feedparser/geoip2 overrides remain.
- research-web-final.log: 8 tests pass across the native run/sequence hooks, covering
  unknown acknowledgments, read-only recovery, failed lookup, changed draft,
  duplicate clicks and unmount. research-web-types.log: cold TypeScript exit 0.
- Backend complexity ratchet holds at the existing ceiling; training has no function
  at CC 15 or above. Frontend research initially reached CC17; the cohesive reuse
  predicate was extracted, with behavior tests rerun. No baseline was raised.
- research-migration-replay.log: native from-empty replay, parent downgrade/upgrade,
  structural equivalence and alembic check all pass on a throwaway database.
- Docker dev was read as b7d04e92a316, then ONLY d9a64c17e830 was applied after that
  proof. research-dev-migration.log exits 0; direct SQL confirms d9a64c17e830.
  This applied migration is now frozen. No Git or production operation was run.

The shared implementation contract is documented in docs/technical/THEATRE.md and
WEB_SEARCH.md. Broader UI coverage/browser proof is still owned by the harmonisation
chat and must be read before citing its final result. Retained selections/draft
handoff, personal Live usage, real voice/device qualification and the remaining T7/T8
work are not completed by these results.

## T6 selected-outcome backend and native export (2026-11-17)

Implemented encrypted, explicitly selected independent outcomes with exact minimal
quotation validation, owner/revision fencing, once-only command receipts, a
published per-account limit, replacement/removal and native account erasure.
History coalesces saved and transient rows by original repetition identity with
one exact count/page statement. Costs continue to read the original native usage.
An explicitly selected retained goal can seed a fresh preparation under the same
exercise identity, without old dialogue/documents/lineage or an automatic model.
The frontend integration remains outstanding; its current harmonisation proof is
still frozen in the other owner-authorized chat.

Account exports now decrypt training content for portability. Real mixed archives
keep the transient deadline; saved-only archives use native export retention.
Selection changes revoke running and already hosted archives. The publication
door was corrected to recheck the database deadline after its filesystem wait;
final settlement also samples database time after acquiring its locks.

Evidence in `.tmp/theatre-implementation-20261117/`:
- `saved-integration.log`: 10 passed, real SQL selection/expiry/erasure/concurrency,
  rollback/replay, precise history pagination, independent cost and goal continuation.
- `saved-export-tests.log`: 85 passed, 1 skipped in 22.04 s. The skip is the existing
  POSIX file-mode check on Windows, not a missing provider credential. Includes two
  real full-account archive journeys and the publication-deadline regression.
- `saved-mypy-final.log`: strict nonincremental MyPy, 59 training files passed.
  `saved-types-all.log`: 72 training/export files passed; existing unused
  feedparser/geoip2 override notes remain.
- `saved-migration-replay.log`: all six native replay checks pass, including an
  empty database, parent cycle, structural equivalence and `alembic check`.
- `saved-dev-migration.log`: only `e2f71c96a408` was applied in Docker dev, exit 0;
  direct SQL confirms that revision. This applied migration is frozen.
- `saved-regressions.log`: 260 passed, 2 failed, 1 skipped, one experimental Gemini
  SDK warning. The failures were the Word-reader file-size cap and unannotated
  existing opt-ins in `.env.prod.example`, not behavioural failures.
- `saved-gates-repair.log`: 94 passed after extracting the complete native DOCX
  reader into `rag_spaces/docx_text.py` and documenting those template opt-ins
  without changing their values. No limit or baseline was raised.
- `saved-complexity.log`: existing backend complexity ratchet passes unchanged.

No Git, production, microphone or paid-provider action was performed. Native mail
draft adoption, saved-result UI, Live personal usage/qualification and remaining
T7/T8 evidence remain incomplete. These results do not close the original T0–T8 scope.

## T6 native mail adoption and overall assessment (2026-11-17)

The native mailbox draft route now adopts an encrypted, owner-scoped temporary
selection. Its durable SQL claim commits before the provider call, preserving an
unknown result without age-based replay. The source revision, ACL and expiry are
checked again at adoption; a saved provider draft has independent retention.
The native transient backup exclusion includes the mail payload, while operational
claims remain in backups. The frontend selection/composer integration is in
progress and is not yet qualified.

Evidence in `.tmp/theatre-implementation-20261117/`:
- `mail-handoff-tests-final.log`: 35 passed in 9.54 s, including real SQL claims,
  concurrent adoption, cancellation, unknown outcomes and native draft regression.
- `mail-handoff-types.log`: strict cold MyPy passes 69 files; existing unused
  feedparser/geoip2 override notes remain.
- `mail-migration-replay.log`: all six native checks pass, including structural
  equivalence and `alembic check`.
- `mail-dev-migration.log`: migration `f5b812d0a967` applied in Docker dev, exit 0.
  This migration is now frozen.
- `native-backup-proof.log`: a native dump/restore preserved one attempt, saved
  outcome, unfinished execution and command receipt, excluded its transient
  payload and left the saved words decryptable. Both disposable databases were
  removed. This proof predates the mail tables and must be extended for them.

The owner additionally requested a global assessment of the exchange. New coach
answers require `overall_assessment`; legacy stored answers accept its absence.
It describes observed strengths, the main difficulty and the next priority relative
to the goal, explicitly limiting claims for a partial exchange. It is independently
selectable for retention. `overall-feedback-tests.log`: 63 passed in 16.78 s,
covering training feedback, retained selections and mail adoption.

The owner-authorized UI harmonisation chat owns the review report and its browser
qualification. It renders only an actual assessment, never an invented summary
for older repetitions. Its prior full coverage proof predates the latest T6 work;
the final global gate remains to be run after that work stabilizes.

### T6 UI wiring and updated evidence

The review now offers an explicit, initially empty retained selection, including
the overall assessment. The editor keeps its opening snapshot through background
refreshes. History opens, edits or removes the independent copy; continuing a
saved goal creates fresh preparation without inheriting dialogue or documents.
The mail preview also begins empty, names what is selected and remains editable.
Only an opaque handoff identity reaches the native composer, which preserves its
existing fields and waits for explicit Save. Unknown or expired imports cannot
autosave, send or restart; late assistant edits cannot restore withdrawn words.

Fresh evidence:
- `t6-frontend-regression.log`: 444 passed across 26 files in 62.58 s, including
  native composer regressions, explicit adoption, source withdrawal, preserved
  independent fields, late-edit rejection, read-only arrival and retained words.
- `t6-native-mail-wire-final.log`: 7 passed in 15.61 s. The native Workbench draft
  route, actual Gmail MIME client and real disposable SQL/Redis cross the durable
  adoption fence. Removing the native submission cache still creates no duplicate.
  Only the provider transport is inert; no real mailbox is contacted.
- `native-backup-mail-proof.log`: native dump/restore now includes the mail tables.
  Transient attempt and imported-mail payloads restore empty; retained words decrypt
  and unfinished execution/unknown adoption claims survive. Probe databases and
  dump files were removed.
- `t6-backend-types-final.log`: strict cold MyPy passes 69 files; the existing
  unused feedparser/geoip2 override notes remain.
- `t6-hooks-ratchet-final.log`: React-hooks ratchet passes. An initial direct
  effect state update in mail arrival was replaced by the actual async read
  acknowledgment; a busy native form is revalidated before import after closing.
- `t6-i18n-final.log`: all six locales pass exact parity.
- `t6-maps.log`: native map renderer/checker passes against a filesystem inventory
  and opening source inventory, without Git. Functional Theatre and technical
  training entries are translated in six languages. No index verdict is claimed.
- `t6-browser-build.log`: isolated production build in Docker passes, including
  TypeScript and all generated routes. The proof runs on port 3031.

The first browser run was interrupted by a concurrent Docker dev recreation;
its failure snapshot contains `ECONNREFUSED`, not a product assertion. Only this
task's browser runner and isolated server were restarted. Final browser, global
frontend coverage and final lint results are still pending at this checkpoint.
The earlier cold TypeScript run saw concurrent World test changes; the new Docker
build passed after those changes progressed. No World code was changed here.

No Git, production, real microphone or paid-provider operation was performed.
The current Live offer remains unqualified; personal-provider usage and the
remaining original T7/T8 work are not closed by these written-flow proofs.

Final written-flow checks at this checkpoint:
- `t6-browser-final.log`: 24/24 hermetic journeys pass in Chromium, Firefox and
  WebKit (6.1 min). Explicit global-assessment selection and editing, empty mail
  preview, draft preservation, review keyboard access, source withdrawal, retry,
  pause/stop, desktop light and narrow dark accessibility all pass. The desktop
  and mobile report captures were visually inspected. The verified port-3031
  proof server was stopped afterward; Docker dev was left running.
- `t6-feedback-selection-final.log`: 92 passed in 44.45 s across training units,
  real SQL retained selections/mail adoption and native Workbench draft regression.
- `t6-e2e-types.log`: native E2E typecheck exits 0.
- Direct SQL after the concurrent dev recreation confirms `f5b812d0a967`.
- `qualified-source.json` records 124 source/fragments fingerprints, including
  the six Theatre locale fragments, without consulting Git.
- The filesystem documentation audit has no broken/stale living link, orphan,
  fact drift, mirror/budget or findings-register failure. It still names a
  pre-existing French local progress document under `.superpowers/sdd/`, outside
  this scope; historical references remain reported separately. This is not an
  index-based `task lint:docs` verdict.

Global frontend coverage and the final full frontend lint are still running.
The coverage collection has reported a concurrent World `cat-blend.test.ts`
failure; no aggregate success or coverage percentage is claimed at this point.

Additional final assessment evidence:
- `t6-overall-retention-final.log`: 10 passed in 32.41 s, exit 0. The real SQL
  selection round trip now explicitly asserts the overall assessment survives
  source deletion and expiry, and disappears when omitted from a later edit.
  The existing feedback tests still require it for new output and accept legacy
  stored reviews without it. Ruff and Black checks pass for the amended test.
- A read-only comparison against `qualified-source.json` finds all 124 recorded
  production source/locale fingerprints unchanged after the browser proof.
- `task lint:frontend` / `t6-lint-frontend-final.log`: exit 0. ESLint, accessibility,
  hooks, complexity and double-assertion ratchets, the native World catalogue
  check and non-incremental TypeScript all pass. Existing baseline debt is unchanged.
- The task-labelled disposable Redis was stopped and removed after its final
  tests; no shared Docker dev service was stopped by this cleanup.

The global coverage campaign was stopped after its corpus changed underneath it:
`cat-blend.test.ts` had been collected and failed before being removed by the
concurrent World work; seven `seasonal-trees.test.ts` cases also failed. Only this
task's verified coverage process tree was terminated. The task exits 1 after
interruption; no final test total or aggregate coverage is claimed. Rerun the
complete gate on a stable shared snapshot. This is separate from the green
frontend lint, targeted tests and hermetic Theatre browser proof.

`training-contract.md` now names the actual lifecycle, evidence, selected-output
and native mail boundaries for the Language handoff. It explicitly retains the
Theatre-specific coach schema, the absent second consumer and the unqualified
Live offer as limits. The final filesystem documentation audit still reports no
new living-link, orphan, fact, mirror, budget or register defect; its pre-existing
French local-progress finding remains. No Git operation was performed.

## Docker-dev Live across all native providers — 2026-11-17

The owner explicitly requested completion of Live qualification on Docker dev,
then required every Live provider. This section supersedes the historical
unqualified-offer statements above for this bounded development target. Work
remained inline and used no Git operation. Exact preimages and fingerprints are
under `.tmp/theatre-live-20261117/`; concurrent World changes were preserved.

The private path now admits Gemini WebSocket, OpenAI WebRTC and both ElevenLabs
transports. OpenAI's native one-use SDP exchange is shared with ordinary Live
through one exchange helper, while the private caller revalidates its purpose,
source, generation and complete setup digest. Redis retains the digest, never
private instructions. A provider lacking ordinary direct tools can still serve
this tool-free purpose. ElevenLabs receives a separately provisioned, verified
empty agent: only allowlisted sound/model settings are copied. Ordinary/phone
agents, knowledge, tools, callbacks, procedures and user memory are not inherited.
Unknown creation cannot be blindly retried. Native closing now really joins both
ElevenLabs transports; a failed join keeps the exact connection available to close.

Private evidence keeps its real finality and playback status. OpenAI's quiet-time
boundary is labelled `client_quiet`, including partial/interrupted spans; it is
never advertised as provider-final. Spoken expression cues are stripped only
from actor captions. Personal consumption adds each connection once to its own
repetition during the current visit: Gemini token tariffs, OpenAI's latest
reported duration and ElevenLabs' native bill, converted with the native rate.
Missing tokens/bills remain unknown. These personal amounts are not persisted
or entered in platform ledgers. The UI explains this in all six locales.

### Actual provider evidence

The isolated account used synthetic French speech through Chromium's fake audio
device. Browser actions, native provider connections and private API calls were
real. No human microphone or private user document was captured. Native frontend
and API ran on Docker dev; the browser was Windows Chrome. Every successful probe
used only the private training paths, with no `/chat/stream` or ordinary Live
session request. Sanitized JSON, screenshots and command logs remain in the task
artifact directory.

| Probe | Observed result | Artifact |
|---|---|---|
| Gemini `gemini-3.8-live`, Erinome, WebSocket | Spoken actor, private evidence, closed; reported tokens and euro estimate | `gemini-native-proof.json` |
| Gemini pause/resume | Two distinct sessions, generations 1 then 2, both closed; final UI accumulated 7,702 tokens over 42 seconds, EUR 0.012644 | `gemini-resume-proof.json`, `gemini-resume-failure.txt` |
| OpenAI `gpt-live-1`, bossa, WebRTC | Private SDP, bidirectional speech/evidence, closed; RTP 134,724 bytes received / 51,780 sent, positive received audio energy | `openai-native-proof.json` |
| ElevenLabs selected agent's `qwen35-397b-a17b` / `eleven_v4_turbo`, WebSocket | Private agent, bidirectional speech, 66 audio frames, native closed bill: 24 seconds, EUR 0.036639 | `elevenlabs-native-proof.json` |
| ElevenLabs same model/voice, WebRTC LiveKit | Real SDK audio connection, bidirectional private transcript, closed native bill: 28 seconds, EUR 0.039546 | `elevenlabs-webrtc-proof.json` |

The Gemini resume command exited 1 because the harness clicked a transient retry
button after closure; both successful close responses and the accumulated final
UI were captured. The harness was corrected and the hermetic pause/resume test
passes. This is explicitly not an exit-0 claim for that real command. The ElevenLabs
WebRTC probe selected the native mobile wire using a user-agent override on desktop
Chrome; it does not qualify iOS hardware or Safari. Its caption playback state
remains unknown where the SDK cannot attest it. OpenAI's indicative duration is
the latest native report, not an asserted final invoice.

L01/L02 setup, single-use ownership, isolation, revalidation and no held SQL
transaction have real persistence/native-boundary tests. L04/L05 evidence and
interruptions, L07 fresh resume, L09 joined close and L11 personal usage have the
bounded native/browser evidence above and regression tests. L03 physical acoustic
conditions and the full permission/device/background matrix remain open, as do
the other physical-platform cells of L01–L12. The previous admission restriction
is removed for Docker-dev transport use; no universal device certification or
completion of all T0–T8 is claimed. In-session Internet research remains disabled;
opt-in preparation research may supply the private initial context.

### Verification and cleanup

- `.venv/Scripts/python -m pytest tests/unit/domains/live tests/unit/domains/training tests/unit/test_jsonb_mutation_guard.py -q --no-cov -o log_cli=false`: **408 passed**, exit 0 (`units-final.xml`).
- Native Live frontend regression: `NEXT_PUBLIC_API_URL='' pnpm exec vitest run src/lib/live/__tests__`: **338 passed / 26 files**, exit 0 (`live-tests-final.log`).
- `playwright test smoke/theatre-live.spec.ts --project=chromium`: **1 passed**, exit 0, real private controller with hermetic API/WebSocket, synthetic mic, pause/new generation/resume/stop, summed usage and zero ordinary calls (`e2e-live.log`). An HTTP test-only frontend proxy forwarded static/SSR to Docker dev; all API requests remained intercepted by the native network guard.
- Strict non-incremental MyPy: **104 source files**, exit 0; only existing unused override notes for `feedparser` and `geoip2`. Ruff, Black, targeted ESLint, Prettier and six-locale key parity passed. Native E2E TypeScript passed after correcting the existing layout fixture's typed Node removal.
- Source-size and user-data classification guards: **21 passed**, exit 0. The training table family moved intact into `user_data_map_training.py`, following the registry's existing family composition, reducing its oversized parent. Private evidence now replaces its list on amendment; the full JSONB mutation guard passes. No baseline was relaxed.
- The wider AST campaign initially reported those size/list findings (237 passed, 2 failed); both were repaired and their complete guards rerun. Other measured guards covered cycles, logging, wall clocks, language defaults, empty handlers and streaming-session lifetimes (`guards.xml`).
- The filesystem documentation audit has no living-link, orphan, fact, mirror, budget or register defect. It still reports the pre-existing French local progress document under `.superpowers/sdd/`. This is not an index-based `task lint:docs` result; Git-backed gates were not invoked.
- Global frontend lint is not green: four concurrent World complexity violations remain (`garden-decor`, `garden-life`, `garden`, `object-motion`). Cold TypeScript reports only `garden-places.test.ts:104` (literal 66 versus 70). The double-assertion ratchet and generated World catalogue check pass. No World implementation or baseline was changed here.

Readback before cleanup proved all **9 private reservations and 49 child works
closed**, with no live cache record. The original user's ElevenLabs selection
remained available; its ordinary agent's complete configuration SHA-256 was
unchanged (`f81779cd5294ffb8075462c1849c31e216adf133ba3e426ae4879a08fdd28548`).
Automatic review initially rejected the combined cleanup script. Read-only
ownership/closure proof then allowed cleanup of the exact created resources.
The managed-agent DELETE lost its response; a subsequent GET proved HTTP 404,
so no DELETE was resent. The fixture account and its closed authorities were
removed and its sole session revoked (`cleanup-local.log`). An unrelated API
container recreation at 18:22 UTC removed temporary container files; its new
instance was rechecked rather than treating that restart as cleanup evidence.

Final verification after the last changes:
- Real PostgreSQL/Redis provider, ownership and execution suites:
  `.venv/Scripts/python -m pytest tests/integration/domains/training/test_live_providers.py tests/integration/domains/training/test_live_ownership.py tests/integration/domains/training/test_executions.py -q --no-cov -o log_cli=false`:
  **27 passed**, exit 0 (`integration-final.xml`). The native Google SDK emits its
  existing experimental-token warning; no resource or unawaited-coroutine warning.
- `task test:frontend`: **22,621 passed, 1 failed / 1,637 files**, exit 1
  (`frontend-full.log`). Its sole failure identified an ordinary SDP URL placed in
  the private destination interface module. URL selection now lives with the
  actual native HTTP caller; the private module contains only its interface.
  Neither route, capability policy nor guard baseline changed. The complete
  capability-caller guard and native controller suite then pass **75/75**, exit 0
  (`capability-guard-final.log`). No second full-suite green result is claimed.
- The temporary agent deletion was read back as 404 before local cleanup; the
  fixture account/session cleanup completed. Only the two containers whose exact
  `lia.task=theatre-live-20261117` label was verified were stopped and removed.
  Temporary credentials are removed from the retained local artifacts.
- A final **cold `pnpm type-check` exits 0** after the concurrent World test
  correction (`types-final.log`); the earlier TypeScript finding above no longer
  describes this last snapshot. API health and the Docker-dev Theatre page both
  return HTTP 200 after cleanup. The retained proof holds 55 file/locale-fragment
  fingerprints; no credential remains in the task's local private-state file.
- Final `pnpm cc:ratchet` also **exits 0** (`cc-final.log`): the concurrent World
  complexity findings were resolved outside this task. No frontend static failure
  remains in these final component checks. The original aggregate frontend test
  run's exit-1 result and its successful targeted correction remain stated above.

## Follow-up: personal Live history and mail composition

The owner explicitly requested persistent per-repetition figures, while retaining
their indicative, personal-key status. This supersedes the visit-only display
decision above. `training_live_usage` stores one cumulative observation per native
connection, with its opening tariff and exchange rate. Reports and closure merge
monotonically under a row lock. History and saved selections read those rows;
deleting the last history reference removes them. They never feed platform token
ledgers, billing, statistics or quotas. Unknown provider figures remain unknown,
including older sessions without a saved meter. A lost closing response can read
the saved figures after Redis cleanup; ElevenLabs' bill is verified against the
private agent before it is retained.

The mail navigation itself passed the complete browser journey. A delayed
signature read reproduced an empty arrival: the native composer waited on
`signature.settled` even though a Theatre import deliberately applies no signature.
That dependency is removed for private imports. Both immediate and delayed
signature journeys now open the native composer with exactly the reviewed words,
without a provider draft write or a send. This identifies a reproduced blocking
condition; the original failure timing was not captured. The owner subsequently
confirmed that mail composition works in the actual Docker-dev session.

Evidence is retained under `.tmp/theatre-followup-20261117/`:

- `task db:migrate:replay-check`: exit 0 on disposable PostgreSQL, including an
  empty-database replay, the head down/up cycle and structural equivalence.
  Docker dev reports `a9320c57de14` as its head and healthy API status.
- PostgreSQL integration: 22 cases passed for observations, native usage,
  providers, saved selections, retention and mail handoffs. After the internal
  simplification, the provider/observation/saved-selection suite passed again;
  `integration-final.xml` has 12 cases. The additional legacy-history test and
  complete observation module pass 4/4 in `usage-final.xml`.
- Backend unit/architecture campaign: 149 cases passed, including the native
  vendor bill, user-data classification, JSONB mutation, source size, coupling and
  log-content guards. Spend declaration/bounds and streaming-session guards pass
  21/21 (`spend-guards.xml`). No provider key is used by these tests.
- Native controller and usage presentation tests pass 73/73. The controller test
  proves that a failed periodic report does not interrupt the wire, and closure
  carries the cumulative counters. Browser regressions pass 3/3 on Docker dev:
  history across reload, and mail composition with either signature timing.
- `task test:frontend`: **22,662 tests / 1,640 files passed**, exit 0, in the final
  full run (`frontend-full.log`). The final history journey also passes at desktop
  and mobile widths, with no horizontal overflow; both screenshots were inspected.
- `task lint:frontend`, the final mail-file ESLint check, final frontend complexity
  check, non-incremental E2E TypeScript and `task lint:i18n` all exit 0. Strict
  non-incremental MyPy passes on 76 affected domain files, followed by the three
  simplified modules; only the existing unused `feedparser`/`geoip2` override
  notes remain.
- The real Docker HTTP proof uses a synthetic account with no connector/key:
  cumulative report, identical retry, independent history read, exact mail-text
  handoff, and zero platform summary rows all pass. Its session and account are
  removed in `finally`, then absence is checked (`http-proof.log`). No native
  paid provider connection or mail send is part of this follow-up.

Global checks are reported separately. Ruff over all backend source/tests passes.
`task lint:backend` stops at Black on two untouched files (`llm_config/constants.py`
and `tests/unit/domains/live/test_standby.py`). The global backend complexity gate
remains above its existing baseline, while no function touched by this follow-up
is at the hotspot threshold; the opening function was reduced as well. No baseline
or unrelated implementation was changed. The filesystem documentation audit has
no living-link, orphan, fact, mirror, budget or register defect; it still reports
the existing French progress document under `.superpowers/sdd/`. Git-index gates
and Git operations were not invoked.

Cleanup verified the exact `theatre-followup-20261117` labels before stopping and
removing the browser and disposable Redis containers. The HTTP fixture's session,
account and temporary container script were removed; the API and web development
containers remain running. The retained local proof contains no provider key or
session cookie.
