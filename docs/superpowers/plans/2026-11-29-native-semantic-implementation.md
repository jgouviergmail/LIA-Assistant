# Native semantic contracts implementation record

Implementation of the [approved v6 plan](2026-11-25-native-semantic-plan.md).
The work is local. No commit, push or deployment is included.

## Execution contract

Each lot requires an observed failing behavioral test, the smallest shared fix,
passing relevant checks, and an independent adversarial review before the next
lot starts. Review findings must be resolved and retested. Existing working files
are preserved; before-images of touched files are kept under
`.tmp/native-semantic-implementation/before/` for comparison without Git actions.
Provider/device qualification is recorded separately from hermetic evidence.

## Progress

| Lot | State | Evidence and remaining work |
|---|---|---|
| 0 | Complete locally | Cold review approved; lint and docs preview pass; full fast unit gate: 65,079 passed, 30 declared skips. Active-turn revocation belongs to lot 1. |
| 0bis | Complete locally, index gate pending staging | Independent review approved; 109 targeted tests; full static checks and documentation preview pass. Full fast gate: 65,187 passed, 30 declared skips, one index-only document-link failure. |
| 1 | Complete locally, index gate pending staging | Independent final review approved the 79-file freeze; static gates and documentation preview pass. Full fast gate: 65,501 passed, 30 declared skips, one index-only document-link failure. |
| 2 | Complete locally, index gate pending staging | Cold review approved 129 paths and 413 independent tests. Final static gates and docs preview pass; full fast gate: 65,866 passed, 30 declared skips, one index-only document-link failure. |
| 3 | Complete locally, index gate pending staging | Independent cold review approved 42 paths. Static gates and docs preview pass; final fast gate: 66,102 passed, 30 declared skips, one index-only document-link failure. |
| 4 | Complete locally, index gate pending staging | Both cold reviews favorable; qualification failures root-caused (global registry leak between test modules) and fixed without touching authorization. Full fast gate: 66,676 passed, 17 skipped, then the two regressions it found fixed and replayed; one index-only document-link failure. 40 disposable-database tests pass. |
| 5a | Pending | SMS contracts and flows. |
| 5b | Pending | Gallery and application projections. |
| 5c | Complete locally, index gate pending staging | Every position of the 5c families typed or disposed; ten named relations with positive paths and refused neighbours; census refinement for optional values; debt 7,227 → 5,695; 55 disposable-database tests pass; cold review findings corrected. |
| 5d | Pending | Media compound identity and film bridges. |
| 6 | Complete locally, index gate pending staging | Dependency sections written from the catalogue each reader receives (planner, revision, initiative); an unscored turn keeps its terminal tool (intent order, panic cap, closure on that cap); the panic retry receives the turn's scores; recall 6/35 → 0 lost paths offline, fewer planner calls; cold review findings corrected. |
| 7 | Complete locally, index gate pending staging | The web declares the API's 29 item kinds once and reads both doors through one decoder (future kind set aside, malformed dropped, both counted); the choice card sends one decision per interrupt, re-arms on a transport failure (not on a rejoined stall), hands the keyboard on when it leaves; six languages, 320 px; cold review findings corrected. |
| 8 | Pending | Final qualification, ratchets and documentation. |

Passing existing tests is not evidence that a new defect is fixed. No lot is
complete until its reproduction and cold review are recorded here.

## Initial verification

- All 583 source/test hashes captured by the v6 analysis matched before implementation.
- `task lint`: exit 0; `.tmp/native-semantic-initial-lint.log`. This initial run
  overlapped implementation and is not the final verification of a closed lot.
- Docker development services were inspected without using their databases for tests.

## Lot 0 review boundaries

The independent reviewer reproduced the deployment-ceiling failure when the
settings store is unavailable, and found that administration only reported
agent-owned catalogue enforcement. Both are included in this lot's correction.
The reviewer also required an on/off/on sequence on the same registry, preserving
previous turn snapshots, rather than three separately constructed registries.

Catalogue removal applies to the next turn snapshot. It does not prove immediate
revocation of a tool already bound to an active turn. The skills tool/executor
paths do not themselves read the SKILLS capability switch. Lot 1 must examine
the actual invocation boundary and test withdrawal before an act, separately
from catalogue selection; this is an explicit outstanding execution check.

### Lot 0 evidence

- RED: 56 expected assertion failures and two passing controls, then one
  additional failing test for inaccurate administration metadata.
- GREEN: 491 targeted tests; independent review: 531 tests, exit 0, no warnings.
  The final fixture typing adjustment passed seven administrative tests again.
- Four isolated real registration/turn/selector profiles: disabled skills are
  absent from both engines and resolution; enabled skills respect application
  tool filtering. The unrelated query tool remains resolvable.
- Eight Media/Media-AI/RAG profiles and same-registry on/off/on snapshots pass.
- Ruff and configured Black: seven source/test files pass. Strict scoped MyPy
  passes those seven files with imported types resolved and imported diagnostics
  silenced. The first unsuppressed strict run found 478 diagnostics in 185
  imported files, none in the changed files; no configuration or suppression was added.
- Changed source functions have maximum cyclomatic complexity 12.
- Before-images and logs: `.tmp/native-semantic-implementation/lot0-*`.
- The first full fast-suite launch was interrupted during startup and restarted
  with the explicit local tokenizer cache; it is not counted as a passing run.

### Global verification findings

The subsequent full fast run exposed two environmental/test-isolation defects.
It was interrupted after the reproductions, and is not counted as passing.

- Missing/stale MCP-vector fixtures reached the real quota store. A controlled
  comparison with only the budget verdict isolated passed the two failing
  stale-cache cases in 0.50 seconds. An opt-in fixture now isolates quota and
  embedding-provider boundaries for the context and confirmation modules;
  their preparation, vector logic and persistence assertions remain real.
  No MCP production code changed. The independent cold review passed 73 tests,
  including quota-refusal controls, without warnings.
- Git Bash failed before running any script under the Windows sandbox
  (`0xC0000142`). The same harmless command succeeds outside it. Entry-point,
  generated-instruction-mirror and diff-coverage tests, plus the route timeout
  case, passed outside the sandbox: 59 tests, exit 0. Their Git operations are
  confined to test-owned disposable repositories. No working-repository Git
  action was performed. The route timeout was not changed based on a single
  failure under the concurrent run.
- Fresh `task lint` after the product correction passed, exit 0
  (`lot0-lint.log`). The later fixture-only changes pass Ruff/Black; their new
  fixture passes scoped strict MyPy.
- The complete fast unit gate outside the sandbox reached 65,073 passed,
  five failed and 31 skipped in 575.07 seconds (`lot0-fast-unit-final.log`).
  All five final failures were Git-reading guards: API runtime directories
  (two cases), tunnel line endings, document orphans and living maps. The
  infrastructure-info guard also skipped because of the same Git error.
- Independent replay of the failing guard modules plus the infrastructure
  guard passed 54 tests. A discriminating Windows probe established that
  `patch.dict(os.environ)` restoration loses inherited empty values in the
  native environment, while Python still retains them. Git succeeds initially,
  fails after that restoration, and succeeds with an explicit copied environment
  (exit statuses 0, 128, 0). The supplied Git overrides must be preserved, not
  removed. A process-local launcher adaptation is being verified before the
  complete gate is repeated. No guard or repository Git configuration changed.

### Lot 0 closure

The exact `task test:backend:unit:fast` gate, launched through the temporary
process-environment adapter, passed: **65,079 passed, 30 skipped in 427.79 s**,
exit 0, no warnings summary. The skips remain explicit platform/declared cases;
this is not Linux sandbox or physical-device qualification. Log:
`.tmp/native-semantic-implementation/lot0-fast-unit-preserved.log`.
All ten changed source/test hashes remained unchanged during this final gate.
`task lint:docs:preview` also passed. The independent reviewer approved both the
product changes and the supporting test-isolation correction. No existing
quality baseline was relaxed; no decrease in measured baseline debt was claimed.

### Lot 0bis configuration preflight

Independent offline subprocesses with divergent deployment limits produced the
same normalized contracts when using validated code defaults before importing
the schemas. Pydantic's settings-source hook supplies those defaults without a
manual tunables list. Required secrets are synthetic and never printed. Runtime
configured bounds remain subject to separate callable parity tests.

### Lot 0bis adversarial counterexamples and wiring

The independent reviewer reproduced stale-exemption risks for removed null
alternatives and changed object openness, a known-type contradiction between a
manifest and its public model, and unnecessary invalidation of unchanged sibling
fields inside a union. These are blocking closure cases, not accepted limitations.
Unknown role-pair entity types must also be rejected by the annotation census.
The final review will replay these cases against the frozen implementation.

The workflow invokes individual lint tasks, so adding a dependency to the local
`lint` aggregate alone would not run the new guard in CI. The backend lint job
now explicitly invokes `task semantic:check`; the implementation stays in the
Taskfile. `task lint:ci-parity` passes (exit 0), and the documentation preview
passes (exit 0, `lot0bis-docs-preview.log`). These intermediate checks do not yet
close the lot or establish that the semantic command itself passes.

`task semantic:check` passed through the actual Task entry point. That intermediate
census included application ACTION input models which subsequent inspection
proved were not always public: for example, the retention operation uses a private
patch with witnesses while its callable publishes a narrower input model. The
intermediate counts are therefore not accepted public-coverage figures. Those
models are removed before the baseline is frozen. READ projections also retain
their distinct phase until their actual result envelope is established. No generic
`Text` annotations were added to reduce debt. `task test:markers` passes: every new
collected test belongs to a CI selection.

Before the first nested disposition backfill in lot 2, exclude
`x-semantic-disposition` from both planner and callable/ReAct schema projections.
The new top-level dataclass maintenance field is already omitted by explicit
prompt exports, but nested JSON-schema extensions currently survive those
projections. No business schema receives that extension in lot 0bis. Lot 6 must
then measure the final prompt rather than assume this exclusion bounds its cost.

### Lot 0bis final cold-review boundary

The independent review found a remaining composition case before closure: a
classified `allOf` branch constraining an otherwise unclassified property could
change that property's effective bound without invalidating its inherited debt.
The correction must join only the same value under conjunctive composition,
preserving the ancestry of alternatives and conditions. Removing every `allOf`
segment would incorrectly share annotations between independent `anyOf` branches;
that counterexample is also part of the required regression tests.

The full lint attempt stopped on the tool guide's link to this new, unstaged
execution journal. The documented `task lint:docs:preview` passes (exit 0,
`lot0bis-docs-preview-final.log`), confirming that this is an index boundary,
not a missing document. No staging or other Git mutation was performed. Static
checks interrupted by that aggregate failure still require their complete run.

The full fast-unit attempt on the pre-correction frozen snapshot completed with
**65,159 passed, 30 skipped and one failed in 464.11 s** (Task exit 201). The sole
failure is the same index-based document-link guard; the preview above verifies
the new target. All twenty captured source/test/configuration hashes remained
unchanged throughout this run. This is not a green aggregate verdict, nor the
qualification of the later conjunctive correction.

### Lot 0bis closure

The final cold review also found unnamed scalar, opaque and array roots absent
from the census. The walker now records those values while preserving object
wrappers, branch ancestry and conjunctive constraints. The independent reviewer
replayed **109 tests, all passing without skips or warnings**, including failing
fixtures for root values, compositions, callable discovery and debt updates.
The final census contains **9,511 positions and 7,295 inherited gaps**. These are
the initial exact baseline, not a claimed reduction of semantic debt.

All lint components passed with the documented documentation-preview variant.
After the final source correction, backend lint, complexity, cycles, semantic
check, documentation preview and marker coverage were replayed successfully:
MyPy checked 4,809 source files and the existing 238-file strict test selection;
the marker guard found no new test running in zero CI jobs.

The final full fast gate completed with **65,187 passed, 30 skipped and one
failed in 512.63 s**. The sole failure is the index-based link to this unstaged
journal described above. This is not a green aggregate verdict; staging remains
the user's operation. All **22 captured source/test/configuration hashes** stayed
unchanged. Evidence: `.tmp/native-semantic-implementation/lot0bis-approved-*`.
No quality threshold was relaxed. The cold reviewer approved this implementation
scope; later lots still owe payload parity, business relations and runtime proofs.

## Lot 1 verification in progress

The source/input changes are frozen for independent review. Source admission
reads the declared mutation policy, rejects delegated work and unavailable
providers, and distinguishes a constructible source from a lookup still needing
a criterion. Places publishes its alternatives from the same owner as its
wrapper and final input validation. The focused source suites passed 280 tests;
the added planner declaration costs 40 locally counted tokens for Places alone.

Native invocation now rechecks its declared capability owners against deployment
and fresh SQL authority. Admission releases its transaction before external
work. Three PostgreSQL tests cover withdrawal on the same bound tool, concurrent
operator withdrawal and connection/lock release. Actual Pipeline, ReAct and
confirmed-call tests cover denial without running the tool body. Telephony also
checks at its service boundary for every call kind. This is admission, not a
promise to cancel work already admitted.

Confirmed failures retain their structured cause through cards and recorded
effects: a disabled capability is distinct from missing account rights and from
an unknown result. Six-language card witnesses and retained-result tests cover
that distinction. The latest retained-refusal change passed 55 focused tests;
the earlier broader effects/switches replay passed 1,815 tests. These overlapping
runs are not added into a claimed total.

Freshness qualification reproduced a late-read race: a read started before a
mutation can finish after it with a newer reception timestamp. Timestamp order
alone is therefore insufficient. The correction tracks the actual read window
against an execution-local effect revision, preserving historical cards. Equal
and backward clocks, overlapping reads, interruption and checkpoint provenance
are being tested. This lot's bound covers the execution and its HITL resumptions.
The central new-turn reset clears these execution accumulators; admitting a
historical card in a later turn still needs the situated-proof work of lot 4,
as does capability withdrawal/re-enablement provenance.

The whole lot is not closed: final static/full-unit gates, shrink-only ratchets
and the independent composition review remain required. Detailed author logs
are under `.tmp/native-semantic-implementation/lot1-*-journal.md`. No lot 2
implementation has started; its read-only preparation identified an existing
workbench protection to reuse against unsafe CalDAV series deletion.

### Lot 1 first cold review

The reviewer requested changes after independently passing 410 targeted tests
and the three PostgreSQL admission tests. New counterexamples exposed three
remaining behaviors: a deduplicated effect after checkpoint loss restored old
proof; explicitly cached output was treated as a new post-effect observation;
and a failed output carrying registry items could still accredit them.

The first correction is exercised by the real confirmation/resume matrix,
including generic and native drafts, cancellation, grouped confirmations and a
fresh read after the act. Replaying the old checkpoint preserves the count of
actual effects and withdraws earlier proof. The permanent matrix produced eight
expected failures before correction; the corrected matrix plus existing gate
and refusal tests passes. Cache and failure admission remain under correction.

The candidate's full static checks passed, including all 4,817 backend source
files, the existing strict test selection, semantic debt, cycles, complexity,
markers and documentation preview. Frontend and other cross-cutting static
checks also passed. The full fast-unit candidate run was stopped after the
reviewer's blocking result; it is not counted as a passing gate. Final gates
must run again on the corrected, independently reviewed snapshot.

### Lot 1 producer provenance and whole-suite corrections

The next independent pass closed the original replay and result-envelope
counterexamples, including fourteen additional retained/unknown outcome cases.
It still requested changes: the actual Contacts batch and Places formatters
discard a client's known cache-hit flag before the proof reader receives their
output. This is a producer-to-consumer defect, not an absence of evidence about
an external provider. The correction must keep per-item provenance through a
mixed batch and through the Pipeline's FOR_EACH identifier projection, without
changing the displayed cards or performing another provider call. The producer
audit also checks contact groups, all three event providers and geocoding.

The complete fast gate on that intermediate snapshot finished with **65,411
passed, 30 skipped, five failed and three errors in 514.39 s** (Task exit 201).
Besides the documented index-only link failure, it detected an incomplete
router-reset fixture, a fake catalogue omitting its global listing, a catalogue
fixture sharing partial singleton state and a one-line size-cap violation in
the effect runtime. Those defects are being corrected without weakening their
oracles or raising a cap. The producer correction and the resulting final
snapshot still require fresh qualification; these figures are not a green
aggregate verdict.

### Lot 1 final cold approval and remaining size gate

The independent final review approved the frozen 78-file candidate with no
open P1/P2 finding: 346 independent tests and counterexamples passed without
skips or warnings. These include actual producer calls, repeated business ids,
mixed cache verdicts, correlated projections and unchanged public rendering.
A complementary review checked seven public projection surfaces and linear
lookup behavior through 8,192 items. Raw internal output serialization keeps
its provenance intentionally; the verified public projections omit it.

Fresh canonical backend/static checks passed, including 4,818 source files and
the existing 238-file strict test selection, complexity, cycles, semantic debt,
documentation preview and marker coverage. No inherited threshold was lifted.

The subsequent full fast gate finished with **65,491 passed, 30 skipped and
two failed in 508.37 s** (Task exit 201). One failure is the known unstaged
documentation link. The other is real: Places grew to 929 logical SLOC against
its existing cap of 921. Consequently the lot remains open despite behavioral
approval. Its author is removing an actual duplicated distance calculation by
reusing the existing formatter owner, followed by focused regression, size and
type checks and independent review of that delta. The local freeze utility now
refuses any owned source already exceeding its real cap before launching the
whole gate; it does not replace the repository's size guard.

The size correction reuses the existing distance formatter and gives it precise
coordinate/return types. Places now measures 919 logical SLOC against its unchanged
cap of 921. The independent delta review passed 180 tests, including the real size
guard, and 300 exact comparisons with the former batch calculation across null/zero
coordinates, sources and six languages. It found no extra provider call or changed
cache ordering. All 79 final candidate hashes matched after review.

The fresh final static run (`lot1-size-final-static.log`) exited 0: canonical
backend checks, complexity, cycles, semantic contracts, MyPy debt, documentation
preview and marker coverage. It checked 4,818 source files and the existing
238-file strict test selection; 74,242 tests were collected by the marker gate,
with 49 declared outside PR jobs. The final full fast run remains a separate
verdict below.

### Lot 1 closure

`lot1-size-final-fast.log` completed with **65,501 passed, 30 declared skips and
one failure in 484.57 s** (Task exit 201). The only failure is the existing
index-only link from `GUIDE_TOOL_CREATION.md` to this unstaged journal. The real
size guard passes, and documentation preview resolves that link. No test oracle,
index or Git setting was changed to hide this distinction. No warning summary
or post-summary resource error was observed.

The final root hash check found zero drift across all 79 files after the gates.
Cold review approval therefore applies to the qualified candidate. Lot 1 is
closed locally with the explicit index boundary retained. Inter-turn historical
cards and capability off/on generations remain lot 4; extending trusted proof
sources beyond the currently qualified families requires their own producer
cache witnesses. Lot 2 can now begin.

### Lot 2 qualification in progress

The callable census now compares native declarations, public argument models and
actual callable signatures. Source owners corrected the measured preference,
location, attachment, calendar, Places, phone and collection contracts. Maintenance
dispositions stay in the audit schema and are projected out of model prompts;
validation models and MCP schemas retain their own contracts. The file-trash
draft is again declared in the native catalogue. The terminal nullable cursor
belongs to Drive's document reader; the knowledge-space reader already had it.

Independent cold review blocked the first candidate. A CalDAV `primary` alias
could change its target between preview and confirmation; a recurrence defined
by explicit dates could be mistaken for one event. Corrections now retain concrete
calendar identity, refuse ambiguous URL-shaped aliases and preserve recurrence
identity. Unsupported schedule edits are refused before mutation, while supported
renaming and explicit whole-series deletion remain available. The Workbench reads
the same targeting and recurrence policies. Independent replays have exercised
the real client selection, normalization and save/delete boundaries. The generic
schema guard also received negative fixtures for evaluation context, declaration
type and Python argument transport; its final review remains open.

The front/platform static components, including documentation preview, exited 0.
The front suite passed 25,399 tests in 1,843 files in 1,250.10 seconds. Its log
still contains a simulated-navigation diagnostic, so no warning-free UI verdict
is claimed. The final combined backend gates and database replay qualification
remain pending. No lot 3 implementation has started.

The source-binding claim in this lot is deliberately precise: calendar update and
delete, and file trash. Calendar creation and invitation replies have not yet been
qualified under this contract. Lot 4 must extend the provenance/freshness audit to
those paths and other mutating drafts, including Contacts and Tasks. Creation
needs a provider/account/container proof without fabricating an existing item id.
These are remaining implementation work, not a claim of protection or a deferred
production acceptance. No deployment is part of this execution.

### Lot 2 cold corrections and evidence recovery

The Workbench correction now resolves a concrete calendar once before its read
and write, and shares the refusal of unsupported explicit-date recurrence edits.
Its final focused run passed 99 tests; strict checking passed for its three changed
modules. The independent reviewer also exercised the real CalDAV selection,
normalization and write paths against controlled DAV boundaries. The database
qualification of effect settlement and resumption passed 31 integration tests in
12.55 seconds on disposable PostgreSQL and explicitly isolated Redis database 15.

During final qualification, an external workspace cleanup removed the scratch
evidence directory. The user restored it before work resumed. Its 644 top-level
files, including the original before-images and logs, were copied to
`output/native-semantic-implementation-20261129/restored/`; new evidence is written
beside that directory. The tokenizer cache was rebuilt and both required encodings
loaded successfully. No lost verdict was reconstructed as a passing log. Source
hashes and the remaining final gates are checked again before lot closure.

### User-requested pause boundary

The user now requests completion and cold review through lot 4 inclusive, then
a pause before any lot 5a implementation. At that boundary, provide an interface
validation protocol with prerequisites, concrete actions, expected outcomes,
refusal cases and Pipeline/ReAct variants. Distinguish automated evidence from
checks requiring the person's actual connectors or devices. Lots 5a through 8
remain planned work and must not be reported as delivered at this pause.

### Lot 2 closure

Independent cold review approved the final 129-path candidate after closing two
P1, three P2 and one P3 findings. It replayed 413 tests, 21 calendar scenarios and
a 289-pair schema matrix with 16 witnesses, without skips or warnings. A later
documentation-only correction identified Drive as the owner of the terminal
cursor; four targeted tests passed and the reviewer resealed the candidate.

The final canonical static run (`lot2-frozen-static.log`) exited 0: backend
formatting/lint, 4,827 production source files and the existing 238 strict test
files, runtime cycles, CC, native semantic contracts, MyPy debt, documentation
preview and marker coverage. The native debt check reports no new or stale
error and retains 7,227 explicitly inherited positions; this is not full field
coverage. The reviewed improvements shrink the existing caps without raising
any threshold or exception. The last documentation preview also exited 0.

The fresh full fast run (`lot2-frozen-fast.log`) completed with **65,866 passed,
30 declared skips and one failure in 470.43 seconds**, Task exit 201. The only
failure is the index-only link at `GUIDE_TOOL_CREATION.md:704` to this untracked
journal; the preview resolves it. No warning summary, timeout or post-summary
resource error was observed in this final run. The earlier watchdog run is not
counted as a qualification. Its corrected calendar module also passed all 222
tests under the canonical eight-worker configuration.

All 129 reviewed paths matched their sealed hashes after the final tests. A
verified source archive and command logs are kept under
`output/native-semantic-implementation-20261129/`. The 31 disposable-database
integration tests and front/platform checks remain the additional evidence
described above. No live provider mutation or physical-device qualification is
claimed. Lot 2 is closed locally with the explicit Git-index boundary; lot 3
can begin. The requested pause remains immediately after lot 4.

## Lot 3 implementation boundaries

Consumer leaves retain their full path, branch and own semantic role. Local
schema references are bounded and preserve their conjunctive constraints. A
missing leaf may be proposed without replacing a supplied value, its siblings,
or an explicit selection of a later item. An unresolved union cannot borrow a
different branch's identity. Suggestions use the offered catalogue and exact
step mapping; a legacy name match must be unambiguous.

Nested suggestions share the existing allowance of their outer argument, read
from `semantic_linking_max_suggestions`. No model or provider call is added.
A proposal remains conditional on reading a usable value: banning nullable
declarations would incorrectly remove legitimate mail-sender, file-owner and
event-location bridges. Their present-value paths are preserved; actual missing,
null or incompatible values are checked before invocation. Whole arrays with no
declared element shape cannot be assumed to contain a scalar of the desired type.

The runtime work uses the existing recursive resolver and shared native input
admission for Pipeline and ReAct. It must preserve safe model normalization and
server-injected parameters, while refusing container/bool-to-text and fractional
integer conversions. MCP's explicit wire adaptations remain separate. The root
planner regression has passed 128 focused tests and scoped strict typing; the
independent review and canonical gates are still pending, so this lot is not
closed.

### Lot 3 adversarial findings and executable boundaries

The review exercised the actual compiled sub-agent graph, recursive plan
expansion and registered tool coroutine. It exposed five failure groups that
focused happy-path tests had missed: unread schema applicators, rounded numeric
values, dynamic dictionary keys in validation diagnostics, admission bypasses
in sub-agent/wrapper calls, and FOR_EACH conversion before admission. Each has
a failing behavioral witness and a correction at its owning boundary.

Native references preserve their JSON kind until validation, including an
explicit null. Missing paths remain distinct from present null values. Pure
references are read structurally; transformed templates remain text. The same
admission policy serves direct and indirect native execution. It preserves safe
normalization, declared aliases and injected runtime, while withholding private
values from failures. MCP's declared wire policy is retained and exercised by
positive controls. Cancellation and graph interruptions still propagate.

Conditional schemas used by actual native settings are read with their branches;
an unresolved partial discriminator cannot assume a branch. Unsupported
applicators and semantic annotations in unsupported positions are refused by
the canonical declaration guard, with failing fixtures proving that the guard
executes. This is a bounded supported schema language, not a claim to implement
all of JSON Schema.

The independent integrated probes and permanent regression selection are green.
The final full fast suite and equivalent static gates are running. Their exact
results, current hashes and any material limits must be recorded before this
lot can be closed or lot 4 started. No live provider or paid-model qualification
is implied by these local tests.

### Lot 3 closure

The final canonical fast suite completed with **66,102 passed, 30 declared skips
and one failure in 537.92 seconds**, Task exit 201 (`lot3-final-fast.log`). The
sole failure is the previously recorded index-only link to this untracked
journal; the documentation preview passes. No warning summary or post-summary
resource error occurred. The ten behavioral-fixture failures of the preceding
run were corrected with real public contracts and independently replayed,
without weakening their assertions.

The equivalent static gates all passed, including the complete backend check
(4,831 source files and 257 strictly analyzed files), frontend non-incremental
typing, i18n, cycles, complexity, semantic drift, documentation preview and
marker coverage. The last eight-file formatting check also passed. The strict
test declaration gained 19 paths without exclusions; the CC baseline shrank
from 234 to 233 entries and the parallel executor's SLOC cap from 1,915 to 1,854.
Semantic inherited debt remains explicitly 7,227 positions, not full coverage.

The clean disposable PostgreSQL/Redis replay passed **31 tests in 31.61 seconds**.
The independent cold review closed all five finding groups and approved all
42 owned code, test and gate paths. Their hashes still matched the frozen input
after the final suite. Command logs, review and a verified source archive live
under `output/native-semantic-implementation-20261129/`.

Lot 3 is closed locally with the stated Git-index boundary. Generic dependency
prompt selection remains lot 6; real providers and devices remain separate
qualification. Lot 4 may now start. No lot 5a implementation is authorized
before the requested pause and interface validation handoff.


### Lot 4 qualification in progress

The registry/publication and situated-reading blocks are frozen for independent
review. Native semantic definitions no longer expose mutable registration
aliases; exact entity/predicate role pairs reach both model-facing catalogue
forms. The final native invocation rechecks selected situated sources against
their owner, producer, observation and capability generation. General identifiers
and MCP retain their existing contracts.

External draft preparations retain the actual provider/account, record and
container where identity requires one. Contact and task drafts keep that proof
through editing and serialization; tasks resolve a default-list alias before
the preview. A failed task read cannot manufacture an empty before-state. The
contact and task executors close their owned clients on every exit. Apple
contact creation rechecks its discovered address book before its actual PUT.
The remaining external draft families and Workspace are still in qualification.

A calendar's free location label remains text. Graph's separate structured
address becomes a physical address only when the available locations identify
one unambiguous, readable address. Other providers' free labels are preserved
and require their existing resolution path. No extra geocoding or model call
was introduced to manufacture that field.

A capability off/on invalidates an old authority proof. A new authorized read
may still serve a TTL-valid cache before an effect, according to the existing
freshness policy: this is not a promise that the provider was physically queried
again. Source checking is not a transaction with an external provider, nor an
ontology reasoner over arbitrary model prose.

The [interface validation protocol](2026-11-30-native-semantic-ui-validation.md)
contains concrete prompts, source-side oracles, Pipeline/ReAct comparisons and
mobile/keyboard checks for the requested pause. It is a protocol to execute,
not a claim that live providers or devices were tested. The independent cold
review and final global checks must complete before lot 4 is closed. Work must
then pause before lot 5a; lots 5a through 8 remain unimplemented in this phase.

### Lot 4 adversarial corrections

The independent review established two additional failure groups before closing
the candidate. First, an observation could still name the same LIA account while
its external connector account had changed. Native reads now capture the actual
client's provider/account identity, serialize it with the observation and check
the current owner, category, account and entitlements before its selected value
is used. A normal token rotation or preference change does not invalidate the
same authorized source. The reviewer exercised the actual connector-tool door,
Graph normalization, registry projection, checkpoint serialization and final
invocation: 16 positive and negative scenarios passed. This does not detect a
provider-side revocation that the application has not yet observed.

Second, a provider response could describe a different or unidentified record
while the proposed act still targeted the requested identifier. Preview and
confirmation now verify the returned record identity at the relevant native
boundaries: mail, calendar, file sharing/trash, attachments and Workspace text.
The documented Drive `root` alias can resolve to a concrete returned identifier;
an arbitrary alias cannot. Calendar occurrence/master targeting and mailbox
draft content checks retain identity as a separate requirement. A title or
unchanged body is not proof of the same record.

External creation drafts carry a destination proof, not an invented record ID.
Contacts, tasks, calendar and the other admitted draft families preserve source
proof through editing and checkpoint round-trips. Workspace revalidates the
file and concrete worksheet identity while preserving the provider's append
and input semantics. Existing personal OneDrive write limitations remain; its
read path is separately exercised. No external-provider transaction or lock is
claimed between revalidation and the eventual write.

The source-policy guard now derives all 24 record/destination executors from
their real registration. Behavioral cases require both an absent source and
another account's source to fail before any provider operation. Deliberate
mutants that write before refusing, or succeed without checking, make the guard
fail. The independent reviewer also removed the check from a real file-trash
executor and confirmed that this matrix detects the bypass. A declaration alone
is therefore not the proof of enforcement.

The final refusal-path correction has passed independent review: an unavailable connector must
name the provider captured by the preview, not a default Google provider for a
Microsoft source. A missing or malformed historical proof requires a new
preview. The correction follows 19 failing witnesses with 54 positive controls;
the independent corrective replay passed 150 tests. The final full suite must
include it before this lot is closed.

### Lot 4 cost, privacy and maintenance boundaries

Semantic role publication uses the offered manifest and the exact registered
entity/predicate pair. It adds no model call, embedding request or geocoding
request. The measured five-tool weather selection adds 404 bound-schema tokens
in total when all five tools are actually bound; those tokens remain in the
existing `bound_tool_tokens` budget. This measurement is not a universal cost
per turn. Neither account nor instance quota enforcement is bypassed.

Source identity is server-captured. It survives internal checkpoints and draft
editing, but its fingerprint and private field names are projected out of cards
and model-facing results. The tests exercise both execution modes and the real
card renderers. Token rotation retains the same account identity; an external
account or permission change is not silently treated as the same observation.

Registry mutation, manifest publication, source policy and actual executor
enforcement have permanent negative witnesses, including a deliberately broken
real executor. The canonical semantic guard still reports inherited debt
explicitly: this lot does not claim that every historical field is semantically
annotated. The remaining plan and its pause boundary are unchanged.

### Lot 4 qualification interruption

The final running processes became unavailable and part of their open log files
was found filled with null bytes. The disposable Redis container had also
disappeared; sufficient disk space remained. The cause is not established. All
161 reviewed source/test/documentation paths still matched their pre-run hashes.
No product correction was inferred from this infrastructure interruption.

The affected `lot4-frozen-*` files are retained as incomplete evidence, not
reported as completed qualification. New full/static runs use the separate
`lot4-recovered-*` prefix. The repeated database qualification uses another
explicitly owned disposable Redis container and a new disposable PostgreSQL;
it does not reconnect to a development database.

The user requested a Claude handoff limited to lots 5c, 6 and 7. The
[handoff prompt](2026-11-30-native-semantic-handoff-5c-6-7.md) names the mandatory
reading, preserves the existing work and excludes 5a, 5b and 5d. This is a
prepared instruction for a future session, not implementation of those lots
or a claim that the current qualification has already finished.

### Current handoff checkpoint — lot 4 is not globally closed

The recovered full fast suite completed with **66,610 passed, 30 declared skips
and 32 failures in 489.81 seconds**, Task exit 201
(`lot4-recovered-fast-results.json` and its stdout/stderr logs). One failure is
the known index-only document link. The other 31 must be resolved before calling
lot 4 globally qualified or starting the selected follow-up lots.

Thirty failures concern Workboard tools, the interest-details contract, document
reading/generation, compressed web reads and third-party skills. The inspected
failures return fresh-authorization `SERVICE_UNAVAILABLE` before their mocked
business service. Two representative Workboard/document cases pass together
in a standalone run (2 passed, 1.31 s). This is evidence to investigate test
initialization/isolation and the actual authority dependency; it does not prove
their root cause and does not replace the failed full run. Do not remove or
bypass production authorization to make these unit tests pass.

The remaining startup test expects the missing effect-label guard, but the new
draft-source guard rejects its uninitialized executor registry first:
`test_effect_labels_boot_catalogue.py`. Its fixture must establish the earlier
guards' real prerequisites while retaining its original effect-label oracle.
No correction of these 31 failures is claimed at this checkpoint.

The recovered database qualification is green: **40 passed, 27.83 seconds**,
exit 0, no skips, separate stderr empty (`lot4-recovered-db.xml`). The final
backend gate also passes through the ordinary Task command after cache repair:
4,847 source files and 300 strict test/helper files. The default MyPy cache's
SQLite file was empirically corrupt (`DatabaseError: database disk image is
malformed`). It was preserved, not deleted, and replaced with the independently
qualified cache only after no MyPy process remained; copied hashes matched.
The normal-cache gate then exited 0 (`lot4-recovered-final-results.json`).

Cycles, complexity, MyPy debt, semantic drift, marker coverage and documentation
preview pass in the recovered runs. Earlier independent frontend/platform
static results remain separate. The 161 reviewed paths still match the cold
review's author hashes. No additional product edit followed that review.
The source review is favorable; the global qualification remains incomplete.

The maintenance ratchets were tightened after measurement: 43 paths added to
the strict-test declaration (257 to 300), four existing SLOC caps reduced, one
size exception removed, and the CC baseline reduced from 233 to 232. No
coverage threshold or debt allowance was relaxed. The inherited semantic debt
remains explicitly 7,227 positions, not a claim of exhaustive field typing.

### Lot 4 qualification closure and cross-review corrections (Claude, 2026-11-30)

A second, independent cold review covered the whole unstaged tree (374 paths at
the 01:29 snapshot), inline and without delegation. Its findings and the root
cause of the 31 qualification failures were reproduced before any correction.

**Root cause of the 30 `SERVICE_UNAVAILABLE` failures (proven).**
`test_agents_startup_guards.py::test_boot_succeeds_on_the_real_catalogue` runs
the real `init_agent_registry`, which installs the process-wide registry
(`set_global_registry`) and never resets it. Since lot 1, `invoke_authorized`
asks `admit_native_tool`, which reads that global registry: once it holds the
real catalogue, every later module scheduled on the same xdist worker
(`--dist loadscope`) finds the manifest, runs the fresh SQL admission, has no
database and refuses `SERVICE_UNAVAILABLE`. Alone, the registry is empty and the
tests pass, which is why the standalone replays were green. A probe checking the
global registry at every module boundary over the whole suite found exactly two
leaking modules (the startup guard and one held-steps module). The correction
is test isolation, not authorization: `tests/unit/conftest.py::_INSTALLED_SEAMS`
now restores `agent_registry._global_registry` after every test. Production
admission is unchanged. `test_effect_labels_boot_catalogue.py` now establishes
the draft-source guard's real prerequisite (`EXECUTOR_REGISTRY` cleared, then
`ensure_executors_registered()`) and keeps its effect-label oracle.

**Cross-review corrections (each with a failing test first).**

- *Pipeline invented option (P1, functional regression).* Lot 2 validated native
  inputs with `extra="forbid"` before `_direct_arguments`, so an option the
  planner invents (`order`, `order_by`) failed the step instead of being dropped
  and logged as before; Pipeline does not re-plan (ADR-346). The Pipeline now
  drops only positions whose sole error is `extra_forbidden`, logs
  `tool_hallucinated_params_stripped` with the option names (identifiers only),
  and validates strictly again; a wrong value beside an invented option still
  fails, and ReAct still refuses so its model can correct the call
  (`tools/input_validation.py`, `validated_tool_input(drop_invented=True)` at
  `parallel_executor._execute_tool`).
- *Logs and model-facing errors (ADR-317, ADR-303).* `semantic_validation_failed`
  and `tool_execution_failed` logged argument values at ERROR, and both engines
  returned the exception text to the model. They now log counts and error types,
  and the model reads `INTERNAL_ERROR: The tool failed.` with
  `ToolMessage.status="error"` in ReAct.
- *Source refusal vocabulary.* A draft whose source changed was reported
  `CONFLICT`, a code with no wording, so the card said "Error during execution".
  It is now `ToolErrorCode.STALE_STATE`, worded in six languages; the census
  guard reads `ToolErrorCode.X.value` forms it previously missed, and found
  `UNAUTHORIZED` unworded (now worded) and `INVALID_PARAM_VALUE` (aliased).
  A raised `SourceTargetChangedError` keeps that known disposition in the effect
  ledger (`effects/known_failures.py`, one projection for card and ledger, placed
  below both to avoid the import cycle a first attempt created).
- *Private source proof over SSE.* The DRAFT registry item's `source_target`
  (provider, account-binding digest, item id, container) reached the browser in
  `registry_update`; it is now withheld there (`published_draft_content`), while
  the server keeps and re-imposes it.
- *Smaller items.* A branch annotation could silently overwrite its parent's
  (now refused as a conflict); a dead `one_of` dict form was removed; the audit
  script keeps the failure text; an ellipsis in five locales was aligned.

Remaining, not corrected and recorded: production `assert` statements used for
typing (repository style, 276 at HEAD); a schema literal repeated 21 times in 12
manifests; an import-time completeness assert in `calendar_targets.py`;
`with_user_preferences` overriding a caller value for internal callers.

**Qualification evidence (this snapshot).**

- Full fast unit suite (`-n 8 --dist loadscope`, no coverage), 02:52–02:59:
  66,676 passed, 17 skipped, 3 failed, 468.6 s. Failures: the size ratchet
  (`effects/runtime.py` 602 > 600 after the known-failure change), a cancellation
  test asserting the exception text the model must no longer read, and the
  index-only document link. The first two were corrected (`LEDGER_KNOWN_FAILURES`
  declared beside the projection; the test now asserts `INTERNAL_ERROR` and the
  absence of the text) and replayed: 42 passed and 43 passed. The third is the
  index distinction kept on purpose.
- `task lint:backend`: exit 0 (Ruff clean; Black 10,042 unchanged; MyPy 4,848
  source files and 300 strict test files). One strict error in a new test was
  fixed with the production `create_initial_state`, not an ignore.
- `task lint:docs:preview`: exit 0 (0 living broken links, 0 living stale paths,
  0 orphans).
- Ratchet gates after the corrections: cycles 22/22, CC 232 within baseline,
  hygiene, CI parity, MyPy debt 76/76, observability, i18n parity: exit 0.
- `task semantic:check`: 9,538 fields, 7,227 inherited positions, 0 errors.
- Durable transitions on a disposable PostgreSQL (testcontainers, pgvector pinned
  by digest) and a disposable Redis on `/15` (own container, port 16391):
  the six lot-4 database modules, 40 passed in 15.90 s, exit 0, no skip, stderr
  empty.

With these results lot 4 is complete locally under the same condition as lots
0bis to 3: the index-only document link remains until the user stages the
journal.

## Lot 5c — relations of the remaining native families (Claude, 2026-11-30)

Scope: the inbox analysis leaves, the RAG document identity, `request.after[]`, the
tickets' order and verdict, contact groups, then every other position of the families
the plan leaves to 5c (everything but `setting` (5b), `film`/`broadcast` (5d) and `sms`
(5a)). Inline, no delegation; each relation written test-first.

### Census refinement: an optional value is the declared value or nothing

The callable census reported 366 positions as unclassified although their manifest
classified them: an optional parameter `T | None` is published as `anyOf: [T, null]`,
whose container has no `type` and whose non-null branch has a branch key the manifest
never spells. `registry/semantic_callable_inventory.py` now reads a nullable wrapper's
selected alternative, and every value beneath it, at the manifest's position for that
value, when the JSON types agree. A union of two values keeps each alternative its own,
an object never lends its meaning to its properties, and a conflicting meaning of the
callable's own is still refused (six tests, four red before the change). Eight of these
positions belong to the SMS family: a census correction, no 5a work.

### Named relations and their proofs

| Relation | Positive path | Refused neighbour |
|---|---|---|
| Inbox analysis thread | `rows[].thread_id` has `get_emails_tool`'s `threadId` type, nullable | a thread is never offered where a mail id is wanted |
| Deadline | a civil `Date`, intact at UTC+14 and UTC−11, feeds a reminder's `until_date` | never an instant (`trigger_datetime`) |
| Appointment | split into `start` (an instant on the person's wall, an event start) and `day` (a whole day) | a whole day never feeds an event start; a day is never midnight |
| Money | `bill.amount` as written beside `bill.currency` and `bill.direction` | a currency the mail does not state is never supplied; a written amount is no number |
| Answered | nullable, described as unknown when absent | absence is never « unanswered » |
| RAG document | `knowledge_document_id`: a search excerpt feeds the whole-document reader | a Drive file or a mail attachment never; a space document never reaches the Drive reader |
| Ticket order | `request.after[]`, `request.parent_id`, `request.ticket_id` fed by a listed or read ticket | a Google task never; legacy designations by id or title keep the tool's resolver |
| Verdict and order | `contract` and `order` are the ticket's own facts | described as never a plan step dependency |
| Contact groups | `contact_group_name` (a name, not an identifier) from the groups listed to `add_to_groups[]`, `remove_from_groups[]`, `group_name` | a mail label or a person's name never; no pattern or id forced |
| Mailbox handles | a filter rule is deleted by the id its settings or its creation gave (`email_filter_id`) | a label id or a mail id never; a saved draft's message id is never a mail to answer |

Each positive path was shown to vanish when the consumer's type is removed (mutation
probe). Owner, loop and concurrency refusals stay the link service's and the reader's,
replayed on PostgreSQL. Three relations were also proven beside them: a listed calendar
answers an invitation (a task list never), a civil day ends an event series (an event's
start instant never), an instant sets a To Do reminder (a civil day or an event start
never).

Two choices already made were kept, each caught by an existing guard or rule: the sent
mailbox draft's message id stays untyped (`test_mailbox_drafts_manifests` refuses any
draft tool producing a mail to answer); names the tool resolves (a peer, a person, a Hue
light, a reminder, a ticket by title) keep a control disposition rather than a type, as
the tool creation guide's measured rule requires (ADR-183).

### Family closure and ratchets

Every position of the 5c families has a type or a motivated disposition. Recurring
reasons live in `registry/value_dispositions.py`, the outputs carrying them in
`registry/output_declarations.py`; dispositions are withheld from every published
schema. The inherited debt went from 7,227 to 5,695 positions, all of them in the
excluded families (`setting` 5,476, `film` 84, `broadcast` 77, `sms` 58). The absolute
annotation floors were raised after measurement (parameters 212 → 281, outputs
387 → 446, consumed types 93 → 101). Eight test modules joined the strict MyPy
declaration (300 → 308). Two manifest modules reached the 600-SLOC cap
through formatting: the spreadsheet manifests moved to `drive/spreadsheet_manifests.py`
(re-exported) and recurring outputs went through the shared declarations; none was raised.

Planner catalogue cost of the added types, measured with the production renderer
(`_manifest_to_dict`, compact JSON, the central token counter), per tool entry and only
when the tool is offered: +350 tokens over 17 entries, the largest +159 for the inbox
analysis (343 → 502), +27 for `create_event_tool`, +21 for each To Do writer, +19 for
`respond_to_event_tool`, +16 for each ticket writer. A first version cost +467: the
descriptive analysis leaves no step reads (reception, earlier starts) and the types on
the tickets' enumerations and instants were withdrawn after measurement; the two
containers stay, because `test_manifest_outputs_are_structurally_sound` refuses a leaf
whose container is undeclared.

### Evidence

- Lot-5c unit tests: 57 in the relation modules, 19 more relations, 6 census tests.
- Disposable PostgreSQL (testcontainers) and Redis `/15`: workboard links and service,
  RAG document reading, the inbox analysis tool and panel, 55 passed in 24.14 s, exit 0,
  no skip, stderr empty.
- `task semantic:ratchet`: 9,545 fields, 5,695 inherited positions, 0 errors.
- Full fast unit suite (`-n 8 --dist loadscope`, no coverage), 12:00–12:06: 66,758 passed,
  17 skipped, 3 failed: the container guard above and the annotation floor I had raised
  before withdrawing four of my own name types (both corrected, replayed: 63 passed), and
  the index-only document link.
- `task lint:backend` exit 0 (Ruff clean; Black 10,052 unchanged; MyPy 4,851 source files
  and 308 strict test files); cycles 22/22; CC 232 within baseline; `task lint:docs:preview`
  exit 0.

Limits: the relations are proven at the planner's link generator and at their real
readers, not by a model-driven Pipeline or ReAct run against a provider. A workboard
action prepared before deployment and confirmed after it meets a changed input-schema
fingerprint and is refused for re-preparation. The workboard HTTP schemas now carry the
census extension keys in their OpenAPI document. `calendar/catalogue_manifests.py` and
`emails/mailbox_drafts_manifests.py` sit exactly at the 600-SLOC cap.

### Lot 5c cold review (inline)

Read again, cold, against the plan's adversarial list. Five findings, all corrected and
replayed before closing: a sent draft's message id typed against a guarded choice
(reverted), four resolved names typed against ADR-183's measured rule (dispositions), a
catalogue cost cut from +467 to +350 tokens, two containers a structural guard requires
(restored), and an annotation floor raised before a revert (set to the measured value).

Checked without finding a defect: a wrong object or branch (every new type has its
same-shape neighbour refused; an optional wrapper never lends its meaning to a sibling
union branch or to an object's properties); another account (owner refusals replayed on
PostgreSQL for documents and tickets); a missing value (absent leaves stay absent and are
published nullable); expansion (no evidence entity provides a newly required type, so no
domain is added: `Contact`, `Place`, `CalendarEvent` and `EmailMessage` checked); model
exposure (dispositions are absent from every model-facing schema, descriptions kept);
resumption (a confirmed workboard draft keeps its validated request; only a draft
prepared before deployment meets a changed schema fingerprint); size, cycles and
complexity (no cap raised, 22 cycles, 232 functions at CC ≥ 15).

## Lot 6 — selection and prompt cost (Claude, 2026-11-30)

Scope: separate functional selection defects from optional savings; write every
dependency section from the catalogue its reader actually receives, a plan revision
included; keep each feasible request's terminal tool and prerequisites; compare the
existing behaviour, text tightening alone and a minimal selection correction, Pipeline and
ReAct, normal and panic catalogues, the initiative and the revision, on a corpus held out of
the tuning. Inline, no delegation, each change test-first. No prompt file changed.

### Method

Offline, no model, the shipped catalogue (`initialize_catalogue`, no 5a/5b/5d relation
assumed). Each corpus request fixes what the analyzer would detect (domains, intent,
mutation, evidence), the acceptable terminal tools and the prerequisite groups. The corpus
was written at 12:18 CET (11:18 UTC) before any selection change: three tuning requests
reproducing the 2026-11-29 countercheck, twenty held out. Two score profiles: none (the
turn the selector did not score) and ORACLE scores (1.0 on the expected tools), the latter
showing that scored seating is unchanged, not what the real router scores. Probes and
results: `output/native-semantic-implementation-20261129/lot6-*` (local evidence, ignored
by git).

### Findings and corrections

1. **The planner's dependency section named tools its menu did not hold.** Written from
   every tool of the domains: 48 of the 50 sections written cited at least one tool outside
   the menu of that call. Now written from the catalogue the call received, a revision
   included, the revision's own plan sources appended after it
   (`semantic/planner_links.catalogue_dependencies`). 48 → 0, against the menus before
   the seating change as after it; section tokens 22,390 → 11,951 over the former menus
   (−46.6 %, text tightening alone) and → 12,635 over the lot 6 menus (−43.6 %). ADR-090
   amendment 2026-11-30 (b).
2. **An unscored turn lost its terminal tool.** Registration order, the first domain
   draining the cap: « send an email to the contact » was offered every contact tool and
   two mailbox settings, never `send_email_tool`, even in panic mode; « tomorrow's weather
   at the event's place » the current weather, never a forecast. Corrected: such a turn
   ranks each domain by the category its intent names and gets the panic cap
   (`catalogue/seats.py`). ADR-293 amendment 2026-11-30.
3. **The panic retry never received the turn's scores.** The 2026-11-15 amendment said they
   ordered its seats; `_retry_with_panic_mode` asked for the panic catalogue without
   `tool_selection_result`, so every production panic was seated as an unscored turn. The
   unit tests handed the strategy scores directly. Now threaded
   (`test_planner_panic_relevance.py`, red before the change).
4. **The initiative's hints named tools it cannot call.** Written over the executed and
   adjacent domains, writers included; the initiative calls only the adjacent domains'
   eligible read tools. Now `offered_consumers`: out-of-offer citations 15–34 per fixture
   → 0, hint tokens 4,707 → 1,825 on seven fixtures.
5. **Found in my own review: the closure arbitrated the wrong cap.** With an unscored menu
   above the normal cap, every provider the closure added evicted a seated tool and the log
   named the normal cap. The closure now receives the cap the seats used
   (`TestAnUnscoredMenuClosesUnderItsOwnCap`, red before the change).
6. **Found while checking my own draft: the panic catalogue applied no closure.** Four
   unscored panic menus of the corpus (H01, H09, H21, H25) offered a mail writer without
   `get_emails_tool`, the only source of the message id it requires, before and after
   the seating change: the 2026-07-30 incident class the normal closure exists for. The
   closure moved, unchanged, from the normal strategy to `catalogue/closing.py`, which
   both strategies now call under the cap their seats used
   (`TestThePanicCatalogueIsClosedToo`, unscored and with the 2026-07-30 scores, both red
   before the change). Four → 0; the panic cap still bounds the menu.

### How the selection correction was chosen

A first candidate (intent order plus an interleaved fill of the domains) fixed the tuning
cases and was rejected by the held-out set: `share_file_tool` (an `utility` by name) lost
its seat to its domain's update tools (H17), and H05 stayed without `send_email_tool` in the
normal menu. A second held-out set of twelve requests was frozen at 12:25 CET (11:25 UTC),
before the next candidate was evaluated, and judged it alone. The baseline replay used for
every comparison restores the seating, the cap and the closure of the code before lot 6.

| Profile / set | Arm | Paths reaching their tool | Planner calls | Catalogue tokens | Tokens per success |
|---|---|---|---|---|---|
| unscored / tuning (3) | A existing | 2 | 5 | 22,946 | 11,473 |
| | B text only | 2 | 5 | 21,715 | 10,858 |
| | C lot 6 | 3 | 3 | 15,429 | 5,143 |
| unscored / held-out (20) | A | 19 | 22 | 83,466 | 4,393 |
| | B | 19 | 22 | 80,273 | 4,225 |
| | C | 20 | 20 | 75,082 | 3,754 |
| unscored / second held-out (12) | A | 10 | 14 | 62,501 | 6,250 |
| | B | 10 | 14 | 59,552 | 5,955 |
| | C | 12 | 12 | 52,912 | 4,409 |
| oracle / tuning | A | 3 | 3 | 12,191 | 4,064 |
| | B = C | 3 | 3 | 11,524 | 3,841 |
| oracle / held-out | A | 20 | 20 | 70,486 | 3,524 |
| | B = C | 20 | 20 | 67,936 | 3,397 |
| oracle / second held-out | A | 12 | 12 | 48,475 | 4,040 |
| | B = C | 12 | 12 | 46,315 | 3,860 |

Model, stated: an attempt costs its menu plus its dependency section when the turn wants
one; it succeeds when the menu holds an acceptable terminal tool and one tool of every
prerequisite group; a failed attempt is followed by the single panic retry. Text tightening
alone (B) saves tokens but leaves every lost path lost: the selection correction was
needed. With oracle scores the 35 menus are the same list, of the same token count, before
and after.

Recall: terminal tool missing from the unscored normal menu 2/3, 2/20, 2/12 → 0 (T1, T2;
H05, H16; H25, H26); from the panic menu 1, 1, 1 → 0 (T1, H05, H26). Prerequisites: none
missing from a normal menu, before or after; four unscored panic menus lacked
`get_emails_tool` before (finding 6), none after. False additions: twelve of the 35
unscored menus grew by two or five tools (average 9.3 → 11.7, 7.5 → 8.8, 8.9 → 10.3
seats); the largest catalogue went from 6,738 to 8,325 tokens. The evidence-driven
expansion adds the contact domain to H01, H04 and H22 (a person is named, but none of these
requests needs a contact read); it removes no tool and was left unchanged: no lost path
reproduced, an optimisation only.

### Pipeline, ReAct, initiative, revision

- ReAct: an unscored turn binds every available tool, the detected families first under
  `react_agent_max_tools` (100 by code default, 500 in the measured environment); the
  largest detected families hold 38 tools, so on the 35 requests they fit whole under
  either cap and hold every terminal tool and prerequisite. Its dependency section was
  already written from the bound tools. No change.
- Panic: unscored panic menus lose no terminal tool and no prerequisite any more; a scored
  panic is now seated by relevance; both are closed (finding 6). For an unscored turn the
  normal menu already has the panic cap, so a retry offers little more: it still runs only
  after a failed plan, as before.
- Revision: the planner node reads the turn's scores from the state for every planning,
  re-plans included; the section of a revision follows its own catalogue and appends the
  plan's sources (`test_a_revision_keeps_its_menu_and_appends_the_plan_s_own_sources`).
- Initiative: finding 4.

### Budgets, cache and accounting

No LLM call added; the model above saves the failed attempts. Spend still goes through the
planner's existing accounting and both ceilings. The dependency sections and the catalogue
sit after `DYNAMIC CONTEXT` in the planner and initiative prompts: the cached prefix is
unchanged. The planner reads no slot window, before or after this lot: the largest unscored
menu exceeds the largest panic menu measured before (6,495 tokens) by 1,830 tokens, a
margin a small local window must absorb. No prompt text changed; the sentences around both
sections stay true.

### Evidence

- Lot-6 tests: 26 targeted, red first wherever they hold a change (unscored seating and
  its intent vocabulary, both closures' caps, the panic scores, the planner's and the
  initiative's dependency scope, the revision); the intent guard was shown to fire on a
  mutated vocabulary.
- Full fast unit suite (`task test:backend:unit:fast`, `-n 8 --dist loadscope`, no
  coverage), first run 7 min 49 s: 66,772 passed, 17 skipped, 2 failed. (1)
  `test_hung_test_watchdog_guard` under xdist: its child pytest failed collecting on a
  directory directly under `%TEMP%` (`remember-summarizer-cwd-*`) that the session's
  `remember` hook deleted meanwhile; replayed alone, 3 passed, and the child's exact command
  in a fresh directory collects its one test. Why that child listed `%TEMP%` once is not
  established; no file it reads changed in this lot. (2) `test_doc_audit_adr_link_guard`:
  four links to files the git index does not hold yet (this journal, linked from the tool
  creation guide since lot 5c, and three external-access documents of another session
  linked from `docs/INDEX.md`); they resolve once staged (`task lint:docs:preview` exit 0).
  Replayed after finding 6 (13:29–13:37 CET): 66,776 passed, 17 skipped, 1 failed, the
  same index-only link; the watchdog passed.
- `task lint` exit 1 on that same `lint:docs` finding alone, which also interrupted the
  parallel steps; each step then run separately, all exit 0: `lint:backend` (Ruff clean,
  Black 10,057 unchanged, MyPy 4,852 source files and 312 strict test files, after finding
  6), `lint:frontend` (ESLint, non-incremental tsc, a11y/react-hooks/CC/double-cast
  ratchets), `lint:docs:preview`, `lint:mypy-debt`, `lint:observability`, `lint:cycles`
  (22/22), `lint:cc` (232 functions at CC ≥ 15, max 77), `lint:hygiene`, `lint:lockfiles`,
  `lint:ci-parity`, `lint:wake`, `lint:deps`, `lint:i18n`.
- `task semantic:check` exit 0: 9,547 fields, 5,695 inherited positions, 0 errors. Lot 6
  adds no field; the 5c figure of 9,545 predates the two inbox-analysis containers its cold
  review restored.
- File size, CC, coupling and MyPy-debt ratchet guards: 27 passed. Four test modules joined
  the strict MyPy declaration (308 → 312).

Limits: no real router score, no model-driven plan, no request no tool serves (refusals and
clarifications), no production frequency of unscored turns; each needs a run on a test
instance (a paid model run needs a validated budget first).

### Lot 6 cold review (inline)

Read again, cold, against the plan's adversarial list. Four findings, all corrected and
replayed before closing: the closure arbitrating the normal cap under an unscored menu
(finding 5); the panic catalogue with no closure at all, found when the claim « no
prerequisite group is lost » of this section's first draft was checked against the
panic menus (finding 6); an intent vocabulary a future intent could leave unmapped in silence (guard
added, `IMMEDIATE_INTENTS` minus `chat`); docstrings describing behaviour the code no
longer had (`seat_tools`, the initiative's `_build_semantic_context`, two test docstrings
pointing at the git-ignored evidence folder, and my own ADR-293 amendment, whose first
draft claimed the unscored menu stayed within the panic size — false, now stated with the
1,830-token margin).

Checked without finding a defect: a wrong object or branch (scored menus are the same list
before and after; within a domain the intent only reorders, both closures re-add every
required handle's source, and no prerequisite group is lost on the corpus, normal or
panic); another account
or provider (the menu is built from the turn's catalogue, connectors and MCP servers
included, unchanged); stale data (each planning, a revision or a HITL resume included, reads
the turn's scores from the state); a missing value (empty scores take the unscored path in
both strategies, an empty initiative offer never reaches the section because the node skips
first); duplicates (the closure and the delegation tool keep their existing guards); cost
(no LLM call added, the cached prefix unchanged, the unscored attempt larger but fewer
attempts per success, both ceilings untouched).

## Lot 7 — SSE vocabulary and accessible choices (Claude, 2026-11-30)

Scope: the contract API → SSE → web types → decoder → rendering of registry items, and the
« which of these? » choice card (ADR-367): one send, an identity that survives order and
refresh, keyboard, cancellation, error, focus, six languages, small widths and reflow. No
visual redesign, no ontology administration screen. Inline, each change test-first.

### The contract, read end to end

- API: `RegistryItemType` names 29 kinds; a `RegistryItem` is `id`, `type`, a `payload`
  object and a `meta` carrying its source and instant (`data_registry/models.py`). The
  stream sends them in `registry_update`; the frame-rendering ones (`SKILL_APP`, `MCP_APP`,
  `PAGE_APP`) are archived on their message in the same serialized form
  (`message_widgets.py`).
- Web, before: a hand-written union of 14 kinds; `handleRegistryUpdate` merged
  `chunk.metadata as RegistryUpdateMetadata` and `collectHistoryWidgets` merged
  `widgets as PersistedWidgets`, unread. Fifteen kinds, `BROADCAST` and `FILM` among them,
  existed for the compiler only by assertion. Only `MCP_APP`, `SKILL_APP` and `PAGE_APP` are
  read by type (each widget checks its own), and every data card is HTML the server renders
  into the answer: the gap was a contract defect, not a visible one (review §11).
- Web, now: `lib/registry-items.ts` declares the 29 kinds once (the chat types re-export
  it), held to the API by `test_registry_item_type_frontend_sync.py` (it fails, never
  skips, when the declaration moves; shown to read all 29). `lib/registry-decode.ts` reads
  both doors: a known kind kept as sent; a kind a newer API names set aside and counted, so
  no widget binds to unchecked data; an entry with no kind or no payload object dropped and
  counted; an archived item without `meta` or `id` (old messages) kept, `meta` now optional
  in the type. The live door logs what it set aside (`chat_registry_items_set_aside`); the
  history door runs inside render and stays silent.
- Rendering: the backend's own card corpus (`card_reference_corpus.json`, six languages,
  broadcasts and films included) already renders whole through the real sanitizer
  (`MarkdownContent.card-reference.test.tsx`); the new E2E plays it live behind a mixed
  registry update and read back from an archived answer.

### The choice card

Three defects, each red before its correction:

1. **Two decisions could leave.** `submitHitlDecision` guarded on `stateRef`, synced after
   the commit: two calls in the same task sent two decisions, the second with another
   `selected_index`. A lock per `message_id`, set before the send and released at its end,
   lets one through and keeps a failed send retryable.
2. **The transport failing froze the card.** Only `STREAM_ERROR` (an error the server
   sends) re-armed a submitting card; `SSE_ERROR` (a network cut, an HTTP error, a stalled
   socket) left it submitting, its buttons inert and a typed reply unable to resolve it,
   although ADR-132 said « erreur transport ré-arme ». One rule now serves both
   (`hitlAfterFailure`).
3. **The keyboard fell to the page.** Cleared at the end of the turn a decision opened, the
   card left with the pressed option. Its region is now a component of its own that hands
   the keyboard to what follows its place (`useHandOnLeave`, never a field).

Found in my own cold review, before closing: re-arming on every `SSE_ERROR` was wrong for a
stalled socket whose run carries on server-side, which the client rejoins: the card would
have stayed awaiting for a decision already carried out, since `done` never touches an
awaiting card. That case now says so (`SSE_ERROR.runCarriesOn`) and keeps the card
submitting until the rejoined run settles it (shown red without the flag). And the stream
door's `'items' in metadata` threw on a metadata that is not an object, where the old cast
did not: it now checks the object first.

Proven without a change: an option sends the index the server gave it, whatever its place
on screen; the server fixes those indexes at the interrupt and the reload reads the stored
interrupt back (`GET /agents/hitl/pending` → `normalizeHitlPayload`, the stream's own
parser); the card's names exist in six languages, rendered with the real catalogues. Limit:
an `expired` card keeps its note and no control, so the keyboard stays on the page there.

Documents: ADR-038 amendment 2026-11-30 (vocabulary), ADR-132 amendment 2026-11-30 (in
French, as the document), protocol UI-24 to UI-29.

### Evidence

- Lot-7 tests, red first wherever they hold a change: `registry-decode.test.ts` (6),
  `handlers.data.test.ts` (+3: mixed kinds, everything set aside, a metadata that is not an
  object), `message-widgets.test.ts` (+1, an archive read through the stream's door),
  `chat-reducer.hitl-card.test.ts` (+3: `SSE_ERROR` re-arms, leaves an awaiting card, keeps a
  card whose run carries on), `useChat.test.ts` (+3: two decisions in one task, a retry
  after a failed send, a stall rejoined; the stall test shown red without its flag),
  `HitlActionCard.test.tsx` (+2: the server's index whatever the place, the keyboard handed
  on), `HitlActionCard.languages.test.tsx` (6 languages, real catalogues), the API guard
  `test_registry_item_type_frontend_sync.py` (2, shown to fail on a removed and on an extra
  kind).
- Hermetic E2E (Chromium, managed standalone build, the environment of `task test:e2e`):
  `chat-hitl-card.spec.ts` (18, the keyboard journey now also at 320 px with an overflow
  check; double activation, a failed then retried send, English) and
  `chat-registry-vocabulary.spec.ts` (2). First run (build from 14:12:36, tests 2.9 min): 19 passed, 1 failed
  (`one-click cancel`, an unmodified test: `browserContext.close: Target page, context or
  browser has been closed` while three tests started against a server just up); replayed
  alone 5/5 and both specs in full 20/20 against the same build. The E2E were not replayed
  against a build without the corrections: their red-before is the unit tests'.
- Frontend gates: ESLint on the touched files clean, `tsc --noEmit --incremental false`
  clean, Prettier applied to my hunks only (two unformatted hunks of `useChat.ts` predate
  this lot and were left). `task test:frontend:coverage` (PowerShell), first run exit 1 on the `src/reducers/**` 100 %
  threshold although its 25,420 tests passed: I had edited `chat-reducer.ts` and
  `chat-state.ts` during the measurement, and v8 remapped the counts onto the edited files
  (lines every test runs reported uncovered). Rerun with no edit, 14:19–14:35: exit 0,
  1,845 files, 25,423 tests passed, every global and scoped threshold held (statements
  88.27 %, branches 82.64 %, functions 86.21 %, lines 89.78 %).
- Backend: `lint:backend` exit 1 at 14:19, on Black alone, for two files another session was
  editing at that minute (`scheduler/page_reading.py` and its test, modified 14:16 and
  14:19, not touched here); Ruff clean, MyPy 4,852 source files and the strict list of 313
  test files clean (run directly), Black clean on all sixteen backend files of lots 6 and 7.
  `task lint:docs:preview` exit 0 after the ADR and protocol changes.

Limits: hermetic Chromium only, no Firefox/WebKit, no physical iOS/Android, no real
provider. An `expired` card holds no control, so the keyboard stays on the page there. A
stalled decision whose rejoined run is already gone (`RunGoneError`) keeps its card
submitting until the next turn's `done` (pre-existing, unchanged). The chat's scroll
position after a choice is the stream's follow behaviour, not measured here. A double
click in a real browser may pass even without the lock (React settles the first click
before the second): the lock is proven at the hook, where two calls share a task.

### Lot 7 cold review (inline)

Read again, cold, against the plan's adversarial list. Two findings, both corrected and
replayed before closing (described above): re-arming a card whose stalled run carries on,
and a stream door that threw on a metadata that is not an object.

Checked without finding a defect: a wrong object (an option sends the server's index; a
future kind binds to no widget; a key and an `id` that differ keep the key, which the
sentinels look up); a wrong branch (the stall is told from every other transport failure;
the cancel and « none of these » answers are unchanged, E2E included); another account or
provider (the registry is the session's, the archive the conversation's, nothing crosses);
stale data (the live registry still wins over the archive, payloads keep their identity,
which a page frame is keyed on); missing values (no `meta`, no `id`, an empty update, all
read); resumption after confirmation (a re-asked question is a new interrupt; the lock is
released when the send ends); partial failure (a mixed update dispatches its known items and
counts the rest); duplicates (one decision per interrupt, each unknown kind counted once);
cost (client-side only, no request or model call added).

## Lot B — a tool that acts says what kind of act (Claude, 2026-11-30)

Asked by the owner after lots 5c–7, before lot 1: the declarations, not the doors. The
decision and its consequences are ADR-256's amendment 2026-11-30.

- Measured on the shipped native catalogue: 47 application commands (ADR-339) that delete,
  create, update or send declared `system`, while their siblings declared the act. Filed
  among the reads by `READ_ONLY_CATEGORIES`, they escaped the validator's mutation net, the
  series-approval threshold (`scope_detector`) and the proof of a requested outcome. The
  effect gate reads the policy, so nothing ran unconfirmed.
- The 47 declare their act: 15 deletions, 7 creations, 23 updates, 2 sends. An AST script
  rewrote only the `tool_category="system"` keyword of each defining `ToolManifest(...)`,
  line endings kept. The five SMS commands come from one generator, so they read a table
  per operation. The three meeting templates take their category from their factory call.
- `assert_mutation_policy_completeness` refuses a native tool that acts
  (`ACTING_POLICIES`) under a category outside `MUTATING_CATEGORIES`, unless
  `ACTING_WITHOUT_MUTATING_CATEGORY` names it with the reason it changes no data. The table
  has 15 entries: downloads, exports and the connection test (11), LIA's own context
  (`set_current_item`, `activate_skill_tool`), and decision C's two
  (`run_python_tool`, `claude_server_task_tool`). A test refuses a stale entry.
- Evidence:
  - `test_mutation_policy.py` 59 passed. Before the recategorization it was red on exactly
    the 47; a command re-filed `system` turns the net-reach test red.
  - Registry tests 719 passed.
  - Agents suite 24,542 passed. One failure is environmental: the dev Redis was down for
    `test_context_cleanup_on_reset`, which feeds `test_teardown_hygiene_guard`.
  - Ruff, Black and MyPy clean on the 42 application files; `semantic:check` 0 errors.
- Cold review (inline): one finding, corrected. The boot refusal did not say how to fix
  it; it now names both ways out.

## Lot 1 — one category door for the planner catalogue (Claude, 2026-11-30)

The decision is ADR-256's amendment 2026-11-30 (b); ADR-293 points to it.

### What the door changed, and what it found

- Both catalogue strategies seated a tool by `SmartCatalogueService._get_tool_category`, a
  substring guess on its name. Over the 343 default native tools it disagreed with the
  registry on 102 seats, 80 of them acting tools seated as utilities.
  `services/catalogue/categories.py::selection_category` now reads `get_tool_category`
  for a native tool (`readonly` → `search`, `system` → `utility`). The guess is removed.
  The « for each » rule reads `MUTATING_CATEGORIES`. An AST test refuses any call to
  `infer_tool_category*` outside the registry.
- Reading declarations made their errors decisive. The first corpus replay changed six
  unscored menus. Five `send` turns lost `send_email_to_me_tool`, declared `create`; the
  outcome proof compares the analyzer's operation to that category, so the e-mail that
  left read as a missing result; the same holds for `send_peer_message_tool`, measured
  both ways. Twenty reads (nineteen `get_lia_*` and `search_lia_peer_directory_tool`)
  declared `system`, the context tools' category, while 41 `get_lia_*` siblings
  declared `readonly`. The first measurement
  of those twenty was cut by a `tail -8`, and only the full rerun found all of them.
  All 22 now declare what they do. The three meeting reads that `system` used to keep
  out of the initiative now declare `initiative_eligible=False`.
- `assert_tool_category_completeness` refuses a native declaration that its name's
  convention contradicts (two data reads agree, `DATA_READ_CATEGORIES`). Its every-flag
  test found `send_peer_message_tool` (`create`), absent from the default catalogue,
  now `send`.
- Readers of the changed categories, each checked:
  - initiative: unchanged, through explicit `False`;
  - phone tools: 64 before and after; the twenty resolve to `setting`, which is no
    phone domain;
  - efficacy verifiers: the twenty count, like their siblings;
  - avatar activity: « reading » and « communicating »;
  - JEV and pure-read policy: policy-first, so unchanged;
  - `export_for_prompt_filtered`: no production caller.

### MCP: the announced invariant, broken then restored

The owner pointed out mid-lot that « no change for MCP » had been announced. The first
version broke it. An MCP manifest carries `declared_tool_category(annotations)` (`delete`
or `update` when the server declares a mutation, else `None`), and the door would have
seated it differently:

- a declared destructive tool would no longer have been a utility;
- an unknown verb would have become a search, through the `readonly` fallback;
- `add_`, `edit`, `apply`, `find` or `detail` after a multi-word server name would have
  read otherwise.

Only the unscored order and the « for each » rule read a seat, never the prompt text,
the confirmation gate or the validator's net. The historical reading is restored for a
third-party tool, written as a table and proven equal to `HEAD`'s verbatim function on
1,014 names. A test pins it, with that function frozen as the oracle, over every ordered
pair of the words it reacts to. A mutation that seats MCP tools by the door turns it red.
The coherence rule skips third-party tools explicitly, whatever the boot order. Seating
MCP tools by their server's declared mutation is left as an open decision.

Which tool is a third party? The code knew two marks: `mcp_origin` (the executor, the
dependency graph) and the `mcp_` prefix (lot B's policy guard, inlined at five places).
Measured: every MCP builder call stamps an origin, while an operator's alias
(`task_alias`, `aliases`) need not carry the prefix. One door, `is_third_party_tool`,
now accepts either mark, and the seat and both boot guards read it. Lot B's guard
would have judged an aliased MCP tool as native, and a test now covers that case. The
four inline prefix tests in files this lot does not touch are left as they were.

### The guard's own blind spot

`enable_every_catalogue_flag`, the « every flag » helper of four full-catalogue guards,
is a hand-written list. It missed six flags the registry reads (`interactive_page`,
`journals`, `mail_analysis`, `media`, `sms`, `workboard`), so the seven media tools
had never met such a guard; the replay corpus (`FLAGS` of the lot 6 probe) had. The list
now has all six. An AST test reads every `*_enabled` flag of the registry package and
refuses one the list lacks; dropping `media_enabled` turns it red. On the completed list,
both boot guards pass on 362 tools, and the « for each » figures are the ones above.

### Evidence

- Measured on the every-flag catalogue (362 tools):
  - the « for each » rule covered 113 tools and now covers 196, and none leaves;
  - the acting tools outside it are exactly the 15 declared exceptions;
  - no read is inside it.
- Lot 6 corpus (35 requests, scored and unscored), replayed on the final code against
  the pre-lot baseline. Three fields differ: the unscored panic tokens of T2, H16 and
  H24, at +103 each, because two context tools are swapped. No terminal or prerequisite
  tool is missing.
- Phone tools: 64 before and after. The table form of the historical reading equals
  `HEAD`'s verbatim function on 1,014 names. The outcome proof was measured both ways for
  both senders.
- Red first, or shown to discriminate by mutation:
  - `test_category_door.py`: the collection error before the module existed; the MCP
    invariant turns red when MCP tools are seated by the door;
  - `TestTheForEachRuleReadsTheDeclaredCategory`: red when `organize_emails_tool` reads
    as a utility;
  - the flag-completeness guard: red without `media_enabled`;
  - every coherence and third-party test carries its native counter-proof.
- Fast unit suite, first run (before the MCP correction): 66,844 passed, 2 failed, 17
  skipped, exit 201. Both failures are outside this lot:
  - `test_place_route_accounting[timeout]` fails alone too (3/3): the dev Redis is down
    and only `immich_redis` runs, the documented « Redis refused » timing trap;
  - `test_demo_instance_capability_coherence` passes alone: another session was editing
    `squid.conf`, the demo env files and that very test during the run.
- Gates on the snapshot after the MCP correction, all exit 0:
  - `lint:backend`: Ruff clean; Black left 10,061 files unchanged; MyPy clean on 4,854
    source files and on the 314 strict test files, `test_category_door.py` included;
  - ratchets: `lint:mypy-debt` 76/76, `lint:cycles` 22/22, `lint:cc` (231 functions at
    CC 15 or more, max 77, within baseline);
  - `lint:hygiene`: every check OK;
  - `test:markers`: 75,592 collected;
  - `semantic:check`: 9,547 fields, 0 errors;
  - `lint:docs:preview`: no living broken link or stale path.
- After the last edits (one third-party filter for both category checks, one refusal
  naming every problem): the lot's suites, 2,923 passed; `lint:cc` OK.
- Final snapshot, 19:07–19:42: `lint:backend`, `lint:cc`, `semantic:check` and
  `lint:docs:preview` exit 0. The fast unit suite reported all 66,863 results: 66,846
  passed, 2 failed, 15 skipped.
  - One failure is the Redis timing test above.
  - Worker gw2 died on « Windows fatal exception: access violation » inside PyYAML's
    pure-Python reader, while `test_pipeline_keep_lists_guard.py` parsed a rule file.
    That is the interpreter, not the code: the module passes alone, 5/5. xdist replaced
    the worker, and the remaining tests ran on gw8.
  - After the last result the session hung, controller and eight workers idle for over
    20 minutes, and it was stopped, so it has no exit code.
  - The host memory notes record the same signature on this machine today (segfaults,
    D: in EIO).

### Lot 1 cold review (inline)

Read again cold, file by file. Findings, all corrected before closing:

1. **MCP seats moved**, against the announced invariant. The owner found it, not this
   review; now restored and pinned.
2. **A truncated measurement.** A `tail -8` hid 13 of the 21 seat mismatches; the
   measurement was rerun in full.
3. **Test hygiene.** A test builder carried `# type: ignore`, which test code must not;
   it is now typed. The « for each » test imported another module's private helpers
   inside a function, shadowing its own; it moved into that module.
4. **Wrong figures and claims.**
   - The docstring's « 125 of 343 » measured another comparison; it is now the
     seat-level 102 (80 acting tools).
   - E06's docstring blamed production for what its own test double did.
   - « 362, every flag » mixed two flag sets.
   - The ADR said « twenty `get_lia_*` » (one is `search_lia_*`), and claimed the peer
     relay's missing proof before it was measured.
5. **The guards' own gaps.**
   - The guards' flag list missed six flags.
   - The registry read a third party by two marks.
   - Lot B's guard did not see an aliased MCP tool.
   - The undeclared-category check still relied on the boot order.
   - The boot refusal named one kind of problem per boot.
6. **Stale documentation.** SMART_SERVICES quoted stale token estimates, so it now points
   to the constant. Two guides taught `tool_category="list"`, a value the new rule would
   refuse at boot. SEMANTIC_INTENT_DETECTION's convention table was wrong (« details »,
   « read_file »).

Checked without finding a defect:

- **Wrong object.** The seats' names for an act are the registry's, so
  `MUTATING_CATEGORIES` applies to both.
- **Wrong branch.** Normal and panic, scored and unscored, all go through one function.
- **Another account.** No per-account state; a personal MCP tool is read by the same
  function.
- **Stale data.** No category is cached; each is computed per call.
- **Missing values.** A native tool with no category falls back to its convention, then
  to `readonly`; a third party without a mark is read as native.
- **Cost.** One map per filter, no I/O, no model call.
- **Every other reader of the changed categories** (listed above).

Limits:

- No real planner or router run, and the share of production turns that go unscored is
  unknown.
- Left untouched and recorded:
  - `export_for_prompt_filtered`, which has no production caller;
  - the `list`/`detail` keys of `V3_CATALOGUE_TOKEN_ESTIMATES`, which no seat produces;
  - `efficacy_runtime.py`, which retypes the two data-read categories;
  - four inline `mcp_` prefix tests outside this lot.
- Whether seats should read a server's declared mutation is left to the owner.

## Lot C — every native tool declares its category

Owner-requested follow-up to lot 1, completed before starting lot D. The proof
directory is `output/native-semantic-implementation-20261129/`; the existing
working files were copied there byte-for-byte before edits. No Git action and
no paid model/provider invocation were made. CRLF/LF forms are preserved.

- `lot-c-before.json` and `lot-c-after.json`: **362 native tools**, every flag
  from `enable_every_catalogue_flag` enabled and the registry installed globally.
  Name, effective category, seat, read-only verdict, initiative eligibility,
  mutation verdict and activity family compare with **0 field differences**.
- Exactly **78** missing declarations became explicit: 73 literal keywords in
  23 files, and five SMS operations in one typed table used by both generators.
  `lot-c-verify.py` proves the literal edits are those insertions alone.
- A native tool with no declaration is refused even when its name is conventional.
  Name inference remains only for third parties. A native `read` policy requires
  `search` or `readonly`, except `system` on `SYSTEM_TOOL_NAMES`. One refusal lists
  all missing and inconsistent declarations. The previous name-contradiction rule
  is removed. The startup call and its fatal failure propagation remain wired.
- Red first: category tests **22 failed, 78 passed**, exit 1; an additional
  policy-guard counterexample **1 failed, 100 deselected**, exit 1. First green:
  the category/policy/door suites **178 passed**, exit 0.
- Enlarged run: **1 failed, 948 passed, 4 teardown errors**, exit 1. Its source
  was the synthetic catalogue fixture's implicit categories, corrected by explicit
  typed declarations in the fixture and its writer callers. Replayed unchanged
  assertions: **950 passed**, exit 0 (`lot-c-corrected.result.json`).
- Mutation proofs: physically removing `get_events_tool`'s new category makes
  the all-flags boot test fail (**1 failed**, exit 1); bypassing the read rule gives
  **23 failed, 32 passed**, exit 1. Source bytes were restored; the category suite
  then passed **102/102**, exit 0 (`lot-c-restored-green.result.json`). Every native
  declaration also has a per-manifest removal counterexample in the suite.
- Initial diagnostic runs had tiktoken prefetch warnings because the default
  cache was unavailable. The enlarged and restored runs use the existing local
  `tiktoken` directory in the proof folder; no download or provider call is needed.

### Lot C cold review and decisions left to the owner

Separate inline review of every changed line/file, including both SMS generators,
MCP admin/personal exemptions, prefix-free aliases, feature flags, the startup
guard and all category readers. `lot-c-cold-review.md` records the checklist.
Corrections: the policy guard's remaining native inference; incomplete synthetic
fixtures; a missing peer-sender category pin; stale source/startup wording. The
review is by the implementer, not independent qualification. Global gates follow D.

The 78 descriptions and their individual review are recorded in
`lot-c-name-review.md`. Names/categories were not corrected. Decisions to consider:

- `remove_labels_tool`: `delete` removes associations from messages, not labels.
- `delete_email_tool`, `delete_mailbox_drafts_tool`: trash, not permanent erasure.
- `send_sms_tool`, `reply_sms_tool`: iPhone hand-off, not proof the SMS was sent.
- `get_hourly_forecast_tool`: longer windows are in three-hour blocks.
- `get_current_location_tool`: an explicitly dated/home fallback may be returned.

Search/readonly differences within weather are also preserved. A future sender
filed `create` no longer has a generic spelling guard: `send_email_to_me_tool`
and `send_peer_message_tool` are pinned explicitly with all flags enabled. MCP
without an actionable mutation annotation remains decision **2b**, outside scope.

### Lot C changed files

- `Taskfile.yml`
- `apps/api/src/domains/agents/calendar/_catalogue_parameters.py`
- `apps/api/src/domains/agents/calendar/calendars_manifest.py`
- `apps/api/src/domains/agents/calendar/catalogue_manifests.py`
- `apps/api/src/domains/agents/context/catalogue_manifests.py`
- `apps/api/src/domains/agents/drive/catalogue_manifests.py`
- `apps/api/src/domains/agents/emails/_mailbox_draft_parameters.py`
- `apps/api/src/domains/agents/emails/attachment_manifest.py`
- `apps/api/src/domains/agents/emails/catalogue_manifests.py`
- `apps/api/src/domains/agents/emails/get_emails_manifest.py`
- `apps/api/src/domains/agents/emails/label_manifests.py`
- `apps/api/src/domains/agents/emails/mailbox_drafts_manifests.py`
- `apps/api/src/domains/agents/emails/settings_catalogue_manifests.py`
- `apps/api/src/domains/agents/google_contacts/catalogue_manifests.py`
- `apps/api/src/domains/agents/google_contacts/group_manifests.py`
- `apps/api/src/domains/agents/health/catalogue_manifests.py`
- `apps/api/src/domains/agents/hue/catalogue_manifests.py`
- `apps/api/src/domains/agents/media/catalogue_manifests.py`
- `apps/api/src/domains/agents/media/watchlist_manifests.py`
- `apps/api/src/domains/agents/perplexity/catalogue_manifests.py`
- `apps/api/src/domains/agents/places/catalogue_manifests.py`
- `apps/api/src/domains/agents/query/catalogue_manifests.py`
- `apps/api/src/domains/agents/registry/catalogue.py`
- `apps/api/src/domains/agents/routes/catalogue_manifests.py`
- `apps/api/src/domains/agents/sms/catalogue_manifests.py`
- `apps/api/src/domains/agents/tasks/catalogue_manifests.py`
- `apps/api/src/domains/agents/weather/_catalogue_parameters.py`
- `apps/api/src/domains/agents/weather/catalogue_manifests.py`
- `apps/api/src/domains/agents/wikipedia/catalogue_manifests.py`
- `apps/api/src/infrastructure/startup/agents.py`
- `apps/api/tests/unit/domains/agents/registry/test_tool_category_completeness.py`
- `apps/api/tests/unit/domains/agents/semantic/test_request_semantic_contracts.py`
- `apps/api/tests/unit/domains/agents/services/catalogue/conftest.py`
- `apps/api/tests/unit/domains/agents/services/catalogue/test_category_door.py`
- `apps/api/tests/unit/domains/agents/services/catalogue/test_domain_coverage.py`
- `apps/api/tests/unit/domains/agents/services/catalogue/test_panic_filtering.py`
- `apps/api/tests/unit/domains/agents/services/catalogue/test_semantic_deps_protection.py`
- `apps/api/tests/unit/domains/agents/telephony/test_live_tools.py`

## Lot D — MCP: the server's declaration before the name

Started only after lot C's separate cold review. The proof directory remains
`output/native-semantic-implementation-20261129/`; every JSON result records the
exact command, working directory, timestamps, exit status and full log filename.

- `selection_category` reads a third party's declared category first. The real
  MCP builder derives only `delete`/`update` from actionable mutation hints. With
  no declaration, `_third_party_seat` stays unchanged, including prefix-free
  origin-marked aliases. Read-only claims never become declared read categories.
- `_declared_mutation_flag` first reads `available_manifest` from the turn, then
  keeps the global lookup when the turn offers no declaration. Personal MCP tools
  absent globally therefore reach the mutation net. Neither classification nor
  the global fallback offers or authorizes an unavailable capability.
- Red before source changes: **9 failed, 99 passed**, exit 1 (`lot-d-red`).
  Green: **108 passed**, exit 0 (`lot-d-green`). Real builder used for admin/user,
  prefixed/alias, destructive/modifying, absent/empty/read-only hints. Explicit
  tests retain the global mutation when the turn has no declaration.
- Mutation proofs: removing the turn lookup gives **5 failed, 70 passed**, exit 1
  (`lot-d-turn-lookup-mutant`); reinstating name-first seating gives **4 failed,
  15 passed**, exit 1 (`lot-d-seat-mutant`). Both source files restored byte-for-byte.
- `lot-d-before.json` / `lot-d-after.json`: **96 cases**, **40 changed rows**;
  full list in `lot-d-differences.json`. Forty seats follow their declared act,
  **12 personal mutation verdicts change false to true**, zero true to false.
  All **48** cases without actionable mutation hints stay identical; eight
  annotated cases already occupied the declared seat. A change between two act
  kinds is not an ordinal severity claim; the mutation safety net never weakens.
- `lot-d-selection-replay.json` compared recursively with the pre-existing
  `lot6-selection-final.json`: **0 differences**, all **35 requests**, scored and
  unscored normal/panic menus, including order and token counts. Probe exit 0;
  `lot-d-selection-differences.json` is the complete empty difference list.

### Lot D cold review and limits

`lot-d-cold-review.md` records the separate exhaustive inline review of every
changed file/line: request ownership, fallback, admin/personal MCP, aliases,
annotations, flags, test state restoration, single-reader AST guard and unchanged
selection mechanics. The final cross-lot pass narrowed the new read-rule helper's
inherited `Iterable[Any]` annotation to `Iterable[object]` without behavior change.
Documentation corrections cover native examples, always-declare checklist,
server declaration priority and the explicit limits of the global fallback.

No live model/server call, Git action or new test module. The review is by the
implementer, not independent evidence. Names, category values and unannotated MCP
decision **2b** remain unchanged. The generic sender-versus-creation name guard
is gone; the two known senders remain pinned as described under C.

The requested `lint:backend` task hardcodes whole-tree Ruff/Black. To honor the
owner's explicit touched-files restriction, `lot-cd-lint.Taskfile.yml` copies
the task and narrows only those two checks to changed Python files; full source
MyPy and the entire `TYPED_TESTS` list are retained. The repository Taskfile is
not weakened. Fresh shared gate results are recorded below after the frozen run.

### Lot D changed files

- `apps/api/src/domains/agents/services/catalogue/categories.py`
- `apps/api/src/domains/agents/orchestration/plan_predicates.py`
- `apps/api/tests/unit/domains/agents/services/catalogue/test_category_door.py`
- `apps/api/tests/unit/domains/agents/orchestration/test_tool_mutation_classification.py`
- `Taskfile.yml`
- `docs/architecture/ADR-256-React-Budget-Conservation-And-Declared-Tool-Safety.md`
- `docs/architecture/ADR-293-React-Tools-Bound-By-Relevance.md`
- `docs/technical/SMART_SERVICES.md`
- `docs/technical/MCP_INTEGRATION.md`
- `docs/technical/SEMANTIC_INTENT_DETECTION.md`
- `docs/technical/AGENT_MANIFEST.md`
- `docs/guides/GUIDE_AGENT_CREATION.md`
- `docs/superpowers/plans/2026-11-29-native-semantic-implementation.md`

### Cross-lot qualification: consumer fixture correction

The requested enlarged run (`lot-cd-targeted`) ended **22 failed, 3950 passed**,
exit 1, with no warning summary. Two fixture defects explain all 22 failures:

- `telephony/test_live_tools.py`: the synthetic native catalogue had no category
  on its search tools. Its manifest now requires a `ToolCategory`; each caller
  states the category, including non-search reads. Its pipeline-only query fixture
  declares `readonly`, preserving the independent mode-exclusion counterexample.
- `semantic/test_request_semantic_contracts.py`: its MCP fixture gave prefix-free
  aliases no `mcp_origin`. It now stamps `user` and the domain's server key, so an
  unannotated alias stays third-party and retains its historical name behavior.
  No read-only server hint was promoted to a category declaration.

The assertions and production boundaries are unchanged. The two whole modules
then passed **57 tests**, exit 0 (`lot-cd-consumer-fixtures`); the sole Black
formatting correction wrapped three newly extended expressions. A separate
review of every added/changed line verified explicit native categories, MCP
identity, mode filtering and unchanged expected tool lists. These two fixture
files are included in lot C's file list. The repeated enlarged run and all
shared gates follow on the refreshed frozen snapshot; no file was edited while
the preceding run was active.

### Full qualification and owner-approved size correction

The repeated targeted suite passed **3972 tests**, exit 0. The scoped backend
lint (Ruff/Black on 37 changed Python files, cold-cache MyPy over all 4854 source
files and all 316 typed-test paths) and every requested static task passed:
`lint:mypy-debt`, `lint:cycles`, `lint:cc`, `lint:hygiene`, `test:markers`,
`semantic:check`, `lint:docs:preview`. Exact argv, status and complete logs are
preserved in each `lot-cd-*.result.json`. The display wrapper alone encountered
a Windows stdout encoding error after recording the backend task's exit 0;
its stdout is now explicitly UTF-8, verified separately. No checker failed there.

The first full `task test:backend:unit:fast` ended **32 failed, 66845 passed,
105 skipped**, pytest exit 1 / Task exit 201 (`lot-cd-unit-fast`). Full failure
blocks and all 32 node IDs are retained in `lot-cd-unit-fast-diagnostics.json`
and `lot-cd-unit-fast-failure-blocks.txt`. No resource-warning summary or Python
access violation was emitted. The observed groups are:

- 19 MSYS subprocess refusals (`NtCreateDirectoryObject`, `0xC0000022`), across
  hook, shallow-clone, effective-worker and demo-compose fixtures;
- 2 skill executor failures with `WinError 1920`;
- 3 Git-attribute/list failures saying `missing config value GIT_CONFIG_VALUE_0`;
- 4 temporary-repository index-discovery failures (returned `None`);
- 1 Windows junction-creation failure;
- 1 index-based documentation failure for the three concurrent debug-panel
  planning/evidence documents, all visible to the successful preview;
- 1 known Places/Routes timeout case (`gate_commits` was `[0]`, expected `[0, 2]`);
- 1 size-guard failure caused by the new native declarations in three files.

The last failure belongs to this task: Calendar went from **600 to 604** logical
SLOC, mailbox drafts **600 to 607**, weather **596 to 601**. No cap, exclusion or
baseline was raised. Because the owner had explicitly requested keyword-only
edits, a concrete extraction patch was prepared in `lot-cd-size-proposal.diff`
and approved in chat: **“Appliquer les trois extractions et revalider”**.

Applied exactly that correction: the shared calendar selector, the two mailbox
draft parameter constructors, and the shared weather location parameter move to
three small internal modules. Every ToolManifest call is AST-identical to the
pre-extraction implementation; field values, names and caller names are retained.
The parent files now measure **598 / 590 / 577 SLOC**, the new modules **8 / 20 /
27**. The unchanged size suite passes **9 tests**, exit 0 (`lot-cd-size-guard`).
All 46 previously changed file hashes were checked against the frozen snapshot
before applying; the original LF/CRLF forms are preserved.

A separate cold pass reviewed the six-file extraction diff: no new registry,
loop, caller, mutable request state, dependency cycle or behavior was introduced.
The imports point at the same registry schema types; every moved expression and
function body was retained. The final suite and static gates are replayed below
on this approved snapshot. Three new source modules must be indexed by the owner;
no new test module was created. Git was not operated on the working repository;
the requested guard suite itself exercises Git in disposable test repositories.


### Final qualification after the approved extractions

The approved final implementation is qualified by the current targeted and
static checks; **the full unit gate is NOT green**. Every exact argv, working
directory, exit status, duration and complete log is in the ignored proof folder's
`lot-cd-verification.json` and `lot-cd-report.md`. The latter contains the complete
per-lot file lists and all 40 MCP changes, not a sampled list.

- Native final snapshot after extraction: **362 tools, 0 undeclared, 0 differences**
  across all seven fields against the original C snapshot. The final replay of
  all **35** native selection scenarios also has **0 differences**.
- Final enlarged targeted suite: **3994 passed**, exit 0. This includes the
  mailbox-draft manifest contracts and all **9** size-guard tests. No warning
  summary or post-summary resource error was emitted.
- Scoped `lint:backend`: exit 0; Ruff/Black over **40** changed Python files,
  a new MyPy cache over **4857** source files and **316** typed-test paths.
  The scratch Taskfile changes only Ruff/Black scope, as explicitly requested;
  it retains the source MyPy command and the complete typed-test list.
- `task lint:mypy-debt`, `lint:cycles`, `lint:cc`, `lint:hygiene`, `test:markers`,
  `semantic:check`, and `lint:docs:preview`: all exit 0. Respectively: **76**
  exemption pairs; **22** cycles; **231** functions at CC >= 15 (baseline 232,
  maximum 77); eight hygiene checks and no missing World docstring; **75697**
  collected tests, **49** intentional out-of-PR cases, two POSIX-only modules
  skipped; **9547** semantic fields, **5695** debt, zero errors; zero living
  documentation findings, **118** quoted facts, four exemptions, zero drift.
  Historical documentation still reports eight broken links and 504 stale code
  paths; roadmap documents report 24 stale paths. These are not new gate failures.
- Final `task test:backend:unit:fast`: **34 failed, 66843 passed, 105 skipped**,
  pytest exit 1 / Task exit 201, 599.64 seconds in pytest (617.631 seconds including
  its launcher). One **Windows fatal exception: access violation** occurred in
  pytest's collection code; xdist replaced worker `gw2` and completed the run.
  There was no resource-warning summary or post-summary Python exception.
  The global size guard now passes. All **49** qualified file hashes stayed
  unchanged throughout the run; original LF/CRLF forms are preserved.

All 34 full-suite failures and their complete diagnostic blocks are retained in
`lot-cd-final-unit-fast-diagnostics.json` and the matching `-failure-blocks.txt`:

- **19** MSYS subprocess refusals (`NtCreateDirectoryObject`, `0xC0000022`);
- **2** script executor refusals (`WinError 1920`);
- **5** Git discovery/attribute subprocess errors (`GIT_CONFIG_VALUE_0` missing);
- **6** discovery anomalies: four temporary-repository index reads returning
  `None`, one empty reasoning-pattern census, and one private runbook falsely
  treated as an orphan after disk fallback. The latter two readers do not retain
  the underlying Git error, so their exact subprocess cause is not established;
- **1** Windows junction-creation failure;
- **1** known Places/Routes timeout case: `[0]` versus `[0, 2]` gate commits.
  Its captured trace explicitly shows Redis refusing `127.0.0.1:6379` (10061).

Compared with the first full run, the size failure and the index-only broken-link
failure are absent, while four discovery checks fail additionally. A fresh-process
diagnostic covering those four checks and one sibling passes **5 tests**, exit 0,
without a code or environment workaround (`lot-cd-final-discovery-diagnostic`).
That diagnostic does not replace the failed global gate. No private runbook was
linked or published to appease a failed index reader, and no unrelated guard was
weakened. The initial broken-link result concerned the three concurrent debug-panel
documents; its absence in the final run is not claimed as a fix by this work.

Cold-review follow-up: every line of the six-file extraction was checked against
the approved patch; the final imports pass the cycle/type/semantic gates. The
native and MCP behaviors measured for C/D remain those recorded above. The review
is a separate pass by the implementer, not independent review or live-provider
qualification. Misleading names, the generic send-versus-create class and the
unannotated MCP decision **2b** remain owner decisions; none was silently changed.

Only three new source modules require indexing by the owner (no new test module):

- `apps/api/src/domains/agents/calendar/_catalogue_parameters.py`
- `apps/api/src/domains/agents/emails/_mailbox_draft_parameters.py`
- `apps/api/src/domains/agents/weather/_catalogue_parameters.py`

The proof scripts, snapshots, complete logs and report remain under ignored
`output/native-semantic-implementation-20261129/`; the creation inventory is
`lot-cd-created-files.json`. No Git mutation was made on the working repository,
and no paid provider/model call was made. Required tests themselves use disposable
Git repositories and read the working repository's index. Final documentation
closeout is checked separately by `lot-cd-docs-closeout.result.json`.

## Three remaining owner decisions — implementation, 2026-11-30

The owner authorized truthful naming/contracts, communication regression protection and
MCP decision 2b, preserving all existing MCP authority and forbidding Git operations.
Implementation and verification are recorded in
`output/semantic-decisions-20261130/progress.md` with byte snapshots and exact command logs.
The final contract is ADR-256 amendment (d), ADR-255's 2b amendment and ADR-368's unknown
effects amendment. This section does not claim that global qualification passed; final
counts and limitations are recorded in the final qualification below.


Independent review (2026-11-30) identified and the implementation addresses: the remaining
trash-retention promise in the draft schema; unknown-effect validation exemptions; realistic
self-mail/peer queue receipts; and automatic `read_me` calls outside the normal tool gate.
The last correction preserves handshake/stored guidance and makes the tool available in both
engines, under the existing owner choices. The resulting snapshot is qualified below.

Known pre-existing limit, outside these three decisions: an interactive HITL question stores
the tool name and arguments; resuming after a catalogue refresh may resolve a newly built
adapter. This lot does not bind that old question to a declaration fingerprint. The strengthened
check concerns a personal adapter built from a stale snapshot and the binding of standing
`never` choices, not arbitrary catalogue changes across every HITL wait. MCP widgets' own
authenticated proxy routes are also outside the two agent engines' confirmation guarantee.


### Final qualification of the three decisions

The affected behavioral suite passes **8707 tests**, with one existing skip for the
unregistered `edit_confirmation` interaction. A final complement covering dedicated-agent
confirmation, pending drafts and derived public counts passes **24 tests**. The unchanged
assertions still check real calls, queued questions, ledger admission, cache invalidation
and recovery refusal; fixtures now carry the permission the registration actually resolves.
The four new or substantially revised boundary modules pass strict MyPy. Independent
in-memory mutants changing each direct sender from `send` to `create` make the expected
behavioral assertions fail. No production file is mutated by those probes.

Full-suite results are deliberately kept separate:

- `task test:frontend`: **25451 passed, 1 failed**. The failure is the existing tracked-import
  guard: `MediaCard.tsx` imports `MediaCardItems`, which exists locally but was absent from
  the index at measurement. Neither file belongs to this lot. A jsdom navigation warning
  was emitted. No Git operation was used to change the index.
- `task test:backend:unit:fast`: **67107 passed, 44 failed, 105 skipped**, Task exit 201.
  Fifteen failures were outdated MCP fixture assumptions; one exposed the derived-count
  updates required by removal of the automatic-reference metric and dashboard panel.
  These sixteen are addressed and pass in the final scoped replays above. The full gate
  was not reclassified as green from those replays.
- The other 28 failures comprise 19 Windows/MSYS process refusals, two script-executor
  `WinError 1920` refusals, one junction-creation failure, five repository-discovery
  failures and one Places/Routes timeout involving Redis. A fresh diagnostic passes the
  five discovery cases and a sibling, without changing code or environment configuration;
  the unrelated route timeout still fails (one failed, six passed). This does not replace
  the failed full gate.
- `task lint` stops on two index-only documentation links from concurrent debug-panel and
  media-card work. The documentation preview passes. Backend and frontend static gates,
  i18n, lockfiles, CI parity, observability, cycles, complexity, MyPy debt, hygiene,
  semantic annotations, marker coverage, dependencies and wake-word contracts pass as
  separately recorded commands. No baseline, threshold or exclusion was relaxed.

The reference counter/panel removal is reflected by the canonical derived-count writer
on every affected public surface; `AGENTS.md` is regenerated from `CLAUDE.md`.
An intermediate node-only run accidentally retained the global coverage gate: its 1471
tests passed, but its command failed on the whole-backend coverage threshold. The final
affected suite uses the fast gate's explicit `--no-cov`; that intermediate result is
retained and is not presented as a successful coverage qualification.

Exact commands, exit codes, durations, complete logs, before-byte snapshots, the review
diff and the final caveats are retained in `output/semantic-decisions-20261130/report.md`
and the adjacent JSON records. Documentation closeout has its own recorded checks. No
paid provider/model call, real MCP action, database migration or Git-state mutation was
performed on the working repository. The gates themselves read the index and exercise
Git only in disposable test repositories. This is local qualification of this lot,
with the pre-existing HITL catalogue-refresh limitation stated above; it is not a
claim of a green full repository, live-provider qualification or complete backend coverage.
