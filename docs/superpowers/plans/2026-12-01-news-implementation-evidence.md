# News implementation evidence

Started 1 December 2026. **In progress; not delivered or deployed.**

Authority: the user authorized the complete [implementation plan](2026-11-30-news-implementation-plan.md), inline, on the basis of the [design](2026-11-30-news-analysis.md) and [resolved decisions](2026-12-01-news-decisions-and-proofs.md). No Git operations or subagents are used.

Each lot records its changed files, observed RED/GREEN commands, adversarial review findings, remaining qualification and measured ratchet changes. Runtime persistence proofs use disposable infrastructure only. Global gates and provider/device qualification are never inferred from targeted tests.

## L0 — Corpus and independent oracles

Status: oracle preparation complete; implementation acceptance belongs to L1/L4.

The source corpus is synthetic and redistributable. It covers empty feeds, stable IDs with changed content, dates absent or in the future, JSON Feed, HTML lists and ambiguous pages, foreign/mixed languages and hostile payloads. External publisher access establishes current technical reachability only; it confers no reproduction rights. No paid model measurement has been performed.

Files: `apps/api/tests/fixtures/news/manifest.json` lists the nine fixtures; three test modules under `apps/api/tests/unit/domains/news/` contain independent literal assertions. The long-text oracle generates 25,000 characters, deliberately beyond the Radio extraction ceiling. Synthetic translations cover all six output languages; independent human/provider fidelity remains an explicit L4/L11 qualification, not an inferred pass.

Observed RED: `apps/api/.venv/Scripts/python.exe -m pytest apps/api/tests/unit/domains/news --no-cov -o addopts= -q` (with local cache/log paths), exit 1, **18 failed in 2.08s**, all on the deliberately missing News/public-content modules. Earlier Docker run of the initial seven cases: exit 1, seven failed in 30.11s, same missing-feature reason. No database or provider call in these unit tests.

Pre-change baseline: the existing Radio fetch/parse/sources/articles, pinned transport/cookies and page-reading suites, same pytest flags, exit 0, **136 passed in 0.96s**. Full command and output are retained locally under `.tmp/news-implementation-20261201/l1-baseline.log`. This is a targeted baseline, not the global backend gate.

Public characterization, 2026-12-01 01:06–01:13 UTC, through the existing pinned fetcher, a caller-owned client, robots checks, a 1 MiB decoded-body ceiling and 15-second timeout; no models, credentials or publisher text persisted:

| Source | Observed shape/status | Bytes | Interpretation |
|---|---|---:|---|
| NASA `/feed/` | RSS, 200, robots allowed | 196693 | Ten entries accepted by the existing parser |
| Chromium `/feeds/posts/default?alt=atom` | Atom, 200, robots allowed | 328777 | Twenty-five entries accepted by the existing parser |
| JSON Feed `/feed.json` | JSON Feed, 200, robots allowed | 3383 | Existing Radio parser does not describe this format |
| MDN `/en-US/blog/` | HTML, 200, robots allowed | 290141 | 71 semantic article elements; News extraction still to prove |
| Cloudflare Blog `/` | HTML, 200, robots allowed | 213668 | 19 semantic articles and one JSON-LD script; extraction still to prove |
| W3C `/news/`, Django `/weblog/` | HTML, 200, robots allowed | 40078 / 56015 | No semantic article or JSON-LD markers; do not promise support |
| NASA `/news/all-news/` | HTML, 200, robots allowed | 532176 | One article container alone does not establish a publication list |
| W3C `/blog/feed/atom`, Planet Python `/atom.xml` | 404, robots allowed | 0 | Failed candidates, never empty valid feeds |

Measurements justify bounded input handling, not a population-wide volume estimate. Successful bodies fit the initial ceiling; no maximum article length or translation quality is inferred from their size. Metadata-only qualification is independent of permission to reproduce bodies/images. The crawler must prefer a working feed even on a site where the HTML adapter also works.

Cold adversarial self-review: every fixture and assertion inspected separately from implementation (none exists yet). Findings addressed: the original seven cases omitted hostile XML, HTML-only positive/negative cases, repeated block identity and long-body completeness; eleven cases were added and observed red. A successful fetch was initially insufficient to distinguish an actual HTML list from chrome; semantic counts are now recorded without claiming extraction success. Corpus rights, missing dates and missing source language have explicit oracles. No baseline changes are justified by test preparation. L0 is ready to feed L1; provider/human validation remains honestly unmeasured and must not be used as evidence for release.

## L1 — Shared public reading and source evidence

Status: implementation closed after inline adversarial review; global release qualification remains L11.

Added the `infrastructure/web_content/` primitives (pinned fetch, robots, encoding, block extraction, public references and unrestricted offline source language) and `domains/news/sources/` (immutable evidence, normalization, feed parsing, semantic lists and bounded discovery). Radio retains public facades and its editorial policy; page watching keeps its two independent readings and caller identity. Existing owner snapshots are under `.tmp/news-implementation-20261201/before-l1/`. Only existing tests' monkeypatch import moved to the new validator owner; their expected behavior was preserved. A production validator-injection parameter solely for obsolete test paths was deliberately avoided.

Observed cycles so far:

- Transport additions: three RED failures on the missing shared module, then green with the original Radio/page-watch assertions. The first combined run exposed seven tests patching the former owner in `test_newsroom_sources.py`; all old patch sites were enumerated, including the collector, and updated without weakening assertions.
- Source/extraction first GREEN: 21 passed in 0.21s.
- Discovery RED: six missing-module failures. Combined reader regression after implementation: 222 passed in 3.02s.
- Security/language RED: four failures (unimplemented classifier, credentialed query admission, destination robots ignored after redirect). After fixes: 42 News tests passed in 1.00s. Portuguese and Japanese classification was measured against the actual installed offline model, concurrently, not mocked.
- Further cold-read counterexamples reproduced RED: unwrapped leading/trailing article words and inline punctuation; JSON UTF-8 BOM; a deeply nested HTML tail discarded by libxml; illustration candidate boundaries; readability's empty-element truth test; HTTP-only charset on HTML lists. Corrections are under renewed verification.

The HTML-depth finding is empirical: this installed libxml reports a `FATAL` `ERR_INTERNAL_ERROR`, not the presumed `ERR_RESOURCE_LIMIT` name. The reader now rejects fatal parser recovery structurally. It must not publish the retained head as a complete article. All excerpts, quoted text and blocks remain external content for later model readers.

Current static evidence: targeted Ruff passed; non-incremental MyPy on the initial 16 source files passed (only existing unused-override notes). The repository's strict AST complexity counter found two new hotspots at 16/15; public URL admission was extracted for reuse by article images, and the visibility predicate isolated. Re-measurement: News maximum 13, public-content maximum 12, no function at or above 15. No baseline was raised. Final size/coupling and coverage evidence is still running.

Real source parsing, 2026-12-01 01:27 UTC, Docker with the new implementation, robots allowed and HTTP 200 on all five; only aggregates retained:

| Format/source | Parsed items | Largest title / summary / body (characters) | Parse duration, one sample |
|---|---:|---|---:|
| RSS, NASA | 10 | 62 / 423 / 5190 | 53.424 ms |
| Atom, Chromium | 25 | 88 / 14714 / 14714 | 109.491 ms |
| JSON Feed, official example | 2 | 21 / 0 / 1233 | 0.870 ms |
| Semantic HTML, MDN | 71 | 96 / 339 / 0 | 20.043 ms |
| Semantic HTML, Cloudflare | 19 | 104 / 350 / 0 | 14.145 ms |

These are individual measurements, not latency percentiles. Both successful real HTML lists also advertise a feed, so this proves the HTML parser, not a complete real-publisher fallback journey without a working feed. The synthetic no-feed discovery journey is independently exercised. That remaining publisher qualification stays visible for L11.

**Sizing consequence for L4/L5:** an editor's `summary` can be a whole 14,714-character body. Retain the source evidence, but produce an explicitly bounded display preview for metadata translation; do not charge automatic metadata preparation for the complete repeated body or silently truncate the stored article. Preview identity includes its publication-policy version; body translation remains whole-plan admitted on request. The preview's bounds must be published through settings and tested separately from body completeness.

Test environment repair: the host's public tiktoken files were absent, causing setup warnings when the sandbox refused downloads. Copied the two existing public vocabulary cache files from the dev container into the task's temporary directory and set `TIKTOKEN_CACHE_DIR` for subsequent runs; no test/network guard was disabled. The initial warning-bearing runs are not used as final clean evidence.

Final L1 review found and reproduced two further malformed-input defects: a lossy UTF-8 decode was labelled complete, and a JSON escaped lone surrogate either raised during hashing or reached the stored feed title. Five new assertions failed before correction. The shared decoder now reports actual decoding loss (a literal replacement glyph is valid); Radio's text-returning facade preserves its replacement policy. News rejects lossy article/list evidence and invalid Unicode at the parsing boundary. Valid CP1252, CJK and surrogate pairs remain accepted.

Final scoped commands and results (host Python, pure unit tests):

- `pytest tests/unit/domains/news --no-cov -q`: **65 passed in 1.11s**, exit 0 (`l1-final-news.log`).
- News + all Radio + page-watch: **1903 passed in 19.79s**, exit 0; followed by the expanded run adding pinned transport and bounded reads: **1945 passed in 172.93s**, no behavioral failures (`l1-closed-coverage.log`). The latter accidentally inherited `--cov=src` from pytest addopts: its command exits 1 on **global** subset coverage (34.62%), which is not a global qualification. Its saved coverage data is separately reported for the two changed packages; no repository threshold was changed.
- Targeted Ruff and Black: clean, 23 files. Non-incremental MyPy on News/public-content: **15 source files**, exit 0, pre-existing unused-override notes only (`l1-unicode-mypy.log`).
- Canonical AST complexity: News max 14, public-content max 13, **zero new functions at CC >=15**. Size/cycle/lazy-import guards: **19 passed in 19.02s**. No eligible owned frozen baseline shrank; no baseline is lifted or mechanically adjusted for concurrent improvements.
- `task lint`: exit 1, Black identifies two concurrent Media test files (`test_stream_details.py`, `test_stream_offers.py`). Those files were not edited by this task. Scoped static checks above remain separate evidence.
- `task test:backend:unit:fast` finished with task exit 201 (pytest exit 1): **37 failed, 67,267 passed, 105 skipped in 1099.05s**. Failures include concurrent Media tests, Windows sandbox/executable cases, documentation/index access and a Python 3.14 AST-reader error; these observations do not establish that every failure predates News. A direct-client classification failure passed all 12 tests in an isolated rerun, without a News correction. Concurrent checkout changes and host-specific failures prevent claiming a globally green snapshot. The Unicode correction occurred during that broad run, so L11 must rerun the relevant complete gate on its final snapshot. Full output: `.tmp/news-implementation-20261201/l1-fast.log` and `l1-fast.stderr.log`.

Cold review covered all new source modules and changed consumers: pinned DNS and each redirect, credential/URL handling, robots refusal, malformed/deep XML/HTML, byte/work bounds, cancellation/client ownership, immutable parse evidence, stable identity, dates, source language, inline words, complete blocks, image references, and imports between layers. Remaining qualification limits are explicit: real no-feed publisher journey, provider translation fidelity, load and UI belong to later lots. L1 does not activate News or introduce background/model work. Within that implemented boundary, no unresolved defect was found after the corrections and fresh scoped tests.

## L2 — Owned persistence and source lifetime

Status: implementation closed for the storage boundary after inline adversarial review. Global release qualification remains L11.

Added `core/config/news.py` and the News contracts, models, typed schemas, ownership fence, repositories/services for preferences, sources, explicit topics, reading states, independent copies, encryption and retention. The model registry has one new import. Account deletion, classification and export use their existing owners; no conversation, memory, journal or learned-interest writer is introduced. No Redis family exists yet, so no speculative cache declaration is added. Static migration `2026_12_01_0300-a4c89e2d670f_news_storage.py` adds these tables; paid jobs and locale publications belong to their producing lots L3/L4.

Design refinements proven against real PostgreSQL:

- Every source-create command has a bounded replay receipt, including commands joining an existing address. A command column on the subscription alone loses those aliases and permits the same command with different content. `news_source_commands` is a content-free manual receipt, **not** an AI job, financial reservation or second spending ledger. It expires through bounded housekeeping, wired by L3.
- Revisions are immutable references. A composite foreign key refuses a head from another article. The parent-row lock coordinates collection, expiry and copying. A saved article is an encrypted copy with its own identity, without a source/revision foreign key; removing a source or expiring its evidence leaves that copy readable by its owner.
- Feed lifetime starts at first observation. Expiry removes revision words and clears the head, retaining a wordless identity. `last_seen_at` advances even for expired entries: an evergreen publisher entry cannot renew its retention or resurrect itself. Tombstones can be purged only after both expiry and absence have passed the configured horizon and the source has successfully been read during that horizon. An unavailable source retains them. Reappearance after that finite absence horizon is explicitly a new observation, not an unlimited deduplication promise.
- Private source identity is compared after decryption under the native account lock; random ciphertext is never used as identity. Private sources are separate across accounts. Only curated sources may be shared. Export includes an account's private addresses and its selected catalogue addresses, excluding other selections and operational claim tokens.
- Pausing a private subscription revokes its collection fence. Replacing an address preserves the subscription identity, creates a new technical source and removes the account's old reading choices. A shared catalogue source and other accounts' choices survive. A read state retains the revision actually marked read. Per the approved design, a correction **keeps the read choice** and exposes `updated_since_read` when that reference differs from the current revision; L5 must not equate that difference with unread. Authorization of that choice does not select or decrypt article words.

Observed TDD / adversarial cycles (all DB targets are the dedicated News containers, never the developer database):

| Probe | Observed result and correction |
|---|---|
| First storage/preference tests | RED: two missing-module collection errors; initial real-DB GREEN: eight passed in 5.18s. A sandbox attempt skipped all eight on network refusal and is **not** counted as database evidence. |
| Batch query growth | RED: 82 SELECTs for 40 articles. Grouped identity/revision reads replaced per-article queries; the test enforces at most six reads for that batch. Large groups are bounded below asyncpg's parameter ceiling. |
| Account purge/export, explicit topics | RED on missing behavior, then included in the 16-test integration pass (8.08s). |
| Two creations / two edits / pause | RED: two failures and one pass; GREEN after source CAS/fence operations. Separate real connections prove one winning edit and one technical source. |
| Retention and catalogue export | RED: missing retention module; GREEN: 18 integration tests in 8.11s. |
| Explicit reading states | RED: missing module. Later passes prove preview read-only behavior, correction identity, stale CAS and foreign-account refusal. |
| Catalogue replacement | RED: one failure, 24 passes in 11.42s; the former account's read state survived. One shared removal helper now owns withdrawal on unsubscribe and replacement; GREEN: 25 passed in 10.89s. |
| Database boundary checks | Two saves race for one slot; byte limit leaves no copy; copied evidence survives an overlapping expiry; raw SQL with another article's revision fails its real FK. Additional late publication after account deletion and source-cap tests are under final verification. |
| Unicode / serialization | 13 tests passed in 0.25s: interval limits, manual/inherited intent, invalid Unicode, term/selection bounds, every stored evidence field and authenticated corruption refusal. |
| Whole migration chain | First replay reproduced a boolean-default rendering defect (`DEFAULT 0`); migration uses PostgreSQL-compatible `sa.false()`. Second `task db:migrate:replay-check` exit 0: empty database, single head, downgrade/upgrade to the parent, structural parity and `alembic check`. The wrapper used explicit private PostgreSQL/API helper container overrides and removed its temporary database. |

Static checks observed: strict nonincremental MyPy on 22 source files passed (an existing unused-override note); Ruff/Black passed for the owned files. News strict AST complexity: 85 functions, maximum 14, none at or above 15. No baseline is raised. A combined unit/regression run (News, deletion/export, data-map completeness, env parity, size and cycles) passed **205 tests, one skipped, 19.92s** before the 13 additional serialization/schema cases. The full backend task and `task lint` have been restarted on the L2 snapshot; their results are recorded separately from these scoped successes.

Environment propagation: five examples and all four live environment files received the applicable News defaults; `NEWS_ENABLED=false` throughout. The demo switches sit in the existing capability section. Before replacement, Docker Compose resolved each **candidate** in a disposable project directory: after removing the eight newly added News keys, every effective service configuration equalled the original. Existing bytes, LF/CRLF and final newline were preserved, all originals backed up under `.tmp/news-implementation-20261201/before-l2-env/`, and each target re-read immediately before atomic replacement. No secrets were printed and no service restarted.

Cold review checklist: inspected ownership predicates and actual SQL, composite FK and cascades, account-deletion lock order, read/save/purge races, source replacement and replay identities, exact storage limits, encrypted fields and export scope, date/lifetime semantics, bounded batches and query growth, parsing vocabulary reuse and configuration defaults. L3 must wire SQL-only housekeeping independently of collection activation; L4 must add owner-scoped translated publication and invalidate it on withdrawal/expiry; L5 must expose only authorized translated projections. No API, model, scheduler or UI is claimed from L2's storage proofs.

Final cold-review corrections and evidence:

- The approved reader contract keeps the read choice on correction; it exposes a separate update indication. The immutable `read_revision_id` already supports that contract; the earlier journal interpretation was corrected before the API reader exists.
- Explicit topics now retain an `enabled` choice in their encrypted rules. Disabling account collection revokes its already-issued **private** source claims, while another account's claim remains valid. Both missing behaviors were reproduced RED (two failures, 5.54s), then passed in the full scoped run.
- Source authors were missing from the preserved metadata. Two independent tests reproduced that loss. Named authors now survive RSS/Atom/JSON Feed/declared JSON-LD parsing, content hashing and encrypted copies; no author is invented. JSON Feed inheritance and precedence follow its [official 1.1 specification](https://www.jsonfeed.org/version/1.1/). All 80 News unit tests passed (1.03s) after that correction.
- Final scoped command: host pytest on `tests/integration/domains/news tests/unit/domains/news`, explicit disposable PostgreSQL/Redis, cleared default addopts and `--cov=src.domains.news`: **112 passed in 16.11s, 96% (1066 statements, 41 missed), exit 0**. Final unit/deletion/export/configuration/size/cycle regression command: **220 passed, one platform skip, 20.32s, exit 0**. Final nonincremental MyPy: **22 files, exit 0**; one earlier host MyPy process exited with Windows access violation `-1073741819`, without diagnostics, and was rerun with a dedicated cache directory. Ruff and Black: **47 owned files, exit 0**. Strict News complexity: **87 functions, maximum 14**. The scoped coverage is not a measurement of global coverage; no global floor or debt baseline was altered without a corresponding global measurement.
- Living maps now claim the News domain and the shared public-reading infrastructure, in all six languages, with wording explicitly describing the still-unavailable feature. The standard generator stamped the translations and regenerated the maps; `task lint:docs:preview` exited 0 (historical-path advisories remain). `task test:frontend -- src/components/maps`: **five files, 24 tests, exit 0, 6.40s**. These prove the documentation surface, not the future responsive News screen.
- Fresh full backend task: **67,531 passed, nine failed, 30 skipped, 548.89s; task exit 201**. Seven failures involved Git-dependent readers in the test process (observed diagnostic: missing `GIT_CONFIG_VALUE_0`); the dedicated retry of those modules and the map guard produced **70 passed, one map failure, 4.04s**. The map guard uses the Git index and therefore cannot see the new untracked News/public-content paths; the working-tree preview above is green. The separate derived-count failure reports concurrent global metric/panel drift and was **not** included in that retry. No Git operation or baseline bypass was used to hide either limitation. The two final cold-review corrections occurred after the broad suite started, so its result is not a frozen final release proof.
- Fresh `task lint` stopped at seven Ruff errors in concurrently edited Media/Stream files (import ordering and an undefined test name), all outside the owned files; they were not edited by this task. The source paths and diagnostics are retained in `l2-lint.log`.

Within the implemented storage boundary, the final review found no remaining reproduced defect. Unfinished capabilities and global qualification are explicitly owned by L3–L11; the feature remains disabled. Logs for the final evidence are `l2-reviewed-coverage.log`, `l2-reviewed-guards.log`, `l2-reviewed-mypy.log`, `l2-map-ui-tests.log`, `l2-docs-preview.log`, `l2-fast.log`, and `l2-global-failures-replay.log` under `.tmp/news-implementation-20261201/`.

## L3 — Work, money and scheduling (review in progress)

The implementation adds exactly two durable work tables, `news_jobs` and `news_job_calls`. Canonical operation identity, joined command aliases and encrypted prepared output are account scoped. Call receipts retain only financial facts after content/account removal. Whole-plan admission and dispatch take the instance fence before the account fence, read today's applied native usage plus **every** open hold, and enforce the total/background/optional shares. One unit per account re-enters round-robin scheduling; dispatched work is never reclaimed on age. The native usage batch and its call link commit together, with actual cost replacing a bound only after the native ledger's `applied_at` is observed.

Collection commits a source fence before HTTP, obeys conditional requests and publisher backpressure, and preserves the last good words/validators on malformed bodies and failures. Automatic collection requires explicit subscription/account eligibility; optional model work checks its own consent again at dispatch and publication. SQL-only housekeeping and native receipt reconciliation remain registered when collection is disabled. Fifteen new settings were propagated to the four full templates and four live environment files with pre/post candidate Compose comparison; no secret values were printed and no service was restarted. `NEWS_ENABLED` remains false.

Initial behavioral evidence (all on the explicitly isolated News PostgreSQL/Redis):

- Whole-plan budget, competing accounts, owner fences and dispatch: **10 passed**, 4.78s.
- Native usage acceptance, rollback/conflict, competing recovery and account removal: **4 passed**, 3.35s.
- Detached HTTP/304/429/cancellation: **3 passed**, 3.31s. The preceding run reproduced an asyncpg naive/aware bind error; the interval comparison now binds an explicitly typed timestamp.
- Native-cost arithmetic and prior Discussion policy: **13 passed**, 0.64s, including an independently enumerated 144-case equivalence oracle.
- Optional consent, fair scheduling and one-unit runner: **11 passed**, 5.94s. Two failing consent tests preceded the shared gate.
- A crash after native billing but before job closure exposed premature receipt deletion. The test failed first; retention now preserves unfinished jobs' receipts. The corrected cleanup/runner run: **4 passed**, 3.39s.
- Complete empty-database migration replay, downgrade/re-upgrade, structural comparison and Alembic check passed for the initial L3 schema. Concurrent Media work introduced a new head after L2; the new News migration extends that head without rewriting Media. Retry attempts and an index predicate were subsequently refined, so this initial success is **not** final migration evidence.

Cold-review counterexamples added after those runs: native dated-model tariff inheritance; an unexpectedly failing source repeated within one bounded pass; certainly-unsent retries with separate receipts and central retry budget; lost acknowledgment **after** committing the native receipt; and retention of an unknown debt indefinitely. Each has a red reproduction log. Retry classification is limited to the model/local-preflight boundary: a receipt/database failure cannot be mistaken for an unsent model call. Native receipt retry reuses the same immutable batch ID and never invokes the provider. Closed-state/settlement-time equivalence is now a database CHECK; open-hold queries use `settled_at IS NULL`, a stable partial-index predicate under prepared statements.

L3 is not yet closed. The full current scoped coverage, strict typing/static guards, query plan, migration replay and final adversarial review follow these changes. The actual operation-specific native LLM adapter, translated publication and its spend/decision registrations belong to L4; no provider fidelity, News HTTP API, page or dashboard card is claimed here.

### L3 closure evidence

The final adversarial author review revisited the independently retained financial identity, publication fence, global/account lock ordering, replay aliases, whole-plan re-pricing, retries, source authority, UTC bindings, cross-day debt, consent revocation, source/receipt retention and interrupted writes. Further corrections separate receipt/database errors from provider dispatch classification, use the native dated-model tariff resolver and prevent one failing source from occupying the same pass repeatedly. Certainly-unsent retries close their old receipt, get a new attempt/ID, recheck both budgets and return to scheduling. Timeouts, lost responses and ambiguous server failures retain the debt. A quota refusal before the provider releases the unsent work. A lost receipt-commit acknowledgment retries only the frozen native envelope; the provider is called once. The operation-specific native adapter in L4 must distinguish actual provider refusal/usage and use `single_async_attempt`; the injected runner never invokes an SDK itself.

Fresh commands/results on this boundary:

- Scoped integration + unit coverage: `pytest tests/integration/domains/news tests/unit/domains/news --cov=src.domains.news --cov-report=term-missing -o addopts='' -o log_cli=false -q`, explicit isolated endpoints: **152 passed, 35.50s, 94% (1,945 statements, 121 missed), exit 0**. This includes actual tariff changes, preflight refusal, malformed/empty/blocked/expired sources, cancellation, lost receipt acknowledgment and full native billing. The final tariff-alias test was then generalized to the configured default's name (no provider assumption): **one passed, 0.41s, exit 0**.
- Related tests, including native one-attempt SDK/retry behavior, Discussion finance, scheduler jitter, environment parity/structure, logs, metrics, enum SQL, cycles and file size: **370 passed with `-n 2`, 99.23s, exit 0**. No pytest resource/unawaited-coroutine warning or post-summary error was reported.
- Strict nonincremental MyPy: **39 source files, exit 0**; the tool notes the pre-existing unused `geoip2.*` section. Scoped Ruff and Black: **exit 0**. Strict complexity: **149 functions, maximum 14, none at or above 15**; dispatch re-pricing was extracted as its own cohesive transaction rule rather than relaxing the cap.
- Current migration chain: `task db:migrate:replay-check`, **exit 0**, including empty DB, all parent round trips, structural equivalence and Alembic check. The temporary replay database was removed by the wrapper. No development/personal database was migrated.
- The **actual compiled `read_exposure` query**, forced to use a generic prepared plan, was measured with **100,000 synthetic receipts**, including old invoices and unresolved holds. Exact added exposure was EUR 3. The planner used the open-unit partial index and receipt-date index; execution **0.070ms**, planning **0.059ms**, on this isolated warm local instance. These are one measurement, not production percentiles or a contention/load claim. All inserted rows/schema were rolled back. Initial probe setup failures and the overly specific expectation of one of two equivalent partial indexes were corrected before this measurement.

Logs: `l3-reviewed-coverage.log`, `l3-related-xdist.log`, `l3-close-mypy.log`, `l3-reviewed-migration.log`, `l3-pricing-final.log`; query facts/plan: `l3-admission-query.json`, all under `.tmp/news-implementation-20261201/`. No quality threshold/baseline was raised. The full global fast and sequential coverage gates remain L11 obligations on the final integrated snapshot; the targeted runs are not substituted for them.

**L3 is closed for the durable scheduling/accounting boundary.** No remaining reproduced defect was found in that boundary. L4 owns the native operation adapter, prompts, result publication, model usage/decision registrations and its provider-shaped tests. Human translation fidelity and paid multi-family calibration remain separate qualification requirements. No News API or screen is delivered by this closure.

## L4 — whole-text translation and native operation boundary

The translation slot, versioned prompt, strict output schemas and immutable publication evidence are wired. Planning covers every original body character before the whole financial admission. The displayed metadata preview has a frozen, explicit bound; a numeric spelling is never cut into a different number. Model instructions and publisher text remain separate, and no model-authored layout is admitted. Every target locale, including backend `zh-CN`, is explicit. Positive contrary language evidence, missing/repeated/reordered spans, changed numbers and truncated answers refuse publication. These mechanical checks are **not a proof of semantic fidelity**.

The native adapter freezes the admitted slot and calls the existing structured-output and usage-limit doors with an explicit account. `single_async_attempt` now also prevents a second structured request form. The actual SDK mock-wire probes observed one HTTP request for success, invalid coverage, output truncation, HTTP 400, HTTP 429, ambiguous HTTP 503, read timeout and missing usage. A reproduced SDK truncation exception carried its invoice outside the normal LangChain result; the central usage reader and native callback now recover that explicit invoice. Missing or partial usage never becomes a synthetic final zero bill. A 429 closes its refused attempt and admits a separate bounded attempt after `Retry-After`, with jitter; timeout/ambiguous outcome retains its hold without relaunching.

Publication is one owner-fenced commit after all validated units and their native invoices. The last dispatch transaction revalidates owner, source authority, article head and current target language. Automatic work also rechecks source pause and hidden state. An unsubscribe, correction, locale change, pause and hide were each reproduced reaching the fake model before that correction; the tests now prove no model dispatch. A change after dispatch prevents stale publication while preserving the real invoice. Publication recovery and native decision recovery read durable outcomes; success, paid refusal, unknown ending and a wholly unsent refusal produce the expected native register result once.

A saved article copies its complete acquired evidence and already-paid locale views in the same account. Its independent UUID survives unsubscribe; reading or preparing that ready copy buys no second translation. Its storage footprint includes source evidence and all locale views. A later locale publication obeys the same account byte ceiling; explicit replacement keeps the last good view until success and accounts only for the size difference. Explicit retry has a fresh command identity and current slot, cannot overlap unsettled work, and cannot automatically replay an unknown generation. Body acquisition is public, bounded and outside database transactions; its timeout is a typed unavailable result. An additional parser counterexample removed a fabricated URL that feedparser derived from an opaque RSS GUID.

Fresh evidence (all files below are under `.tmp/news-implementation-20261201/`):

| Check | Observed result |
|---|---|
| Sequential News unit/integration + native callback/one-attempt regression suite | **233 passed, 70.62s, 93.60% scoped coverage (2,592 statements, 166 missed), exit 0**; `l4-coverage-final.log` / XML. No source was edited during this final coverage run. An earlier coverage report overlapped formatting and is superseded. |
| Additional saved publication and replacement/storage boundary | **2 passed, 4.72s, exit 0**; `l4-saved-publication.log`. |
| Current related xdist suite | **381 passed, 26.69s, exit 0**; `l4-xdist-final.log`. No unawaited coroutine, resource warning or post-summary error reported. |
| Output schema, spend, quota doors, decision filers, data-map, prompt and scheduler guards | Initial **919 passed / 1 failed**; failure exposed the new direct-only consultation noun before its L10 agent exists. It is explicitly declared and worded in six languages; the repaired consultation suite is included in the 381-test pass. L10 must remove the direct-only exception while adding the complete assistant taxonomy/context/tool chain, not leave a second vocabulary. |
| Strict nonincremental MyPy | **58 source files, exit 0**; `l4-mypy-closed.log`; pre-existing unused `geoip2.*` override note only. |
| Scoped Ruff / Black; six-locale key parity | **Exit 0**; `l4-ruff-final.log`, `l4-black-final.log`, `l4-i18n.log`. No quality threshold/baseline raised. |
| Strict complexity | **191 domain functions, maximum 14**; 32 native News/callback functions, maximum 12. The touched callback's error path was simplified rather than carrying a new hotspot. |
| Migration replay | **Exit 0**, empty database, single head, parent round trip, structural model/schema equivalence and Alembic check; `l4-migration-replay.log`. Translation rows, usage finality and the automatic-preparation cursor are included. The temporary replay database was removed. |

Cold adversarial review covered: private references and cache scope, source/revision/locale races, paused/hidden automatic work, whole-input coverage and output refusal, SDK relaunches, partial/final invoices, cancellation ownership, receipt recovery, decision authorship, saved-copy lifetime and byte accounting, literal numerical boundaries, query fairness, no session held around network/model waits, callback reuse and strict complexity. All reproduced defects in this implemented boundary are corrected. The API, UI, dashboard, optional AI and assistant interfaces remain subsequent lots; this is not a feature-completion claim.

L11 obligations retained explicitly: full global gates on the final integrated snapshot; completed-job/private-payload retention without deleting a referenced saved translation or expiring unknown financial debt; actual configured multi-family measurements and human fidelity review; physical/mobile and pilot qualification. No paid provider request was made: the project memory requires an announced estimate and explicit budget authorization first. `NEWS_ENABLED` remains off. No Git operation, deployment or subagent was used.

## L5 — owned passive projections and command API

The API now separates passive records from collection/translation acts. Archive reads, personal settings, topics, read/hide choices and deletion remain available when News is switched off. Spending routes and scheduler admission recheck the native operator capability, including when a cached allow predates the SQL switch. `NEWS_AI` is a distinct operator ceiling; turning it off does not disable mandatory translation. Its optional operation routes arrive in L9. Both deployment flags remain off. Configuration templates and all four live environments were compared before/after through Compose, without exposing their values or restarting services; the only intended L5 addition was the disabled AI flag. The demo edge allowlist includes News.

Feed and saved queries use one filtered SQL statement for the page, exact totals and facets. Short repeatable-read transactions keep topic rules, source/revision authority and the page coherent. Authenticated encrypted cursors bind owner, locale, full normalized filters, first-page instant and cohort fingerprint; a changed cohort refuses continuation explicitly. Literal punctuation, percent/underscore and Chinese queries have independent oracles. Unprepared entries never fall back to source-language prose. The dashboard preview selects ready titles while keeping the exact whole-feed counts from that statement. It performs no network read, model call or implicit read marking.

Source discovery returns bounded, owner-bound proofs. Adding a source requires a fresh proof, but replaying an already committed identical command remains possible after preview expiry. A reused command with different content is refused. Source management, topic edits, preference edits and reading state use ownership plus version checks. Manual refresh shares the ordinary durable source machinery and respects publisher backpressure. Its receipt survives replay without issuing another read. Pausing an automatic subscription does not prevent an explicit manual request.

The read contract includes translated preparation state, exact immutable references and observed usage. Native accepted receipts, applied billing and unresolved commitments are separate figures: a partial paid invoice never releases or disguises its remaining hold. The command response and later job reads use the same snapshot projection. Account export decrypts the saved source label and withholds another subscriber's refresh marker. News change hints are armed after a successful outer commit; nested rollback discards its hint. The browser validates the owner, deduplicates hints and rereads through the application resource bus; it never creates a notification or launches work from a hint.

### Adversarial review and reproduced corrections

The separate author review covered foreign IDs and receipts, operator-cache drift, disabled archives, source removal, private source attribution, stale version/cursor/topic races, literal-search widening, migration backfill, saved copies, cancellation and invoice finality, refresh replay, failed network readings, and nested transaction notifications. Concrete red reproductions led to these corrections:

- PostgreSQL aggregate ordering used the correct `string_agg` argument boundary; initial real-query tests refused the earlier SQL.
- Native sessions disable autoflush. A refresh completion followed by a repository reread could restore an uncleared manual marker. Both autoflush modes now prove the explicit flush before that reread.
- Removing one subscriber could leave their manual marker on a shared source and prevent another account's request. Removal now clears only that owner's marker.
- An empty result of Unicode search normalization could match everything. Nonblank but empty-normalizing input is refused at both query and stored-topic command boundaries.
- A worker could settle a job between admission and HTTP response, yielding an old queued state beside new final usage. The red HTTP race observed `queued` instead of `cancelled`; the shared snapshot projection now reports the settled state and released commitment together.
- Newly added saved labels and shared refresh metadata needed explicit export handling; the real account export test now proves the readable private label and absence of the other account's marker.

The preview-expiry test initially failed because its fixture had retained a native cached operator refusal. The fixture was corrected through the native invalidation lifecycle; that initial failure is **not** claimed as proof of the expiry bug. The final HTTP journey proves expired new commands are refused while committed identical commands replay.

### Fresh validation

All log names below are under `.tmp/news-implementation-20261201/`. Integration used only the dedicated disposable News PostgreSQL and Redis database 15.

| Check | Result and limit |
|---|---|
| Current sequential News unit + integration coverage | **248 passed, 88.20s, exit 0; 94% rounded (3,498 statements, 227 missed)**. `l5-final-coverage.log` / XML. No source edits overlapped this run. Includes real HTTP journeys, migration data round-trip, concurrency, volume and native billing. |
| Related xdist guards | **884 passed, 2 skipped, 3 failed, 58.80s, exit 1**, `l5-final-related.log`. Failures identify concurrent surfaces: unclassified `media_ai_requests`; route-table drift under `/media/ai/*`; size growth in `semantic/core_types.py` and `tools/media_tools.py`. News does not raise their baselines or rewrite their work. These are retained final-integration obligations, not a green global gate. |
| Strict nonincremental MyPy | **71 News source files, exit 0**, `l5-final-mypy.log`. Pre-existing unused override notes only. |
| Scoped Ruff / Black | **Exit 0**, `l5-final-ruff.log`, `l5-final-black.log`; four import issues corrected, four files formatted. No ratchet threshold raised. |
| Strict complexity | **258 News functions; maximum 14; none at or above 15**, `l5-final-cc.log`. |
| Frontend signal/native integration | **101 targeted tests passed**; full `task lint:frontend` passed including installed lockfile, accessibility/hooks/complexity/double-cast guards and nonincremental TypeScript. This validates the L5 signal integration, not News screens which do not yet exist. |
| Migration replay | **Exit 0**, `l5-migration.log`: empty-database upgrade, single head, parent downgrade/re-upgrade, structural parity and Alembic check. `test_projection_migration.py` additionally proves actual old encrypted data, personal source label and translated-search backfill survive down/up. |
| Query volume | **100,000 global articles, 5,000 owned translated articles**, exact totals/facets and stable tied-date pagination; exactly three SQL statements per page including active-owner and topic reads. First page **0.06558s**, two pages **0.12415s**, in `l5-volume.xml`. One isolated warm local measurement, not production percentiles. Synthetic rows rolled back. |
| Waiting and snapshot isolation | Two actual concurrent PostgreSQL readers/writers prove stable topic selection and stale-continuation refusal. `pg_stat_activity` during a deliberately blocked body acquisition observes no held application transaction. `l5-snapshot.log`, included again in the final 248-test run. |

**L5 is closed for its implemented API boundary.** No outstanding reproduced News defect remains in this lot. L6–L10 still own settings, reading UI, dashboard card, optional AI and assistant tools. L7/L11 must expose the explicit uncertain-generation recovery/cancellation journey; L11 still owns global integration, private-payload retention, paid semantic qualification and device evidence. This closure does not claim delivery or enable the feature.


## L6 — native settings, ownership and responsive navigation

Sources, explicit topics, frequency and independently switchable optional AI now live in the native Settings registry, search and shortcuts. Required translation is explained separately from optional enrichments. Discovery shows the exact item count plus at most three article URLs/dates, without presenting foreign-language source prose. Sources can be verified, selected, added, edited, paused, refreshed, replaced and removed; topic rules remain explicit and independent of learned interests. Existing records remain reachable with News disabled. Every application label has six translations.

The account query/mutation doors own cancellation and stale responses. Accepted writes publish the News resource signal; failure retains the entered form. Version conflicts retain the draft and require an explicit reload rather than quietly replacing it. The create-topic command is owner-scoped and idempotent while its row exists: a repeated lost-response submission cannot duplicate or rewrite it. Deleted topics are not backed by a permanent tombstone, and this UI performs no automatic mutation retry. Discovery itself has no model call. No data is sent to another account, memory, portrait or RAG.

### Cold adversarial review

This was a separate author self-review, strictly inline, not an independent reviewer. The review traced account switches/unmounts, racing preference/source edits, a lost create response, expired discovery proof, source deletion while editing topic rules, 204 acknowledgements, partial/unavailable query states, native accessible names and focus after cancellation/removal. Red counterexamples are kept in `l6-edit-race-red.log`, `l6-source-conflict-red.log`, `l6-preview-red.log` and `l6-topic-red.log`.

Visual review found a false global refresh error following a successful save: the resource signal started a GET which the acknowledged value then correctly superseded. The native query door previously conflated cancellation and failure. It now exposes `accepted | cancelled | skipped | failed`; the account wrapper reports only a real failure. The original verified-boolean and void interfaces remain compatible. The adversarial test proves a late obsolete response cannot overwrite the accepted value (`l6-refresh-superseded-red.log`, then `l6-query-green.log`). Four existing hook test doubles were updated to publish the complete native read contract; the actual request path is covered without those doubles.

A complete-header browser fixture caught a second false positive: the previous “widest” fixture omitted destinations. With all destination flags present, Settings/Help overlapped controls at 1064 px and Help still overlapped at 1104 px; 1144 px fitted at rest. The native CSS dock boundary is now 1184 px, reserving room for the hover wave. Below it the existing logo menu contains every destination. No destination was regrouped and no JavaScript layout observer was added. The shared `Required<DestinationFeatures>` fixture makes the next forgotten gated destination a type error. The old Media boundary test was only adjusted to the new shared threshold.

### Fresh evidence

All logs below are under `.tmp/news-implementation-20261201/`; browser artifacts are under `output/playwright/news-20261201/`. Application execution used an owned disposable Docker web snapshot with a clean frozen install; the browser shared its loopback namespace so the native HMR fixture remained applicable. No personal/development database was tested or migrated.

| Check | Result and boundary |
|---|---|
| News unit + real PostgreSQL integration, sequential coverage | **250 passed, 86.86s, exit 0; 93% rounded, 3,522 statements, 238 missed** (`l6-backend-coverage.log`). Covers bounded discovery previews and replay-safe topic creation. No backend edits overlapped coverage. |
| Native settings/navigation regression | **327 passed across 14 files** before the shared query correction (`l6-regression-final.log`); **40 passed across 5 files** for the corrected query boundary (`l6-query-green.log`); **109 passed across 5 files** after the complete-header contract changes (`l6-shared-final.log`). These are distinct snapshots, not one aggregate count. |
| Settings browser proof, Chromium | **6 passed, 1.7m, exit 0** (`l6-dock-fixed.log`): 320/390/1280 px, keyboard save, retained input after 503, discovery/creation, axe, French disabled-state records, threshold at 1183/1184 px, and the complete hover sweep at 1184 px. Screenshots reviewed at 320/390 and desktop. |
| Complete-header regression | **11 passed, 1.0m, exit 0** (`l6-header-regression.log`): all six locales over the width matrix, native mobile menu in light/dark, and the actual boundary. A scroll-width assertion alone was not used as the oracle: every control box is checked for clipping/overlap. |
| Strict backend checks | MyPy **71 files, exit 0** (`l6-mypy.log`), scoped Ruff/Black and i18n parity passed. Strict News complexity has no function at/above the forbidden boundary. |
| Scoped frontend lint | **Exit 0** (`l6-eslint-final.log`). No baseline or threshold was raised. |

Full-suite evidence is deliberately kept distinct from scoped closure. The initial full frontend run started before final mock/header fixes and cannot certify the final snapshot. Global frontend lint reported concurrent `useStreamRead` React-hook debt; the complexity gate reported concurrent `CinemaPanel` growth. E2E host typecheck reported concurrent Media fixture drift; the isolated browser package alone lacks the app's `vite/client` types. Those are final-integration obligations, not suppressed findings. Provider-language fidelity, physical devices, screen-reader qualification and clean production build remain L11; no paid provider call was made.

Implementation sequencing clarification: `useNewsJobs`, `newsSettingsHref` and the canonical News URL parser belong with their first real reader in L7. They are not shipped as unused placeholders in L6. Both News flags remain disabled. No Git operation, deployment or subagent was used.

Final L6 contract pass: **188 passed across 9 files**, exit 0 (`l6-final-contract-closed.log`), including Relations, Journals, SandboxEgress and debrief consumers; **16 archive/navigation tests passed** (`l6-record-door.log`). Nonincremental application TypeScript passed (`l6-types-closed.log`); documentation preview passed (`l6-docs-preview.log`). The archive-door oracle now explicitly proves that both disabled News ceilings retain records while other switched-off acts disappear. Source hashes are retained in `l6-source-snapshot.json`. **L6 is closed for this implemented boundary**; the final integrated full-suite verdict remains L11.

The long full frontend run completed: **25,517 passed, 13 failed across 1,853 files, 1,416.76s, exit 1** (`l6-frontend-full.log`). It began before the final fixes. Its News/navigation/shared-reader failures were reproduced and resolved in the targeted runs; remaining unrelated findings are the git-index import guard and concurrent Media's session-storage refusal test. Native busy/pressed guards exposed five inappropriate sending-state `disabled` attributes: they were replaced by native loading states or focus-preserving controlled checkboxes. An unavailable AI switch remains focusable, explicitly aria-disabled and refuses both mouse and keyboard reactivation; it may still be turned off, keeping focus. No guard allowance was added. **65 tests passed across 5 files** including those guards and the added behavioral oracle (`l6-native-closed.log`); **5 browser journeys passed in 20.0s** after these corrections (`l6-focus-final.log`). Scoped ESLint passed again (`l6-eslint-focus-final.log`). This supersedes the earlier L6 screenshot/guard snapshot; L7 starts only after these corrections.

## L7 — feed and reader, implementation and adversarial qualification in progress

The feed now uses native search, filters, cards and reading routes. Private search stays in a passive POST body and visit-scoped memory; URL selectors contain identities, dates, enums and validated language tags. The page carries its canonical target language, including empty selections. The reader accepts only matching admitted localized blocks, without raw HTML or original-language fallback. Reading acknowledges a presented body; serial compare-and-swap writes preserve a later deliberate unread choice. The visit retains private filters, cursor history and return position without browser persistence of article words.

Opening a missing translation submits a stable owner/locale/reference command. Re-observation is bounded, and distinguishes provider completion from publication. A lost generation is never silently retried. An explicitly acknowledged replacement has its own command and a durable `replaces_job_id`, retains the previous financial hold and goes through the same whole-plan ceilings. Its previous receipt is available through an on-demand disclosure. The acknowledgement accepts the JSON boolean `true` only, not a coerced `1` or string. These changes implement the D3 recovery already chosen in the analysis.

Illustrations follow only declared feed/HTML metadata. The owner-authorized proxy uses pinned public fetches, robots checks, a byte/pixel limit, static raster re-encoding, metadata removal, a bounded off-loop decoder and a private encrypted Redis cache. No publisher image host was added to browser CSP. Every cache hit rechecks ownership; removal and capability withdrawal during a fetch prevent publication. Pictures remain best-effort illustrations, not a promise of permanent archival media. Retained article words stay independent of publisher availability. Migration `f47a1d9e632b` adds indexed image availability (older unindexed records remain explicitly unknown) and uncertain-work replacement provenance.

### Adversarial findings and changes

- The first browser test sought a textbox instead of the native searchbox; the test was corrected without changing the native input. An integration double was updated for the added typed replacement parameter.
- The first desktop reading proof found a real defect: the expanded filter form put the first title below the viewport. Dense News filters now use the existing native disclosure at all widths, with the active criteria announced on its closed line.
- An enlarged-text proof found a native header action extending past the viewport. `HeaderActions` now permits label wrapping and keeps children within its available width. The final six-language browser replay is still pending; the failing oracle has not been weakened.
- Source-language filtering was case-sensitive, too permissive in accepted text and too narrow for subtags. The selector now accepts bounded language tags, normalizes once, and the same SQL predicate filters rows and exact totals case-insensitively, including descendant subtags. Real PostgreSQL proves the result.
- Transparent raster pixels previously became black; they now composite onto the neutral backdrop. JSON-LD image objects/arrays are recognized without accepting internal addresses. A process-wide decoder allowance is held inside the worker thread, including through caller cancellation, following the existing document-preview ownership pattern.
- A provider success could precede translation publication. The UI now continues bounded passive observation until an admitted view or an explicit refusal; stale evidence does not offer a futile replay. Explicit retry additionally requires financially final usage.
- The return-position animation frame now marks itself restored only when it runs, so React's effect rehearsal cannot cancel the sole restoration. Refreshing from a later page acknowledges the change hint while restarting at the first page.
- Complexity review found `feed_images` at 16 and the expanded job presenter at 20. Image declarations/enclosures and generation/publication policy were separated by responsibility. No baseline increase or lint suppression was introduced; final measurements follow below when available.

### Evidence obtained so far

Logs remain under `.tmp/news-implementation-20261201/`, screenshots under `output/playwright/news-20261201/`. These are distinct snapshots, not one aggregate success:

| Check | Observed result |
|---|---|
| News unit and real PostgreSQL integration, sequential coverage | **268 passed, 171.10s, 93% rounded (3,708 statements, 268 missed)**, `l7-backend-coverage.log`. This predates the final decoder-slot and in-flight image-revocation additions. |
| Reader/query/navigation/save/job tests | **46 passed across 11 files**, `l7-review-front3.log`, before the final shared header wrapping and previous-receipt disclosure. |
| Decoder and selector counterexamples | Seven original failures reproduced, then strict-boolean numeric coercion reproduced separately. **20 passed**, `l7-decode-green.log`, including the bounded parallel decoder and complete slot release. |
| Chromium reading journeys | **3 passed, 1.6m**, `l7-browser-third.log`: 320/390/1280 px, first title in view, private search, returning filters, real delayed CAS responses, deliberate unread and axe. The subsequently added return-focus assertion has not yet been replayed. |
| Native type checks | MyPy **83 source files, exit 0**, `l7-mypy-reviewed.log`, before decoder-slot extraction. Frontend found and corrected an unsupported test-library `exact` option; the current nonincremental result is recorded separately when completed. |
| Migration replay | Empty-database upgrade and parent downgrade/re-upgrade reached the new head. The six-step check did **not** finish before Docker became unavailable; no complete replay/schema-parity claim is made. |

**L7 remains open.** Docker's engine subsequently returned HTTP 500 for both owned proof containers and `/version`, although Desktop reported `running`. Host memory inspection still showed about 16 GiB available; this does not establish a VM/kernel cause. The engine is shared with other work, so no global restart was attempted without the person's approval. The pending browser/migration/integration results must be rerun on a healthy engine. No paid provider request, Git action, subagent, deployment or feature enablement occurred. L8–L11 have not started.

The final offline pass completed on the revised source: **73 frontend tests across 14 files, exit 0** (`l7-last-front-tests.log`), strict **MyPy on 83 source files, exit 0** (`l7-last-mypy.log`, one existing unused `geoip2.*` override note), nonincremental **TypeScript, exit 0** (`l7-last-types.log`), scoped Ruff and strict frontend ESLint **exit 0**, i18n parity and `task lint:docs:preview` **exit 0**. News complexity is **274 functions, maximum 14, none at/above 15** (`l7-last-cc-direct.log`). No baseline was raised: a scoped success cannot justify changing a global coverage floor, whose final measurement belongs to L11. An empty filtered saved selection now says “no matches”; only an unfiltered empty library says there are no saved articles. Short card titles have a full-width minimum touch target. **210 scoped source/test fingerprints** are retained in `l7-source-snapshot.json`.

The user explicitly approved restarting Docker Desktop after being informed that other projects' containers would be interrupted. The supported `docker desktop restart --timeout 180` was started; recovery and the pending runtime proofs remain in progress. The stuck browser, image-revocation integration and migration commands were interrupted, not counted as passes. The replay's disposable database was `lia_alembic_replay_check_7c2e97f0` on the owned News PostgreSQL target; verify its cleanup after recovery. No other database is in scope.

### Recovery and final visual counterexample

The authorized Desktop restart succeeded (exit 0). Only owner-labelled disposable News targets were recreated, with explicit memory bounds. Their former tmpfs PostgreSQL, including the interrupted replay database, ceased to exist. The shared browser-dependency volume was retained. A malformed fixture-only Fernet key on the first recreated migration container was corrected before replay; this was an environment failure, not a migration pass.

- **271 News unit/integration tests passed, 100.24s, 93% rounded scoped coverage**, `l7-recovered-coverage.log`. This includes the decoder's thread-owned allowance and access/capability revocation during an image fetch.
- **The complete six-step migration replay passed**, `l7-recovered-migration2.log`: empty database, parent downgrade/re-upgrade, structural parity and Alembic check. Its temporary database was cleaned by the replay script.
- The first reconstructed browser remained on the loading screen because `E2E_MANAGED_SERVER=0` was missing. The native `dev-hmr.ts` relay is explicitly conditional on that variable. With the documented environment restored, **9 unchanged Chromium journeys passed in 32.6s**, `l7-recovered-hmr.log`.
- Screenshot inspection then found something the element-box oracle had missed: three French navigation labels escaped their own buttons at 320 px with a 32 px root font. A text-rectangle oracle reproduced all three failures (`l7-label-red.log`). The native `HeaderActions` now wraps by the labels' intrinsic width instead of sharing zero-basis columns, with bounded emergency word wrapping. **9 journeys passed in 55.9s** after correction (`l7-label-green.log`). The reading ceiling also uses the application's `max-w-reading` token. This is enlarged text/reflow evidence, not a claim of physical-device or actual browser-zoom qualification.
- The latest native frontend run passed **77 tests in 13 files, 18.70s**, `l7-final-unit.log`; nonincremental TypeScript and scoped ESLint passed (`l7-final-types.log`, `l7-final-eslint.log`). No baseline or coverage threshold was weakened.

The first broad header replay was interrupted by a development reload while the shared primitive was being corrected (`Execution context was destroyed`), not by its geometry assertion. The final combined replay runs on a stable copied application, with no hot edits during the run (`l7-final-stable.log`). L7 stays open until that result is read.

The stable combined run completed **43/43 Chromium tests, 7.1m, exit 0** (`l7-final-stable.log`). The complementary reflow run reported six passes, but inspection of the German screenshot caught a false positive: it still showed the feed, because the assertion accepted the card's heading before the navigation completed. **Those six passes are NOT reader-reflow evidence.** The test now waits for the immutable reader URL and its level-one heading. L7 remains open, and no L8 source change began. The separate inline review also traced ownership/revocation, read-state CAS, source-language queries, uncertain replacements, publication and return focus. Global suites, other browser engines, physical devices and the paid/human semantic corpus remain L11 qualification.

**L7 final verdict:** the corrected reader oracle reproduced an overflowing original-site link (`l7-reader-reflow-precise.log`). Reader/save/preparation/retry actions now compose the native `HeaderActions`; costs stack at narrow widths, and initial feed loading uses the native announcement. **9/9 precise feed/reader/reflow/navigation journeys passed, 1.0m, exit 0**, `l7-reader-reflow-fixed.log`; the resulting German screenshot shows the actual level-one reader, its full text and its actions within the viewport. The revised source passed **77 frontend tests, 19.59s**, nonincremental app TypeScript and scoped ESLint (`l7-reflow-{unit,types,eslint}.log`). The separate E2E TypeScript gate still reports five errors in concurrent Media fixtures and none in News (`l7-final-e2e-types.log`); it is not globally green. The 43-test shared-header result remains applicable: its source did not change again. L7 is now closed for its local boundary after the separate author review, with the global/provider/device limitations explicitly retained for L11. L8 can begin.

## L8 — Passive dashboard card, closed locally

The card reads the canonical owned News projection and whole-set counts. Hidden means no News query. It never fetches a source, prepares an article or invokes a model; News is excluded from both the briefing synthesis and its fingerprint. Retained articles remain readable when the capability is withdrawn. Missing configuration uses the native source-settings CTA, with no misleading CTA when the operator disabled the capability.

The separate adversarial pass found and corrected three substantive issues: stale cached words must not survive an ownership change, an unfenced read must never populate the cache, and at 320 px with enlarged text the fixed card height concealed the actual headlines. Invalidation now follows the outer SQL commit, withdraws every locale before the SSE hint, and fences a concurrent old read using the native Redis generation. News declines last-good fallback and rereads its owner projection. The mobile card follows page flow; the shared heading wraps. Literal article links, exact counts, dates and unavailable-source states remain available with keyboard navigation.

Final evidence (logs under the existing task proof directory):

- `pytest tests/unit/domains/news tests/integration/domains/news tests/unit/domains/briefing/test_news_card.py -o addopts='' -q -o log_cli=false --cov=src.domains.news --cov=src.domains.briefing.news_card --cov=src.domains.briefing.news_invalidation`: **285 passed, 120.83 s**, `l8-coverage-final.log`; real disposable PostgreSQL and Redis. An earlier run exposed ten failures because admission used the real clock while claims used a fixed earlier instant. The tariff fixture now supplies the same explicit simulated admission clock; production scheduling was correctly refusing not-yet-due work.
- Related briefing/shared-surface units: **850 passed, 136.55 s**, `l8-briefing-regression8.log`. Old unit harnesses accidentally reached ambient Redis and private-session SQL; they now isolate those unrelated dependencies. The actual cache and outer-commit boundaries have separate real-service tests. The direct-read vocabulary assertion checks the native six-language consultation vocabulary; the independent semantic exception guard still requires removal of `news_article` when L10 installs its assistant chain.
- Final frontend selection: **130 passed in 11 files**, `l8-final-front.log`. Nonincremental application and E2E TypeScript exited 0 (`l8-final-types.log`, `l8-e2e-types.log`). Strict source MyPy passed 79 files, with the pre-existing unused geoip2 override note.
- Final `news-dashboard.spec.ts`, Chromium: **4 passed, 29.6 s**, `l8-browser-stable.log`. Widths 320/390/1280, enlarged root text, axe, immutable navigation, passive refresh and native settings destination; page/console errors are asserted absent. The final mobile screenshot was inspected. An immediate development-source-sync replay had transient script errors; this final stable replay had none. This is not a production-build or physical-device claim.
- Scoped Ruff and Black (**131 files unchanged**), scoped ESLint, i18n parity and `task lint:docs:preview`: exit 0. Frontend complexity ratchet holds; one obsolete test double assertion was removed and its shrink-only baseline tightened (106 remaining across the repository).

L8 is closed for its local boundary. The user's subsequent instruction supersedes the earlier unconditional translation policy: already-target-language words must be preserved without a model call. That amendment is the next TDD boundary, before L9. L9–L11 remain outstanding; neither News flag was enabled, and no paid request, Git action, subagent or deployment occurred.

## R08/T32 — Conditional translation, closed locally

The accepted steering is implemented. Whole target-language evidence is published verbatim through the same owned projection, with no model configuration, tariff lookup, provider call or financial reservation. Mixed content preserves already-local blocks; only remaining evidence enters a translation prompt. Source-language declarations never stand alone, unknown languages never inherit the account's default, and all windows of a long block are examined. The policy key is `local_words_v2`; the view records `original`, `translated` or `mixed`, including in independent kept copies. Settings and reader wording were updated in all six languages.

The separate adversarial pass reproduced and corrected: a language change between committed local preparation and recovered publication; a non-finite/out-of-range classifier score being treated as positive evidence; and an existing local Chinese-code conversion rejected by the repository's native-language guard. Publication now reuses the dispatch evidence predicate, invalid scores remain unknown, and output validation reads the central canonicalizer. The whole-source coverage verifier was separated into literal-evidence and translated-span responsibilities after strict CC measured 16; the final maximum is 14, with no baseline increase.

Fresh evidence:

- Whole News + real PostgreSQL/Redis + News briefing coverage: **314 passed, 82.87 s; 3,870 statements, 208 missed, 95% rounded**, `language-coverage-final.log`. Commands used the owned disposable endpoints and a separate coverage data file. This is scoped coverage, not a basis to raise the repository-wide floor without the L11 aggregate measurement.
- News plus the full native language-default guard: **313 passed, 43.62 s**, `language-final-units.log`. The earlier wider seven-file guard selection had **195 passed, one failure** in the now-corrected Chinese conversion; cycles, file size, JSONB, SQL-enum, language-table and model-clock checks passed in that selection.
- Exact-original/mixed coverage, real SQL search/dashboard, zero-budget admission, concurrent commands, independent copies, cancellation and changed-locale recovery: **38 passed, 5.74 s**, `language-review-final.log`, before the final invalid-score correction; the full run above includes the corrected score cases.
- Frontend reader/settings/dashboard selection: **22 passed**, `language-front-green.log`; nonincremental application and E2E TypeScript exited 0; strict ESLint and six-locale parity passed. Strict MyPy passed **77 source files**, with the existing geoip2 override note only. Black checked **130 files** unchanged; Ruff passed.
- Chromium original-reader journeys: **six passed, 35.1 s**, `language-browser.log`. Each locale proves the original label and absence of a translation request, with mobile enlarged-text reflow and axe. The final French screenshot was inspected. These are hermetic browser results, not physical Safari/iPhone or assistive-technology qualification.
- `task lint:docs:preview` passed after the analysis, decision and T32 updates. No global floor, exemption, rule or baseline was loosened.

The detector remains a measured heuristic: unresolved short or ambiguous content still takes the translation path, or stays unavailable when admission is refused. No classifier result proves semantic fidelity mathematically. Paid multilingual provider qualification remains distinct and requires the explicit budget authorization already required by the project. L9 is next; L10–L11 remain outstanding. No paid call, feature enablement, deployment, Git action or subagent occurred.

## L9 — Article and feed assistance

Implemented: deliberate article summary, explanation and question; explicit comparison of prepared previews; independent automatic digest, explicit-topic classification and grouping. `ai/door.py`, `planning.py`, `validation.py`, `eligibility.py` and the existing durable runner own the shared contracts rather than seven duplicated action services. Both native slots (`news_article`, `news_curator`) use the same pricing, immutable usage receipt, dispatch claim, quota and decision path as translation. The whole evidence must fit one admitted call; otherwise the request is refused before spending. No hidden reduction or partial reading is claimed. Manual history and feed panels are passive, account- and locale-scoped. History states its exact total and newest-page cut. The latest still-authorized successful feed result survives subsequent failed refreshes.

The model sees external evidence with immutable article/block identities. Literal citations, known article/topic identities, output bounds, group membership and canonical language are enforced. Only explanation and questions receive the native personality instruction. Topic source restrictions and exclusions are evaluated before model use. Classification never reads learned interests. Neither citations nor local language checks establish semantic fidelity; paid cross-family and human qualification remain L11.

Cold adversarial author review reproduced and corrected these concrete faults:

- Returning to a visible tab could leave passive polling stopped. The shared visibility reader now resumes bounded GET polling without issuing a new paid command.
- Two explicit retries with different command UUIDs could reserve the same retry twice. The canonical retry identity now names the previous job and exact request; concurrent aliases join its original plan and hold.
- After two failed automatic refreshes, the last success disappeared. SQL separately selects the newest request and newest success; stale authority still withdraws the content.
- Completed jobs did not emit the committed News hint. Settlement now arms the native after-commit signal; a real SQL test first failed on the missing signal, then proved one owner hint.
- An automatic selection of 101 active sources failed the interactive filter ceiling. The reproduced `NewsQuery.source_ids` failure is eliminated by an account-owned SQL subquery, excluding paused sources without materializing a capped filter list. The real-database oracle also proves the exact total and prepared-only selection.
- Capability wiring/golden tables omitted the new IA route; the frontend guard then exposed an indirect two-door helper it could not verify. Both actual capability predicates are now declared together in the native helper. Records remain readable while acts are withdrawn; no guard or baseline was weakened.
- Screenshot inspection found a clipped long question button on narrow screens. Native disclosure titles, buttons and citation labels now wrap. Browser oracles check both document overflow and the actual button bounds. Comparison fixtures now carry two real preview identities and assert a revision-bound citation link.

Fresh evidence (logs under `.tmp/news-implementation-20261201/`):

- `pytest tests/unit/domains/news tests/integration/domains/news tests/unit/domains/briefing/test_news_card.py` with separate coverage file and disposable PostgreSQL/Redis: **356 passed, 195.49 s; 4,527 statements, 307 missed, 93% rounded**, `l9-coverage.log`. This predates the final source-selection correction; its affected integration boundary was replayed below. This scoped measure does not justify changing the global floor.
- `pytest tests/integration/domains/news/test_assist_automatic.py tests/integration/domains/news/test_assist_jobs.py tests/integration/domains/news/test_assist_http.py tests/integration/domains/news/test_assist_subjects.py tests/unit/domains/briefing/test_news_card.py -o addopts='' --no-cov -q -o log_cli=false`: **18 passed, 23.28 s**, `l9-final-boundaries.log`. Subjects, foreign ownership, prepared scope, concurrent aliases/retries, final receipts, locale/revision withdrawal, fair options, HTTP capability withdrawal and the source-count counterexample use real SQL.
- Model bounds and prompt placeholder guards: **558 passed**, `l9-prompt-guard2.log`. Native model adapter probes exercise SDK-shaped refusals, truncation, timeout, 429/503 and missing usage without a paid request.
- Frontend News, polling and capability-flag tests: **43 passed**, `l9-front-final.log`; complete caller-chain guard plus manual AI interaction tests after the route-table update: **19 passed**, `l9-front-capability2.log`.
- `task lint:frontend`: exit 0, `l9-lint-frontend.log`, including frozen dependency alignment, accessibility/hooks/complexity/double-assertion ratchets and nonincremental application TypeScript. Six-language parity passed. Subsequent helper changes preserve behavior and passed the caller-chain suite; E2E types are checked separately.
- `task db:migrate:replay-check` against owned disposable containers: exit 0, `l9-migration.log`; fresh replay, downgrade/re-upgrade and model parity. The new migration follows the actual concurrent Media head and preserves that work.
- Hermetic `news-assists.spec.ts` + `news-reading.spec.ts`, Chromium/Firefox/WebKit: **24 passed, 2.2 min**, `l9-browser-final.log`. A subsequent stricter two-source/revision citation oracle passed Chromium (**1 test, 5.2 s**, `l9-compare-browser2.log`). The 320/1280 screenshots were inspected; these are development-browser/reflow observations, not production build or physical-device qualification.

No global ratchet was relaxed. No paid call, deployment, Git action or subagent occurred. Large-history query cost, aggregate qualification, assistive technology and paid semantic fidelity remain explicitly assigned to L11; the final account settings and complete native UX review are L12.

Final local closure: the eight capability/spend/chokepoint/decision/consultation guard files passed **434 tests, 31.76 s** (`l9-boundary-guards-final.log`); MyPy passed **92 News files**, with the existing geoip2 override note only (`l9-mypy-final.log`); strict complexity remained below 15 (`l9-cc-final.log`), Ruff/Black passed the last touched files, and E2E nonincremental TypeScript exited 0 (`l9-e2e-tsc-final2.log`). L9 is locally closed; L10 starts next.

## L10 — Native passive assistant reading (2026-12-01)

The singular `news_article` taxonomy now owns `search_news_tool` and `get_news_article_tool`, the `news_articles` context, an external-trust registry item and a native card. The catalogue agent has no empty LangGraph or additional model slot. Both tools use the existing metrics/rate/context decorator and capability gate. Search inherits the UI's exact query fields, validators and bounds; its assistant schema adds maintenance-only semantics, checked against the native schema. The temporary consultation-taxonomy exception is removed.

An opaque handle names an exact article/revision or an independent saved copy. Links are rebuilt from that handle, through the canonical frontend-language mapping; an arbitrary payload URL is ignored. Every read rechecks the active account and its current language. Persisted list/current contexts use the native live read guard; source withdrawals, obsolete heads, removed copies and foreign owners fail closed. The owned revision predicate is shared with the existing repository. The real-database volume oracle validates forty references in exactly three SQL statements, without decrypting article bodies.

Only prepared localized words are returned. The native text-window mechanism states offsets and remaining characters, outside the database session. Neither tool fetches a source, starts a translation or assistance job, spends, marks read or writes learning data. Exact local totals, unread/unsearchable counts and continuation are preserved. Missing metadata/body remains explicit; an excerpt does not become a complete article because its last window was reached.

### Cold adversarial author review

- Tested the actual decorated tool invocation and native `ToolContextManager` save/read paths, including withdrawal after saving. Fixtures were corrected to provide the real runtime language and Store, rather than bypassing those requirements.
- A changed locale originally returned `FORBIDDEN`; the real SQL counterexample now requires `STALE_STATE`. Other HTTP errors reuse the central structural classifier.
- Corrupted encrypted evidence originally returned `INVALID_INPUT`, blaming the caller. A reproduced database corruption now returns `INTERNAL_ERROR`; invalid caller handles have a separate exception type. Neither result contains the damaged value, source words or raw diagnostics.
- Both engine projections retain the body-window continuation and excerpt scope; concatenating all source windows reconstructs every original character. Returned failures stay failures. The live capability is also checked after tool binding.
- Cards escape hostile titles, previews and attribution in all six languages, carry no arbitrary image/URL and invent no missing publication date. Saved-copy authority survives unsubscription but ends on deleting the copy.

### Executed evidence and limits

- `pytest tests/unit/domains/news tests/integration/domains/news tests/unit/domains/briefing/test_news_card.py -o addopts='' --cov=src.domains.news --cov=src.domains.agents.news --cov=src.domains.agents.tools.news_tools --cov=src.domains.agents.display.components.news_article_card ...`: **381 passed, 126.16 s**, **93.565%** statements, no exclusions (`l10-coverage2.log`, `l10-coverage.json`). The first invocation named a nonexistent additional test file and ran nothing; it is not evidence of success.
- After the adversarial classification refinements, the complete two-file assistant boundary suite passed **24 tests, 4.95 s** (`l10-adversarial-final.log`), including real PostgreSQL, actual tool decoration and retained-context revocation. This is the final behavioral replay; the earlier aggregate coverage is not presented as a fresh post-refinement measurement.
- Language/default-language/log-content/file-size/tool-smoke/capability/registry/consultation guards: **585 passed, 70.95 s** (`l10-guards.log`). Earlier native contract, semantic drift and all-flag catalogue discovery checks passed 74 tests alongside the fixture failure, which the subsequent real-invocation suite resolved (`l10-native4.log`).
- Strict MyPy: **12 source files**, clean nonincremental pass (`l10-mypy-closed.log`), with existing feedparser/geoip2 unused-override notes. The final exception refinement is rechecked in `l10-mypy-last.log`. Ruff/Black and strict complexity pass (maximum 13 in the new assistant package, `l10-complexity.log`); no baseline increased.
- `task lint:frontend`: exit 0 (`l10-frontend-lint.log`), including frozen installed dependencies, all frontend ratchets and nonincremental TypeScript. `task lint:i18n`: exit 0 (`l10-i18n.log`); the two native tool progress labels exist in all six locales.
- `task semantic:check` reports **no News debt** but remains globally red on concurrent Media watch-list declarations (new `scope` positions and stale prior output fields); see `l10-semantic-check.log`. No unrelated baseline was altered to conceal those findings.

L10's implemented boundary is locally closed. Aggregate qualification, production build, physical-device/assistive-technology evidence and paid semantic fidelity remain L11 work. No paid call, deployment, Git operation or subagent occurred.

## L11 — aggregate qualification in progress

This section records measured results, not a completion verdict. The additional personal
preferences and UI scope is authorized as L12 and its brief is prepared in the execution
ledger; implementation has not started at this checkpoint.

### Cold review: storage, money and large histories

- Closed call rows could expire while a readable job still owned them, making a paid history
  appear to cost zero. Cleanup now removes closed calls only after their job has gone. Native
  invoices remain independently retained. Real PostgreSQL proves the exact recorded cost
  before and after word expiry and the later explicit absence of the removed job.
- Terminal encrypted plans/results lacked a finite lifecycle. Unreferenced terminal words now
  expire at the content horizon. Settled wordless jobs then leave, allowing a fresh request
  for still-available evidence; unknown financial debt retains its wordless identity and
  replay protection. Pending translations and saved language copies protect their original
  frozen evidence. Reading an expired plan is an explicit absence, never an empty success.
- Migration `c9e62a17b534` follows `b8d51f06a423`, admits only valid terminal wordless records,
  and adds the feed-history indexes. Downgrade refuses existing wordless canonical jobs rather
  than inventing erased words or deleting unknown financial obligations.
- Optional feed history previously ranked the entire account history. The production selector
  now makes bounded newest/current-success reads through partial indexes. Over **100,000**
  rolled-back jobs with a forced generic prepared plan, measured SQL execution went from
  **121.336 ms to 0.048 ms** (`l11-feed-before.json`, `l11-feed-after.json`). This is the selector,
  not end-to-end request latency. Existing tests preserve the last successful answer behind
  failed refreshes and keep option, source, owner and language authority.
- `l11-retention-history2.log`: **79 passed in 26.13 s**, including actual retention, native
  invoices, saved publication, rollback, automatic history and routing. The initial RED was
  the missing lifecycle API; a later failing fixture bypassed the real revision-expiry door
  and was corrected to call `expire_articles`, not to weaken a foreign-key invariant.

### Transverse completeness and scoped compatibility

The first full fast backend run produced **67,892 passes, 35 failures and 31 skips**
(`l11-backend-fast2.log`), not a green verdict. News omissions found by those guards were
corrected in type/result mapping, analyzer availability, optional LLM slots, settings pins,
habits decisions, trust/context declarations, dashboard defaults and consultation labels.
Intentional independent vocabulary/count oracles were extended for the new capability.

Concurrent Media compatibility changes are limited to its existing watch-list scope metadata,
retired fixture arguments and two French no-break spaces. The native renderer regenerated only
the six existing `films` reference cases. No Media business behavior was changed. The semantic
ratchet then removed **11 resolved entries**, without increasing a baseline
(`l11-semantic-ratchet.log`). Strict MyPy passed **104 source files** before the final News
after-commit signal addition; a final replay is still required.

The full integration collection also exposed two flat-module basename collisions with
Conversations and Training. News tests were renamed to `test_news_lifecycle.py` and
`test_news_retention.py`; their behavior and assertions were retained. The full integration
replay is running on its own disposable database and Redis, separate from other test services.

### Runtime and UI evidence

- `task db:migrate:replay-check` completed all six checks against a virgin disposable database:
  full chain, single head, last migration down/up, structural model/schema parity and Alembic
  drift check (`l11-migration2.log`). The first attempt failed during a vendor import before
  application migrations; its cause has not been established. Five additional fresh-process
  Alembic/PostgreSQL dialect imports passed (`l11-alembic-cold-imports.log`).
- The real robots-aware, pinned News HTTP transport and parser read two public feeds without
  a database write or model call: BBC World returned **26 valid dated/linked excerpts**;
  NASA returned **10 valid dated/linked full entries** (`l11-publisher-probe.log`). This dated
  availability observation is not a permanent publisher compatibility guarantee.
- The production Dockerfile passed a **no-cache build and frozen dependency installation**
  (`l11-production-build.log`). Its CSS optimizer reported vendor `::highlight` warnings;
  successful compilation is not presented as a warning-free build.
- The complete frontend suite gave **25,596 passes and one failure** in **1,038.47 s**
  (`l11-frontend2.log`): the sole failure requires imported new files to exist in the Git index.
  No staging was performed. The prior interrupted run has no claimed aggregate result.
- Production browser journeys first caught a stale pre-amendment test label, then **15 actual
  presentation failures** across the three engines. The title now precedes its illustration;
  feed-assistance actions use the native responsive `HeaderActions`. The overflow oracle now
  identifies offending text without relaxing its criterion. The retained portrait images are
  still shown whole. All **18** six-language presentation/keyboard/large-text/reflow/axe cases
  passed against the corrected isolated preview (`l11-presentation3.log`); the earlier
  production run had **54 passes** and is not relabelled green.
- The corrected News components and FAQ registry passed **20 targeted frontend tests**
  (`l11-front-polish.log`). The full frontend coverage run is still in progress at this checkpoint.

### Documentation and remaining qualification

ADR-402, the technical domain document, user guide, recovery runbook, six-language FAQ,
system-knowledge sheet and architecture/index entry points are written. Six living maps
describe the implemented capability. `task lint:docs:preview` passes with no live broken links,
quoted-fact drift, stale map translation or new French document (`l11-doc-preview2.log`).
The ordinary global lint stops on index-based documentation findings; the documented preview
does not stage files or suppress that gate. An isolated backend static replay additionally
requires Black formatting in the touched consultation-surface declaration; that remains open.

Still running or pending: global backend unit coverage and full integration, frontend coverage,
final static/ratchet replays, current source inventory and final cold-review verdict. Real
provider semantic fidelity, independent language/accessibility review and physical devices are
not inferred from mocked providers or browser emulation. No paid call, deployment, repository
Git operation or subagent has occurred.

## L12 — feed repair and personal policy (in progress)

The user's latest report prioritized illustrations and feed controls. A deterministic burst
simulation reproduced valid pictures being rejected while the two decoder slots were occupied.
News then cached that temporary refusal as a missing image. News now waits on the bounded decoder
off the event loop; busy/network/429/server failures answer retryable 503 and are not negatively
cached. Permanent refusals remain bounded. Other picture consumers retain their original contract.

Cards now offer list, tiles and magazine views, an always-visible unread switch, native disclosure
filters and direct **Conserver / Source** actions. Saving reuses the reader's immutable command.
Source redirects re-authorize the exact article/copy before validating its URL and answering 303;
they do not read the publisher, mark the article read or invoke a model. Missing illustrations use
a neutral paper panel; failed ones offer keyboard-accessible retry. Titles precede reader images.

Cold author review covered account isolation, stale revisions, URL schemes, cache identity,
decoder capacity/cancellation, repeated saves, failure recovery, focus and narrow reflow. Findings
fixed during that review: unavailable icon export, the children-only HeaderActions contract,
component complexity, stale preview compilation and a leaked test owner. No ratchet was raised.

Evidence in `.tmp/news-implementation-20261201/`:

- `l12-image-red.log`: four expected failures; `l12-image-green.log`: ten passes.
- `l12-source-red2.log`: real SQL 404 reproduced the missing source route.
- `l12-source-image-green3.log`: six PostgreSQL/Redis passes, including cross-account refusal,
  unsafe URL refusal and transient-image retry followed by a cache hit.
- `l12-front-regression2.log`: 56 passes in 12 frontend files.
- `l12-controls-browser5.log`: five passes; the first Chromium navigation timed out during
  development compilation, before any interaction. `l12-controls-browser6.log`: that exact
  mobile Chromium case passed on replay. The combined six cases exercise all three engines,
  phone/desktop, modes, image retry, save failure/retry, focus, source target and axe.
- `l12-front-cc2.log`: News is below the complexity boundary; the global check still reports
  two concurrently changed Media components. The final global gate remains open.

L12a started with three expected real-SQL failures for unsupported personal preference fields
(`l12-personal-red.log`). Implementation and broader adversarial policy checks are in progress.
Global unit coverage completed on an intermediate source snapshot: 67,915 passes, 15 failures,
31 skips, six deselections; this is not a clean final qualification. The failures are being
classified rather than hidden by weakening guards. Full integration is also an intermediate run.

## L12 — personal policy, retention and final interface review

The requested `NEWS_ACCOUNT_DAILY_EU` spelling maps to the existing EUR allowance. Account
overrides now cover topics, retention, identity retention, automatic check interval and exact
decimal allowance. The existing `frequency_minutes` remains the only refresh control, including
manual mode. Defaults remain inherited until explicitly overridden. No News-specific instance
ceiling remains; native platform account/instance guards and accounting remain in force.

The owner fence serializes policy writes and paid admission/dispatch. Lowering a topic maximum
preserves old rules and permits edits. Exposure retains unresolved holds across UTC days. A
separate short retention fence precedes owner/content fences for horizon edits and housekeeping.
Live queries, source counts and exact-reference authority share the personal expiry predicate;
shared originals follow the longest subscribed horizon, including paused subscribers. Saved
copies remain independent. Due accounts are selected once under `SKIP LOCKED`, committed, and
the same cohort reaches collection and automatic translation/enrichment. This cursor is not
an external-effect claim; durable source/job claims remain authoritative.

Cold author review found and fixed: source counts including personally expired articles;
unkept translations retained past their reader's horizon; a saved button retaining its local
acknowledgement after server-side deletion; a source action offered for an article without a
usable URL; the common settings heading skipping a level; controls clipped inside an
overflow-hidden card despite a clean viewport-width check. The new source-availability boolean
is derived at the existing ingestion/copy doors; its migration backfills encrypted old records
in bounded batches. The reader and redirect share the same URL normalization.

Meaningful current evidence under `.tmp/news-implementation-20261201/`:

- `l12-personal-red.log` / `l12-personal-green1.log`: unsupported fields reproduced, then
  versioned independent account settings, exact decimals and current-budget enforcement passed.
- `l12-retention-count-red.log` / `l12-retention-count-green.log`: the stale source count was
  reproduced; four real-SQL retention/cadence scenarios passed after the repair.
- `l12-boundaries.log`: 13 PostgreSQL/Redis passes, including previous-day debt and the
  committed cohort observed from independent sessions at all three automatic producer seams.
  `pg_stat_activity` showed no other idle transaction during those external-work boundaries.
- `l12-retention-race.log`: eight passes. PostgreSQL reported the cleanup actually waiting on
  the advisory fence; after the concurrent horizon extension committed, it erased nothing.
  The maximum topic/term set reached its last distinct inclusion term under a real database
  statement timeout. The measured 1.57 seconds includes setup writes inside that test, not
  merely query execution and not a production latency claim.
- `l12-save-invalidation-red.log` / `l12-settings-save-green.log`: stale save state reproduced;
  18 frontend tests then passed, including failure/retry, preserved draft/focus and re-saving
  after a remote copy removal.
- `l12-source-card-red.log` / `l12-source-card-green.log`: absent-source card action reproduced;
  14 News/common-settings tests passed after repair. `l12-source-availability-green2.log`:
  five real-SQL source/ownership tests, including populated migration down/up, absent and unsafe
  destinations, independent copies and unchanged encrypted evidence.
- `l12-clipping-red.log`: the browser named five clipped controls/titles at narrow large-text
  size. `l12-clipping-green.log`: six passes across Chromium/Firefox/WebKit. The additional
  six-language replay found the Italian toolbar button; its shared primitive now wraps its
  complete label. Final production-browser replay remains the next integrated proof.
- `l12-front-regression-final.log`: 58 passes in ten files after the common-toolbar correction.
- `l12-migration-replay.log`: the actual canonical empty-database replay, head downgrade/upgrade,
  schema equivalence and Alembic model check passed at `e18a4c39d756`.

The cold review checked lock order, rollback, private evidence authority, old/saved content,
unchanged same-language words, exact decimal transport, user-language isolation, no per-item
body decrypt on list reads, no network under a transaction, source validation, bounded raster
decoding, focus retention and stale client state. No new model call or learning/memory write is
introduced by these settings or presentation changes. The remaining integrated gate results
must be reported as observed; this review is not an independent reviewer or provider pilot.

## Final local qualification — 1 December 2026

This section supersedes the earlier running/pending checkpoints. L0–L10 and the authorized
L12 product changes are implemented and locally qualified. L11's repository-wide release
verdict is **not fully green**; its remaining findings are stated below. No deployment,
personal-database migration, paid provider call, Git operation or subagent was performed.

### Delivered behavior and final adversarial findings

| Request | Implemented contract and evidence |
|---|---|
| Intermittent illustrations | The bounded decoder waits for temporary capacity; transient failures are not negatively cached. Owned image access is rechecked. Real transport/cache tests precede the browser failure/retry scenarios. |
| No illustration | A native neutral newspaper panel identifies the absence. An unavailable image offers an explicit retry; an absent image does not. The panel grows with enlarged text. |
| List, tiles, magazine | Native, keyboard-operable choices retain URL state. Multi-article phone/desktop screenshots and the final three-engine journeys exercise all three modes. |
| Filters and already-read articles | Native search, filter disclosures and choice chips, with a directly accessible unread toggle. Queries preserve the exact server count and snapshot rather than recounting one page. |
| Direct card actions | “Conserver” and “Source” in French, translated in every locale. Saving is explicit and idempotent; source redirects authorize the immutable reference and offer only validated destinations. No source button is invented for an absent URL. |
| Personal controls | Topics maximum, refresh frequency, retention, tombstone duration, processing cadence and exact decimal daily News allowance are persisted per account and consumed by the owning paths. Shared retained evidence follows the longest subscribed horizon; saved copies stay independent. |
| Instance allowance | The News-specific instance ceiling is removed. Native platform accounting and platform-wide admission remain in force. A zero personal allowance remains a real zero. |
| Same-language articles/dashboard | Already matching words retain their original text without translation spend. The dashboard reads the same private prepared projections; opening it performs no collection or paid generation. |

The final mixed-image review found two additional defects after the first 99-case production
pass: retry removed its own button before the answer, losing keyboard focus on a repeated
failure; the fixed illustration ratio clipped the fallback at narrow enlarged text. The new
browser oracle reproduced both. The existing `RetryButton` now remains present and busy
during the attempt; success alone replaces it. The fallback keeps an intrinsic height while
real pictures retain their aspect ratio. The unit test proves focus, refusal of repeated
presses while busy, another failure and eventual success. No provider or paid path changed.

### Fresh evidence

Logs below are under `.tmp/news-implementation-20261201/`; screenshots and browser artifacts
remain under `output/playwright/news-20261201/`.

| Command/scope | Observed result |
|---|---|
| News unit and real PostgreSQL/Redis suite, `l12-news-suite-final.log` | **410 passed**, 824.00 s; 4,687 domain statements, 281 missed, displayed **94%** coverage. No backend business change followed this run. |
| `task test:frontend:coverage -- src/lib/news src/hooks/__tests__/useNewsJob.test.tsx src/hooks/__tests__/useNotifications.test.ts src/components/news` with the declared News-core include, `l12-front-final-ratchet.log` | **115 passed**, 14 files, 12.41 s. Core statements/branches/functions/lines: **92.77/87.03/95/97.87%**. The scoped floors are now **90/85/93/95**, each with the required margin; global floors are unchanged. This is not whole-UI coverage. |
| Production browser, seven News specs, all three engines, `l12-release-browser.log` | **105 passed**, 5.5 min, on immutable `lia-news-proof:20261201-final`. Includes six languages, phone/desktop, enlarged text, keyboard, axe, missing/failed/portrait pictures, exact settings and direct actions. |
| Common components, `l12-front-regression-final.log` | **58 passed**, ten files, after the shared section heading and toolbar wrapping changes. |
| Native card corpus, `l12-native-cards-final.log`, then `l12-native-layout-replay.log` | **55 passed / 5 failed**, then the five Firefox cases passed. The failures were the measured 44 px rectangle reported as 43.99998474121094; the oracle now reads the browser's layout border box, retaining the 44 CSS-pixel minimum. No native-card production behavior changed. |
| `task db:migrate:replay-check`, `l12-migration-replay.log` | All six canonical checks passed on a virgin disposable target, including head down/up and schema/model equivalence at `e18a4c39d756`. Populated source-availability backfill additionally passed five SQL cases. |
| `docker build --no-cache -f apps/web/Dockerfile.prod -t lia-news-proof:20261201-final .`, `l12-production-final-build.log` | Exit **0**, frozen dependencies, compilation, TypeScript and standalone image. Manifest `sha256:5c15621efd94b299a6e3455a43f37fc33192af90dbe01d253c915b1c40b62429`. Vendor `::highlight` CSS warnings remain; this is not a warning-free claim. |
| `task lint:backend`, `l12-lint-backend-final.log` | Exit **0**: Ruff, Black (10,364 files), production MyPy (5,043 files), canonical strict-test MyPy (316 files). The unrelated discussion-volume test now imports its actual public owner instead of a private re-export; four behavior tests also passed. |
| `task lint:frontend`, `l12-lint-frontend-final.log` | Exit **0**: installed lockfile, ESLint, a11y/hooks/complexity/double-assertion ratchets, catalogue and non-incremental TypeScript. |
| E2E `tsc --noEmit`, `l12-e2e-types-green.log` | Exit **0** in an isolated offline container with both frozen application and E2E dependencies. The first attempt lacked application Vite types; the complete check then found and fixed a nullable fixture key. No cast or ignored diagnostic was added. |
| `task lint:cycles lint:cc lint:hygiene lint:mypy-debt lint:observability semantic:check test:markers`, `l12-transverse-final.log` | Exit **0**. 76,946 tests collected; no newly orphaned CI test. Measured complexity debt decreased from 232 to 231 functions; `measure_cc.py --update-ratchet` locked that reduction and its subsequent check passed. |

The route-table refresh added exactly the two News source redirects and the concurrently
existing media cinema search route; no router flag changed. Its fresh backend and frontend
consumers passed **27** and **13** checks. The production environment example's existing true
News flags were preserved and annotated as deliberate deviations from defaults; their values
were not silently changed. The actual environment file was not edited.

### Repository-wide limits, reproduced rather than hidden

- `task test:backend:unit:fast` ended with **67,949 passed, 5 failed, 30 skipped** in
  1,259.54 s. The stale route table and contradictory environment comments were repaired and
  their 27-test replay passed. The separate tunnel/document guards gave **46 passed and one
  index-based map failure**: the tunnel Git-child configuration error did not reproduce.
  The map cannot discover new unindexed News routes. No index change or test suppression was made.
- Full frontend coverage ran all **25,614 tests**: **25,613 passed, one failed**, 2,230.13 s.
  The remaining tracked-import guard names new unindexed files, including concurrent Media
  work. The failing run did not produce an accepted global coverage verdict; the News-core
  scoped measurement above must not be substituted for it.
- The full backend integration run ended with **7,780 passed, four failed, one skipped,
  seven deselected**, 7,840.40 s. Three failures assumed every refused tool returned an object;
  the native admission boundary may return the standard failure dictionary. Those two test
  modules now read the canonical outcome/code and still require no data/registry publication.
  The complete three-file replay gave **29 passes and one failure** in 53.45 s.
- The remaining failure is reproducible in
  `tests/integration/test_sms_display_qualification.py::test_exact_name_pages_and_honest_body_bounds_at_archive_ceiling`:
  the narrowed body query reaches PostgreSQL's statement timeout and returns
  `QUERY_TOO_BROAD`, where the test expects one row. This is outside the changed News paths.
  The SMS budget, query, fixture and oracle were not relaxed. It prevents claiming a fully
  green repository integration gate.
- An additional exploratory strict MyPy run on the two legacy integration modules found
  **27 existing diagnostics**, chiefly decorator `.coroutine` typing. Reconstructed pre-edit
  copies under the same import/configuration context produce the same 27 diagnostics
  (`l12-integration-contracts-before-mypy2.log` versus `l12-integration-contracts-mypy.log`).
  This is outside the canonical strict-test subset, not a clean extra gate or a new override.
- The integration warning was the SDK's explicit experimental-token API warning. It is not
  presented as a transport leak, nor silently removed. The no-cache web build's vendor CSS
  warnings are also retained.
- Ordinary `task lint` still encounters index-based documentation links. The documented
  `task lint:docs:preview` passes on files actually present; it neither stages files nor
  weakens the indexed release gate.

### Cold-review verdict and operational boundary

The final author review is favorable for the implemented News boundary: shared native
primitives, bounded work, owned immutable evidence, atomic retention/budget decisions,
explicit failures and local/production-image behavior agree. The image counterexamples were
fixed rather than accepted. The UI review inspected actual phone and desktop multi-article
captures, not only CSS or passing unit tests.

This is **not** a claim of 100% perfection, independent review, real-provider semantic
fidelity, screen-reader operator qualification or physical Safari/iPhone/Android testing.
No paid measurement envelope was granted. The supplied development URL was opened read-only
and redirected to sign-in; the authenticated personal installation was not validated or
migrated. Local source changes and the tested production image are distinct from deployment.
Existing personal databases and unrelated containers were left intact.

The final declared inventory is `final-source-inventory.json` in the same proof directory:
**2,013 hashed verification surfaces**, including prior lot inventories and selected shared
dependencies, with no change observed on its final verification. It is not a Git change list
or a whole-repository seal. The last fixture/type and native geometry-oracle corrections do
not alter a bundled application input of the tested image. The final documentation preview,
AGENTS mirror, findings-register and CLAUDE-budget checks passed. Cleanup removes only the
nine labelled News proof containers; the shared E2E dependency volume, final image, logs,
screenshots and source files remain available.
