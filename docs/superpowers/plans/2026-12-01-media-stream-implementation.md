# Stream — implementation evidence

Authority: the owner's 2026-12-01 instruction to implement every lot of the
[accepted plan](2026-11-30-media-stream-plan.md), inline, without Git or subagents.
No deployment is included. Each entry describes actual evidence, not future qualification.
Detailed logs and source snapshots are retained in the local working evidence directory
`.superpowers/sdd/2026-11-30-media-stream-plan/`.

## L11 — Final qualification and operational correction

The final review is inline, against actual sources and executable boundaries. It is not an
independent review, a live-provider certification or a declaration that the shared repository
is globally green. The concurrent News work remains present. No deployment was performed.

### Findings resolved

- Complete the series domain's availability, habit-use classification, skill classification,
  independent routing corpus, consultation labels and mutation labels. An all-flags-open boot
  exposed missing readers that a Media-only test run did not exercise.
- Match effect names by both TMDB kind and number. A series and a film carrying the same
  number cannot borrow each other's title, regardless of registry order; historical film
  and broadcast-film records remain readable.
- Keep paid-search receipts visible when the AI producer is disabled, on all three tabs.
  The shared search area gates new acts and preserves the original result, cost and errors.
- Retain one visible-time polling budget across component unmount/remount. Hiding a surface
  pauses it; a new explicit gesture alone gets a new budget. A failed GET never repeats a POST.
- Keep unresolved browser identities when storage is full or corrupt; only settled identities
  may be reclaimed. The boundary has a measured, enforced scoped coverage floor.
- Restore six-language card wording, French non-breaking spaces, central language resolution
  and the published prompt-prefix vocabulary. Move existing semantic definitions to their
  owning module and share film-offer projection to keep the size ratchets.
- Group Media's four completeness checks behind `domains/media/registry.py`. The startup
  door and its fail-fast behavior are unchanged; the shared startup module shrinks below
  its logical-SLOC cap without increasing a baseline.
- Isolate public genre/provider cache keys in scripted integration fixtures on disposable
  Redis DB 15. Previously retained reference data made the next fixture observe the wrong
  source response after a restart. No production cache policy was relaxed.
- Update browser fixtures to the complete typed preferences contract, including campaign
  captures. The settings journey now proves distinct film/series genres, keyboard control,
  persistence across reload and read-only state under the capability switch.
- Correct the development environment after the owner reported missing
  `@noble/hashes/sha2.js`: the host and isolated builds had the pinned dependency, but
  `lia-web-dev` still carried an older root manifest/lockfile and lacked it. Copy the current
  manifest and lockfile, install frozen dependencies using the container's existing pnpm
  store, then restart only that web container to clear its negative compilation cache.
  The installed-lockfile guard validates all 77 direct dependencies, the SHA-256 known
  vector passes and `/en/dashboard/media?tab=stream` answers HTTP 200 without that error.
  This missed environment synchronization was part of this delivery, not a user setup issue.
- After a later external recreation reproduced the missing dependency, replace the manual
  synchronization with a durable dev contract: root workspace inputs mounted read-only,
  the current mounted entrypoint, validation of every direct dependency and frozen repair.
  Recreate only `lia-web-dev` and recheck all 77 direct dependencies and SHA-256 import.
  The production build below also starts from a fresh frozen install. Initial plain-HTTP
  development probes reset because this dev server uses HTTPS; they are not accepted proofs.
- Apply the owner's correction to independent Cinema and Stream lists throughout SQL,
  API, browser writer, assistant manifests and retained-record views. The unique key now
  includes list scope; each list has its own existing configured ceiling. Historical films
  remain in Cinema and series in Stream because old film rows carry no tab-origin evidence.
  Cinema's list no longer reads or renders TV broadcasts. Separate film details and optional
  alerts retain their existing contract, with Cinema membership only.

### Measured evidence

Counts describe their individual runs and overlap; they must never be added together.
Paths below are relative to the local `L11/` evidence directory.

| Boundary | Result | Evidence |
|---|---|---|
| Media, briefing, assistant and affected guards | 3,005 passed; exit 0 | `backend-accepted.log` |
| Full Media integration, real disposable PostgreSQL/Redis | 157 passed; exit 0; sequential | `integration-qualified.log` |
| Effects and all-flags-open startup after typed-label correction | 116 passed; exit 0 | `effects-startup-green.log` |
| Registry extraction, corrupted declaration and size guard | 44 passed; exit 0 | `registry-extraction-green.log` |
| Media frontend including retained paid search | 293 passed; exit 0 | `frontend-search-green.log` |
| Critical browser identity/polling coverage, floors enforced | 258 passed; exit 0; 95.80% statements, 89.28% branches, 100% functions, 98.63% lines | `coverage-critical-enforced.log` |
| Cold application TypeScript and separate E2E TypeScript | Both exit 0 | `types-final.log`, `e2e-types-qualified.log` |
| Cold canonical MyPy before final registry extraction | 5,009 source files; exit 0 | `mypy-canonical-final.log` |
| Ruff/Black over the recorded Python scope | 221 files; exit 0 | `owned-static-closure.log` |
| Runtime Media size and complexity | 90 files; maximum 469 logical SLOC, maximum function CC 14 | `media-metrics.json` |
| Six-language parity, CI parity, lockfiles, hygiene | Pass; exit 0 | `i18n-qualified.log`, `static-shared.log` |
| Frontend strict hooks, accessibility, complexity, double assertions | Pass at unchanged or tightened baselines | `lint-frontend-final.log`, `cc-frontend-final.log`; double-assertion command below |
| Empty-database full migration replay and autogenerate check | Both exit 0; no new operations; head `f47a1d9e632b` in this snapshot | `migration-upgrade-qualified.log`, `migration-check-final.log` |
| Production browser matrix | 148 passed, 2 WebKit console failures; exit 1; diagnosis retained below | `browser-production-matrix.log` |
| Development dependency repair | Frozen install, installed-lockfile guard, hash vector and HTTP page check pass | `dev-dependencies-qualified.log`, `dev-http-qualified.log` |

The production image was built from `apps/web/Dockerfile.prod` with `--no-cache`; the frozen
install fetched the pinned inputs. The first attempt lost Docker's connection under host
memory pressure and was not accepted. The next exported image is
`sha256:09fbb32f275c8316b816d3a49f59d29a4b82d9b3c0ffb14e1c8c4a7ea654d527`, served with its
actual production command, non-root user and 512 MiB limit. Image inspection and startup
passed; the build shell's final exit code was not recovered, so none is invented here.
The browser matrix used this immutable image, not the development server. The latter's
earlier memory-triggered restart is explicitly visible in `browser-dev-server.log`.

The critical coverage floor in `vitest.config.mts` is 93/87/98/96 for the grouped identity,
request and polling modules. This run measures only those modules and is **not** the global
frontend coverage gate. No global floor, exclusion or baseline was loosened.

### Global limits and instruction incident

The initial backend fast suite reported 37 failures, 67,737 passes, 30 skips and one collection
error. After owned corrections, rechecking the 29 failing cases that do not need Git yielded
19 passes and 10 failures. Nine concern concurrent News contracts (language handling, optional
slot declaration, expected slot count, settings classification, demo routes, capability
destinations and frontend treatment labels). The tenth was the startup-size overflow, then
resolved by the Media registry extraction and its 44-test green run. The duplicate News/World
test module name remains a full-suite collection limitation. No unrelated failing expectation
was changed to accept the current tree.

The protected global frontend coverage run reported 25,561 passes and 5 failures, not a green
coverage gate: two tests require Git; two fail on concurrent News accessibility/capability
contracts; one toolbar case passed on focused replay without a change. The two News failures
reproduced in `frontend-boundaries.log` (18 passes, 2 failures). Global Ruff also retains the
two unrelated import-order findings in LLM configuration and its single-attempt test.

**The no-Git instruction was breached by indirect test execution.** The first frontend guard
invoked `git ls-files`. The initial Python audit hook did not recognize Windows string-form
process arguments; Git-dependent repository guards and throwaway-repository fixtures ran
before this defect was diagnosed, and one attempted hook check executed `git --version`.
No deliberate versioning operation, commit or push was performed in the LIA repository.
The correction blocks both Python process-entry shapes and Node child-process calls;
synthetic audit events verified the Python block without executing Git again. Subsequent
Git-dependent gates are refused, not bypassed or reported as successful. This is a process
failure, and prevents claiming that the session respected the no-Git instruction completely.

Documentation instruments also have an index contract. The filesystem-only inventory used
for links, facts and map generation is labelled as such; it does not prove a fresh clone or
replace `task lint:docs`. It found no living broken links or stale code paths; the existing
private Cloudflare runbook orphan and historical diagnostics remain reported. The whole
filesystem language run includes ignored historical output and is not an accepted index gate.
The scoped document-language check and canonical map rendering are recorded separately.

### Commands retained for reproduction

Use the repository's pinned tools. Backend commands run from `apps/api`, web commands from
`apps/web`, Docker commands from the repository root. Set `TEST_DATABASE_URL` and
`TEST_REDIS_URL` to explicitly disposable services (Redis DB 15). `PYTHONIOENCODING=utf-8`
is required for the Windows boot proof. The final runs inherit the local no-Git audit hooks.

```powershell
.venv/Scripts/python -m pytest tests/integration/domains/media --no-cov -q -o addopts='' -o log_cli=false
.venv/Scripts/python -m pytest tests/unit/domains/media/test_registries.py tests/unit/domains/media/test_stream_platforms.py tests/unit/infrastructure/startup/test_boot_step_every_gate_open.py tests/unit/test_file_size_ratchet_guard.py --no-cov -q -o addopts='' -o log_cli=false
.venv/Scripts/python -m mypy src --config-file=pyproject.toml --no-incremental
.venv/Scripts/python -m ruff check src tests --output-format concise
pnpm exec tsc --noEmit --incremental false
pnpm exec tsc --noEmit --incremental false --project e2e/tsconfig.json
pnpm exec vitest run src/components/media src/lib/media src/hooks/__tests__/useMediaAiRequest.test.tsx --coverage --coverage.include='src/lib/media/{stream-clock,ai-session,ai-request}.ts' --coverage.reporter=text --coverage.reporter=json --coverage.reportsDirectory=../../.superpowers/sdd/2026-11-30-media-stream-plan/L11/coverage-critical-enforced
pnpm double-cast:ratchet
node ../../scripts/world-catalogue.cjs --check
docker build --no-cache --label codex.task=media-stream-20261201 --file apps/web/Dockerfile.prod --tag lia-stream-web-proof-build:20261201 .
docker exec --env E2E_BASE_URL=http://127.0.0.1:3000 --env E2E_ALL_BROWSERS=1 --env NODE_OPTIONS='--require /proof/no_git/node.cjs' lia-stream-production-browser-20261201 xvfb-run -a npx --no-install playwright test smoke/dashboard-media.spec.ts smoke/dashboard-media-stream.spec.ts smoke/settings-media.spec.ts smoke/media-home.spec.ts smoke/chat-media-cards.spec.ts --workers=1 --reporter=line --output=/proof/production-matrix
docker exec --env NODE_OPTIONS='--require /tmp/lia-stream-no-git.cjs' --workdir /monorepo lia-web-dev pnpm install --frozen-lockfile --store-dir /monorepo/.pnpm-store --filter @lia-assistant/web
docker exec --workdir /monorepo/apps/web lia-web-dev pnpm lockfile:installed
```

An initial MyPy invocation incorrectly added global `--strict`, overriding this repository's
reviewed module configuration. Its 553 diagnostics are superseded by the canonical cold
invocation above, not treated as newly introduced debt. The full lint/CI/coverage gate remains
unqualified until the concurrent findings and index-dependent checks can be resolved.

### Browser and final-review closure

The earlier WebKit trace locates the access-control page errors during reload, before
fixture teardown, on dashboard RSC prefetches. Those requests were recorded as HTTP 200;
later connection/501 messages occur after quarantine. This evidence does not establish a
fixed cause, and neither the page-error nor console oracle was weakened. The final scoped
production run below rechecks this boundary on the current compiled source.

### Owner correction — independent lists and repeatable dev dependencies

The new membership is `(user_id, scope, kind, tmdb_id)`. The real SQL tests cover same-number
film/series identities, identical movies in both lists, independent removal, separate quota
consumption, concurrent writes, rollback and account isolation. The migration test compares
every old field before/after, round-trips the reversible state and refuses a lossy downgrade.
An actual HTTP/SQL test keeps the same film through both API doors, removes Cinema membership
and verifies that Stream still holds it. No provider wait holds a SQL session.

The browser has a separate instance of the same writer per scope. The three-engine journey
keeps/removes a film with the keyboard, changes tabs, reloads and verifies both memberships.
Cinema list tests require absence of TV commentary even when legacy fixture fields contain
an airing; the film-detail TV contract is still tested separately. The assistant publishes
scope in its input/output, and the disabled Media view reads both retained lists separately.
FAQ, maps, analysis, plan, README and the technical contract describe the same behavior.

Fresh accepted runs after this correction (overlapping suites, not an additive test count):

| Boundary | Result | Evidence |
|---|---|---|
| Media unit tests, film tools and deterministic cards | 1,189 passed; exit 0 | `watchlist-units-verified.log` |
| Entire Media integration suite, disposable PostgreSQL/Redis | 160 passed; exit 0, no skip | `watchlist-integration-required.log` |
| Media frontend and critical identity/polling coverage | 259 passed; exit 0; scoped coverage unchanged at 95.80/89.28/100/98.63 | `watchlist-frontend-closure.log` |
| Full frontend static gate, including cold TypeScript and ratchets | Exit 0 | `watchlist-frontend-static-final.log` |
| E2E cold TypeScript after oracle reconciliation | Exit 0 | `watchlist-e2e-types-closure.log` |
| Canonical cold MyPy | 5,014 source files; exit 0 | `mypy-scoped-final.log` |
| Recorded Python scope: Ruff and Black | 226 files; exit 0 | `owned-static-scoped-verified.log` |
| Migration replay continuation and schema drift check | Exit 0, no new operations; single head `a6c40e93b217` | `migration-scope-verified.log` |
| Independent-list browser journey, development proof server | Chromium, Firefox, WebKit: 3 passed; exit 0 | `watchlist-independent-final.log` |
| All Stream journeys and affected Cinema/home/settings journeys, production image | 65 passed, 1 WebKit reload page-error failure; exit 1 | `browser-scoped-production-qualified.log` |
| i18n parity, lockfiles, hygiene | Exit 0 | `static-scoped-shared.log` |
| Development runtime | Mounted lockfile read-only, all direct dependencies match, SHA-256 import succeeds, trusted-local-CA HTTPS page 200 | `dev-recreate-durable.log`, `dev-scoped-https.log` |
| Development schema, read-only inspection | Already at `a6c40e93b217`; no migration issued against this database in the final correction | `dev-schema-current.log` |

The final production build completed with **exit 0**, `--no-cache` and frozen installation.
Image: `sha256:61e61432278397c918b2946933ae0f183abbcf686e5fda0039148e9c03f4158d`;
evidence: `production-scoped-build.log`. It reports eight generated-CSS optimization warnings,
retained in the log. It runs locally with the actual production command, non-root user and
512 MiB ceiling; Media answers HTTP 200. This is a local qualification image, not a deployment.

The first final integration attempt skipped because the sandbox could not reach Docker's
loopback service. It is not accepted. The successful run explicitly sets `LIA_REQUIRE_DB=1`
and uses only the owned disposable services. An obsolete browser test still required shared
membership; the broad run was stopped, its oracle rewritten to preserve typed identity and
focus checks, with the independent-scope journey retained separately. No production predicate
was changed to satisfy that obsolete test. The browser error oracle remains strict.

The documentation budget ratchet tightens from 147,469 to 147,271 bytes after replacing the
stale dev-lockfile rule; both AGENTS mirrors are generated and checked. Code/coverage debt
baselines are unchanged because the new scoped-list cases do not establish a higher aggregate
floor. Filesystem-only facts report no drift; links report no living broken link or stale code
path, with the pre-existing Cloudflare runbook orphan keeping that filesystem check red.

The final browser failure is the existing reload/prefetch boundary: WebKit reports access
control errors for the settings and FAQ RSC requests while reloading a typed Stream link.
The independent-list, Cinema-without-TV, typed movie/series removal, retained AI receipt,
home and settings cases pass on all three engines. No failed assertion is suppressed.
The broader 153-case attempt is explicitly aborted, not a completed green matrix.

Fresh screenshots inspected: French phone listing/filters and English desktop at 2× zoom.
The phone controls and labels fit. At desktop zoom, the existing companion overlaps the
filter area and the header is crowded; no pixel-perfect or physical-device claim is made.
The final inline review and hash inventory live in `L11/review.md` and `L11/final-sources.json`.
The two owner-reported list defects and dependency recreation defect are locally corrected.
L11's universal qualification remains open because of the recorded browser/global gates;
no deployment, live-provider qualification or independent external review is implied.

All fourteen task-owned test containers were removed after label verification. The final
production image and host-side evidence remain available. Dependency-volume cleanup stops
on a volume still referenced by another container; shared dev volumes and services are kept.
No global Docker prune or repository cleanup was performed.

## L10 — Preferences, Tonight and home closed locally

Closed locally on 2026-12-01 after inline adversarial review (`L10/review.md`). One shared
selection consumes stored views, typed genres, preferred platforms and the typed watchlist.
It returns at most one film and one series from fresh cached regional offers; home never
warms Stream. Source waits consume freshness. Partial, cold, expired and unavailable reads
remain distinct. TV personal alerts retain their priority and movie-only matching.

One curator pass explains all selected works. The native home links and Tonight buttons
open the exact kind/ID/country. The six locales, dated offer stamp, expiration and keyboard
handoff are covered. A paid Tonight receipt remains readable after remount or producer
disablement, without another POST. The review caught and fixed preferred-brand comparison,
unknown votes, cached expiry, receipt hiding and an actual browser heading-order failure.

Evidence: 1,659 Media/briefing unit tests and 9 PostgreSQL/Redis integration tests passed on
explicitly isolated services; 228 frontend tests passed, with 17 passing on the final delta;
48 contract/selection tests and 2 curator tests passed (overlapping suites). Six actual
browser journeys passed across Chromium, Firefox and WebKit; phone captures were inspected.
Ten Python source files pass strict MyPy; scoped ESLint/complexity passes. No ratchet is raised.
An initial broad unit run without explicit service URLs was stopped and superseded by the
isolated run. Cold full TypeScript still reports concurrent News errors, not a clean global
gate; L11 owns the final shared-tree verdict. No deployment or paid live-provider proof.

## L9 — Durable AI gestures and Stream aids closed locally

Closed locally on 2026-12-01 after inline adversarial review (`L9/review.md`, 88 source
hashes in `reviewed-sources.json`). The four paid Media POSTs require a gesture UUID and
share committed PostgreSQL admission; Redis stores only the encrypted expiring answer.
One immutable owner/run/configuration, unknown-without-replay, late-owner completion,
call-time capabilities and both native spend ceilings hold across every operation.
Typed Stream search, reasons and server-owned translation reuse the native slots/prompts.

The review found and fixed disabled-at-boot receipt removal, missing explicit account purge,
inner-quota refusal misclassified as uncertain spend, browser eviction of pending receipts,
search-resumption without retaining private words, automatic title restart after context
changes, and storage refusal being incorrectly described as uncertain spend. The browser
retains opaque identities and uses bounded visible-time GET polling. Original cost is shown
as such. New attempts require an explicit gesture. Receipt growth has actual-byte and
estimated-row Grafana panels through the shared table-volume reader.

Evidence (overlapping suites, never summed):

- `backend-and-guards.log`: **1,726 passed**, exit 0; Media plus affected accounting,
  consultation, prompt, metrics, lifecycle and streaming-session boundaries.
- `final-boundaries.log`: **5 passed**, exit 0; configuration freezing, complete result
  readers, request identity and real API route mounting with both static flags off.
- `integration-receipts-volume.log`: **14 passed**, exit 0, real disposable PostgreSQL/Redis;
  64 admissions/executions, ownership, commit failure, cancellation, late response, source and
  billing failure, cache outage/loss and actual metric publication. Restart proofs preserve
  receipts through both server restarts. A populated downgrade refuses; full migration
  replay and autogenerate check pass. The new revision follows the current News head.
- `mutant-redis-authority.log`: expected exit 1, **64 owners instead of 1**; the deliberately
  incorrect cache-authority policy is caught. No product file was mutated by this test.
- `frontend-final.log`: **257 passed**, exit 0; `controller-final.log`: **11 passed**, exit 0
  after the final storage-recovery refinement.
- `browser-final.log`: **21 passed**, exit 0, Chromium/Firefox/WebKit, actual native UI with
  strict HTTP mocks, including legacy TV/Cinema AI, close/reopen, reload, disabled production,
  unknown outcomes, explicit new identity and typed Stream filters/title identity.
- Strict MyPy: **25 files**, exit 0 (existing unused feedparser/geoip2 override notes).
  Scoped ESLint CC <=14 passes; new/touched Python Media functions stay below 15. The volume
  extraction shrinks the existing lifetime-metrics file; no baseline or threshold was raised.

The directly pinned portable SHA-256 dependency supports ordinary HTTP servers without
WebCrypto. Its isolated Linux browser copy writes no shared development volume. Full clean
installation/build and global docs/ratchets remain L11. The latest cold frontend type run has
one concurrent error in `capability-flags.guard.test.ts:121` involving language_quarter_enabled;
it is recorded for L11, not reported green. Earlier malformed browser fixtures and a provider-
client test double omitted during a RED attempt are documented separately from valid proof.
No live model answer, physical-device behavior or production deployment is claimed.

## L8 — Assistant and typed series closed locally

Closed locally on 2026-12-01. No Git, subagent, production or paid model call.

Reviewed typed identity, actual context/list references and checkpoint reconstruction,
Pipeline/ReAct data projection, offered and retained capability gates, semantic contracts,
registry trust, production response rendering, six languages, regional offer dates,
watchlist ownership/atomicity/shared quota, cancellation, bounded requests and no session
across provider waits. The new tools use native registration, metrics and rate-limit gates.
There is no new compiled agent or LLM slot; phone eligibility remains unchanged.

Findings fixed before closure:
- PEP-695 aliases require their underlying vocabulary for completeness checks.
- Native IDs reject booleans and fractional numbers before any source read.
- Source failures retain metadata and are never empty availability claims.
- Manifest write projections now describe the actual typed reference returned.
- Film/series keywords do not pull the other kind; no unconsumed semantic relation.
- Every new public field has its exact semantic/disposition declaration; no debt added.
- Native links normalize regional locales and keep the typed ID and country.
- Credits projection is shared; maximum measured new/touched function CC is 13.
- A test through response_node reproduced missing series cards: the historical type/domain
  reader now derives both namespaces from WORK_VOCABULARY, as the output registry does.

Evidence (overlapping suites, not summed): tests-media-full.log 1258 passed;
tests-review.log 1276 passed and two owned failures subsequently corrected;
tests-final.log 560 passed, one unrelated concurrent News capability expectation failure;
tests-render.log 243 passed including actual response rendering, typed registry and legacy
films; integration.log 8 passed against disposable PostgreSQL/Redis (duplicate add/remove,
owner isolation, same-number film retention, no SQL session at the provider boundary);
web-tests.log 240 passed; cold frontend TypeScript and six-language parity passed.
semantic-after.json: 9646 fields, 5695 inherited debt positions, zero errors, no baseline increase.
types-final.log and types-render.log: strict MyPy on 14 source files passed; only existing
unused override notes. Ruff/Black passed. No warning/resource-leak summary in the green suites.

The full feature-switch suite still reports the concurrently added News/News AI entries
missing from its expectation. This was not hidden, altered or attributed to Stream.
L11 must rerun the current global snapshot. Production/device qualification is not claimed.

## L7 — Stream interface closed locally

Media now offers TV, Cinema and Stream. The Stream tab reuses the native poster, select,
filter, dialog and focus components; its typed list shares one writer with Cinema.
Title lookup is explicit and independent of AI. Detail enrichment distinguishes missing
metadata from unavailable offers, groups subscription/free/rental/purchase, identifies the
selected provider/mode pairs, dates the observation in the account's timezone, and keeps
TMDB/JustWatch attribution. Saved records remain readable when Media is disabled.
Preferences use the existing serialized writer and all six languages.

The inline adversarial review reproduced and corrected: a fresh cache hiding an ongoing
refresh; origin failure lacking a retry generation; lost optimistic Stream preferences;
film genres reapplied under a series filter; a preceding country's refresh refusal shown
on the next; title-search offers never aging; and list focus lost as controls disappear.
Offer expiry never causes an automatic provider search. No AI or billing path is added here.
The local `L7/review.md` records the boundary tracing; `reviewed-snapshot.json` records
43 source/integration surface hashes, without using Git.

Fresh evidence (exit 0 unless the preceding failure is explicitly mentioned):

- `pytest tests/unit/domains/media --no-cov -q`: **1,017 passed**; the additive HTTP vocabulary
  guard rerun after the title input bound: **12 passed** (overlapping, not summed).
- `pytest tests/integration/domains/media/test_stream_admission.py --no-cov -q` against the
  dedicated Redis /15: **14 passed**. An initial assertion mistook Lua's empty table `{}`
  for `[]`; the corrected oracle checks zero queued jobs and unchanged queued metadata.
- `pnpm exec vitest run src/components/media src/lib/media
  src/hooks/__tests__/useMediaStream.test.tsx src/hooks/__tests__/useStreamRead.test.tsx`:
  **244 passed, 20 files**, clean final summary. Cold `tsc --noEmit --incremental false`,
  owned-file ESLint with CC <=14, Ruff, Black, strict MyPy on four backend modules and
  `validate_translations.py` passed. MyPy reports unused pre-existing override sections.
- `playwright test smoke/dashboard-media-stream.spec.ts --workers=1 --reporter=line`:
  **33 broad cases + 3 title-search cases passed**, across Chromium/Firefox/WebKit. Real
  image decode, keyboard, axe, 320/390/768/1280 widths, light/dark, six languages, account
  maximum text size, 200% zoom, typed deep link, shared list and last-removal focus.
- `playwright test smoke/dashboard-media.spec.ts smoke/media-home.spec.ts --project=chromium`:
  **20/21 initially passed**. The failing test raced account font initialization with a
  manual CSS scale; it now uses the real maximum account preference, keeping its wrapping
  oracle. The affected broadcast and three home cases then passed **4/4**. All 21 historical
  cases have a green observation; this is not represented as one clean 21-test run.

Runtime proof uses dedicated disposable containers. Automatic approval rejected starting a
second server inside the shared development container; the replacement uses its exact image,
read-only source/dependencies, its own temporary copy and dist. A fresh compiled snapshot
eliminated development-HMR races seen during early attempts. Missing shell fixtures for
unread broadcasts and active runs were corrected from their actual contracts; API/JavaScript
errors are now explicit browser assertions. WebKit reload waits for the controlled companion
read to settle, preserving its cancellation behavior. No production service was modified.

Inspected captures: phone first view, detail, expanded filters, 320px German, maximum account
text and dark WebKit detail. No new dependency, raised quality baseline or weakened oracle.
The affected production files have no frozen debt entry to lower. General gates and physical
mobile/provider qualification remain distinct from these local proofs and are addressed in L11.
Provider-link and credit behavior was checked against the official
[movie watch-provider](https://developer.themoviedb.org/reference/movie-watch-providers) and
[TV watch-provider](https://developer.themoviedb.org/reference/tv-series-watch-providers) contracts.

## L6 — browser foundation closed locally

One account-owned provider now holds the mixed watchlist writer. Cinema reads through
an explicit movie adapter; a same-number TV work stays independent. Mutations serialize
per identity, preserve the latest intent, wait for removals before spending quota, and
stop queued sends on owner unmount. A lost response triggers a fresh record read after
all pending writes; a later removal is sent even if the preceding keep's outcome is
unknown. The cold review reproduced this defect before correcting it.

Stream hooks use the existing query/mutation doors. Typed links carry work kind and
country without changing saved preferences; API vocabularies and ID bounds are guarded
against Python declarations. Responses are scoped to query identity/language. Source
expiry is anchored conservatively at request start with a monotonic clock. Visible
polling has a separate, server-bounded budget, suspended when hidden and renewed only
by a new gesture. Simultaneous wake events share one revalidation. Terminal/deferred
states stop polling; title polls retain one request UUID and never POST.

Evidence (exit 0): `pnpm exec vitest run src/components/media
src/hooks/__tests__/useMediaStream.test.tsx src/lib/media` — **233 passed, 19 files**;
`pytest tests/unit/domains/media/test_media_frontend_sync.py -q --no-cov` — **12 passed**;
`pnpm exec tsc --noEmit --incremental false`; targeted ESLint with a stricter complexity
ceiling of 14; Prettier; Ruff and Black on the contract guard. Focus-event duplication
was first reproduced (four requests instead of two) then fixed and replayed. No quality
baseline was lifted; touched frontend functions meet the stricter ceiling.

This closes the shared state and transport foundation. Rendering the actual third tab,
consuming its deep link in a real dialog, scroll/focus recovery and device/browser
qualification belong to L7 and are not claimed from these hook tests. No provider or
paid model was invoked. Source hashes and command logs are in `L6/`.

## L5 — closed locally

Stream now has additive catalogue, refresh, provider-reference, typed-genre, detail and
title-search routes. Its personal-list routes expose typed identities and the common
quota, while the existing movie endpoints keep their original response shapes. The
read limiter and capability dependency are shared. Record reads remain available with
Media off; saves are server-authored, duplicate saves do not call TMDB, and removal
does not depend on the provider. Short preference/record transactions end before source
calls; HTTP-to-PostgreSQL integration checks this with an execution-local session oracle.

The provider metadata reader uses TMDB's declared [movie provider reference](https://developer.themoviedb.org/reference/watch-providers-movie-list)
and [TV provider reference](https://developer.themoviedb.org/reference/watch-provider-tv-list),
with explicit region and language. These references only enrich names/logos. Their absence
cannot remove a declared brand or prove that a work is unavailable. Invalid references
produce `unavailable`, distinct from a verified empty inventory. Safe image paths use
Media's existing proxy; response projection keeps original offer timestamps unchanged.

New queries reject unknown parameters, unsupported Media regions and invalid typed IDs.
`kind=all` explicitly overrides a saved type; omitted kind/view follows preferences.
Genres travel as repeated `genres=movie:28` / `genres=tv:10765` parameters. Later catalogue
pages pin a generation and, when needed, an origin revision. Title search requires one
stable UUID and unchanged inputs across polls; an unavailable authority publishes no
invented attempt ID or successful empty result. Existing central error raisers handle
provider/configuration failures; structured state codes are translated by the UI in L7.

Fresh evidence under `L5/`:

- Initial route collection failed because the new API module did not yet exist. The first
  complete route pass then exposed two 400/422 contract mismatches; both were fixed at
  the central exception boundary, without relaxing the assertions.
- **1,232 passed** in the Media unit suite and direct-client, personal-data, session,
  cycle, size, logging and language guards. After the additional six-language cases and
  allocation cleanup, **165 route/reference cases passed**, including legacy routes.
  These counts overlap and must not be added as distinct coverage.
- **3 real-service integration cases passed**: HTTP account isolation and typed identity
  through PostgreSQL, regional/language cache separation and gate-before-hit through Redis,
  and invalid reference versus verified empty inventory. TMDB transport is hermetic.
- Strict MyPy on **7** affected source modules: no issue, only existing unused-override
  notes. Ruff and Black checks passed on all 13 owned source/test files. Maximum logical
  size **467 SLOC**, maximum measured complexity **10**. No frozen baseline entry applies
  to the changed modules, and no ratchet was relaxed.

Cold inline review covered source diffs, schema bounds, route ordering, namespace and
account collisions, call-time switches, cancellation ownership, detached sessions,
bounded provider reads, partial failures, URL/image trust, timestamps, allocation cost
and real-database behavior. It removed redundant nested serialization and corrected the
status mismatches. No model is called by these routes. Browser and assistant integration
remain the next lots; this entry makes no deployment or physical-device claim.

## L4 — closed locally; global schema drift remains outside Media

The saved list now uses `(account, kind, TMDB ID)` while keeping the legacy movie doors.
Both kinds share the existing account lock and quota. The aggregate and paged rows come
from one SQL statement even when the requested page is empty. Movie IDs, alert candidates,
and the alert claim itself explicitly exclude TV series. The existing account deletion,
export and reset classifications cover both kinds without another table or registration.

Stream preferences add view, optional kind, preferred brands and two separate genre lists.
Partial upserts preserve other choices; explicit null on kind returns to both types.
Genre references are fetched before opening the write session, then checked against the
proper namespace before writing. The source declares separate [movie genres](https://developer.themoviedb.org/reference/genre-movie-list)
and [TV genres](https://developer.themoviedb.org/reference/genre-tv-list); no second hardcoded
ID catalogue was introduced. A partial reference still serves Cinema's existing display
contract, but is not accepted as a complete reference for rejecting saved preferences.
Completeness travels in the shared cache and a strict reader revalidates an incomplete hit.

Revision `b7e29c5d810a` follows the observed head `a4c89e2d670f`. It backfills movie through
an additive server default and preserves row IDs, all historical timestamps, title/image
snapshots, alert claims and country choices. Downgrade takes exclusive table locks before
checking, and refuses saved series **or explicit Stream preferences**, without deleting them.

Fresh evidence, with commands/logs retained under `L4/`:

- Media unit tests plus briefing, assistant watchlist, account deletion, JSONB, cycle,
  file-size, personal-data and session-lifetime guards: **1,041 passed**, exit 0.
- PostgreSQL/Redis integration across mixed lists, legacy lists, preferences in all six
  languages, concurrency, migration and source reads: **39 passed**, exit 0. After the final
  genre-cache compatibility correction, the **9 source/cache cases** passed again.
- Actual historical Media migrations were applied to a disposable schema containing a
  legacy film and preferences. Upgrade preserved every old column, downgrade/upgrade
  preserved the film, and both data-loss refusals retained their rows. This is included in
  the preceding integration count, not a schema-text assertion.
- The entire Alembic chain replayed from an empty task-owned database to the previous
  head, then upgraded and cycled the new head to its parent and back: exit 0. One head.
- The subsequent **global `alembic check` is not green**: it reports the concurrent
  `news_jobs` and `news_job_calls` tables and their six indexes. The structured drift
  measurement names no Media difference. No News source or migration was modified to
  silence it; L11 must repeat the whole gate after those concurrent migrations exist.
- Strict MyPy on all **7** affected source modules: no issue, only the previously documented
  unused override notes. Ruff passed; Black applied. Maximum **469 logical SLOC / CC 12**.
  None of these files has frozen baseline debt to lower; no ratchet was relaxed.

Cold inline review covered the six source diffs, new preference contract and migration,
test oracles, old callers, ownership, two-type collisions, one-statement counts, rollback,
quota races, null/partial updates, genre outages, cache compatibility, FK deletion and
provider work outside sessions. Findings were fixed before this local closure. This is
not a claim that the concurrent checkout's global migration gate or later UI is qualified.

## L3 — closed locally

Stream now builds finite, typed catalogues through one cross-process Redis authority.
Readers return preparation or retained dated content immediately. Only the registered
bounded drain performs discovery, title searches and origin collection. Every HTTP retry
is shaped and then separately admitted; its entire body has a wall bound. Generation
publication checks the current epoch, fence, token and claim atomically. Origin publication
also requires the original catalogue still to exist. Pagination pins both revisions.

Queue insertion and owner acquisition must be one atomic transition: the Lua authority
therefore performs the owner-token `SET NX` together with FIFO removal, then delegates
renewal/cancellation/release to the existing `held_claim`. A separate `try_claim` call would
create a crash window. Existing shared-flight and connector fail-open shapers are unchanged.
Private title inputs/results are encrypted, account-scoped, declared USER_CACHE and bounded
to one day's retention. An explicit origin retry names its retained catalogue generation.
No SQL session or model is opened by this orchestration.

Cold inline review reproduced and corrected: a thousand joined readers exhausting the
Redis pool; a missing job record duplicating an active owner; a Redis admission outage
hiding already-read dated content; cancellation swallowed during permit cleanup; readable
coverage alone or a total offer outage replacing the prior catalogue with fresh empty;
unpinned origin pagination; orphan origin publication; and configurable private retention
exceeding its published maximum. A valid empty source remains cacheable. Partial failures
remain named. A failed job is not restarted by polling.

Fresh evidence (final commands exit 0; logs under `L3/`):

- Media/TMDB unit suites: **982 passed**; the final build pass adds the no-deduplication
  boundary case and has **8 passed** (seven overlap the preceding suite).
- Six integration modules (`test_stream_admission`, `test_stream_cache`,
  `test_stream_runner`, `test_stream_title_jobs`, `test_stream_reads`,
  `test_tmdb_observation_cache`): **33 passed** on task-owned PostgreSQL/Redis.
  HTTP is scripted; shutdown and failed heartbeat close active transports.
- Redis-family, import-cycle, direct-client and metric-consumer guards: **31 passed**.
- MyPy `--no-incremental`: **25 source files**, no issue; existing unused override notes
  for feedparser, geoip2 and readability. Ruff passed and Black applied. Expected failure
  fixture logs are retained; no resource/unawaited-coroutine warning or post-summary error.
- Actual AOF-backed Redis restart: persisted old state survived, its server run ID changed,
  the old publication was refused, a new UUID epoch was created, the full **11-second**
  quarantine elapsed, and stale settlement could not delete the successor's claim.
  Docker reassigned its loopback port; the probe was corrected to use the observed port.
- Four separate Python processes, each with its own Redis client: **36 jobs**, **72
  admissions**, exact FIFO, maximum **2 owners / 4 HTTP reservations**, minimum observed
  admission gap **0.1323 seconds**. HTTP occupancy is simulated; this measures the actual
  production admission code. Worker scheduling is not a fairness guarantee; the corrected
  oracle verifies all four contenders, FIFO job order and job/global limits.
- A no-deduplication cold fixture produces **289 requests**, **256 works**, **149,651
  serialized bytes**. The realistic small fixture uses 35 requests (regional coverage,
  32 cohorts, two typed offers), then serves both frozen pages without new requests.
  These are fixture measurements, not a promise about vendor latency or real overlap.
- AST measurements: maximum **180 logical SLOC**, function CC **14** across Stream helpers.
  No new frozen debt or raised baseline; no existing ratchet entry could be tightened here.
  The reviewed file/hash manifest is retained. L3 has no complete pre-edit snapshot; L2
  snapshots and the explicit manifest provide the available comparison, without Git.

The review covered admission/lease races, loss of acknowledgement, Redis failure/restart,
cache clocks, identity/region, source failure, encrypted request ownership, cancellation,
bounded tasks/memory, disabled capability and telemetry consumers. This closes L3 locally;
API, browser, assistant, paid-request receipts and end-to-end qualification remain L4–L11.

## L2 — closed locally

The movie and series readers now share neutral parsing and small-object caching. Series
metadata never passes through a movie model. Metadata, exact regional offers and their
cache lifetimes remain separate. Only explicit 404 means a missing work. Search reads
one page per requested kind, states provider totals/cuts/failures and verifies a bounded
number of offers. Title search uses country/language/kind; catalogue ranking filters are
not title-search filters. Origins reuse Cinema's movie cache and never infer countries
from a language. Stream requires official trailers; Cinema retains its earlier policy.

Each successful HTTP attempt supplies its observation instant, including after a retry.
A wall timeout includes the response body. Cancellation closes the stream and owned pool.
Redis publication orders immutable observations atomically; duplicate/older writes cannot
renew retention. Invalid schema, mismatched identities and future/corrupt stamps are misses.
Corruption removal compares the exact value read, preserving concurrent repairs.

Adversarial failures reproduced before correction included a mismatched cached series,
lowercase region lookup, invented zero counts, unrepresentative episode duration, malformed
movie origins/details, numeric overflow, inconsistent provider totals, and poisoned cache
entries that prevented replacement. The duplicate pre-existing TMDB ID constant added in
L1 was removed; its original declaration remains the single owner.

Fresh evidence (all final commands exit 0):

- `pytest tests/unit/domains/media/ tests/unit/domains/connectors/clients/test_tmdb_client.py
  tests/unit/domains/connectors/clients/test_tmdb_observations.py --no-cov -q`: **964 passed**.
- `pytest tests/integration/domains/media/test_stream_reads.py
  tests/integration/domains/media/test_tmdb_observation_cache.py --no-cov -q`: **13 passed**,
  actual task-owned PostgreSQL and Redis on loopback; scripted HTTP, no personal data.
- Direct-client declaration and import-cycle checks: **15 passed**.
- MyPy `--no-incremental` over 18 affected source modules: no issues; existing unused
  override notes only. Ruff passed, Black applied.
- The 120 temporal cases execute product models; changing freshness to publication + TTL
  fails **96 cases** (the other 24 publish at the original observation instant).
- **5,000** seeded populations equal the original Cinema gems function extracted from the
  pre-edit source. New/changed Stream helpers have maximum CC **14**, maximum logical SLOC
  **177**. No baseline is raised; none of these modules has frozen debt to lower.

Cold inline review traced every new module and changed source hunk through its readers,
cache identity, privacy boundary, URL validation, cancellation, typed failures and exact
counts. These are source/cache proofs; distributed job admission belongs to L3, and no UI,
paid model, physical-device or production qualification is claimed here.

## L1 — closed locally

Typed identities distinguish movie and TV namespaces, including serialization. Exact
regional provider/mode pairs decide platform admission. Selection uses typed genres,
calendar months, explicit unknown origins and per-kind popularity. Cinema delegates its
gems rule to the same injected policy, with its previous parameters and ordering preserved.
Observation expiry survives copies and negative results participate in generation freshness.
Corrupt identities, regional mixtures, impossible numbers and deadlines are refused.

Configuration declares the Stream selection and instance-wide admission bounds. Four
templates and their four local deployment profiles received the same default keys without
changing existing bytes. Private backups live outside the repository. No feature was enabled.
The actual Media startup step now refuses an incomplete platform registry.

Evidence, all exit 0 unless explicitly marked RED:

- Initial interface RED: three missing-module collection errors; no assertion ran then.
- Cinema before extraction: 75 tests passed, including the hand-derived gems oracle.
- Adversarial RED: six behavioral failures (boolean numeric facts, missing freshness
  predicate, duplicate identity and foreign-region observations); all corrected.
- Boot RED: a missing brand did not refuse startup; corrected at the existing startup door.
- `pytest tests/unit/domains/media/ tests/unit/test_env_template_parity_guard.py --no-cov -q`:
  792 passed. The narrow Stream/Cinema pass before the boot case had 136 passes.
- `pytest tests/unit/core/config/test_media_settings_matrix.py
  tests/unit/test_file_size_ratchet_guard.py tests/unit/test_annotated_metadata_guard.py
  tests/unit/test_no_language_default_guard.py --no-cov -q`: 192 passed.
- MyPy `--no-incremental` on the seven new/modified domain/config modules: no issues.
  It reports existing unused override sections for feedparser, geoip2 and readability.
- Ruff on every touched Python file: passed. Black applied to the touched modules/tests.
- Seeded simulation compares 5,000 populations against the original Cinema function
  extracted from the pre-edit source snapshot: zero differences, including ties and thresholds.
- Repository AST instruments: new domain modules at most 173 logical SLOC, function CC at
  most 12. None was an existing frozen entry; no quality baseline was raised or needed lowering.

Cold inline review covered every new module, test and changed hunk, configuration, boot
failure propagation, model round trips, time boundaries, deterministic ordering, origin
honesty and Cinema compatibility. Concurrent public-fetch/news constants discovered in the
shared constants file were preserved and excluded from this lot's ownership. No network,
database or model call is made by the new selection rules. All L1 findings are resolved.
L2–L11 remain unimplemented; these results do not qualify the eventual runtime or UI.
