# Media interface unification

The preceding interface review did not establish consistency across TV, Cinema and
Stream. The user's comparative review found a missing Stream icon, different saved
list layouts, no Cinema title search, ambiguous format/genre wording and differently
placed search, AI and filter controls. This supersedes its positive UX assessment.

## Acceptance and execution

1. Expose Cinema's existing cached movie search through a bounded, authenticated,
   rate-limited route. State the provider cut; do not imply theatrical availability.
   Prove query bounds, country/language, projection, empty and failed reads first.
2. Share the query-bar layout and title-search controls. Keep the three sections'
   modes first, with search, AI and filters in the same order. Keep explicit provider
   searches, opaque Stream gesture identities, cancellation and keyboard focus.
   A title search replaces the catalogue; returning restores its filters.
3. Use one saved-work row and metadata order in Cinema and Stream, preserving their
   separate persistence scopes and typed movie/TV identities. Reuse known snapshots;
   never add per-row provider lookups to make metadata look richer.
4. Distinguish formats from genres. Offer every returned movie/TV genre, including
   documentary, animation and programme categories. Prove same-id namespaces remain
   independent. Add the missing section icon and translate changed wording in all
   six languages.
5. Review each lot against actual contracts. Run behavioral suites, static gates and
   comparative browser journeys at phone and desktop sizes, with real poster assets,
   keyboard, failure/empty states and language/reflow checks. Record exact outcomes
   and limits below; no production readiness claim from unit tests alone.

## Evidence

Evidence is under `.superpowers/sdd/2026-12-01-media-ui/`, with this pass's logs prefixed
`unification-` and browser artifacts prefixed `unified-`. Older `qualified-*` artifacts
belong to the superseded review. No deployment, Git operation or subagent was used.

### Adversarial review decisions

- **Provider boundary:** the new Cinema route uses the existing search service and image
  projection, detached authentication, the Media capability/read limiter and centralized
  typed errors. Preferences are read before provider work, with no open database session
  across that wait. There is no model call, new cache family, per-row lookup or dependency.
  The provider's first-page cut is explicit; search does not promise theatrical availability.
- **Control semantics:** common query and AI controls retain native forms and buttons,
  translated names and stable focus keys. Typing does not submit a provider search. A hidden
  catalogue filter is not presented as active on title results. Close, context changes and
  late responses are covered, including the original Stream AI request identity.
- **Saved records:** one row renderer owns geometry and metadata order. Scope remains in
  the existing list provider; movie/TV identity remains typed. A bookmark in one section
  cannot mutate the other list. Saved rows do not fetch availability to embellish the layout.
- **Genre vocabulary:** movie/TV formats are distinct from documentary, animation and other
  genres. Same-id genres remain separate across the two formats; applied labels name both.
  The same translated format vocabulary reaches settings and the public controls.
- **Corrections before closure:** complexity regressions in CinemaPanel and StreamChoices
  were removed through cohesive shared controls and filter derivation, with no raised
  baseline. Red behavioral tests reproduced stale Cinema results during a new query and an
  ineffective retry on an unconfigured source; both pass after their source fixes.
- **Filtered collections:** the last review reproduced a false empty-collection message when
  a Stream format matched no saved work. A red behavioral test preceded its correction.
  The empty state now resets the format in place, and the header distinguishes matching
  titles from the whole collection. Both items and count come from the same filtered response;
  the independently loaded identity count is never substituted for it. English/French browser
  cases cover singular/plural wording, numeric totals and the reset's keyboard hand-off.
  The new browser case was also run against the preceding image and failed for the expected
  reason: it displayed "1 title in your list" for a two-title collection filtered to one movie
  (`unification-count-browser-red.log`).
- **Keyboard reset:** the added browser path exposed a focus hand-off to the TMDB attribution
  while the keyed saved list remounted and loaded. The unit test reproduced the actual focused
  link (`unification-empty-focus-red.log`). The reset now focuses the existing Filters button
  before changing the format; all 11 Stream-panel tests pass afterward. No generic focus
  mechanism is changed. The browser oracle names Filters, the control owning that reset.

### Completed checks

- `pnpm exec vitest run src/components/media/__tests__ src/hooks/__tests__/useMediaStream.test.tsx src/lib/media/__tests__`
  with `NEXT_PUBLIC_API_URL` blank: **227 passed, 22 files**, exit 0. Real HTTP-hook boundaries
  cover the changed journeys; the shared search control also uses real English/French resources.
- Complementary AI, settings and Media-query suites: **56 passed, four files**, exit 0
  (`unification-indirect-unit.log`). These are disjoint from the preceding 227 tests.
- Media backend unit domain: **1,067 passed**. Final route replay:
  `.venv/Scripts/python -m pytest tests/unit/domains/media/test_router.py -q --no-cov`:
  **120 passed**, exit 0. Query bounds, typed failures, projection, country/language and the
  capability switch are exercised.
- Targeted backend Ruff/Black and strict MyPy: passed (two source files for MyPy; existing
  unused-override notes for `feedparser.*` and `geoip2.*`).
- E2E non-incremental TypeScript: exit 0. `task lint:i18n`: exit 0, all six locales in parity.
- A development-browser campaign exercised languages, layouts, receipts and list isolation,
  but was **stopped and is not final qualification**: Windows bind-mounted source changes
  were readable in the container while some already compiled modules remained stale. An old
  search/filter test oracle and a calendar navigation timeout were also observed. Final
  browser evidence must come from the frozen production build below, not these captures.

### Final qualification

The full suites run with explicit no-Git subprocess guards; tests requiring
a Git index cannot be counted green under the user's prohibition. Thresholds are not lowered
and no coverage floor is raised from an incomplete global measurement.

- `task lint:frontend`: **exit 0**, including installed-lockfile parity, ESLint, all shrink-only
  ratchets, World catalogue and cold non-incremental TypeScript. The measured baselines remain
  unchanged: a11y zero, hooks 22 across 18 files, complexity 29 across 29 files (maximum 46),
  double assertions 106 across 67 files. A separate stricter lint over touched Media source
  refuses complexity above 14 and all warnings: **exit 0** (`unification-cc-frozen.log`).
- `docker build --no-cache --progress=plain -f apps/web/Dockerfile.prod -t lia-media-unified-qualified:20261201 .`
  with `BUILDX_GIT_INFO=false`: **exit 0**, clean frozen dependency install, webpack compilation,
  TypeScript and static generation. Immutable image:
  `sha256:2955893dd9e5b101da0cf8617e8858c303087d134f822318a5b67d30bb22685e`.
  Eight existing SuperDoc CSS pseudo-element optimization warnings remain; compilation succeeds.
- First frozen Chromium/Firefox/WebKit production matrix: **157 passed, 17 failed** out of
  174 cases, no retries, two workers, six Media spec files (`unification-production-matrix.log`).
  Fifteen failures were the chat-card test expecting a TV airing on a saved Cinema snapshot:
  this contradicts the requested Cinema-specific list and the existing backend payload
  contract. That oracle now asserts no TV airing there, retaining its exact airing assertions
  on the actual film-detail card. The corrected cases require replay below.
  Two WebKit failures were strict console assertions on RSC prefetches during document
  replacement; their functional assertions passed. The same browser behavior was reproduced
  without LIA (`reproduce-webkit-replacement.cjs`, `webkit-replacement-proof.jsonl`). The console
  oracle remains strict: no suppressed errors, disabled prefetch or retry-until-green.
  API/SSE traffic is controlled; dashboard fixtures use real local poster assets and the
  chat-card corpus uses a flat image fixture for framing checks. These tests do not
  exercise paid providers, real subscriptions or physical devices.
- `task test:frontend:coverage`: **25,604 passed, three failed**, 1,870 files, exit 1.
  This broad diagnostic run started before the final source freeze. Two failures require
  prohibited Git-index access; the third used the former Stream genre-chip wording and
  passed after the oracle was corrected to require the genre and its format. The final targeted
  suite replays that correction. No complete coverage report was produced, so this is not
  a valid global coverage measurement and no threshold was raised from it.
- `task test:backend:unit:fast`: **67,575 passed, 147 failed, 147 errors, 105 skipped**;
  exit 1 from pytest, Task reports failure. No failed/error case is under the Media domain.
  The log includes unavailable DNS for the `o200k_base.tiktoken` download, explicitly
  blocked Git subprocesses, documentation drift and other non-Media assertions. This is
  not a green global gate, nor a claim that every unrelated failure predates this work.
- `task lint:backend`: latest attempt stops on two unused imports in the concurrent News
  integration test `test_job_fairness.py`. The earlier attempt had stopped on News formatting;
  neither is absorbed into a baseline or modified by this task.
- `task lint:hygiene`, `task lint:lockfiles`, `task lint:ci-parity`: passed. Documentation
  audit reports no broken living link or stale living code path, but fails on the unrelated
  living orphan `docs/runbooks/CLOUDFLARE_TUNNEL.md`; later aggregate documentation instruments
  therefore did not execute. Index-based qualification remains unavailable under no-Git.
- Prettier found locale/test formatting; it was corrected. Parsed JSON trees of all six
  locales were checked equal before/after formatting. Input manifests distinguish the first
  qualified snapshot from the final filtered-collection correction; no earlier build is
  presented as evidence for code changed afterward.

### Final filtered-collection replay

- Combined targeted frontend command (Media components, AI/settings, Media query/Stream hooks
  and Media libraries): **284 passed, 26 files**, exit 0
  (`unification-unit-final-snapshot.log`). This includes the new empty-filter regression.
  From `apps/web`, with `NEXT_PUBLIC_API_URL` blank and the no-Git guard installed:
  `pnpm exec vitest run src/components/media/__tests__ src/components/media/ai/__tests__ src/components/media/settings/__tests__ src/hooks/__tests__/useMediaStream.test.tsx src/hooks/__tests__/useMediaQuery.test.tsx src/lib/media/__tests__`.
- Visual inspection of the production captures confirmed the same saved-row geometry,
  complete poster framing, format/date order and bookmark position in Cinema and Stream.
  Comparative captures cover French at 390px/light and 320px/dark, English at 1280px/light,
  and German with the largest text setting at 320px. Filters wrap and the page does not
  overflow. Automated axe checks accompany the comparative journeys. No companion placement
  or overlap measurement was performed; the fixtures only use the existing user preference.
- `docker build --no-cache --progress=plain -f apps/web/Dockerfile.prod -t lia-media-unified-final:20261201 .`
  with `BUILDX_GIT_INFO=false`: **exit 0**, including a new frozen dependency install,
  compilation, TypeScript and static generation (`unification-build-final-snapshot.log`).
  Immutable image before the keyboard correction:
  `sha256:22bed8b7e3dedcbabcae960ba4e3d376141e05a3ed8dd49025fe7a21a972fbdf`.
  The same eight SuperDoc CSS optimization warnings remain; there is no new dependency.
- `task lint:i18n` and cold E2E TypeScript: **exit 0** on the final snapshot.
- The 102-case campaign on that image finished **91 passed, 11 failed**, no retries
  (`unification-browser-final-snapshot.log`): six reset-focus failures, two WebKit capture
  timeouts, one WebKit comparative-journey timeout, and the same two WebKit RSC-console
  failures. These failures remain in the evidence; later replays do not erase them.
- The capture probe with one worker also timed out. Its trace shows repeated calls setting
  the viewport to the dimensions it already had (`unification-webkit-capture-timings.json`).
  The helper now sizes once for the tallest card, only when needed, captures every card, then
  restores once. All six photographs, functional/geometry/axe assertions and the original
  test timeout remain. No production behavior was changed to satisfy the capture machinery.
- `task lint:frontend`: **exit 0** again (`unification-static-final-snapshot.log`), including
  non-incremental TypeScript after the keyboard correction. The changed Stream files also
  pass targeted ESLint with complexity limited to 14 and no warning
  (`unification-keyboard-lint.log`). No measured debt increase or lowered threshold.
- The keyboard-correction build, again with `--no-cache` and `BUILDX_GIT_INFO=false`, passed
  installation, compilation, cold TypeScript and static generation: **exit 0**
  (`unification-build-keyboard.log`). Final image `lia-media-unified-keyboard:20261201`:
  `sha256:439c89e6858e39c3961a8daabf3c77f9d17fe0e6ea0fef18966b6e6b15f8a570`.
  Eight SuperDoc CSS optimization warnings remain. The only runtime change since the preceding
  image is the reset's focus destination; its 11-test component replay and strict lint pass.
- The final E2E TypeScript check passes after the capture-helper correction
  (`unification-e2e-types-keyboard.log`). `unification-keyboard-inputs.json` records the
  reviewed source/test inputs without Git. The production server loads the immutable image;
  browser tests load the corresponding current fixtures and specs.
- Final replay: **42 passed, exit 0**, Chromium/Firefox/WebKit, one worker, no retries,
  no concurrent build (`unification-browser-keyboard.log`, `unified-keyboard-artifacts/`).
  All six chat-card photographs per layout are retained. The final French saved-list captures
  and WebKit Cinema card were inspected again. The corrected empty-filter reset returns focus
  to Filters in both English and French on all three engines; counts and list contents agree.
  Exact browser command, against the final production image:

  ```powershell
  docker exec -e E2E_BASE_URL=http://127.0.0.1:3000 -e E2E_MANAGED_SERVER=0 -e E2E_ALL_BROWSERS=1 lia-media-unified-qualified-browser-20261201 xvfb-run -a node node_modules/@playwright/test/cli.js test --config playwright.config.ts smoke/media-unification.spec.ts smoke/chat-media-cards.spec.ts --workers 1 --retries 0 --reporter line --output /repo/.superpowers/sdd/2026-12-01-media-ui/unified-keyboard-artifacts
  ```

- The final input check reports no drift across the 124 recorded source/test inputs
  (`unification-input-stability.json`). The later documentation updates do not alter runtime
  or test inputs. Disposable browser/preview containers and dependency volumes are removed
  after verification; the images and host-side evidence remain available for review.

## Verdict and limits

The reported Media inconsistencies are corrected and locally verified: the Stream icon,
common command order and saved rows, Cinema title search, typed genres, truthful filtered
counts and keyboard recovery. The preceding review is explicitly superseded, rather than
being left as a second positive verdict for an interface the user rejected.

This is not complete release qualification. The global frontend coverage run was not green,
the global backend/static/documentation gates reported the failures above, and two strict
WebKit document-replacement diagnostics remain outside the final no-reload replay. No oracle,
coverage threshold or debt baseline was weakened. Paid-provider behavior, subscription
entitlements, physical devices and production deployment are not established by these local
controlled journeys. No Git operation, delegation or deployment was performed.
