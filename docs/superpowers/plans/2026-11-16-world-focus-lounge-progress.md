# Focus implementation ledger

Plan: `docs/superpowers/plans/2026-11-16-world-focus-lounge.md`.

The owner authorized implementation with “si tu es prêt, alors GO !” after the
critical review. Implementation started on 2026-11-16. D01–D11 remain unchanged.

## Execution constraints

- Inline only, no subagents and no Git operations, including indirect discovery.
- Preserve concurrent files. Capture filesystem hashes/preimages before edits.
- Use disposable SQL/Redis targets; do not migrate, reset or reuse development,
  release or production databases for tests. No paid provider probe yet.
- Ruling: the execution skill's Git/worktree/reviewer helpers do not apply under
  the owner's explicit restrictions. Keep this filesystem ledger and review inline.
- Ruling: full lint/unit tasks containing Git-backed audit tests cannot be run
  verbatim under this restriction. Record the actual permitted checks and gaps;
  never describe a narrower run as the complete CI gate.

## Current status — 2026-11-17

The unified-history correction was published locally after hash verification of
all 34 changed code/test/locale paths. Its complete frontend gate passes
22,455 tests in 1,608 files and its browser matrix passes 27 journeys. The owner's
subsequent pause/resume and presentation clarifications are now implemented in
the isolated snapshot. Their final local gates pass: 22,456 frontend tests and
33 browser journeys across Chromium, Firefox and WebKit. The owner then
explicitly authorized the local migration. Revision `0b6a17f2c4d8` is applied and
all 30 reviewed files are published with verified hashes and no concurrent
conflict. The live API exposes pause/resume and the Focus page answers HTTP 200.
The final dated entry below records publication checks and the unrelated global
schema drift; the earlier approval-pending entries are historical. The owner
subsequently authorized its correction: reconciliation revision `c7d29e4a6b81`
is now applied locally, and the global Alembic check passes (see closeout below).

The owner's subsequent spent/planned-duration request is now also published
locally (24 reviewed files, hashes verified). Its targeted, SQL and browser
checks pass, as does the final complete frontend coverage gate: **22,460 tests
in 1,609 files**, with every unchanged threshold met. The dated duration entry
below records its evidence and limits. The pause/resume migration above remains
applied, with no additional migration required for duration metadata.

The earlier 22,445-test frontend and 21-journey browser results describe the
previous UX and remain historical evidence. The owner authorized Docker
Desktop recovery: all 19 development services are running again, and both the
Focus web page and `/auth/features` answer HTTP 200. The local runtime block is
resolved; see the recovery entry below.
The native development API is serving `/api/v1/auth/features` with
HTTP 200. No Git command, subagent, paid provider call or pilot activation was
used. The dated entries below preserve earlier failures and intermediate states;
the final verification entry is authoritative for the completed local checks.

B0–B5 implementation and the automated portion of B6 are present. This does not
close B6 release qualification: actual provider billing/cancellation, physical
phones and assistive technologies, numeric calibration and the pilot remain
unperformed. The default capability switches remain off.

## Pre-flight and dependencies

| Producer → consumer | Contract / disposition |
|---|---|
| B1 → B2 | Current/history and retained-record access; UI cannot assume only an active interval. |
| B1 → B3/B4 | Native policy revisions and short SQL ownership; fresh booleans alone are insufficient. |
| B3 → B4 | Fail-closed peer/source revocation; callbacks inherit existing transaction order. |
| B4a → B4b | Native usage-batch idempotency before enabling paid coaching. |
| B2/B3/B4 → B5 | One private workspace and authoritative purpose/availability contracts. |
| B1–B5 → B6 | Actual SQL, wire, browser and device evidence, not documentation-only acceptance. |

## Initial progress (historical)

- B0: source inventory in progress. At the starting snapshot, native settings
  had no revision and the central writer did not serialize absent keys. Peer
  removal still differs from blocking. Docker is available through its named pipe
  outside the sandbox. Existing development/release containers are not owned by
  this work and will not be used as disposable fixtures.
- B1: native setting revision prerequisite implemented locally. Positive SQL
  revisions, an absent-key transaction fence and the existing audited writer
  now serialize value transitions; an unchanged value preserves the revision.
  Migration `a7d43e9b6c12` follows the filesystem-discovered single head
  `6a1f3c9e2b7d`. No existing database was migrated.
- B1 interval/model/API/export/account lifecycle and B2–B6 remain pending.
  No Focus route, UI, paid offer or FOC acceptance criterion is qualified yet.

Ruling: direct setting writes in demonstrator/reference provisioning concern
initial non-capability defaults and seed markers, not capability transitions.
They retain their existing meaning and receive the column's initial revision.
The native administrative writer is the capability-transition owner. A future
capability writer must use the same key fence and revision contract.

## Verification

Results are appended as each behavioral change is exercised. Baseline preimages
are task-owned under `.tmp/focus-implementation-20261116/`.

- RED: the new off/on unit scenarios failed twice against the starting writer
  (no initial revision; unchanged revision after a changed value); one no-op
  preservation scenario already passed.
- GREEN: `python -m pytest tests/unit/domains/system_settings/ -q --no-cov
  -p no:cacheprovider -o faulthandler_timeout=45`: exit 0, 53 passed.
- Real SQL: `TEST_REDIS_URL=redis://127.0.0.1:16403/15 LIA_REQUIRE_DB=1
  python -m pytest tests/integration/domains/system_settings/test_revision_fence.py
  -q --no-cov -p no:cacheprovider -o faulthandler_timeout=90`: exit 0, 4 passed;
  disposable PostgreSQL Testcontainers. Concurrent first inserts, absent/present
  key lock conflicts, rollback and persisted off/on are exercised.
- Regression: `python -m pytest tests/unit/domains/system_settings
  tests/unit/domains/feature_switches tests/unit/infrastructure/provisioning
  --no-cov -p no:cacheprovider -n 4 --dist loadscope -o faulthandler_timeout=90`:
  exit 0, 423 passed. This is the selected native suite, not the entire backend.
- Migration: a fresh PostgreSQL Testcontainers instance ran `alembic upgrade
  head`, explicit `downgrade 6a1f3c9e2b7d`, `upgrade head`, native
  `structural_diffs` and `alembic check`: exit 0, one head and no drift.
  This reproduces the native replay gate's operations on a separate container,
  without using its default development-container wrapper.
- `python -m ruff check src/`: exit 0. Full non-incremental `python -m mypy src
  --no-incremental`: exit 0, 4,297 source files. Targeted MyPy also checks both
  new test modules; the reduced target reported only unused configuration sections.
- Black formatted the touched production/test files; targeted Ruff passed.
- `BLACK_NUM_WORKERS=1 task lint:backend`: exit 0. Ruff over source/tests,
  Black over 8,940 files, MyPy over 4,297 source files and the native strict
  selection of 140 test/helper files all pass. This task's commands contain no
  Git execution; filenames referring to Git are only parsed by the type checker.
- The initial sandboxed asynchronous test/formatter launches stalled and were
  interrupted. The same commands completed outside that restriction. No test
  assertion or production behavior was weakened to accommodate the environment.
- Filesystem documentation parsers report no broken local link or stale code
  path in the five updated plan/handoff/native-reference documents. The final
  filesystem migration graph still has one head, `a7d43e9b6c12`.
- Testcontainers closed their own PostgreSQL instances. The dedicated Redis
  was stopped after matching its exact creation ID and task label; no task-owned
  container remains. Existing development/release containers were untouched.

## Continuous implementation — 2026-11-16, B1 in progress

The owner asked to continue through B0–B6 without a checkpoint at each batch.
Work continues inline, without subagents or Git operations.

- RED: eight deterministic policy tests failed because the Focus domain did not
  exist. Added a pure UTC state machine distinguishing preparation, explicit start,
  deadline, personal finish/stop and abandonment, with frozen retention.
- Added private encrypted interval/copy models, command receipts, an expiring
  resource-bound creation grant, owner SQL fences, native capability declarations,
  explicit commands and an always-mounted detached-auth API. New capabilities
  default off. These changes are under verification and not yet qualified.
- Added real-SQL scenarios for concurrent preparations, lost acknowledgment,
  changed-payload replay, guessed identifiers, expiry and saved-copy independence.
- Export, lifecycle, cleanup, shared rhythm, native paid accounting, frontend and
  cross-surface qualification remain in the same ongoing implementation scope.

### Fresh intermediate evidence

- Deterministic policy: 8 tests passed (`policy-green.log`).
- Private/shared SQL: 6 tests passed on disposable PostgreSQL (`shared-sql.log`),
  including independent start/deadline, invitation visibility, host leave and
  rollback/commit of pair withdrawal. This is not yet the full race matrix.
- Native accounting RED: lost commit acknowledgment duplicated usage, and an
  externally rolled-back transaction had already cleared the tracker (2 failed).
- Added a native stable usage-batch envelope, durable acceptance, atomic ledger
  receipt and replay-only recovery. The 2 new SQL cases plus the native concurrent
  commit/exit case pass (3 passed, `usage-green.log`). Incremental/multimodal,
  restart, concurrent recovery and full native regressions still require checks.
- No paid Focus route is offered yet. No frontend, live device or provider
  qualification has been claimed. The dedicated test Redis is task-owned;
  PostgreSQL tests use disposable Testcontainers.

### Continuing implementation: B2/B4b/B5

- Added operational `FocusExecution` ownership independently of erasable attempt
  payloads, explicit reservation/dispatch/publication fences, source withdrawal,
  policy revision checks and cross-worker cancellation polling. Shutdown joins
  owned invocations and finalizers before closing their database/client owners.
- Added one `focus_coach` native slot and versioned prompt, single-attempt raw
  invocation, a frozen configuration/tariff, native usage batches and a USER
  decision with readback. Provider-side behavior remains unqualified.
- Added the shared native/World workspace, personal words and saved copies,
  invitation consent, independent starts, selected-context paid consent and
  explicit proposal copying. Private state has no persistent browser storage.
  Existing sound rendering is reused with the native audio priority owners.
- Added complete Focus wording in the six locales. Capabilities remain opt-in;
  retained records keep a permanent navigation entry.
- The first new SQL attempt suite stopped at collection because its test imported
  the setting writer from the wrong module. Corrected to the native administrative
  service, including its audit context. No test result is inferred from that run.
- The first new targeted MyPy run reported a missing native factory literal for
  `focus_coach`; the slot now extends that same native vocabulary.

## Work still under qualification

Complete migration replay, the source/purge/export and accounting race matrix,
operator recovery, bounded cleanup, browser identity/offline/clock scenarios and
the relevant native static/regression gates. Current files are implementation in
progress, not a completed B0–B6 or a pilot authorization. Physical devices, assistive
technology and actual provider billing require distinct evidence.

### Native boot incident and ongoing verification

The reported `useAuthFeatures` failure came from a native boot completeness
assertion: Focus incorrectly declared the consultation domain as `workboard`.
The native register's canonical domain is `ticket`. Corrected the declaration;
42 native label tests pass (`focus-boot-labels.log`), the development API reload
completed, and HTTPS `/api/v1/auth/features` returned HTTP 200. No container
restart, development migration or frontend error suppression was performed.

The first broader accounting/Focus SQL run passed 12 cases and failed one new
assertion: native account statistics keep Google/image costs in separate columns,
while `total_cost_eur` holds model and speech costs. The oracle now checks each
native column and the native `billed_cost_eur` aggregate; production accounting
was not changed to satisfy an incorrect test expectation.

Cancellation now erases both selected context and proposal and invalidates ready
exports. The joined finalizer also owns the revocation watcher, so a second
cancellation cannot abandon that join. Retained usage reads recognize a native
batch recovered after a pending close. These changes are being tested.

### 2026-11-16 — isolated backend qualification and owner UX correction

The second reported `useAuthFeatures` failure occurred during repeated development
reloads caused by this task's source writes (21:39–21:42 UTC), not in the logger.
The last observed restart completed at 21:42:19 UTC and `/auth/features` returned
HTTPS 200. To avoid repeating that interruption, remaining backend work is in
`.tmp/focus-stage-20261116`; its baseline SHA256 inventory protects concurrent
workspace changes before one consolidated publication. No development database
migration, container restart, Git operation or subagent is part of this work.

Fresh intermediate evidence (logs in `.tmp/focus-implementation-20261116`):

- Native xdist regression selection: **3,005 passed, 1 skipped**, covering chat,
  Focus, account export, usage limits, system settings, capabilities and native
  LLM infrastructure. One test which invokes `git grep` was explicitly excluded;
  the skip is the existing POSIX permissions case on Windows (`native-fast2.log`).
- Real PostgreSQL accounting and Focus: **22 passed** (`accounting-focus-sql5.log`),
  including exact history pagination and stale shared-consent retirement. A new
  race reproduced lost concurrent model/STT account statistics; the shared native
  writer now uses atomic SQL UPSERTs, including cycle rollover and delayed usage.
- Full disposable migration replay: upgrade head, downgrade to the pre-Focus
  revision, upgrade head, `alembic check` and structural comparison passed
  (`migration-replay-all3.log`). Existing development data was not migrated.
- Frontend full unit run: **22,431 passed, 2 failed, 1 worker error**; this is NOT a
  green gate. Fixed the missing Workboard offer guard and updated the navigation
  contract. The new focused selection passes **25 tests** (`focus-regressions4.log`).
- The initial three browser journeys passed on Chromium, Firefox and WebKit.
  After the UX rewrite, **11 of 12** passed; the first Chromium closing journey
  used an obsolete English button label. The label and test now agree; a fresh
  full run remains required. No physical-device or assistive-technology result
  is implied by these checks.

The owner rejected the first interface as inconsistent with LIA and unclear.
The new interface uses native SectionHeader/Card/Input/Textarea/Button/Tabs and
GlyphSelect components. Preparation, work and recap are separate visible stages;
recap fields are absent while working, history/saved copies have their own views,
and sharing is an optional disclosure. Each AI entry explains its concrete role
(first step, obstacle, next steps), with explicit selected context and paid consent.
All six languages are updated. Desktop and narrow-layout captures were inspected.

The review also exposed two substantive gaps, now being corrected and tested:
keeping a recap must atomically copy the currently typed words, and the initiating
HTTP request must own coaching through disconnect/cancellation rather than
silently launching background model work. Coaching now has an independent client
lifetime so timer completion is never blocked by a model wait, a published native
slot HTTP budget, and GET-only recovery of an uncertain paid submission. The
request ownership/cancellation unit suite passes **18 tests** (`focus-unit7.log`).
These backend corrections are still in the isolated copy and not yet published.

Qualification continues. Actual provider billing/cancellation probes, physical
phones/screen readers and an enabled pilot remain separate, unperformed evidence.

### 2026-11-17 — owner-requested coherence corrections

The latest owner feedback supersedes the previous UI proposal. Implemented:

- A fresh session landing with one preparation button; no automatic selection of
  completed work. Cancel an unsaved draft locally or cancel a saved preparation
  through its revisioned command. Edit task/duration before Start; preserve a
  running deadline. No preparation, resume or edit implicitly calls a model.
- History resumes from the next step into a new editable preparation. A separate
  View recap recovers an unkept terminal session after reloading. Saved recaps
  show their timestamp and next step, with the same next-step preparation flow.
- Deletion occurs only in History, with native confirmation and atomic removal
  of both the session and its saved recap. The saved-only row path also removes
  its source interval if that interval is outside the current history page.
- Removed the extra paid-consent checkbox, privacy/deletion section and completed
  proposal history. The explicit Ask LIA click remains the server's consent.
  Adopting a suggested next step preserves the person's recap. Only pending
  requests retain cancellation controls; native accounting remains unchanged.
- Fixed the ticket picker at its actual cause: `/workboard` was not the board
  list route. Picker and native board now share `WORKBOARD_TICKETS_PATH` for
  `/workboard/tickets`. All six locale files carry the new wording.

The architecture review found two new import cycles. Focus export invalidation
now uses the existing `AccountExportGateway` port; native usage recovery belongs
to the infrastructure scheduler composing chat and conversations. No coupling
baseline was increased. Shared interval/publication authority is read through
one predicate. The strict AST complexity measurement for Focus now reports no
function at or above the forbidden threshold (`focus-backend-cc-final.log`).

Fresh checks on the isolated backend snapshot:

- `pytest tests/integration/domains/focus
  tests/integration/domains/chat/test_usage_batch_replay.py
  tests/integration/domains/chat/test_cycle_reset.py tests/unit/domains/focus
  --no-cov -p no:cacheprovider -q -o faulthandler_timeout=45`: exit 0,
  **52 passed**, real disposable PostgreSQL and task-owned Redis
  (`backend-sql-final.log`). Includes duration/cancel, both combined deletion
  doors, native ledger replay, pre-entry cancellation and joined transport closure.
- Native xdist selection, same seven subsystem roots listed in the earlier
  entry, excluding the Git-invoking name-pattern test: exit 0, **3,007 passed,
  1 skipped**, the existing Windows/POSIX permissions skip (`native-fast-final2.log`).
- `task lint:backend`: exit 0; Ruff, Black, source MyPy and native strict helper
  selection passed (`backend-lint-final3.log`).
- Focus hooks and solid-surface icon guard: exit 0, **10 passed**; clean
  non-incremental TypeScript and targeted ESLint passed (`frontend-targeted12.log`,
  `tsc12.log`, `frontend-eslint-final.log`).

The first expanded three-browser run passed 20 journeys and failed one WebKit
journey when Firebase's unsupported-browser rejection opened the Next dev overlay.
The proof server had inherited local Firebase configuration. Qualification now
uses an isolated Docker server with external-provider configuration blank, the
same controlled API fixtures and unchanged transport guard. No assertion is
weakened and no Firebase production fix or qualification is claimed here.

Final browser/coverage, filesystem documentation checks and consolidated backend
publication are still being completed. The earlier sequential run overlapped a
source move and emitted a coverage warning; it is superseded only by a clean
fresh run. Local implementation is not authorization to enable a pilot.

### 2026-11-17 — consolidated verification and local runtime

The 34 reviewed backend/catalogue paths were published at
`2026-11-16T23:27:53Z`, preserving their preimages and rejecting any concurrent
destination change. A subsequent SHA-256 comparison found no mismatch.
`publication.json` and the logs named below are under
`.tmp/focus-implementation-20261116/`. This publication is a local filesystem
operation, not a deployment or a Git operation.

- The native HTTP journey uses an actual session cookie, disposable PostgreSQL
  and the task-owned Redis database 15. Authentication refusal, native ticket
  selection, preparation/edit/start/finish/save, timestamp and next-step reads,
  and combined deletion with capabilities off pass: **1 passed**, exit 0
  (`http-journey.log`). Focus test helpers pass strict MyPy: **9 files**, exit 0
  (`focus-test-types-final2.log`). These supplement the 52 SQL/unit tests above.
- The seven-root native regression selection was rerun with an explicit
  `TEST_REDIS_URL=redis://127.0.0.1:16403/15` in both modes. Xdist: **3,007 passed,
  1 skipped**, exit 0 (`native-fast-isolated-final.log`). Sequential collector:
  **3,007 passed, 1 skipped, 1 deselected**, exit 0 in 319.88 s
  (`native-sequential-isolated-final.log`). The skip is the existing POSIX-only
  permissions case; the deselection is the test that invokes Git. This partial
  collector is not the whole-backend coverage floor. Simulated failure-path
  logs remain; no coroutine, resource, unraisable or coverage warning was found.
- `task lint:frontend`: exit 0 (`frontend-lint-final.log`), including ESLint,
  all frontend ratchets, the native World catalogue and non-incremental
  TypeScript. `task lint:i18n`: exit 0 (`i18n-final.log`). E2E TypeScript: exit 0
  (`e2e-typecheck-final.log`). Targeted strict Focus ESLint passed after the last
  native Disclosure changes (`frontend-eslint-final2.log`).
- The frozen final UI passes **21 journeys** in 1.7 min, exit 0, on Chromium,
  Firefox and WebKit (`browser-final-snapshot.log`). They exercise native ticket
  selection, preparation cancellation and duration editing, history recap/reuse,
  confirmed combined deletion, lost acknowledgments, reload with the same
  deadline, typed recap/next-step preservation, explicit AI requests, invitations,
  capabilities off, narrow reflow and axe. The preceding overlapping-rebuild run
  had one Firefox loading timeout; its failure is retained in
  `browser-fresh-final.log`. No timeout or assertion was relaxed.
- The first complete frontend coverage run passes **22,442 tests in 1,606
  files**, but exits nonzero on three scoped coverage floors
  (`frontend-coverage-final.log`). Missing cases cover the new dashboard-to-World
  Focus route and audio ownership, including late release by the previous
  player. Those cases were added; the final regression selection passes
  **30 tests**, exit 0 (`frontend-final-regressions.log`). Their ESLint and
  Prettier checks pass (`frontend-final-test-lint.log`). The unchanged full
  coverage gate is being rerun; this intermediate result is not green.
- The filesystem documentation audit reports no fact drift, orphan, live stale
  code path, mirror drift or register mismatch (`docs-filesystem-final.log`).
  It still reports an existing ADR-099 link to the ignored private ADR-033,
  historical references, and a pre-existing French habits progress document.
  Its exit 0 is execution success, not a clean full documentation verdict.
  The Git-index audit and full Git-backed lint/CI tasks remain intentionally
  unrun under the owner's restriction.

The task-owned web proof container and Redis were stopped after verifying their
ownership labels. Next's six task-only `tsconfig.json` include additions were
removed; a new non-incremental TypeScript run passes (`tsc-final-clean.log`).
The isolated backend and proof logs remain as evidence; development databases
were neither migrated nor reset.

Local runtime caveat: the development API answers `/auth/features` with HTTP
200. The existing development web container keeps an old compile error in its
log and no longer answers on port 3000. Docker refuses its targeted restart:
the container's PID is a zombie that cannot be killed. The current source export
is present and verified by TypeScript and all three browser engines. Restarting
Docker Desktop would interrupt the other development services too; the owner
has been asked before that broader recovery. No global restart has occurred.

Read-only runtime follow-up: `docker exec lia-api-dev python -m alembic current`
exits 0 and reports `f14db9ea8c62 (head)`. The development database already carries
the expected revision; this command performs no migration. The final tests-only
changes pass a further non-incremental TypeScript run (`tsc-final-tests.log`).

### Final local verdict — 2026-11-17, 00:55 CET

`task test:frontend:coverage -- --maxWorkers=4` exits **0**: **22,445 tests in
1,607 files pass**, 810.34 s (`frontend-coverage-complete.log`). Every existing
global and scoped threshold passes unchanged. Measured totals: statements
88.50%, branches 82.98%, functions 86.39%, lines 89.98%. The new World entry and
audio ownership paths are fully covered; the dashboard navigation floor passes.
There are no test/coverage failures, unhandled-error summaries or resource
warnings in this final log. The earlier failed coverage measurement is retained
above as superseded evidence, not presented as a successful gate.

The final UI source snapshot remains the one exercised by all 21 browser
journeys. Later changes only add the three navigation/audio test cases and
update this documentation. No source fix, gate exclusion, lowered threshold or
raised debt baseline was used to make the final gate pass.

All corrections in the owner's latest UX list are implemented and locally
verified. This is **not release/pilot qualification**: the full B6 external and
device matrix remains open, and the Git-backed gates remain unrun. Docker
Desktop recovery is pending the owner's answer because it interrupts the 19
existing development containers. No global restart, migration, deployment,
Git operation or subagent was performed in this correction pass.

### Authorized Docker recovery — 2026-11-17, 01:12 CET

The owner explicitly answered **"Relancer Docker Desktop"** to the recovery
question. `docker desktop restart --timeout 180` completed with exit 0, clearing
the zombie-process condition. `docker start lia-web-dev` initially succeeded.
Docker events then showed a complete concurrent recreation of the LIA compose
stack; the attempt to start its stopped supervision containers encountered
`No such container` during that transition. No additional recreation or removal
command was issued by this recovery.

The final inventory matches all **19 previously running development services**.
The API, PostgreSQL and Redis report healthy. Both read-only HTTP checks pass:

- `https://127.0.0.1:8000/api/v1/auth/features`: **HTTP 200**.
- `https://127.0.0.1:3000/fr/dashboard/focus`: **HTTP 200**; the development web
  log confirms successful compilation and serving of the Focus route.

The backup container is running with zero failures; at this observation its
first health check is still pending on its existing five-minute interval.
No Git command, subagent, volume removal or database reset was issued.
The pending-authorization/runtime caveats in the preceding dated entries are
superseded by this recovery; the B6 external/device qualification limits remain.

### 2026-11-17 — unified history and explicit session lineage

The owner's title/history clarification is implemented and published in 34
code/test/locale files at `2026-11-17T01:14:01Z`, after comparing each destination
with its captured preimage. `publication.json` under
`.tmp/focus-b6-proof-20261117/` records their SHA-256 values; a subsequent check
found no mismatch. No Git operation or subagent was used.

Functional decisions made explicit:

- The preparation intention is the session title. A next-step preparation keeps
  the server-validated original session identity/title and has its own step title.
  Equal titles never imply identity; legacy unlinked records remain independent.
- History is the sole record list: By day uses the account timezone and the
  native SMS timeline; By session uses explicit lineage. A saved recap replaces
  its source entry in the same SQL page and total, even after source expiry.
- An entry exposes its dated recap, assessment and next step. Individual deletion
  removes that entry/recap atomically and preserves sibling steps and their copied
  lineage. Recap editing cannot rename an already-started session.
- The server rejects stale, foreign, erased or nonterminal continuation sources.
  An exact command replay still succeeds after source deletion. Requests without
  a continuation retain their pre-existing command fingerprint.

Fresh evidence for that published snapshot:

| Command / scope | Result | Evidence file |
|---|---|---|
| `task test:frontend:coverage -- --maxWorkers=4`, actual workspace | Exit 0; 22,455 tests, 1,608 files, 949.31 s; statements 88.48%, branches 82.97%, functions 86.38%, lines 89.96%; all existing floors unchanged | `frontend-coverage-published.log` |
| `task lint:frontend`, actual workspace | Exit 0; native ratchets and non-incremental TypeScript | `frontend-static-published.log` |
| `task lint:backend`, actual workspace | Exit 0; Ruff/Black, 4,345 source MyPy files and 140 strict native helper files | `backend-static-published.log` |
| Focus plus native usage-batch/cycle SQL selection and Focus units | Exit 0; 64 passed, 41.37 s | `backend-sql-final.log` |
| Seven-root native xdist selection | Exit 0; 3,013 passed, one existing POSIX-only skip, 86.41 s | `native-fast.log` |
| Same selection, sequential coverage collector | Exit 0; 3,013 passed, one skip, one Git-invoking test deselected, 347.09 s; partial collector, not the whole-backend floor | `native-sequential.log` |
| Eight native guard modules listed in `guard-paths.txt` | Exit 0; 89 passed, 52.78 s | `native-guards.log` |
| Focus source/tests/helper strict MyPy with `--follow-imports=silent` | Exit 0; 48 files | `focus-types-final.log` |
| `E2E_MANAGED_SERVER=0 E2E_ALL_BROWSERS=1 E2E_BASE_URL=http://127.0.0.1:3148 node node_modules/@playwright/test/cli.js test --config playwright.config.ts smoke/focus.spec.ts`, from web/e2e | Exit 0; 27 passed, 3.1 min | `browser-final.log` |
| `task lint:i18n`; E2E `tsc --noEmit` | Exit 0 | `i18n.log`, `e2e-types.log` |

The seven roots are `tests/unit/domains/{chat,focus,account_export,usage_limits,
system_settings,feature_switches}` and `tests/unit/infrastructure/llm`.
Xdist uses `-n 4 --dist loadscope --no-cov -p no:cacheprovider`; sequential uses
`--cov=src --cov-report= --cov-fail-under=0`. Both exclude only
`test_the_name_pattern_is_read_from_a_single_module`, which invokes Git.
All backend runs set `TEST_REDIS_URL=redis://127.0.0.1:16403/15`; SQL runs also set
`LIA_REQUIRE_DB=1` and use fresh PostgreSQL Testcontainers. No development data
serves as a test fixture. Expected failure-path logs remain; no unawaited coroutine,
resource, unraisable or coverage warning was found in these final backend logs.
Playwright reports only the existing NO_COLOR/FORCE_COLOR environment warning.

New behavioral evidence includes an actual native SDK HTTP connection to a
task-owned loopback server: connection loss and timeout after dispatch each send
exactly once, even with configured retries. The error receipt records unknown
usage as unknown, never zero. The server joins and closes its owned connections.
The native cookie journey also covers retained-recap continuation and original
title preservation through the actual API, SQL and isolated Redis session store.

Corrections found during qualification: WebKit pointer clicks did not focus the
recap opener, so the native dialog could not return focus; the opener now focuses
itself. Deleting the last row of the last history page hid Previous; pagination
now stays reachable while its offset is nonzero. Homonymous session regions have
distinct accessible names. No baseline or timeout was increased.

The initial staged full-coverage run was interrupted after the font-source test
detected a staging junction outside its root. The unchanged test passed after
fonts were copied into the isolated public tree; the complete actual-workspace
gate above supersedes that incomplete measurement. Earlier browser and test
failures are retained in the proof folder, including the corrected fixture title
assumption and the uncertain-usage receipt expectation.

Runtime verification on the configured development origin: the sign-in page and
`/api/v1/auth/features` both answer 200 in a fresh unauthenticated Chromium,
without a page error or `api_query_failed` (`dev-auth-configured-origin.log`).
The first probe used an unconfigured `127.0.0.1` frontend origin and was correctly
refused by CORS. No CORS relaxation was made. Docker was not restarted again.

### 2026-11-17 — pause semantics and readable records, final checks in progress

The owner clarified that Interrupt must preserve remaining time without a recap,
whereas the deadline and explicit finish open the recap. This supersedes the
design's initial no-pause proposal; the design, brief, plan, technical guide and
ADR have been amended together. The subsequent presentation request is included
in the same isolated change, not treated as a separate cosmetic patch.

The complete journey is preparation → active work → pause/resume or finish →
recap → History → next-step preparation. A pause retains the same identity,
original title/start and exact subsecond remainder. Resume from History is one
explicit command. Preparing another session while paused is refused; finishing
or deleting paused work remains available when creation is disabled. The shared
rhythm and other participants' deadlines never move. Existing stopped rows retain
their original terminal meaning.

Migration `0b6a17f2c4d8` adds nullable `paused_at`, a consistency check and the
paused phase to the unique unfinished-owner index. It makes no destructive data
rewrite. Downgrade refuses while paused work exists. The API exports the pause
instant with the other private timing facts. Reading a pause cannot extend its
retention. Its explicit resume consumes the native bounded edit allowance.

The record layout now separates title, date/assessment, labelled next step and
actions. Saved recap details and the just-saved recap share that layout. Native
icons distinguish date, assessment, recap, next step, edit, pause and resume.
Preparation, running and paused history entries have different action labels.
Visual review covers the narrow history and the paused desktop session.

Current evidence in `.tmp/focus-b6-proof-20261117/`:

- `pytest tests/integration/domains/focus tests/unit/domains/focus --no-cov
  -p no:cacheprovider -q`: exit 0, **65 passed**, 24.48 s (`pause-sql.log`).
  Includes rollback, lost pause acknowledgment, two concurrent resumes, exact
  remaining-time arithmetic, no recap while paused, capability-off finish/delete,
  shared-clock independence, actual cookie HTTP pause/resume and retention.
- Native seven-root xdist regression selection: exit 0, **3,019 passed,
  1 POSIX-only skip**, 84.68 s (`pause-native-fast.log`).
- `task lint:backend` and `task lint:frontend`: exit 0, unchanged native gates
  (`pause-static-backend.log`, `pause-static-frontend.log`). Strict Focus MyPy:
  exit 0, **49 files** (`pause-types-api2.log`). E2E types and six-language parity:
  exit 0 (`pause-e2e-types.log`, `pause-i18n.log`). Targeted frontend complexity
  is below 15; backend Focus maximum is 14 (`pause-cc-web-final.log`,
  `pause-cc-api2.log`).
- Disposable full migration upgrade → downgrade to `f14db9ea8c62` → upgrade,
  `alembic check` and native structural equivalence: exit 0
  (`pause-migration-replay.log`). The additional paused-row rollback refusal
  probe is still running.
- The expanded browser matrix currently has **32 passed, 1 failed**: the French
  Chromium route exceeded navigation load time while other heavy gates ran
  (`pause-browser-final.log`). This is not a green final gate. It will be rerun
  without changing its timeout or assertions. An earlier run omitted the native
  `E2E_MANAGED_SERVER=0` HMR setup and could not hydrate; another retained the old
  flat next-step text assertion. The corrected oracle checks the semantic term
  and definition separately, still requiring both exact texts.
- The full frontend coverage gate for this final UI is still running in the
  isolated snapshot (`pause-coverage-final.log`). The preceding published
  snapshot's green gate does not stand in for it.

Follow-up at 03:04 CET: the full frontend gate exits **0**, **22,456 tests in
1,608 files**, 1,002.59 s. All unchanged coverage floors pass: statements 88.41%,
branches 82.91%, functions 86.29%, lines 89.91%. The native guard selection also
passes **89 tests**, 53.27 s. The paused-row downgrade probe exits **0**:
downgrade refuses, the transaction preserves both the row and revision, then
empty downgrade/upgrade/check passes (`pause-downgrade-guard2.log`).

The additive migration file alone has been copied to the working directory,
with its hash recorded in `pause-migration-publication.json`. Applying it with
`docker exec lia-api-dev python -m alembic upgrade 0b6a17f2c4d8` was **rejected by
automatic approval review**: modifying the existing development database was not
explicitly authorized. No database command ran. The owner has been asked for
that specific authorization. The other 29 reviewed files remain staged to avoid
serving code that requires a column absent from the local database. Destination
hashes still match their preimages. No alternate execution path will bypass the
review refusal. Browser verification and the final evidence matrix continue
independently while that answer is pending.

#### FOC evidence matrix for the amended journey

| Criterion | Local evidence and practical limit |
|---|---|
| FOC-01 | Deterministic preparation/start/pause/resume/finish/save and native cookie journey pass without model execution. Browser request oracles reject implicit coaching. |
| FOC-02 | PostgreSQL rollback, exact-command replay and two-resume race preserve one interval and its precise remaining duration. Browser reload/history resume and server-expiry recap are covered. Actual device sleep remains unmeasured. |
| FOC-03 | Native owner/source refusal and shared allowlist tests remain green; lineage is server-derived inside encrypted private content. No inference from matching titles. This is controlled-account evidence, not a production privacy audit. |
| FOC-04 | Native usage-batch/cycle SQL and seven-root accounting regressions pass; unknown usage stays unknown. Vendor receipts and actual paid cancellation still require separately scoped authorization. |
| FOC-05 | Native capability/quota selections pass; paused work can finish or be erased while new acts are disabled. No provider load or numeric calibration claim is made. |
| FOC-06 | Actual loopback SDK HTTP timeout/disconnect sends once; ownership/recovery/cancellation tests pass. A loopback vendor simulation does not qualify each real provider family. |
| FOC-07 | Native shared/account/pair tests pass, including personal pause/resume preserving the common and peer deadlines. Physical multi-device presence and audio handoff remain open. |
| FOC-08 | Native ticket cookie journey and browser network oracles pass. Pause, finish, recap and next-step preparation create no Workboard write. |
| FOC-09 | Semantic controls, labelled record fields, keyboard focus return, axe and narrow reflow are exercised on three browser engines. The final complete matrix is reported below; no physical NVDA/VoiceOver/iOS/Android claim is made. |
| FOC-10 | SQL erasure, stale/foreign source refusal, source expiry with kept-copy survival, no resurrection and pause-retention boundaries pass. Downgrade refuses to discard paused work. Production outage/backlog/load remains unmeasured. |

The native DTO, SQL and browser sources were reviewed together after the last
owner clarification. No provider setting, threshold, debt baseline, time budget
or concurrency limit was raised to absorb these changes. There is no automatic
model call, ticket mutation, reminder, publication or new session on pause.

The filesystem documentation checks use native audit modules with discovery by
`rg --files --hidden --no-require-git --ignore-file .gitignore`, not Git's index.
There is no Focus finding, fact drift, live stale path, orphan, language drift,
mirror drift, register mismatch or CLAUDE budget regression. The existing
ADR-099 link and living-map reference to ignored private ADR-033 remain reported.
The Git-backed full documentation/CI verdict remains unmeasured.

Release remains withheld pending the external B6 matrix: separately authorized
real provider billing/cancellation probes, actual Android/iOS and screen readers,
numeric/load/usability calibration, and a pre-agreed pilot baseline and sample.
No enabled pilot or production operation is implied by these local checks.

### Final local qualification — 2026-11-17, 03:07 CET

The complete final browser matrix exits **0**: **33 passed**, 3.1 minutes,
across Chromium, Firefox and WebKit (`pause-browser-complete.log`). Both English
and French routes were compiled before this run, after the heavy coverage gate
finished. No assertion or timeout was relaxed. The preceding 32-pass/one-timeout
run is retained and is not evidence of successful cold navigation under load.

The final snapshot also passes the complete frontend coverage gate (**22,456
tests**, unchanged global and scoped floors), **65 Focus unit/SQL tests**,
**3,019 native backend regression tests** (one existing POSIX-only skip),
**89 native guard tests**, both native static gates, strict Focus typing,
E2E typing, formatting, complexity and six-language parity. Exact commands,
durations and material limits are recorded above. No whole-backend coverage or
Git-backed full CI verdict is claimed.

The narrow grouped-history capture (`history-by-session-mobile.png`) and paused
session capture (`focus-paused.png`) were inspected. Titles, timestamp and
assessment, labelled next step and actions are visually separated; icons have
text equivalents and the paused countdown stays distinct from a completed
session's recap.

The requested development migration remains unapplied. Do not publish the other
29 dependent files until the owner explicitly authorizes the migration and its
execution succeeds. The reviewed snapshot, preimages, hash inventory and all
test evidence remain available under `.tmp/focus-b6-proof-20261117/` and
`.tmp/focus-b6-20261117/`. There was no Git operation, subagent, paid provider
probe, pilot activation or production deployment.

Close-out: the final hash inventory reports **30 changed paths, zero concurrent
conflicts**. The two task-labelled web test containers were removed after
stopping; the task-labelled disposable Redis removed itself on stop. A final
`docker ps -a --filter label=lia.task=focus-b6-20261117` returns no container.
Development services were not stopped. Evidence, staged files and preimages
were retained; no recursive filesystem cleanup was attempted across junctions.
The final filesystem documentation audit exits 0 and retains the already
reported private ADR-033 findings; it is not the Git-index gate. The owner's
specific migration authorization remains pending at this close-out.

### Authorized local activation — 2026-11-17

The owner answered **“Autoriser la migration locale”** to the explicit request
for revision `0b6a17f2c4d8`. This supersedes the pending-authorization status
above. The exact previously refused operation was then executed through the
normal approval boundary, not through an alternative path:

- `docker exec lia-api-dev python -m alembic upgrade 0b6a17f2c4d8`: **exit 0**,
  from `f14db9ea8c62`, transactional DDL (`dev-pause-migration.log`). No reset or
  deletion was performed.
- A fresh inventory found **30 changed paths, zero conflicts**. The guarded
  publisher copied all 30 reviewed files, preserved preimages and checked every
  destination hash (`pause-publication.json`, `dev-pause-publication.log`).
- A read-only transaction on the actual local database confirmed revision
  `0b6a17f2c4d8`, nullable timezone-aware `paused_at`, both validated phase/pause
  checks, and the valid unique unfinished-owner index including paused work
  (`dev-pause-schema-focus.log`). It read no account content.
- The running API's OpenAPI contract contains required nullable `paused_at`,
  phase `paused`, and actions `pause`/`resume`
  (`dev-openapi-contract-final.log`). The first probe incorrectly looked for a
  standalone `Phase` schema; the API declares the literal inline on
  `IntervalView.phase`. The final probe reads that actual location and asserts
  every field. No application contract was weakened.
- `/fr/dashboard/focus` responds **200** in 0.26 s after publication
  (`dev-focus-page-after-pause.log`). This is compilation/access evidence, not
  an authenticated user journey. The hermetic browser and native cookie/SQL
  journeys above remain the behavioral evidence; no personal session was
  created or changed on the development account.
- The first fresh-browser auth probe failed with aborted feature requests and
  a timeout (`dev-auth-after-pause.log`). Direct local health/features reads
  then returned 200 in 0.07/0.02 s. The unchanged browser probe then exits **0**,
  login **200**, auth features **200**, without page error or `api_query_failed`
  (`dev-auth-after-pause-recheck.log`). The first transient failure is retained;
  no precise cause beyond its publication/reload timing is claimed.

**Global schema limitation:** `docker exec lia-api-dev python -m alembic check`
exits **255** (`dev-pause-schema-check.log`). It reports column-comment drift
outside Focus and a missing `provenance_references.interest_id` column, index
and FK. That column is declared by the existing `b2c3d4e5f6a7` migration and is
not touched by this additive Focus migration. This run does not establish why
the local database lacks it. No repair outside the authorized migration was
attempted and the global schema gate is not claimed green. The explicit Focus
schema evidence and the previous disposable full replay are kept separately.

No Git operation, subagent, paid provider call, pilot activation, production
deployment or global Docker restart was used for this activation.

The post-publication native `task lint:frontend` also exits **0**
(`dev-pause-frontend-static.log`), including non-incremental TypeScript. A final
hash check finds all 30 published paths unchanged (`dev-pause-final-hashes.json`).

### Spent/planned duration refinement — 2026-11-17

The owner requests both durations in history and recap. The implemented rule is
active work, excluding every pause, beside the originally selected duration.
One producer at `apply_timing` banks the private measurement atomically with the
native state transition, inside the existing encrypted envelope. Shared late
starts count only their actual active segment. Kept copies retain the measure
after source deletion and word edits. Client content cannot forge it. Historical
records without a measurement show “Not recorded”; no wall-time approximation
is presented as actual work. No additional migration is introduced.

The UI shares one labelled two-column component with Clock/Timer icons across
history, the unsaved recap and the kept recap. Units follow the six locales;
seconds are kept rather than rounding work up to a whole minute. The active
display projects the server sample and remains bounded by its deadline.

Evidence is stored under `.tmp/focus-duration-20261117/`. So far:

- Focus unit suite: exit 0, **34 passed**, 1.47 s (`unit.log`).
- Focus unit and real PostgreSQL suite: exit 0, **70 passed**, 30.41 s
  (`sql.log`), including exact 300 active seconds across a one-hour pause,
  persisted commands and a kept copy surviving physical source deletion.
- Native seven-root regression selection: exit 0, **3,023 passed**, one existing
  POSIX-only skip, 80.44 s (`native-fast.log`). The single Git-calling test remains
  excluded under the owner's restriction.
- Native backend static gate: exit 0 (`static-api.log`); strict Focus types:
  exit 0, **50 files** (`types-api.log`). Frontend/E2E types also exit 0.
- The complete frontend coverage and static gates are running; final browser
  assertions now require the displayed durations in history, after a paused
  reload, and in both recap states. Earlier qualification does not replace them.

Initial sandbox formatter/unit launches stalled without output and were
interrupted; the normal approved host launches passed. The first disposable
browser container lacked its source/dependency mounts and was stopped. The
second could not follow the staged public-asset junctions. Browser qualification
therefore uses the staged Next server on the host, with its own build directory.
No development data or service was reset.

Duration follow-up: **33 browser journeys pass**, 2.5 min, across Chromium,
Firefox and WebKit (`browser-final.log`). The first run had 30 passes and the
same stale single-definition oracle failing on all three engines. The corrected
oracle requires all three exact terms and values, including the new spent and
planned times; no UI assertion or timeout was weakened. Native Playwright
`test.info().outputPath` now owns captures instead of machine-specific paths;
the grouped-history capture was rerun successfully after that test-only change
(`browser-portable-artifacts.log`, 1 passed, 5.6 s).

The inspected narrow history shows the two labelled durations with icons and no
overflow. Older recaps preserve a known plan from a still-visible source, while
an unrecorded elapsed value remains explicitly unknown in both history and
recap. Focus component/clock/hook tests pass **21 tests in 4 files**
(`vitest-focused.log`). Native guards pass **89 tests**, 63.96 s. Frontend native
static checks pass; the final touched-file ESLint/CC gate and non-incremental
types also pass (`final-files-lint.log`, `final-types.log`). All six locales,
formatting and E2E types pass. Focus backend maximum strict CC remains **14**;
the new duration transition is **12**, with no threshold or baseline changed.

The first complete frontend coverage run was interrupted before its verdict
when the final legacy-record display and its behavioral tests were added; its
log is retained as `coverage-before-legacy-refinement-interrupted.log`, never
counted green. The unchanged native coverage gate runs on the final production
sources in `coverage-web-final.log` (dot reporter for progress visibility).

All **24 reviewed duration files** were published after hash-conflict checks,
with preimages retained (`publication.json`, `publication.log`). The running
development API exposes `DurationView` and required nullable duration fields on
both interval and kept-copy responses (`dev-contract.log`). The first immediate
HTTP probe timed out while the API reloaded; its subsequent contract probe is
green. Fresh-browser login and auth-features both answer **200**, without
`api_query_failed` or page errors (`dev-auth.log`). No personal development
session was created to obtain this evidence.

Both failed task-owned browser containers and the disposable Redis were
removed; the host test server remains owned until final verification finishes.
The filesystem documentation audit reports no Focus defect or new fact,
language, mirror or navigation drift; the existing private ADR-033 findings
remain. The previously documented global database drift and external B6 limits
are unchanged by this duration refinement.

#### Final duration qualification

`task test:frontend:coverage -- --maxWorkers=4 --reporter=dot` exits **0**:
**22,460 tests in 1,609 files**, 955.28 s (`coverage-web-final.log`). All unchanged
global/scoped floors pass: statements **88.45%**, branches **82.93%**, functions
**86.34%**, lines **89.93%**. The run includes expected mocked failure-path logs;
it also emits React script-render/`act` warnings in the unrelated theme and mail
test modules. No resource-leak, unhandled-error or worker-teardown failure is
reported. These warnings were not suppressed or presented as Focus defects.

The live Focus page responds **200** in 0.31 s (`dev-page.log`), the live API
contract and fresh-browser auth checks pass, and a final filesystem hash check
confirms **24 matching files, zero mismatches** (`final-hashes.json`). The host
qualification server is stopped, port 3148 refuses connections and no container
with task label `focus-duration-20261117` remains. Test evidence and preimages
remain available. No Git operation, subagent, new database migration, paid
provider call or production operation was performed for the duration request.

Local duration work is complete. The remaining B6 external/device/pilot limits
and the separately documented non-Focus development schema drift are not closed
by these results.

## Local schema reconciliation and B6 closeout — 2026-11-17

The owner explicitly requested correction of the non-Focus schema drift and all
remaining locally possible B6 checks. No Git operation or subagent is authorized.
Evidence for this entry lives in `.tmp/focus-b6-closeout-20261117/`.

The read-only probe found the old two-subject provenance CHECK, the absent
`interest_id` column/FK/index, and 19 stale column comments. The current historical
migration and ORM both already describe the three-subject contract; a fresh full
replay agrees with them. The cause is an installed historical-schema mismatch,
not a Focus migration defect; when/how that older definition was installed has
not been established. Reconciliation revision `c7d29e4a6b81` restores the canonical
parent contract, including the CHECK Alembic does not compare. Downgrade preserves
that parent-owned schema and records; it does not recreate the defective state.

| Check | Result | Evidence |
|---|---|---|
| Read-only development diagnosis | Revision `0b6a17f2c4d8`, old CHECK, no interest column, zero provenance rows | `schema-facts.log`, `dev-schema-before.log` |
| Real PostgreSQL migration cases | Exit 0, 3 passed: legacy/canonical parent, row conservation, FK cascade, invalid subject refusal, downgrade/upgrade, failed-DDL rollback | `schema-tests.log` |
| Native `task db:migrate:replay-check` | Exit 0: full empty-database replay, single head, parent cycle, structural equivalence and Alembic check | `migration-replay.log` |
| Authorized local upgrade to `c7d29e4a6b81` | Exit 0, no data removal | `dev-migration.log` |
| Global development `alembic check` after upgrade | Exit 0, no new upgrade operations | `dev-schema-after.log` |
| Backend static gate after reconciliation | Exit 0: Ruff, Black, MyPy | `static-backend.log` |
| Native mobile generator contract | Exit 0, 15 Node tests | `mobile-generator.log` |

The real worker/CLI exercise exposed a missing composition step: the standalone
recovery command did not install the native account-export gateway, so closing
an execution failed when withdrawing its exports. The command now owns that
adapter and restores its predecessor on exit. A real disposable subprocess
reserves two executions, marks one dispatched, releases SQL, and is killed and
joined before its exact boot is attested. The test proves mismatched attestation
refusal, `not_sent` versus `unknown`, unavailable usage, export withdrawal and
idempotent second closure. `recovery-native-before.log` is the reproduced product
failure; `recovery-after.log` passes (1 test, 29.44 s). Earlier harness failures
(Windows selector subprocess support and a missing fixture commit) remain in
their logs and are not counted as product failures or green qualification.

Native browser qualification and the fresh sequential accounting regression
collector are still in progress at this entry; their final results follow below.

### Final local evidence

The native browser harness proxies only Focus, Workboard and authentication
requests to the actual FastAPI routers and cookie dependency. PostgreSQL is a
pinned disposable Testcontainers instance; Redis is the task-labelled container
on loopback port 16403, database 15. No authentication, Focus result, source ACL,
timer mutation or persistence boundary is replaced by a mock. Unrelated dashboard
widgets use the existing shell fixtures. Each engine uses a fresh fictional
account, a real Redis session and a real Workboard ticket. Coaching is disabled;
any browser attempt to call it fails the test. SQL also proves zero provider
usage, effects, decisions, treatments and Focus executions for this timer journey.

| Final check | Result | Evidence |
|---|---|---|
| Native browser + SQL, Chromium/Firefox/WebKit | Exit 0, 3 passed, 48.34 s; 34 native HTTP requests per engine plus 20 concurrent read probes each | `browser-native-verified.log`, `native-*-evidence.json`, `browser-summary.json` |
| Pause → Redis restart → expired session → fresh authentication → resume | Exit 0, 1 passed, 14.29 s; identical paused state, no recap or restarted countdown | `redis-restart.log` |
| Consolidated Focus unit/SQL, native accounting replay, schema repair, account erasure and export downloads | Exit 0, 99 passed, 65.93 s | `sql-final.log` |
| Final exact-boot CLI exercise after resource-ownership review | Exit 0, 1 passed, 30.68 s | `recovery-final.log` |
| Native accounting/Focus selection, sequential coverage collection | Exit 0, 3,023 passed, one Windows-only skip, one Git-invoking test deselected, 257.96 s | `native-sequential.log` |
| Same native selection, final xdist run | Exit 0, 3,023 passed, one Windows-only skip, 73.73 s; same Git-invoking test excluded by name | `native-fast-final.log` |
| Skipped POSIX archive permission test, executed separately under Linux | Exit 0, 1 passed, 3.77 s; archive mode is 0600 | `posix-archive.log` |
| Final native backend static gate | Exit 0; Ruff, Black (9,008 files), MyPy (4,346 source files + 140 typed helpers) | `static-backend-final.log` |
| New command and test strict typing; explicit migration/script formatting and lint | Exit 0, 5 strictly typed files; 6 formatted/linted files | `new-files-types.log`, recorded tool command |
| Existing duration application/test/locale snapshot | All 24 published file hashes still match; no frontend runtime edit in this closeout | `duration-hashes.json` |
| Fresh local unauthenticated Chromium | Login and `/auth/features` HTTP 200, no page error or `api_query_failed` | `dev-auth-final.log` |
| Development schema facts after reconciliation | Revision `c7d29e4a6b81`, interest FK/index and three-subject CHECK present, zero stale comments | `schema-facts-after.log` |

The full frontend coverage result from the unchanged published snapshot remains
22,460 tests / 1,609 files, with every native threshold met; its 33 hermetic browser
journeys remain separate evidence from the three newly measured native journeys.
The partial backend coverage collector is not the whole-backend coverage gate;
its low global percentage measures only the stated selection. No threshold or
baseline was changed, and no full CI/index/diff-coverage verdict is claimed.

New account-erasure coverage calls `AccountDeletionService` and the real cleanup
adapters: the owner's intervals, recap, attempt and hosted export are removed;
the peer's active deadline, recap and remaining shared participation survive;
unjoined execution debt remains revoked and occupied. Native export-download
and multimodal usage-batch rollback/recovery tests also pass in the consolidated
run. The standalone CLI defect was corrected at its composition root, without
changing Focus business transitions or bypassing export withdrawal.

The concurrent-read samples have p95 approximately 1.12 s / 1.40 s / 1.47 s for
Chromium / Firefox / WebKit's runs on this machine. They are bounded local
diagnostics (one account, 20 requests, disposable services and other checks
running), not production capacity calibration or usability evidence. Exact
samples and effective test settings are retained; browser overrides enable Focus
and Workboard while disabling coaching. Model probes, provider pricing behavior
and pilot thresholds cannot be inferred from these samples.

Initial native-browser harness failures are retained: test environment loaded
too late, a fixture email rejected by the native profile validator, onboarding
and the unminimized mobile companion, and incomplete expectations for recap
terms and the content-free deletion tombstone. The final assertions check the
complete native shape, including erased encrypted content and source pointer;
no production guard or timeout was weakened. The final Node runners emit only
the module-type auto-detection warning for directly imported existing TypeScript
fixtures. Final pytest logs contain no resource/unraisable/unclosed-transport
warning or post-summary error. Existing synthetic provider-failure logs remain
expected test inputs, not real provider requests.

The filesystem documentation audit finds no Focus defect, new French document,
stale language, orphan, fact/mirror/register/budget drift. Its pre-existing
ADR-099 → private ADR-033 link and ADR-033 living-map reason findings remain
outside this work. This is explicitly a filesystem audit, not the forbidden
Git-index audit. Android tools are installed, but `adb devices -l` found no
device or emulator; no iOS toolchain is available on this Windows host. The
15 mobile generator tests do not qualify hardware, accessibility technology,
keyboard-open behavior, sleep/background delivery or audio arbitration.

Local schema correction and the executable B6 checks above are complete.
Release/pilot qualification remains withheld for separately authorized real
provider receipts/cancellation, physical devices and assistive technologies,
representative capacity/usability calibration and an agreed pilot. No deployed
rolling replacement, paid provider call, Git operation or subagent was used.
The owner's product-design/native-integration lessons were also recorded in
persistent memory at their explicit request for the Théâtre des conversations
and subsequent features; no other chat was modified or messaged.

Cleanup completed: the task-owned Redis container was stopped and removed,
the isolated Next server stopped and port 3148 refuses connections, all disposable
PostgreSQL test scopes exited, and the ADB server started for the empty device
inventory was stopped. Development services were not restarted. The only
development database mutation in this closeout was the explicitly requested,
prequalified reconciliation migration. Exact commands and final source hashes
are retained in `commands.md` and `final-files.json` in the evidence directory.
