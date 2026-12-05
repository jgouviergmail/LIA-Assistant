# Debug observation implementation — execution ledger

This is the implementation record for the [approved TDD plan](2026-11-30-debug-panel-plan.md).
The [analysis](2026-11-30-debug-panel-analysis.md) and [protocol experiments](2026-11-30-debug-panel-simulations.md)
remain design evidence, not proof of the implementation.

## Execution contract

- Inline implementation and adversarial self-review, no delegation. Git commands, including inspection,
  are prohibited; an indirect read-only violation during lot 7 is disclosed below, with its correction.
- Existing uncommitted changes are preserved. Filesystem copies/hashes record the baseline of touched files.
- No provider calls, migration, deployment, dependency addition or business prompt change is planned.
- Each lot records RED, GREEN, review findings, checks and limitations before the next lot.
- The executing-plans skill's Git checkpoint and delegated review are replaced by this ledger and inline review,
  following the user's explicit instructions. No quality gate is weakened to obtain a passing result.

## Lot 0 — Baseline and behavioral oracles

Current source inspection confirms the defects characterized on 30 November: permission is used as capture
activation, hidden discussion slots inherit the debug flag, chat initialization hydrates debug storage,
and the final metrics builder waits for background work and invokes interest analysis.

The permanent existing tests for context preservation, turn verdicts, extraction, permissions and register
delivery are rerun before edits. New boundary oracles will accompany the production seams they exercise;
the disposable prototype is not copied into runtime wholesale.

## Lot status

| Lot | Status | Exit evidence |
| --- | --- | --- |
| 0 — corpus and baseline | Baseline established; cross-boundary oracles accompany their lots | 155 backend / 372 frontend passing; shared synthetic corpus |
| 1 — shared contract and state | Contract verified; HTTP schemas accompany lot 2 | 12 backend / 14 frontend passing; Ruff, Black, ESLint, scoped MyPy |
| 2 — optional server presence and feed | Control/feed implemented; integrated qualification continues | 64 combined tests + real transport-loss test; no held-session guard passing |
| 3 — frontend visibility boundary | Visibility boundary verified locally | 2,177 broader frontend tests passing; adverse lifetime/storage/error proofs |
| 4 — passive producers | Implemented and reviewed; global qualification in lot 7 | 759 broad tests; 235 final boundary tests; real native/Redis/PostgreSQL checks below |
| 5 — chronology and durable facts | Implemented and reviewed | 82 frontend, 33 backend, 3 real-commit PostgreSQL tests; cold types |
| 6 — interface and accessibility | Implemented and reviewed | 27 browser cases across three engines; 268 component and 386 design/interaction tests |
| 7 — integrated qualification | In progress; final global suites running | 23 real-service tests, 15 detected mutations, legacy retired; final results below |
| 8 — owner feedback | Implemented and reviewed; final integrated qualification in progress | Completed/unused/unknown lifecycle, simultaneous discussion/JEV capture, visual overview; final results below |

## Honest completion criteria

Hidden local work must be absent, independently counted. Distributed revocation is immediate after the
server accepts closure, with a conservative lease bound during disconnection; no instantaneous cross-network
guarantee is claimed. A simulation proves only the boundary it actually runs. Physical devices, production
providers and a full deployment are not silently represented by unit or hermetic browser tests.

## Lot 1 — cold review

Reviewed every new contract, state and test file plus the shared fixture. The review found replay after
eviction (fixed with bounded producer watermarks), accidental retention of the first event in the scope
(fixed with an explicit identity projection), Python boolean/literal equality and numeric-string coercion
(refused), and the frontend's mandatory CSP-safe Zod entry point (corrected after ESLint refusal).
Adversarial tests failed for both coercions and both eviction cases before their fixes. The state bounds
UTF-8 bytes, event count, run count and producer count. It makes no claim of global causal ordering.

Commands (all exit 0 after correction): `pytest tests/unit/core/test_debug_observation.py --no-cov
-o addopts= -o log_cli=false -q` (12); `task test:frontend -- src/components/debug/__tests__/observation.test.ts`
(14); Black and Ruff on the two Python files; ESLint on the three TypeScript files; MyPy on
`src/core/debug_observation.py` (unused-configuration-section notes from this deliberately narrow invocation).
The baseline backend command covers the existing debug service, context isolation, verdict, permission,
extraction, register and JEV suites (155). The baseline frontend command covers debug components, JEV,
chat side-channel reducer and SSE handlers (372). Neither suite reports a warning.

The corpus is a wire-contract oracle, not yet proof of real provider calls, business equivalence or final UI.
Those checks remain in lots 4 and 7. HTTP schemas are kept with the atomic endpoint implementation in lot 2
to avoid an unwired API contract. No runtime producer or consumer uses the new wire yet.

## Lot 2 — control, resource ownership and cold review

Implemented separate reserve/attach/renew/close doors, owner and nonce checks, revision revalidation,
bounded pending capacity, idempotent creation and rate bounds, atomic publication/deduplication/retention,
temporary worker mirrors and fair local queues. A local projection failure is contained and counted;
its losses reach only the relevant viewer. The existing bus carries a synchronous wake before its PID
filter; cache handlers and their awaits remain unchanged. The new route uses streaming authentication
on every door, with short ownership reads. Dedicated Redis clients have no automatic retry.

Cold review corrections: scoped loss reporting, exception containment during client construction,
owned async-generator closure on disconnect, cancellation-safe client cleanup, renewal of the creation
idempotency record, the configured account ceiling reaching Lua, and the custom nonce header in CORS.
All new files were read in full; existing files were reviewed at each precise changed seam against
filesystem copies. No business producer has switched to the observer yet: global hidden inactivity
cannot be claimed before lots 3–4.

Verification: 64 tests pass in the combined contract/control/cache/route/Redis/stream-session/key-family/
environment-parity selection (13.12 s). An additional real fault test kills only the named observer
connections in the disposable Redis and confirms the mirror sleeps, its connections disappear and Redis
still answers (1 passed, 10 deselected, 5.06 s). The transport suite previously passed all ten scenarios
(5.42 s). MyPy passes on ten new source modules; narrow invocation emits unused configuration notes only.
Strict complexity: maximum 9; new source files have at most 221 logical SLOC at this checkpoint.
No size/complexity debt was reduced in existing frozen files yet, so no baseline is artificially changed.

The Redis is task-owned (`lia-debug-implementation-20261203`, ephemeral /15, no volume); PostgreSQL is
created and removed by the repository's integration fixtures. Production/development data is untouched.
Four visibility settings were appended to existing active/dev/prod templates without printing secrets;
the absent `.env.min.prod` was not invented. Full UI, cross-process load, coverage and integrated business
equivalence remain required in later lots. Historical-read endpoint semantics belong with lot 5.

## Lot 3 — visible frontend ownership and cold review

The opening is explicit and independent of permission. A small context owns intent/document visibility;
only the displayed discussion mounts the dynamic boundary. World supplies its existing covered/suspended
state without unmounting the business chat. Mobile uses the existing Dialog; desktop keeps the resizable
frame and its viewport-width contract. Revoked eligibility retires the opening before child effects commit.

The observer uses the shared authenticated HTTP client. An explicitly unbounded stream requires its own
AbortSignal; all existing finite requests retain their timeout. A viewer owns attach, bounded framing,
renewal, reader cancellation and final close. Every async continuation checks lifetime before parsing or
notifying. StrictMode's discarded mount makes no request. Closing a late reservation never attaches it;
a late HTTP stream body is cancelled. Neither path calls chat cancellation.

Removed debug hydration/persistence and debug state/actions from useChat and its reducer. Legacy SSE
chunks are acknowledged without inspecting their metadata. Their former tests asserted behavior being
retired, so the replacement oracle proves zero storage access and zero payload inspection/dispatch.
Normal registry, chat lifecycle, token batching, screenshots, HITL, waiting and voice tests remain intact.

Visible-only history reuses the owner/discussion/revision namespace and logout purge family. Each scoped
archive is bounded by the observation event/run/byte limits; browser quota denial is non-fatal and stated.
Only allowlisted technical facts survive, with partial availability; prompts, code, payload trees and
credential fields do not. Pending persistence is cancelled on unmount, never flushed after hiding.

Cold review found and fixed: World retaining a covered chat; an eligibility withdrawal reopening itself;
plain-HTTP UUID creation (shared generateUUID now used); the need to join an in-flight renewal; and the
old diagnostic error boundary exposing/logging raw exception strings. The error-isolation fixture was
RED with its private marker visible, then GREEN after the bounded translated fallback. Lazy-import faults
are contained inside the diagnostic slot. Raw data is not retained in the boundary's error state.

Verification at the broad checkpoint: 181 files / 2,177 tests pass (121.74 s, exit 0), including debug,
reducers, SSE, the HTTP client, chat components and useChat-related suites. Cold global tsc passes; the
subsequent archive/error changes are rechecked separately. Seven UTF-8/framing cases, five transport
lifecycle cases, the real lazy-subtree lifecycle, storage quota/scope/retention and pending-write cleanup
also pass. New functions pass ESLint with CC <=14; the global CC ratchet passes (29 hotspots, max 46).
The double-cast baseline shrank by the removed obsolete test fixture (104 remaining across 67 files).
No threshold was lowered and no new lint allowance was introduced. Browser appearance and full provider/
producer equivalence remain lot 6/7 qualification, not conclusions from these component tests.

Final lot-3 checks: 73 files / 699 scoped tests pass (38.12 s), ESLint including the strict new-function
complexity ceiling passes, and non-incremental global TypeScript passes again. A final adversarial
permission check found that local history must wait for the SERVER attachment, not merely account
eligibility: its new oracle was RED, then GREEN after hydration moved behind that acknowledgement.
A denied renewal now withdraws displayed facts and closes the viewer; the six transport cases pass.
The final file-by-file review used filesystem baseline diffs, not Git. Broader appearance, expiry under
real browser scheduling and performance remain the integrated qualification, not an implied guarantee.

## Lot 4 — passive producers and cold adversarial review

Replaced the old chat-side aggregate, destructive extraction caches, paid interest re-analysis and
diagnostic checkpoint fields with bounded lazy factories on the optional port. No diagnostic SQL,
Redis await, provider call or join remains on those producer paths. Normal extraction, JEV decisions,
agreement statistics, accounting, journal revisions, heartbeat entries and sandbox execution budgets
remain business-owned. Sandbox source is emitted only through an admin-only factory and checked again
atomically by Redis. Diagnostic-only committed LLM/image copies were retired; the Google/TTS records
still needed by business readers remain bounded and unchanged in purpose.

The review compared every touched source seam against filesystem baselines, checked retained decorators,
read the new adapters and controller changes, and exercised actual stream, extraction and commit paths.
It found and corrected: an orphan extractor decorator accidentally attaching to the initiative's profile
reader (a failing behavioral test reproduced the extra observer); eager native question serialization;
duplicate JSON parsing of extractor output; off-loop calls touching an asyncio-owned queue; unbounded
entry comprehensions; and strict complexity regressions. Native previews now state when their source was
bounded, rather than claiming the original tree was fully counted. Ordinary viewers cannot receive an
admin script through a mixed-viewer queue. Failure of an optional projection does not become a tool error.

Fresh results, all exit 0: the broad lot selection passed 759 tests (16.85 s); following final review,
the JEV/interests selection passed 334 (5.82 s), and chat/journals/memory/open-loops/stream projections/
sandbox/visibility/file-size guards passed 235 (6.89 s). Real disposable Redis/PostgreSQL presence and
accounting replay passed 18 (9.33 s); native encrypted storage, actual session authentication, owner
isolation and permission withdrawal passed 4 (7.67 s). No skips or warnings in these successful runs.
The first sandboxed integration attempt skipped its database cases; it is not evidence. The required-DB
rerun used disposable services. Integration fixture fixes retain real authentication/SQL: a separate
short ORM session joins the fixture's external transaction, since uncommitted fixture accounts are
intentionally invisible to other connections. Real independent-connection lifetime proof remains lot 7.

Commands use `pytest <listed affected modules> --no-cov -o addopts= -o log_cli=false -q --tb=short`;
the detailed command outputs are in `.tmp/debug-panel-implementation-20261203/lot4-*.log` (local only).
Cold global `mypy src --no-incremental` passes all 5,078 modules. Black/Ruff pass on changed Python files.
`measure_coupling.py --check-cycles` passes with the same 22 cycles. The CC ratchet tightens to 229
hotspots, max 77; no touched existing hotspot grows and no new function reaches 15. Size caps shrink
for the API service, streaming service and accounting service; the deleted builder and newly compliant
interest extraction service leave the frozen list. Unrelated concurrent size improvements are not adopted.

This closes the producer migration, not the complete feature: durable reconciliation, the full explanatory
matrix, final UI, browser qualification and broad coverage are explicitly the remaining lots 5–7.

## Lot 5 — chronological facts and durable reconciliation

The live timeline retains arrival order, producer sequences, operation IDs and separate invocation
segments. A clean transport close is not business success. Waiting, cancellation, parallel model work
and an incomplete elapsed interval remain distinct. Typed plan/catalogue/validation adapters describe
planned work without counting it as an executed act; extraction and source snapshots are passive.
RAG search bounds now come from the arguments resolved before its await, proven while settings change
during the search. Uncaptured limits, reasoning metadata or quotas are not reconstructed from current
settings. They remain unavailable; the existing business gates and prices are unchanged.

An explicit history request requires an attached, owned viewer and the exact discussion revision and
runtime of the run. The existing repositories supply owner-filtered queries; only declared scalar
columns leave SQL. Every family publishes its exact total and a bounded oldest-first page. Decisions,
actions and consultations stay separate. Billing reads the authoritative persisted billed amount,
including modalities, without adding cache tokens twice or repricing calls. A read does not certify
that late charges have all arrived. SQL closes before Redis revalidation; account permissions are read
again before returning. No consultation or decision is created by the diagnostic reader.

The frontend reads only on demand through its private, active lease. Its body is byte-bounded, aborted
with the viewer, checked before decoding and validated against the requested run. Legacy local history
is read only after server attachment, only under the existing owner/discussion/revision key, and reduced
to scalar summaries. It acquires no fabricated run identity. The unscoped legacy key is never read.

Cold adversarial review corrected malformed JSON terminating the entire feed, a native JEV batch that
could violate its own storage schema, unknown timeline segments appearing running, and stale account
authorization after a historical read. The native batch now reports its exact omission. Cohesive source
and native-answer projectors keep existing hotspots from growing; no ratchet allowance was raised.

Fresh evidence: 82 frontend diagnostic tests across 16 files pass (12.82 s), 33 passive source/native/
stream/history-lifetime tests pass (1.24 s), and three real-commit PostgreSQL history cases pass (6.42 s).
The latter cover scope isolation, absent and late bills, paid failure, cache-write accounting, rollback,
exact count beyond the page limit and deterministic ordering. New transport and native batch cases were
first observed RED. Global non-incremental TypeScript and MyPy pass (5,079 Python modules); scoped ESLint
uses the strict new-function ceiling. The backend CC ratchet remains 229/max 77 and coupling 22 cycles.
No additional debt reduction is claimed for unchanged baselines. Browser presentation and exhaustive
cross-surface qualification still belong to lots 6–7.

## Lot 6 — presentation and cold adversarial review

The panel now separates the chronological execution view from the native account-wide JEV view.
The initial lot made each tab own its lease. This was superseded by the user's lot-8
requirement below: both leases and reads now belong to the visible panel. Native tabs, dialogs,
selectors, buttons, semantic badges and the existing resizable pane preserve the application's chrome.
Status and capture limitations precede a run selector, compact summary, collapsed local filters,
invocation segments and lazy event details. Durable facts are an explicit read below the timeline;
refresh retains the previous content and the focused button. The export only projects the loaded
snapshot through the existing technical allowlist; it performs no request and omits observed content.
All six locales carry the new vocabulary. Times use the account zone and display its abbreviation.

Cold review findings were reproduced and corrected before closure: timezone followed the browser;
empty/blank/hexadecimal/negative billed values were misrepresented as money; expanding the last page
lost the keyboard; at enlarged text the sticky chat heading and composer covered one another. The
last correction uses the actual chat container height and text size to let short surfaces scroll
naturally. The browser test reaches both heading and composer and opens event details at 200% text.
It changes no chat controller, request, model, input or message behavior. The final-page control uses
LIA's existing LeavingButton rather than introducing another focus implementation.

The hermetic network guard gained an explicitly registered, exact-path SSE socket, tested over real
HTTP including query/method refusal and cleanup. It still refuses arbitrary API traffic and CONNECT.
Chromium's own denied Google proxy probe is identified separately from page requests, which remain
empty. The discussion fixture lacked the exact Main-detail GET used by the real controller; the
fixture now serves that existing contract. No production API/provider was contacted.

Observed RED: account-zone browser oracle; four malformed money cases; final-page focus under the
repository's Chrome-blur simulation; 640 x 450 with 200% root text. The initial malformed-money oracle
used an incorrect translated label; its corrected replay failed only for the four actual defects.
Final component selection: 268 tests / 32 files, exit 0 (31.24 s); final pagination/money file:
15 tests, exit 0 (5.28 s). CSS/design and the final interaction file: 386 tests / 11 files,
exit 0 (8.98 s). The earlier design-token selection passed 109 / 24 files. Global frontend lint,
installed-lockfile equality, all existing frontend ratchets and non-incremental TypeScript passed.
The final modified files also passed strict ESLint and E2E type checking. No baseline was raised.

Browser infrastructure is disposable: a pinned Playwright image, real frontend source served from a
Linux snapshot inside the existing development container on its own HTTP port, and mocked API/SSE
traffic. The shared HTTPS server was not restarted. Failed infrastructure attempts are not passes:
HTTP against the HTTPS listener failed; a second server reading the host bind stalled compilation;
a run immediately after a hot source copy hit a transient lazy-chunk syntax error and was stopped.
A fresh replay passed; outer bundle and all evaluated module bodies parsed successfully. Later runs
keep the snapshot stable. An outdated OLED button label also failed and was corrected to the actual
accessible name; themes are exercised through the real header control, including its mocked save.

The seven final Chromium cases pass (1.4 min), including zero diagnostic requests/storage after a
hidden-document transition while the normal chat continues. This controls the visibility API input;
it is not a physical operating-system background test. Screenshots actually inspected include the
320px French dialog, German landscape, enlarged English text, desktop light/dark/OLED and narrow JEV.
The dark/OLED native selector is legible when the real theme control owns color-scheme.
The expanded three-engine matrix passes all 27 cases (6.2 min, exit 0), including detail access on small
screens, private export, native lease ownership, permission withdrawal, real-theme controls, account
timezone, hidden-document shutdown and continued chat. All three engines pass axe in the exercised
states. The final-page handoff uses the shared primitive and passes its new behavioral test after this
browser snapshot; the complete frontend gates cover that final source. The final cold TypeScript check
also exits 0. Review verdict: no known blocking defect in this lot; real service fault/load proof and
cross-surface retirement remain lot 7. Physical devices and a screen reader remain distinct, unmeasured
qualification targets, never implied by the browser emulation.


## Lot 7 — integrated evidence (qualification in progress)

### Retirement and final adversarial findings

The import census permitted removal of 80 unused frontend legacy modules and fixtures. Retired
`debug_metrics` and `debug_metrics_update` wire names remain explicit compatibility no-ops; tests give
them metadata getters that throw, proving the old aggregate is not even inspected. The backend no
longer emits these aggregates. The old query-intelligence conversion and stage mapping are removed.
No message trace, run verdict, accounting path or resume state was removed with them.

The global frontend suite exposed two stale contract assertions: the mobile doctrine still called the
panel desktop-only, and the SSE census still required the retired backend frames. Both now describe
the actual mobile Dialog and the explicitly retired compatibility handlers. The focused replays pass
54 and 8 tests respectively. No business handler or mobile visibility guard was weakened.

Cold review also found that the local archive omitted the accounting producer's real cache-write
field names and rejected its scientific decimal notation. A failing round-trip preceded the correction;
the final selection passes 98 tests across 17 files. Decimal text remains text in storage; display
validation neither reprices nor aggregates it. Invalid, infinite and negative amounts stay absent.
Requested and reported model names and the paid failure kind remain distinct.

### Real-service fault, capacity and persistence proof

The final integration command runs `tests/integration/infrastructure/debug_observation`,
`tests/integration/domains/agents/test_debug_history.py` and `tests/integration/test_jev_debug.py`
against disposable services, with `--no-cov -q --tb=short -o junit_family=xunit1` and a JUnit report.
Result: **23 passed, exit 0, 41.46 s, no warnings** (`lot7-real-final.log/xml` in the local evidence
folder). Two actual OS processes exercise lost control delivery, worker death, expiration and reopening.
PostgreSQL's `pg_stat_activity` proves that the scope query releases its transaction before XREAD;
a deliberately open control transaction proves that the oracle can see the failure it forbids.
History tests use committed rows and rollback, exact totals beyond the page limit, account/discussion/
revision isolation, missing and late bills, paid failure and cache-write accounting.

All 32 admitted viewer buffers were filled and churned under the actual production bounds. Redis
reported 42,536,832 bytes at the full point and 33,804,224 after churn; diagnostic content allocations
were zero after closure, and the remaining control records had positive TTLs. These are measurements
of the disposable Redis configuration, not a production worker-heap or end-user latency claim.

### Mutation counterproofs

All fifteen required regressions were detected in isolated test interpreters or Vite transforms;
no mutated production file was written. They cover: always-active capture; wrong revision; delivery
to the newest run; persistence after unmount; eager journal details; duplicate paid extraction;
an awaited producer drain; unknown time converted to zero; prolonged TTL; a retained mutable factory;
renewing a closed lease; publishing after close; missing producer watermark; evaluating a hidden
factory; and awaiting diagnostics from the shared invalidation bus.

The first Lua mutation harness changed the defining module but missed constants already imported by
the real consumer. Those three apparent survivors were invalid experiments, corrected by rebinding
the consumer. Their repeated runs fail at the intended behavioral assertions. Likewise, a frontend
harness import failure was not counted as a detection. The reconciled backend report names the corrected
logs; the four frontend logs contain the actual failing assertions. The unmutated control tests pass
9 cases, the frontend selection 98 cases, and the final real-service run all 23 cases.

### Ratchets, types and documentation

Measured retirement lowers the frontend complexity census from 29 to 23 functions and double
assertions from 104 to 99 across 64 files. The streaming-service SLOC cap decreases from 1070 to 1069,
computed by the repository's updater on a scoped copy and merged for the owned entry only. Global
limits were never raised. Fourteen new protocol/helper/integration modules pass strict MyPy and are
now permanent inputs to `lint:backend`; the full source check passes 5,080 modules and its typed-test
selection 331 modules. The existing French-document baseline loses the three translated diagnostic
documents. The six locale keys and six living-map translations remain aligned.

The user guide, architecture guide, ADR-209 amendment, ADR-063, architectural overviews, debugging
guide, interests documentation, README, index and living maps explain the actual passive protocol,
visibility, partial chronology, rights, retention and distributed stop bound. Documentation validation
uses a filesystem inventory under the Git prohibition; it is explicitly not an index/fresh-clone proof.
Its latest run also reports an unrelated benchmarking link and five alert-runbook paths to retired
Prometheus files; these are not silently reported as a clean global documentation gate.

### Execution incident: prohibited indirect Git inspection

The first full frontend coverage invocation ran the pre-existing `tracked-imports.guard.test.ts`.
That guard invokes `git ls-files -z` in read-only mode. This violated the user's no-Git instruction;
the run was interrupted and the incident disclosed immediately. No Git mutation was executed.
Subsequent Python and Node commands carry a process fence rejecting Git launches, and Git-dependent
guards are explicitly omitted from these local runs. Production tests and their oracles are unchanged.
The omissions are listed by `backend_qualification.py`; the frontend omission is exactly the tracked
imports guard. Index-based qualification remains the user's later Git-enabled gate.

### Browser build and ongoing global gates

A shared development container was recreated during the first global browser run, removing its
private proof server. Its connection failures are infrastructure failures, not product verdicts.
A separate task-owned container now serves a Linux snapshot; the production build passes, including
TypeScript. Eight vendored Superdoc `::highlight` CSS parser warnings remain stated. A prior incomplete
snapshot failed TypeScript on missing test fixtures; adding the real fixtures fixed that environment.
Four independent browser checks pass against the isolated server, including older-server compatibility,
normal chat continuation and hidden-document shutdown. The complete Chromium suite now runs against
the final isolated production build. Global frontend coverage, sequential backend coverage and the final
broader browser matrix are not yet declared complete in this record.

## Lot 8 — owner feedback: lifecycle, full capture and visual explanation

The owner requires capture of both streams for the visible panel, regardless of the
selected tab. This supersedes lot 6's tab-owned native lease. Both capture hooks and
the native read/poll owner now live in `DebugObservationBoundary`. The views remain
mounted but hidden when not selected, retaining the chosen execution and disclosures.
Closing the entire panel still unmounts and stops both owners. No business model,
prompt, quota, ledger or extraction path was added.

The backend's node execution-step metadata says `started` although its only node
producer is called after the node update. The observation adapter reports `completed`
without changing that ordinary SSE metadata. `done` and clean `closed` are technical
completion, not evidence that an act succeeded. Explicit disabled/not-requested
observations are `not_used`; a running operation with no matching end when its
invocation closes is `incomplete`. Matching uses operation identity, never a tool name.

The default overview presents chronological cards, observed costs and token counts,
measured durations with relative bars, and lazy text sections for inputs/context,
choices, outputs and other facts. Technical events and private-content-free export
remain available. Neither the overview nor tab changes fetch new business facts.
Native reads follow the visible panel after attachment. Missing prices remain unknown;
cache tokens are not added to input tokens, and invocation wall time is not compared
as though it were another operation. All six locale vocabularies were updated.

Behavioral red evidence: five backend lifecycle failures; two outcome-projection
failures; a native read expected before tab selection but absent; the three-engine
browser matrix losing the selected execution on tab return; a hostile `__proto__`
field lost by object assignment. Each had its cause inspected before correction.
The last is now a linear Map-based partition preserving ordinary own fields, without
changing prototypes. The browser defect is corrected by retaining the presentation
subtrees, not by weakening the selection assertion.

Current green evidence: 108 diagnostic frontend tests in 19 files, 65 backend
lifecycle/memory/consent tests, strict MyPy on the newly registered behavioral modules,
and a Chromium replay of the selection failure. New frontend functions stay below
CC 15. The first production build passed; its CSS warnings belong to the vendored
editor. The first new browser matrix passed 27 and failed the same selection assertion
in all three engines; it is not counted as a clean matrix. The final build and fresh
matrix are being completed before declaring this lot qualified.

Browser environment defects were kept separate from product verdicts. The isolated
container lacked localhost entries; after fixing its own hosts file, binding the Next
server to `localhost` (rather than `127.0.0.1`) also kept middleware rewrites internal
and stopped a public-route redirect loop. A copied CLI wrapper was repaired by an
offline frozen `npm ci` in the isolated E2E package. No shared server was changed.

### Final boundary evidence and cold review

The final real-service replay passes **23 tests in 41.55 s**, exit 0, with no warnings
(`lot8-real-qualified.log/xml`). The capacity harness now renews its simulated visible
panels, with an incrementing control sequence, through one owned `TaskGroup`. Under
global-suite load the original harness let those panels expire during churn. Production
lease deadlines, admission bounds and the separate expiry oracles were not relaxed.

The seven critical frontend modules (`archive`, `contract`, `frames`, `journey`,
`outcomes`, `state`, `transport`) measure **92.58/88.28/96.49/95.41** percent for
statements/branches/functions/lines. A permanent scoped floor of **90/86/94/93** locks
that result with more than two points of margin. Its verification passes 108 tests in
19 files, exit 0; existing global and native-JEV thresholds remain unchanged.

The three-engine diagnostic matrix passes **30 tests in 7.5 minutes**, exit 0,
including native reads before selecting JEV, chat events arriving while JEV is selected,
selection retention, no extra leases on tab changes and whole-panel shutdown.
Visual inspection then reduced the header footprint and kept tab controls at least
40 CSS pixels tall. The first chronological card is now readable at 320px and on a
720px-high desktop. The final cosmetic build/matrix is recorded separately below.
The final component replay passes **109 tests in 20 files**, exit 0, 27.47 s.

The general browser suite caught an old width scenario assuming automatic opening
from an operator setting. Its fixture now uses the real discussion/observation contract,
an authorized account and an explicit opening. It first proves the resize handle and
diagnostic creation are absent while closed, then retains all original drag/keyboard
geometry assertions. The transport harness passes 20 tests and the E2E type check exits 0.

Current static evidence: full backend Ruff/Black, strict MyPy on **5,079 source modules**
and **333 typed test modules**, exit 0; the capacity helper also passes fresh scoped
Ruff/Black/strict MyPy. Full frontend lint and cold TypeScript pass; the final visual
files pass fresh ESLint, formatting and another non-incremental TypeScript run.
All six locale key sets remain aligned (`lot8-i18n-final.log`).

Global results are kept separate from those boundary passes. The fast backend run
reports **68,286 passed, 30 skipped, one failed**, 982.48 s: the evidence-recipe census
did not see two core-alert recipes. Both are present in the current workspace and its
fresh replay passes all **16 tests**, 3.30 s, without changing that unrelated registry.
The sequential coverage run later reports a source removed during its lifetime
(`agents/drafts/action_models.py`); that mutable-workspace warning is retained rather
than hidden. Filesystem documentary validation reports six existing living references
to retired Prometheus paths and a newly translated unrelated runbook still listed in
the French baseline. No index/fresh-clone or entirely clean global gate is claimed.

The sequential unit coverage gate finishes with **68,307 passed, 30 skipped and 11
deselected**, exit 0, 5,818.45 s. It reports 81% unit-only coverage; this is not the
combined unit/integration coverage gate or a reason to lower its floor. The warning
about the removed source remains a material qualification limit. There is no unawaited
coroutine, unraisable exception, unclosed transport or resource warning in its output.

The expanded browser matrix passes **45 tests in 8.2 minutes**, exit 0, including the
original answer actions and panel-width geometry on all three engines. A final inline
status-label adjustment removes the isolated disclosure marker on narrow screens;
its fresh production build passes and **six focused browser replays pass in 1.6 minutes**,
with axe and inspected desktop/320px captures. The same eight pre-existing vendored
editor CSS warnings remain. All product changes are now frozen for qualification.

The first long frontend coverage pass encounters the deliberately added hostile-key
test against a previously transformed module: **25,951 passed, one failed**, 2,717 s.
Its received value is the pre-fix projection, which omitted `__proto__`; the corrected
Map implementation passes its fresh isolated preflight. To prevent a second mixed-
version measurement, the next whole-suite run uses a filesystem snapshot (19,907
source inputs, SHA-256 manifest), without Git or live environment files. Installed
dependencies are shared by junction, not reinstalled. This is a local immutable-source
proof, never a claim about a Git commit or deployment.

## Usage reassessment — 2026-12-04

The owner repeated that native JEV calls were empty away from their tab, events lacked
useful inputs/outputs, and the overview needed input/output/cache-token and euro bars.
The subsequent request was to step back before making more changes. **Lot 8's functional
acceptance is reopened.** Its passing boundary tests are not evidence that these needs
were met. No application code was changed during this reassessment.

### Confirmed findings

| Finding | Current source and measured consequence |
|---|---|
| Native browser proof was empty by construction | `apps/web/e2e/fixtures/debug-observation.ts` always returns `calls: []`. The browser case checks `nativeReads > 0`, then tests chat events while JEV is selected. It never proves a populated native call captured while another tab is selected. |
| Native integration proof bypassed capture | `tests/integration/test_jev_debug.py` writes through `write_observed_trace` directly. `test_jev_debug_flow.py` replaces `begin_trace`. These remain useful tests of their respective boundaries but do not cover the omitted bridge. |
| LLM observation carries accounting, not messages | `domains/chat/observation.py` publishes `breakdown_entry`, cache-write counts and billing state. `TokenTrackingCallback` receives messages/results, but their contents are not in that observation, and its `operation_id` is null. |
| Tool observation loses useful data | The real `react_started_steps` / `react_finished_steps` produce the business stream's names/status/counts only. The diagnostic adapter copies this metadata. A recognizable argument and result disappear before the diagnostic event. |
| Final response observation loses its answer | `observe_node_updates` does not project `messages`. A completed response update containing a recognizable answer produces an empty `facts` object. |
| Cache is present on the wire, absent from the summary | The real billing producer and safe projector retain cache-read/write counts. `journey.ts` aggregates only input/output counts; `ExecutionOverview` draws only duration bars. This is a presentation omission, not missing vendor accounting. |
| The plan retained a contradictory JEV instruction | Lot 6 still said no capture/poll while its view was not shown. It is now corrected to whole-panel visibility, matching the owner's repeated instruction and the plan's top-level rule. |

### Focused characterization, not a delivery verdict

The scratch probe `lot9_diagnostic_probe.py` runs actual `begin_trace`, `finish_trace`,
`ObservationController`, Redis storage/readback and visibility shutdown against the
task-owned disposable Redis. It uses synthetic data and a random namespace, cleans up
its own keys, and calls no provider or business execution. The same probe passes real
ReAct start/end producers and a response update through the diagnostic projector.

Command, from `apps/api`, with the existing no-Git Python fence and synthetic required
settings inside the probe:

```text
.venv/Scripts/python ../../.tmp/debug-panel-implementation-20261203/lot9_diagnostic_probe.py
```

The qualified run exits **0**, recorded in `lot9-diagnostic-probe-qualified.log`:

- Native capture returns the same call with recognizable input, choice, 42 input
  tokens, 2 output tokens and EUR 0.001; no projection occurs after visibility closes.
- Streamed billing retains cache read 70 and cache write 10, with no input/output text.
- Both real tool events omit their argument/result; the response event omits its answer.
- This is **not a browser or live-provider proof**. The reported JEV user journey
  remains unresolved; its cause is not attributed to tab gating from this result.

The first standalone attempt lacked required synthetic settings and did not execute
the probe. The next sandboxed attempt could not connect to Redis. Neither is counted
as a product failure or passing evidence. The qualified invocation has local network
access to the already-created disposable container. Shared development services were
only inspected, never restarted or changed. Their mounts point at the workspace;
this alone does not establish what a user's browser executed.

### Correction contract

The revised plan's R9A–R9D sequence starts with useful-data assertions across the actual
producer/projector/transport/UI boundary. A fabricated populated event cannot stand in
for a producer that emits none. Each recognizable input, decision and output must be
readable in the interface before claiming completion. The native tab must show a call
created while Synthese was selected, not merely a successful empty GET.

The intended human view has one identifiable operation per step with incoming facts,
declared decisions, outgoing facts, explicit outcome and comparable measures. Duration,
input tokens, output tokens, cache and euros have both readable values and bars. Cache
read/write remain distinct: reads are excluded from normalized input, writes included
in it, with neither added a second time. Elapsed delivery intervals
are not operation runtimes. Parent/child costs, native details and billing events never
create a second charge. Unknown, not used, unavailable and incomplete remain distinct.

Detailed private content is only captured within the authorized visible lifetime,
bounded and shown as inert text with any cut stated. It does not enter the technical
archive or public logs. The debug path does not run a model to explain a choice, replay
an operation to recover missing data, or alter the business prompt, result or ledger.

No additional whole-repository suite was launched in this reassessment. Earlier long
qualification jobs concern the preceding snapshot and cannot settle these findings.

## R9 — Useful execution data and human views, 2026-12-04

This delivery follows the owner's explicit GO after reassessment. All work remains
inline. No provider is invoked, no dependency is added, and no business prompt,
provider routing, quota, ledger, database model or shared development service is changed.
The earlier disclosed indirect Git reads remain in this journal; subsequent Python,
Node and container qualification runs use the no-Git subprocess fences.

### R9A and R9B: producers and ownership

The existing token-accounting callback now inherits a passive observer of real
LangGraph node, LangChain model and tool starts/results. Inputs and outputs are
projected only after the active-visibility check. The callback retains bounded IDs,
ancestry and monotonic starts, never payloads. An exact callback ID travels through
a scoped context variable around the existing accountant; two concurrent calls and
an accounting exception prove that their identities neither mix nor leak.

Explicit parent links attribute a model's measured spend to its enclosing step.
Delivery-only chat facts remain available in Events but do not produce duplicate
human steps. Callback and billing durations describe one call, not two. Plans and
known typed outputs use explicit adapters; arbitrary objects remain opaque.

`tests/helpers/debug_execution.py` executes a real StateGraph, StructuredTool,
FakeMessagesListChatModel and LIA TokenTrackingCallback/TrackingContext. Its complete
normalized output is compared to `tests/fixtures/debug_execution.json`; the browser
loads that exact file through the frontend schema. Only IDs and clocks are normalized.
The model's 100 input tokens with 60 cache reads become **40 normalized input tokens**;
10 cache writes remain included in the input, 20 output tokens and EUR 0.002 retain
the accountant's values. No browser fixture invents richer inputs or outputs.

The JEV integration now runs `begin_trace` and `finish_trace` through the real
ObservationController, encrypted Redis and authenticated HTTP reader. It verifies
native context, choice, input/output counts, euros, ownership and permission
revocation. The browser starts with an empty native feed, stays on Overview while
a native call arrives on the next poll, and only then opens JEV. Both sides of the
journey are proven; this does not retrospectively invent a cause for the originally
reported user-session failure.

### R9C: reading and comparing

Each operation card has readable inputs/context, actual choices, outputs/results,
status and six comparable measures: duration, input tokens, output tokens, cache
reads, cache writes and euros. Model messages have role-labelled text cards. Nested
facts expand progressively; private content is inert text, never HTML. Events also
expose these readable groups beside their technical identifiers.

Separate Durations, Tokens and Euros views rank the captured operations. Parent
subtotals are explicitly labelled; the grand total counts each accounting record
once. Missing figures remain absent, and unbilled captured model calls are named.
Tiny positive charges remain distinguishable from zero in both card headers and
bars. Long comparisons initially show 60 rows, with keyboard-safe progressive
loading. Desktop and mobile use the existing LIA panel/dialog, controls and palette.

The panel boundary continues to own discussion and native observation together,
independently of the selected tab. No new diagnostic reads, projections or timers
run after hiding; already-owned resources are released. On a network partition,
server shutdown remains bounded by the existing lease deadline, not instantaneous.
Technical session archives keep safe billing/visibility flags, never the newly
captured private inputs or outputs. No missing detail is reconstructed by replay.

### R9D: cold review and fresh evidence

Review found and corrected: a projection import cycle, callback override typing,
duplicate duration counting, descendant-spend double counting, a non-versioned
UUID in the normalized browser fixture, missing invocation closure in that fixture,
invalid definition-list markup detected by axe, two backend complexity hotspots,
the tiny-charge header rounding and an unbounded comparison list. Tests first
demonstrated the applicable defects; the scoped checks below verify the corrections.

All logs below are under `.tmp/debug-panel-implementation-20261203/`. They are local
evidence, not a Git-index, fresh-clone, deployment or real-provider performance claim.

| Check | Command / evidence | Result |
|---|---|---|
| Callback and producer contract | `pytest tests/unit/infrastructure/observability/test_debug_callback_flow.py tests/unit/infrastructure/observability/test_debug_execution_contract.py --no-cov -q`; `lot9-projection-green.log` | 10 passed; exit 0 |
| Diagnostic/backend boundary matrix, including the actual complexity guard | `pytest` over core observation, controller, callback, native flow, passive accounting, streaming and diagnostic route tests plus `test_cc_ratchet_guard.py`; `lot9-back-sealed.log` | 102 passed; exit 0; exact file selection below |
| Existing accounting attribution, failure and timeout path | `pytest tests/unit/domains/connectors/test_place_route_accounting.py::test_two_km_correction_files_each_legitimate_call_once[timeout] tests/unit/infrastructure/observability/test_token_callback_slot_attribution.py tests/unit/infrastructure/observability/test_metrics_callback_failure_attribution.py --no-cov -q`; `lot9-accounting-sealed.log` | 9 passed; exit 0 |
| Native capture, real Redis/PostgreSQL and authenticated access | `pytest tests/integration/test_jev_debug.py --no-cov -q`; `lot9-native-integration-sealed.log` | 4 passed; exit 0; disposable services |
| Distributed presence, capacity and streaming ownership | `pytest tests/integration/infrastructure/debug_observation --no-cov -q`; `lot9-presence-sealed.log` | 16 passed; exit 0; disposable services |
| Final frontend scope | `pnpm exec vitest run src/components/debug/__tests__ src/hooks/__tests__/useJevDebug.test.ts --reporter=dot`; `lot9-front-sealed.log` | 115 passed in 19 files; exit 0 |
| Human journey, JEV arrival, hidden-document shutdown, narrow viewports | Playwright `debug-readable-execution`, `debug-jev`, `debug-observation`, `debug-observation-mobile`, Chromium/Firefox/WebKit; `lot9-browser-final.log` | 36 passed; exit 0 |
| Last UI corrections, rebuilt production bundle | Playwright `debug-readable-execution.spec.ts`, all three engines; `lot9-browser-sealed.log` | 6 passed; exit 0; desktop/320px, axe and hidden-panel inactivity |
| Production build | `next build --webpack` with `NEXT_DIST_DIR=.next-proof-final`, two workers, in the task-owned Docker server; `lot9-build-sealed.log` | Exit 0; eight inherited Superdoc `::highlight` CSS warnings |
| Core frontend coverage | Nine core projection/transport modules; `lot9-front-covered2.log` | 93.65% statements, 89.93% branches, 96% functions, 96.26% lines; exit 0 |
| Native view/hook coverage | `lot9-native-view-qualified.log` | Component 100/97.91/100/100, hook 100%; existing floors retained |
| Strict typed proof modules | `mypy --strict --follow-imports=silent` on helper, callback, contract, native integration and value projector; `lot9-test-types-sealed.log` | 5 files; exit 0 |
| All current backend source types | `.venv/Scripts/python -m mypy src --config-file=pyproject.toml`; `lot9-mypy-sealed.log` | 5,090 files; exit 0 |
| Six languages | `task lint:i18n`; `lot9-i18n.log` | Exact key parity; exit 0 |

Backend boundary command, from `apps/api`, using the existing no-Git Python fence:

```text
.venv/Scripts/python -m pytest tests/unit/core/test_debug_observation.py tests/unit/core/test_debug_observation_port.py tests/unit/infrastructure/debug_observation tests/unit/infrastructure/observability/test_debug_callback_flow.py tests/unit/infrastructure/observability/test_debug_execution_contract.py tests/unit/infrastructure/observability/test_callbacks_token_dedup.py tests/unit/infrastructure/observability/test_token_tracking_observation.py tests/unit/infrastructure/llm/test_jev_debug.py tests/unit/infrastructure/llm/test_jev_debug_flow.py tests/unit/domains/chat/test_passive_observation.py tests/unit/domains/agents/services/streaming/test_observation.py tests/unit/domains/agents/api/test_debug_observations.py tests/unit/test_cc_ratchet_guard.py --no-cov -q
```

The core frontend ratchet includes `measurements` and `operations` and is tightened
to 91/87/94/94 (statements/branches/functions/lines), preserving at least two points
of measured margin. The new backend proof modules join Taskfile's strict typed-test
selection. No threshold is lowered and no new exclusion absorbs a regression.

Desktop and 320px screenshots from the last bundle were visually inspected in
`lot9-browser-sealed/`, including the step cards, expanded model message and euro
comparison. The browser data are synthetic; their producers are real, their clocks
normalized. This validates the reading journey and transport contracts, not actual
provider latency, physical-device behavior or deployment readiness of unrelated work.

### Whole-workspace limits

The broad fast unit selection finishes with **68,295 passed, 104 skipped, 25 failed**,
exit 1, in 1,171.77 seconds (`lot9-back-unit-fast.log`). Fourteen failures are Windows
Bash startup failures (entrypoint, pre-push harness and demo build checks); two skill
executor cases encounter Windows error 1920 and a meeting purge test cannot create
its temporary junction. The connector timeout case fails while Redis is inaccessible
and passes the isolated accessible-Redis replay above. Three failures concern the
concurrent Writing work (recent receipts, model-output bounds and a model wall clock).
The route-table guard and debug golden fixture saw changing source snapshots; both
pass fresh isolated replays. The two complexity failures exposed debug code and are
fixed, with the full complexity guard passing in the final 102-test matrix.

`task lint:backend` passes whole-tree Ruff, then stops at Black differences in
`document_generation/renderers/chart_svg.py` and three concurrent document/writing
test modules. `task lint:frontend` passes installed-lockfile alignment, ESLint and
accessibility, then stops at a React-hooks regression in `useWritingFigure.ts`.
The separately run complexity gate names `writing/WordInsertBar.tsx`; cold TypeScript
names six errors in `useWritingFigure.test.tsx`. Double-assertion and world-catalogue
checks pass. These unrelated files are not reformatted or rewritten by this task.

The full frontend coverage gate runs on an immutable filesystem snapshot (19,934
source inputs with SHA-256 manifest), excluding only the Git-dependent tracked-imports
guard to obey the owner's no-Git instruction. The final comparison pagination and
tiny-charge header tests are newer than that snapshot and have their fresh scoped
and browser replays. Its final result is recorded below; no mixed-snapshot
whole-suite result is claimed for the final workspace.

The final filesystem documentation audit exits 0 (`lot9-docs-sealed.log`): no quoted
fact drift, no new/stale French baseline entry, AGENTS mirror aligned. It is not the
Git-index audit. Scoped Ruff, Black (12 files) and frontend Prettier also exit 0.
The debug translation subtree in all six languages is structurally identical
to the coverage snapshot, despite concurrent changes in other translation namespaces.

The immutable-source full frontend gate completes with **25,959 tests passed in
1,901 files**, exit 0 (`lot9-full-front-coverage.log`). All configured global and
scoped thresholds pass: aggregate coverage is 88.42% statements, 82.89% branches,
86.34% functions and 89.95% lines. The output retains jsdom's existing
`Not implemented: navigation to another Document` diagnostic. The command, from
the frozen repository root, is:

```text
task test:frontend:coverage -- --exclude src/__tests__/tracked-imports.guard.test.ts
```

The three task-owned containers were identified by `lia.task=debug-panel-implementation`,
stopped and removed after their checks (`lot9-cleanup.log`, exit 0). Shared dev
services were not stopped or restarted. Screenshots, logs and the immutable-source
manifest remain available in the evidence directory.

The final whole-backend static replay (`lot9-back-lint-delivery.log`, task exit 201,
Ruff exit 1) encounters a newly changed, unrelated syntax error in
`src/domains/writing/figure_numbers.py:122`. It does not invalidate the scoped Ruff,
Black or typed proofs above, and is not repaired by editing another active work area.
The final frontend replay (`lot9-front-lint-delivery.log`, task exit 201) again passes
lockfile alignment, ESLint and accessibility, then stops at `useWritingFigure.ts`'s
React-hooks regression. The final filesystem documentation replay exits 0
(`lot9-docs-delivery.log`).

### Final self-assessment

| Criterion | Evidence and boundary |
|---|---|
| Answers the stated use case | Actual inputs, outputs, declared choices, outcomes, runtimes and recorded spend are readable; native calls arriving away from their tab are tested. |
| Generic implementation | Explicit operation IDs and parent links, existing accounting authority and typed adapters; no pairing by name/time or provider-specific repricing. |
| Reliability and neutrality | Inactive factories remain uncalled, business stream equality holds, concurrent billing identities isolate, denied/closed leases stop capture, partial data and missing measurements remain explicit. |
| Cost, memory and quotas | No model or provider call added; bounded traversal, buffers and displayed lists; no business-memory or ledger mutation. |
| UX and access | Existing LIA surfaces and six locales, desktop/320px, keyboard/focus and axe checks on Chromium/Firefox/WebKit. Physical devices and real providers are outside this hermetic proof. |
| Quality gates | Targeted suites and frozen-source frontend coverage pass. Global live-workspace lint and fast backend-unit failures are separately recorded, never represented as green. |

The requested diagnostic behavior is implemented and supported by these proofs.
This is not an assertion of universal perfection or a release authorization for the
other changes in the shared workspace.

## R10 — Every native JEV call, batch answer and observed cache read (2026-12-04)

### Diagnosis from Docker dev

The latest observed turn returned five calendar items. Its four native JEV calls
(execution mode, memory-reference presence, bounded consultation and event
classification) each had a corresponding retained native trace. The classification
call contained one input item, one question and one answer, with no omitted answer
or context cut. It was not a five-call batch silently collapsed by the view.

Earlier classification annotations were present in the existing cache, and the
bounded observed tool output contained annotations evaluated before this turn.
This establishes cache reuse, not an exact retrospective four-hit reconstruction:
the retained historical projections do not contain all five original inputs. The
new real-Redis integration test independently proves the four-cached/one-new case.
No paid provider call was repeated and no cache entry was altered for diagnosis.

### Changes and invariants

- Each native attempt retains its UUID, including concurrent attempts of the same
  usage and run. A final trace cannot be overwritten by a late pending write.
- The native trace records its exact question count before preview truncation.
  Historical traces keep an unknown count. Batch answers carry the source item's
  own bounded title; time, tokens and euros remain those of the one native call.
- `qualification/observation.py` reports each accepted cache read through the
  existing passive observer. It reports the final cache lookup, once, including
  the re-read under the source claim. Its lazy factory is never called while
  hidden. It neither changes classification policy nor writes business records.
- Cached categories remain distinct from paid calls: zero **new** tokens/euros,
  retained source input, annotation and original evaluation/validity times. A
  cache read is not proof of success of the enclosing tool. Cached snapshots do
  not enter the billing totals and their private content does not enter archives.
- The JEV view reads the already-owned panel observation feed, independently of
  the selected tab. No additional poll, lease, task, endpoint or dependency exists.
  A refused native feed read hides both native and cached private details.
- The top summary distinguishes displayed native calls from observed cache reads
  in the current discussion. Secondary explanations are folded. Existing LIA
  components, theme, inert text rendering and six languages are retained.

### TDD and final focused evidence

Evidence directory: `.tmp/jev-all-calls-20261204/`. The Python and Node subprocess
fences from R9 stay active: commands attempting Git are rejected before execution.

| Check | Evidence | Result |
|---|---|---|
| Red frontend | `red-frontend.log` | 3 failed, 19 passed: missing call/batch/cache presentation |
| Red backend | `red-backend.log` | 4 failed, 4 passed, 26 deselected: missing exact count, cache facts and labels |
| Focused backend | `backend-final.log` | 86 passed; exit 0 |
| Focused frontend | `debug-frontend-final.log` | 118 passed in 19 files; exit 0 |
| Final frontend with coverage | `scoped-ratchet-final.log` | 120 passed in 19 files; exit 0; all strengthened scoped thresholds pass |
| All-usage runtime and registry matrix | `all-usages-unit-final.log` | 102 passed; exit 0 |
| Real Redis/PostgreSQL boundaries, every usage | `all-usages-integration.log` | 25 passed; exit 0 |
| Final browser journeys, every usage | `all-usages-browser.log` | 4 passed; exit 0 |
| Final backend static gate | `lint-backend-sealed.log`, `task lint:backend` | Ruff, Black, whole-source MyPy and expanded strict typed-test selection pass; exit 0 |
| Final frontend static gate | `lint-frontend-final.log`, `task lint:frontend` | Every stage, including non-incremental TypeScript, passes; exit 0 |
| Scoped final formatting/lint | `scoped-static-back.log`, `scoped-static-front.log` | 8 Python files and changed TS/TSX modules; exit 0 |
| Six-language parity | `i18n-final.log`, `task lint:i18n` | Pass; exit 0 |
| Complexity and runtime cycles | `cc.log`, `cycles.log` | Both existing shrink-only gates pass; exit 0 |
| Strict all-usage proof types | `all-usages-types-final.log` | 3 modules; exit 0; the runtime matrix and registry guard join the CI typed-test selection |
| Filesystem documentation validation | `docs-final.log` | Links, maps, quoted facts, language baseline, AGENTS mirror and CLAUDE budget pass; exit 0; no Git-index claim |

The focused coverage measurement includes `JevDebugSection`, `JevCachedResults`
and `useJevDebug`: 100% statements/functions/lines and 98.85% branches. The native
view's branch floor rises from 95 to 96 after measuring 98.38%; the fully covered
cache view receives 98 on all four axes. Existing floors remain in force. Additional
tests cover partial cache facts, missing titles, escaped source text and refusal
after a previously successful read.

The backend tests exercise zero, four and five cache hits with the panel both
visible and hidden, source-title labels, billing neutrality, unchanged returned
classifications, cancellation and optional failure. The integration tests warm four
appointments, request five, then request the fully cached five; they also reverse
concurrent native trace completion and reject a late pending overwrite.

The browser runs against a task-owned Next container and controlled API/SSE
traffic, using the repository's pinned Playwright image. At 1280 and 320 px they
deliver data while Overview is selected, then verify the JEV tab: one native call
plus four cached results, one batch with five named answers, and five distinct
calls of the same usage, then every registered usage's translated title. Revocation
removes private content. After closing, read
and lease-renewal counts remain unchanged past a polling interval. Axe and
horizontal-overflow assertions pass. The final screenshots were visually read,
not only generated; they are under `output/playwright/jev-all-calls-20261204/final/`
and the final all-usage replay is under `output/playwright/jev-all-calls-20261204/all-usages/`.

### All JEV usages, not a calendar-specific collection rule

The owner's clarification applies to the whole registry. The current source census
finds one native client caller, `infrastructure/llm/jev_runtime.py`; every consumer
uses that common capture path. The matrix iterates `JevUsage` itself, not a copied
list: each usage makes two distinct calls under one run, with one or five questions,
visible and hidden, including mixed Choice/Noul answers. It checks unique trace
identity, retained inputs/answers, exact question counts, unchanged billing and
zero projection calls while hidden. The observed discussion's run is deliberately
different, proving that native capture is not limited to the active chat turn.
Real Redis also retains five concurrent calls separately for every registered usage.

The census caught two missing members in the frontend `JevUsage` type:
`execution_mode` and `news_categories`. The new registry-parity test failed on those
exact omissions (`all-usages-red.log`: 1 failed, 2 passed) before the type was fixed.
This was a type-contract drift, not evidence that these two native calls had been
dropped from the string-valued diagnostic feed. The six-language label census and
browser checks cover their display as well. No consumer's prompts, switches,
thresholds, quotas or execution decisions were changed.

### Whole-workspace qualification boundaries

`task lint` is blocked by the explicit no-Git subprocess fence in an inventory
gate. This is not a green full static gate or an automatic approval rejection.
The first `task lint:frontend` run reports type errors in concurrent Live camera
mocks after its other stages pass. Its final replay passes every stage, including
non-incremental TypeScript (`lint-frontend-final.log`, exit 0). The separate E2E type
check still reports a missing Writing usage `kind` in an unrelated capture fixture
(`e2e-types-final.log`, exit 2). Neither work area is rewritten by this task. No
baseline is raised or coverage floor lowered.

The broad backend selection (`task test:backend:unit:fast`, `backend-fast.log`)
ends with 68,809 passed, 30 skipped, 45 failed and 75 setup errors; task exit 201,
pytest exit 1. Git-dependent inventories and isolated-Git-fixture tests are refused
by the subprocess fence. The two other defects are a recurrence timing assertion
(52.26 ms against its 50 ms bound under concurrent load) and the existing semantic
debt gate on routine condition fields. The recurrence case passes its unchanged
isolated replay (`recurrence-recheck.log`, 1 passed, exit 0). No JEV failure appears.

The broad frontend run (`task test:frontend`, `frontend-full.log`) ends with
26,114 passed and 5 failed, in 1,909 files; task exit 201, Vitest exit 1. Two failures
are the Git-dependent tracked-imports guard. Three are concurrent video-pricing
tests calling the then-unavailable `buildVideoPricePayload`. This run observes a
changing shared workspace; the later JEV type fix and two additional partial-cache
tests have their fresh scoped proofs, not a fabricated whole-suite green result.
The output also contains the existing jsdom navigation-not-implemented diagnostic.
The final unchanged isolated pricing replay passes all 50 tests (`pricing-recheck.log`,
exit 0), confirming that the broad run observed a concurrent source transition.

These results qualify the local implementation, not a deployment, actual provider
latency or a physical mobile device. The three task-owned disposable containers
were identified by the `codex.task=jev-all-calls-20261204` label, stopped and removed
after validation (`cleanup.log`, exit 0; no labelled container remains). Their
volumes were not removed. Shared Docker dev services were not restarted or modified.

The final cold review found no remaining JEV-specific defect in the tested scope:
one common capture path, registry-driven completeness, per-attempt identities,
explicit batching/cache semantics and measured hidden-panel inactivity. Retention
and projection remain bounded and stated in the interface. An expired or previously
uncaptured detail is not recreated, and the unrelated broad-gate findings above
remain disclosed rather than converted into a claim of universal success.

## R11 — Independent node/model comparison filters (2026-12-04)

The requested change is presentation-only: **All / Nodes / Models** in each of
**Durations**, **Tokens** and **Euros**. The overview owns one selection per view,
so changing tabs preserves each choice. The shared `FilterChip` provides translated
pressed-state semantics and native keyboard activation. All six locales are updated.
Closing the overview discards these preferences; nothing is stored or fetched.

Filtering runs before measurement ranking and pagination. Each bar uses the largest
matching measurement as its scale. An empty selection says that no measurement is
available. **All** retains the previous operations, including measured tools;
**Nodes** and **Models** select the exact event kinds. No measurement is recomputed,
no parent/child amount is added to the total, and incoming events keep the selection.
The collector, lease ownership, business execution, prompts and accounting are unchanged.

### TDD and current evidence

Logs are in `.tmp/debug-comparison-filters-20261204/`.

| Check | Command or evidence | Result |
|---|---|---|
| Red selection tests | `red.log` | 3 failed, 2 passed: the filter did not exist |
| Final debug behavior and coverage | `task test:frontend:coverage -- src/components/debug/__tests__ --coverage.include=src/components/debug/ExecutionMeasures.tsx --coverage.include=src/components/debug/ExecutionOverview.tsx --coverage.reportsDirectory=../../.tmp/debug-comparison-filters-20261204/coverage`, `coverage-final.log` | 121 passed in 18 files; exit 0 |
| Browser | Pinned Playwright image, `debug-readable-execution.spec.ts`, Chromium, `browser-verified.log` | 2 passed; exit 0; English at 1280 px and French at 320 px |
| Complete frontend static gate | `task lint:frontend`, `frontend-lint-final.log` | Installed dependency alignment, ESLint, all frontend ratchets, catalogue and non-incremental TypeScript pass; exit 0 |
| Whole frontend behavior | `task test:frontend`, `frontend-full.log` | 26,126 passed, 2 failed; 1,909 files; task exit 201, Vitest exit 1; both failures are prohibited Git inventory calls |
| Six locales | `task lint:i18n`, `i18n.log` | Exit 0 |
| Changed frontend formatting | `format.log`, `format-final.log` | Exit 0 |
| Filesystem documentation validation | Project Python, `docs_without_git.py`, `docs-sealed.log` | Links, maps, quoted facts, language baseline, AGENTS mirror and CLAUDE budget pass; exit 0; no Git-index claim |
| Disposable environment cleanup | `cleanup.log` | Exit 0; no task-labelled container remains; no volume removed |

The measured comparison/overview scope is 97.70% statements, 89.15% branches,
94.44% functions and 98.66% lines. A new scoped ratchet in `vitest.config.mts`
retains at least two percentage points of margin without lowering any existing floor.
The bilingual behavioral tests cover independent selections, keyboard focus and
activation, rescaling, token submetrics, live data, unchanged totals, empty results
and filtering beyond the first page. Existing debug lifetime tests remain green.

The browser uses the backend golden trace through real, test-owned SSE sockets.
It checks both filters in all three views, operation kinds, values and counts,
horizontal overflow and axe findings. After closing, both observation leases close
and the request counters remain unchanged beyond the renewal interval. Desktop and
mobile screenshots were visually inspected in
`output/playwright/debug-comparison-filters-20261204-verified/`.

The first browser setup failed before these comparisons: its copied development
environment pointed at another API origin. The captured trace identified that URL;
the isolated server was recreated with `NEXT_PUBLIC_API_URL=`. The test oracles and
production transport were not relaxed. Initial static checking also rejected four
Testing Library role-query options copied from Playwright; these were corrected
to the library's exact string matching, then the debug suite passed again.

### Cold review and qualification boundary

The review followed the controls through the existing journey, measurement,
pagination and visibility owners. Filtering creates no asynchronous work and changes
neither the capture scope nor its lifetime. Shared controls and theme tokens retain
the application's interaction and visual patterns. No new dependency, API, database
state, prompt, quota rule or billing path is introduced. No remaining defect was
found in this change's tested scope.

The whole-frontend run ends with 26,126 passed and two failures in
`tracked-imports.guard.test.ts`: both try to inventory Git-tracked files and are
refused by the explicit no-Git subprocess fence. No other test fails. The output
also carries the existing jsdom navigation-not-implemented diagnostic. This is
not a green whole-suite verdict. The final test-only role-query option cleanup
has the fresh scoped and TypeScript checks above; the comparison implementation
was unchanged during the broad run. This work makes no Git-index, deployment, paid-provider or
physical-device qualification claim. No Git operation or sub-agent was used.

## Whole-panel acceptance review

On 2026-12-04 the owner asked whether the entire panel could be relied on. The
focused suites then passed. Independent replays exposed the following limits
before the fixes recorded below.

| Scenario | Result on the current code | User-visible consequence |
|---|---|---|
| Keep a chat viewer open for 72 successive invocations in the same discussion. Exercise the real capture scopes and Redis admission, then independently feed the browser reducer. | Redis admitted turns 1 through 64 and returned `producer_capacity` for turns 65 through 72. The reducer separately retained turn 64 as its newest. Each invocation creates a producer identity. Both limits count identities since opening the viewer. | Eviction of older events frees no producer slots. A person can keep the panel open and stop seeing new turns. |
| Write 35 distinct JEV attempts for one run under an active lease before the next read. Use the production encrypted write and read paths on Redis. | All 35 writes succeeded. The read returned the newest 30. The five oldest IDs were absent. The page reports its retention limit and lifetime, with no count for displaced attempts. | A short burst can disappear in part before the person first opens the JEV tab. This applies across registered usages and is independent of batching or cache hits. |
| Archive an invocation start and a running node before their terminal events, then reload the scoped archive through both presentation models. Separately archive a source explicitly marked disabled. | The invocation and node still displayed `running`. The disabled source changed from `not_used` to `observed`. | The reopened panel presents an unverified current state and loses a previously known verdict. No hidden capture is required to display the distinction correctly. |
| Inspect closed-panel ownership from the workspace through the responsive hook. | The closed slot unmounts both diagnostic collectors. The outer workspace still subscribes to media-query changes. The chat runner also binds a lightweight local observation context on entry. | Closing stops capture and polling on the exercised paths. A resize can still wake panel code while closed. |

The front run (`task test:frontend -- src/components/debug src/hooks/__tests__/useJevDebug.test.ts`)
passed 125 tests in 20 files. The focused API unit run passed 135 tests. The API
integration run passed 39 tests on disposable PostgreSQL and Redis, including lease
closure, ownership, native JEV storage and billing history. All three exited 0.
The actual reducer, archive and display projections were used for the interrupted
state replay. The Redis replays used synthetic inputs. They neither reconstruct
the owner's past Docker turn nor measure a paid provider or a physical device.
Review logs are in `.tmp/debug-panel-review-20261204/`. No product code was changed
in this review. Both disposable service containers were removed after the checks.

## Four acceptance fixes

The replays use synthetic events, the production Redis transitions and a real browser.
The browser receives controlled HTTP and SSE traffic. Native accounting tests run
the actual decision runtime with a deterministic provider. These tests do not replay
an individual's private appointments or spend money on a provider.

| Lot | Failing observation | Correction and cold review |
|---|---|---|
| Continuous discussion | The 65th distinct producer stopped progress on both sides. | Redis and the web reducer rotate the oldest replay watermark within their existing bound. A continuous viewer reaches turn 72. Repeating the first event cannot duplicate it, and a later fact from that producer can still arrive. The browser keeps recent runs under its separate history limit. |
| JEV from Summary | History retained 30 of 35 distinct calls between reads. | Each active account viewer receives the encrypted native updates on its existing diagnostic stream. The tab merges recent history and live stages by native call ID. The Redis replay checks two authorized viewers and a foreign account. On desktop and narrow mobile the first five calls remain accessible alongside the other thirty. Under buffer pressure the reader counts missed ordinals. Closing a paused HTTP reader retires its authority before another batch can leave. |
| Reopening | An archived unmatched start remained running, and an unused source became observed. Closing quickly could lose the last visible batch. | A visible commit archives only allowlisted facts and source verdicts. The display keeps observed terminal facts, calls an unmatched archived start incomplete and preserves explicit non-use. The browser closes immediately after the verdict appears, checks the persisted scrubbed fact and reopens across a blind interval. |
| Hidden panel | The closed workspace subscribed to the viewport, every turn entered a diagnostic scope, and a late native result could prepare a capture closure. | The real toggle releases the breakpoint listener. The admission already owning the conversation supplies public invocation coordinates. A visible fact alone creates diagnostic sequence state. Hidden native starts, saves and late results stop at presence. The replays count factory evaluations, stream closures, fetches, history reads and renewals. A blocked or unavailable observer cannot affect the turn. |

Closing aborts the browser readers immediately. Redis rejects publication against
a closed lease. A lost close is bounded by the configured lease deadline. Work during
a blind interval contributes no invented duration, outcome or cost to the archive.

The browser replays are in [the execution journey](../../../apps/web/e2e/smoke/debug-readable-execution.spec.ts)
and [the native calls journey](../../../apps/web/e2e/smoke/debug-jev-batches.spec.ts).
The independent service replays are in [Redis presence](../../../apps/api/tests/integration/infrastructure/debug_observation/test_presence.py)
and [native delivery](../../../apps/api/tests/integration/test_jev_debug.py).

### Verification on disposable services

| Check | Command or entry point | Verdict |
|---|---|---|
| Chat, native decisions, observer, callback accounting and runner closure | Scoped pytest over the debug core, controller, runner, native runtime and accounting tests | 135 passed. The six complementary extraction, batch and verdict modules passed 63 tests. The open-loop fixture now gives the extractor and its admitted discussion the same owner, exercising the actual consent check with capture both off and on. |
| Redis and PostgreSQL | `python -m pytest -q --no-cov tests/integration/infrastructure/debug_observation tests/integration/test_jev_debug.py tests/integration/domains/agents/test_debug_history.py` | 42 passed. The burst enters through native capture, crosses the asynchronous writer, produces an initial and a settled frame per call, and reaches both authorized viewers. Recent history still contains 30 distinct calls. |
| Sequential execution | pytest-cov over the affected core, runner dependencies, open-loop extraction and integration modules | 166 passed. Coverage with branches was 88% across the five measured API modules. This is a scoped measurement. |
| Browser state and source projection | Vitest over `src/components/debug` and `src/hooks/__tests__/useJevDebug.test.ts` | 131 passed in 20 files. The live native merge reached 100% on statements, branches, functions and lines. CI now enforces 98% on each axis for this module. |
| Rendered journeys | Playwright Chromium over the five `debug-*.spec.ts` smoke files, against an isolated Next.js dev container | 15 distinct scenarios passed. These cover the continuous 72-turn session, 35 calls received on Summary, reopening, revocation, viewport changes, hidden documents, keyboard dismissal and the measure filters. Desktop and emulated mobile use the actual layout. |

Both `task lint:backend` and `task lint:frontend` exited 0, including the
frontend complexity, accessibility, hook and double-assertion ratchets and cold
application type check. Six-locale parity, the scoped browser type check and the
filesystem-only documentation audit also exited 0. The broad E2E type check
also includes the Spaces screenshot fixture, which omits the required
`WritingAssistUsageItem.kind` field. The focused E2E type check exited 0.

`task test:backend:unit:fast` reported 68,954 passed, 30 skipped, 51 failed and
75 setup errors on the shared workspace. The process fence refused Git-dependent
guards before the command could run. Both panel-related open-loop cases were
fixed and replayed in the 63-test run above. A separate replay passed the route
timeout case and the metric label case in isolation. The diagnostics recipe guard
still reported the out-of-turn alert `OutOfTurnRunsFailing` without a recipe.

`task test:frontend` reported 26,156 passed and two failures in
`tracked-imports.guard.test.ts`. Both tried to execute Git and stopped at the
process fence. The two broad test tasks exited 201 (suite exit 1).

The browser used the installed desktop Chrome and emulated viewport sizes, with
local services and controlled SSE. Its runner emitted the Node colour-environment
warning. The three labelled containers were removed after verification.

## Docker dev cold review (2026-12-04, afternoon)

### Live calendar and accounting

Two read-only calendar requests ran through the signed-in French chat on the shared
Docker dev stack. Both started after the discussion observer attached. The default
execution view selected **Synthèse** as soon as the first event arrived. That view
stayed selected until the assistant finished each reply. **Appels JEV** was then
read against the execution ID in each article. The comparison used the individual
appointment labels in memory. This evidence contains only aggregates.

| Observation | First read | Second read |
| --- | ---: | ---: |
| Native JEV calls matched to the turn in the browser and PostgreSQL usage log | 4 | 4 |
| Native appointment classification requests | 1 | 1 |
| Appointment questions sent / answers received | 5 / 5 | 1 / 1 |
| Appointment results served from the classification cache | 0 | 4 |
| Appointments explained, with the same five distinct labels across both reads | 5 | 5 |
| Classification tokens, input / output | 2,950 / 188 | 808 / 40 |
| Classification cost shown, EUR | 0.00011444 | 0.00003134 |
| Whole-turn input / output / cache read / cache write tokens | 95,007 / 3,487 / 0 / 34,768 | 57,700 / 4,358 / 34,768 / 0 |
| Whole-turn observed cost shown, EUR | 0.039271 | 0.026833 |
| Persisted turn total, EUR | 0.039269 | 0.026832 |

The four token measures agreed with the usage rows. The live cost adds the observed
charges. The database accumulates its turn total in a six-decimal column across
persistence batches. The observed differences were two and one millionths of a euro.
Each completed summary showed zero steps still in progress. During preparation the
dev API health check timed out. The health check recovered after the API completed
startup. Reopening the panel attached both observers before the first request.

### Closed panel

The API received two closing requests for the two scopes. No subsequent diagnostic
request started during the next 58 seconds measured in the dev access log. The Redis
active-viewer and reservation indexes both had zero members. The interrupted-work
and hidden-document browser checks additionally exercise a continuing chat, late
callbacks, archive writes and renewals.

### Reproduced findings and acceptance checks

1. **Reopening loses the cache count.** Immediately before closing, the second turn
   explained one appointment through JEV and four through the cache. After reopening,
   eight native articles were still shown and the discussion cache count read zero.
   The [archive](../../../apps/web/src/components/debug/archive.ts) strips the source
   marker required by the [cache view](../../../apps/web/src/components/debug/components/sections/JevCachedResults.tsx).
   Preserve a technical count or explicitly state that it is unavailable. Verify
   that private labels and inputs stay out of storage and export.
2. **The appointment result names the wrong producer.** The classification article
   described its result as a generative extraction proposal awaiting validation.
   The [classification service](../../../apps/api/src/domains/agents/services/qualification/service.py)
   sends the accepted annotations after the cache write. The [result component](../../../apps/web/src/components/debug/components/sections/JevObservedResult.tsx)
   applies the extraction label to every usage with an observed result. Verify the
   attribution on both a classification and a genuine extraction observer.
3. **An unavailable history endpoint blanks a healthy live JEV view.** In an
   isolated browser, one native article was visible. History then returned HTTP 503,
   a second live call arrived, and the observation continued renewing. The view
   showed zero articles until history recovered. An empty successful history page
   immediately restored both. The [feed](../../../apps/web/src/components/debug/components/sections/JevDebugSection.tsx)
   hides every article on a history error. Distinguish temporary history failure
   from authorization loss and exercise both outcomes with an active stream.
4. **Chat buffer eviction reports false transport loss.** A disposable Redis ran
   the production writer and SSE reader at the normal 1,000-event buffer limit.
   The reader consumed all 1,003 sequence numbers exactly once, in order, before
   each subsequent write. The stream still reported three dropped events. The
   [Redis writer](../../../apps/api/src/infrastructure/debug_observation/_scripts.py)
   increments the loss count on every chat eviction. The [reader](../../../apps/api/src/infrastructure/debug_observation/feed.py)
   then reports it as a gap. Exercise both a fast reader and a lagging reader and
   count missing delivery separately from local history eviction.

### Verification on this snapshot

- The focused frontend suite passed all 131 tests. The API observation, routing,
  JEV and classification suites passed all 153 tests. Six-locale key parity passed.
- All 15 Chromium journeys passed on the full repeat with retries disabled. They
  covered 72 turns, a 35-call JEV burst while the summary stayed selected, reopening,
  visibility changes, measure filters and mobile layouts down to 320 px. On the
  first run, the cold Next.js navigation timed out once. The affected test also
  passed on its own. The separate HTTP 503 reproduction passed with controlled
  traffic. The 72-turn replay and 35-call burst used fixtures.
- The isolated Redis probe delivered all 35 native call IDs. Its bounded history
  retained the latest 30. The chat probe reproduced the three spurious losses
  described above. Both temporary containers were removed after the runs.
- The release-wide gates were outside this review. The calendar table above is
  from the shared dev deployment with its configured providers and the real chat.

## Corrections and configured models (2026-12-04)

| Lot | Reproduction before the fix | Verification after the fix |
| --- | --- | --- |
| Session history | Four known calendar cache hits became zero after closing the panel. | Reopening restores the count from a technical receipt. A legacy receipt with the dedicated cache phase is readable. An unknown source stays unknown. The archive and export omit appointment text and classification results. |
| JEV result provenance | The classification article labelled an accepted decision as an extraction proposal. A hidden observer could still load its preview. | The producer identifies accepted classifications and pre-validation extraction proposals separately. Hidden readers make zero preview calls. Each actual native request keeps its batch and each cache hit stays separate. |
| JEV history and live capture | An HTTP 503 emptied the view while native events continued to arrive. | Starting with 35 calls on Summary, a new live call remains visible during a 503. A successful empty history preserves it. Revocation clears access and capture. A keyboard user can retry from the same focused control. |
| Transport and retention counts | Redis stream trimming charged a caught-up viewer for lost events. A loss-only update disappeared after reopening. | A real Redis consumer received all 1,003 events with zero lost. A delayed consumer missed exactly three ordinals. Deliberately refused events and browser history eviction are counted independently. The 72-turn browser replay retained its latest turn, 52 evictions and three missing events through two reopenings. |
| Model identity | Six of fourteen historical model rows lacked the provider. Flattening the real ReAct callback manager also removed the runnable parent. | A callback records the requested model before its result. Direct extraction and embedding paths capture the configured client. A genuine graph with two visits to the same node links both models and both direct bills separately by task UUID. Billing outside the graph stays unassigned. An ambiguous coordinate never attributes a bill to either node. |

### Verification on the shared Docker dev deployment

Two read-only Pipeline turns requested the next five appointments with **Synthèse**
selected throughout. The first classification batch had five questions and five
answers. On the second turn one appointment was classified and four came from the
classification cache. Each turn made four native calls across all JEV usages.
The account view showed 16 calls and eight cache hits before and after reopening.
The finished turns showed no step still running.

A subsequent ReAct turn returned five appointments. All 16 model rows named the
provider and the requested model across **Durées**, **Tokens** and **Euros**,
including after reopening. It used Anthropic, DeepSeek, TypeSafe and Google.
The account view kept its 11 native calls and eight cache receipts. During the
following 566 seconds with the panel closed the API received zero debug requests.
A separate closed-panel check queried the lease store and found zero active
observers and zero pending reservations.

The account feed and session archive have different retention windows. The counts
above are before/after pairs within each check. Calendar titles and account or
execution identifiers are omitted.

### Regression evidence

The scoped pytest run passed 432 cases, including direct billing with partial
adapter metadata and the logical file-size guard.
The separate 44 integration cases exercised PostgreSQL, disposable Redis and
multi-worker lease expiry. The 21 Vitest files passed 145 tests. The observed
frontend coverage on the diagnostic modules and hooks was 93.66% statements,
90.44% branches, 93.58% functions and 95.58% lines. The six locale files passed
key parity. The cold TypeScript check for the browser tests also passed.

The browser fixture now runs the exact callback enrichment helper used by ReAct
and the response node. Its model callbacks have no runnable parent. Chromium at
1280 and 320 pixels displays the configured provider, requested alias and reported
revision under both filters in all three comparisons. This check reproduced the
failure on the older compiled Next.js bundle before passing on the fresh build.

The final Chromium run passed all 15 journeys in 3.2 minutes with retries disabled,
including 72 turns, all 35 JEV calls collected on Summary, both reopenings,
keyboard focus, hidden-tab traffic and the mobile comparisons. One earlier mobile
run timed out before the panel opened. The journey now waits for the selected
discussion and its hydrated trigger, opens once and checks that capture attached.
The two disposable test containers were removed. A standalone process in
`lia-api-dev` also reproduced all nine golden receipts exactly, including the
common graph task, provider, requested alias and reported model.

`task lint:frontend`, `task lint:i18n`, `task lint:cc`, `task lint:cycles` and
`task lint:mypy-debt` passed. The project MyPy run passed on 5,113 source files.
Ruff and Black accepted the panel changes. The latest full `task lint:backend`
was stopped by Black on a concurrently edited file outside this work,
`tests/integration/infrastructure/streaming/test_orphan_recovery.py`. The
repository-wide suites that invoke Git were outside this qualification.

### Outstanding verification on the shared database

After the change linking parentless calls to their actual node, a fresh five-item
calendar request from Summary received HTTP 500 before graph admission. PostgreSQL
reported SQLSTATE `42703`. A read-only schema check found revision
`c63f9e1ad2b8` and no `conversation_executions.liveness_attested` column. The
concurrent execution-recovery work introduces it in `e8d1c4a7b902`.
The calendar runs above are live evidence for capture and model identity. The
post-change node linkage is verified in Docker and Chromium on the reference
trace. Its final live calendar check awaits the shared database migration.

## Exhaustive review and readability pass (2026-12-04, evening)

The owner reported partial details (« Détail partiel ») and a hard-to-read step view,
labels standing above their values. Every finding below was reproduced before its fix.

### Capture: why details were partial

- The copy cut every real model input: 24 KB of text per event and 4,096 characters per
  string, against response inputs of 13 k tokens at the median and 25 k at p90 (dev
  stack, 30 days). Texts were cut from their end without saying where.
- Standard scalars outside `str`/`int`/`float` (`StrEnum`, `IntEnum`, `datetime`, `UUID`,
  `Decimal`) became `None` plus « partial ».
- Script fields were withheld from administrators too.
- The analysis, the routing decision and the plan crossed as `unavailable_type`, and a
  node's input copied the whole graph state at every step.
- A model reply lost its reasoning and the provider's stop reason.

Decision (ADR-209 amendment 2026-12-04): a 256 KiB event bound, a two-pass fair copy
(water-filling: short texts whole, long ones cut in their middle, both ends kept),
every loss written in place as a marker, standard scalars read through their base
classes, scripts kept for administrator leases only, a node's input as an index of
the state, the agents domain's data contracts by their declared fields.

Cold-review defects found and fixed in this pass, each with a test that failed first:

- A cut past the exact-measure bound could keep more characters than its text (head
  and tail overlapping, a negative omitted count) and could triple the event's size on
  an under-estimated wide script (510,243 bytes against 262,144). The kept ends are now
  measured and a cut always omits at least one character.
- A step merged its events' data shallowly: a later `inputs`/`outputs`/`facts` erased
  the earlier one's fields. Containers now merge field by field, and the merge builds
  own properties, so a `__proto__` field stays data.
- Loss markers inside a message's content or tool calls read as raw JSON or as a call
  named « ? ». They now read as loss notes in place.
- A duration of 119.6 s read « 1 min 60 s »; dollar estimates read « 0,050000 $ » in
  every language.

### Presentation

Property sheets put each short value on its label's line; long texts, conversations,
lists and records stand under their own heading. Every key of the agents' state has a
label in six languages (a unit guard holds the list complete); a field nobody labelled
reads as its own key in code type, never as English invented from it. The « show more »
buttons agree with their count and name what they page; the comparison's help has its
own title; the capture notice counts what was cut, left out, masked or unreadable.

### Verification on this snapshot

- Backend: the 33 unit test files touching the observation pipeline passed (446 tests),
  including the new projection, value-adapter and state-label guard tests. Ruff, Black
  and MyPy accepted the changed modules; `task lint:cc` held (228 functions at CC 15 or
  more against a baseline of 229).
- Frontend: the panel's 22 test files passed (176 tests). `task lint:frontend` passed
  (installed lockfile, ESLint, a11y, React-hooks, complexity and double-assertion
  ratchets, a non-incremental `tsc`). Three functions this pass had pushed to CC 15 or
  more (`TextBlock` 19, `partsOf` 16, `MessageCard` 16) were split into pure helpers and
  components before the gate. The whole frontend unit suite ran 26,251 tests:
  26,250 passed. The one failure, `tracked-imports.guard.test.ts`, names the new panel
  modules this pass created (`facts.ts`, `format.ts`, `glyphs.ts`, `FactValues.tsx`,
  `FactList.tsx`, `MessageThread.tsx`), which git does not hold yet; staging them with
  this work clears it. Its four other entries belong to the concurrent writing work.
- i18n: parity across the six locales holds; an integrity pass found no empty or
  truncated value.
- Documentation: in preview mode `doc_audit`, `doc_facts` (no drift), `doc_language`,
  `doc_maps` and `agents_mirror` passed. The plain `lint:docs` run reports one living
  link to `apps/api/src/infrastructure/streaming/live_orphans.py`, an untracked file of
  the concurrent execution-recovery work, which clears once that file is staged.
- Browser: an isolated production build served on port 3102 inside `lia-web-dev` ran the
  readability journey and the five existing debug journeys (20 tests): 18 passed. The two
  JEV failures looked for the old `<pre>`; the spec now reads the named region, which
  is the only scrolling box. Specs importing application modules need a Linux root
  `node_modules`: `lia-e2e-root-nm-v61` mounted read-only on `/repo/node_modules`.

Not verified on this snapshot:

- The final rebuild, after the cold-review fixes, stalled in « Creating an optimized
  production build ». Its `next-build` process stayed in uninterruptible sleep after
  SIGTERM and SIGKILL. `lia-web-dev` then held 31,433 tasks, and `runc` could no longer
  start a process in `lia-web-dev` or `lia-api-dev` (« OCI runtime exec failed »). The
  dev web server still answered. A restart of `lia-web-dev` is the owner's decision; the
  six journeys and the captures must be replayed on the final code afterwards.
- No paid chat turn was played: a live check of the capture needs the owner's budget.
