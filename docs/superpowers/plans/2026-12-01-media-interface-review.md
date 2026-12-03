# Media interface review — 2026-12-01

This earlier pass did not establish the requested UX consistency. Its assessment is
superseded by the [interface unification review](2026-12-01-media-interface-unification.md),
following the user's findings about icons, saved rows, search, AI controls and genres.
The measurements below are retained as historical evidence, not as the final verdict.

## Scope and evidence contract

Review TV, Cinema and Stream against the application's actual primitives. Work inline,
without Git, delegation or deployment. Preserve independent saved lists, paid gesture
identities and concurrent News/native work. The movable companion is a user-controlled
surface, not a layout constraint (owner instruction).

Status at the end of this earlier pass: the identified interface defects were corrected.
The targeted 190-test suite,
complete frontend static gate and no-cache production build pass; the final browser matrix
is 158/159. The remaining WebKit diagnostic and the last full-suite failures prevent an
unqualified production-ready claim; evidence and limits are recorded below.

## Lots

1. **Browse and filter ergonomics.** Reduce Stream's stacked controls; fold secondary
   filters; display and count only filters affecting the current view; make every applied
   filter removable. Share readable responsive poster geometry with Cinema. Verify
   title readability, complete image framing, focus, filter reset and switching views.
2. **Details and feedback.** Review TV/Cinema/Stream sheets, actions, saved lists,
   availability, loading/empty/error states and settings. Align Stream's detail hierarchy
   with Cinema, prioritising where to watch before the extended credits. Preserve dated
   availability and provider failures explicitly. Review each lot before continuing.
3. **Qualification.** Inspect actual browser screenshots at narrow, phone, tablet and
   desktop sizes, six locales, alternate fonts, largest text, dark/OLED and zoom. Run
   targeted behavioral suites, static gates and the affected hermetic journeys across
   Chromium, Firefox and WebKit against a production build. Record failures honestly;
   no weakened assertions or coverage baselines.

## Initial findings

- Stream's navigation, selection, platform, filters and title search stack before content.
- Cinema/Stream use three small posters on phones; nested title buttons escape the
  intended title clamp. Width and font size need to govern card density.
- Stream counts catalogue genres/origin in the saved-list view although only kind acts
  there. Kind itself has no removable applied chip.
- Stream's availability sits after synopsis, AI rationale and credits, delaying the main
  viewing decision. Its header and trailer actions diverge from Cinema's sheet.
- Existing WebKit deep-link reload checks reported RSC fetch errors in the previous
  qualification. Keep the error oracle intact and investigate the actual boundary.

Evidence and command logs: `.superpowers/sdd/2026-12-01-media-ui/`.
## Lot 1 review

- Reproduced the misleading filter count, the lost catalogue view, and a saved-list
  filter changing the URL back to the catalogue. Tests failed before each correction.
- Catalogue-only filters are folded and removable; the count names only active filters
  of the current view. Returning to browsing retains the selection. List filtering keeps
  its own URL; applying AI filters explicitly selects its target view in the same update.
- Cinema and Stream share a grid that adapts to text size. Posters are contained whole;
  the title is bounded to three visible lines while keeping its full accessible name.
- Cold review: no new request, provider call, dependency, persistence or spend path;
  typed movie/series identities and list scopes preserved. Existing focus keeper remains
  the owner of disappearing filter controls. Null kind is treated as unrestricted.
- Evidence: 131 targeted tests pass; cold TypeScript check passes. The three actual
  Chromium membership/AI journeys pass. The original build fails the new title geometry
  oracle (89.375px versus 54.625px allowed), proving it detects the original defect.
- Production build initially caught an unsupported test-query option, corrected and
  checked with the cold compiler. Final production qualification remains in lot 3.
- Visual preview: French 390px, German 320px and largest account text pass; inspected
  photographs from the repository's fictional promotional fixtures, not gradient-only
  screenshots. The bind-mounted Turbopack cache was stale; the fresh Webpack polling
  preview reads current files. Discard `lot1-dev` as evidence of changed behavior.

Status: lot 1 locally reviewed; detail review and final production gates remain.

## Lot 2 review

- Cinema/Stream now share the sheet heading and trailer action. The heading wraps with
  the reader's font size, preserves the complete poster, protects the close control and
  avoids repeating an identical original title. Stream places its dated availability
  before the extended synopsis/credits; subscription, rental and purchase remain distinct.
- Source notices are grouped without duplicate messages. Title-search results have a
  separate surface, an explicit empty state and a focus hand-off when closed.
- The baseline production build reproduced lost focus after closing search. The existing
  focus keeper deliberately refuses text fields as a fallback (to avoid summoning a
  phone keyboard); the corrected contract returns to Search, with Shift+Tab reaching
  the input. The browser test passes with this application-standard hand-off.
- 185 targeted tests passed. The six settings journeys passed, including Stream genre
  separation, reload, disabled capability and mobile dark-mode accessibility. TV and
  Cinema detail/phone journeys passed; their existing behavior is preserved.
- Cold review: source availability stays explicit, external links retain the safe/new-tab
  contract, retained items remain removable after a failed provider detail, and no new
  persistence, quota, prompt or provider call is introduced. No production rule is waived.
- The first clean production build stopped at a temporarily absent News component imported
  by its concurrent test. The component has since appeared; a fresh build is in progress.

Status: both UI lots reviewed locally; qualification and final cold review in progress.

## Final adversarial findings and corrections

- An unspecified Stream kind is the same unrestricted selection as `all`: both genre
  namespaces and preferred genres must remain available. The added test failed before
  the correction and passes afterwards (`nullable-kind-red.log`, `complete-media-unit.log`).
- The font preference changes inherited text size, not the root `rem`. Poster minimums
  and the detail title's preferred width therefore use `em`. At the largest setting on
  a narrow phone, the title takes a full row; the original build fails this browser oracle.
  Cinema credits now expose complete names and roles instead of truncating them.
- The shared trailer's accessible name had no space before its external-site announcement.
  Real English/French catalogue tests found it; the corrected accessible names and safe
  external-link attributes pass (`heading-accessibility-green.log`).
- The full Chromium sweep found a TV reminder focus loss that the old isolated unit harness
  missed. The action owner now uses `useFocusKeeper` with keyed controls during its commit;
  the disappearing child's later hand-off could lose the race with the dialog focus trap.
  The unit harness now includes the real dialog and Chrome-like removal blur. The existing
  browser oracle remains unchanged. No reminder time, payload or calendar behavior changed.
- Settings now describe TV, Cinema and Stream. The six public feature descriptions state
  the independent Cinema/Stream lists and stop promising TV-airing rows in Cinema's list.
- The first complete production matrix exposed a genuine WebKit title-layout defect:
  the engine does not apply the line clamp to native button content. A standalone three-engine
  probe reproduces it with long titles: WebKit keeps 134.75px instead of 57.75px; changing
  native appearance does not fix it. A clamped text child inside the unchanged semantic
  button works on every engine and keeps the full accessible name and keyboard activation
  (`title-clamp-browser-proof.jsonl`). Both the poster card and Cinema's row use this shape.
  All nine unchanged layout journeys then pass in the WebKit preview (`title-clamp-green.log`).
  The production image and final qualification are renewed after this correction.

## Global gate evidence and limits

- `task test:frontend` under the no-Git subprocess guard: 25,574 passed, 14 failed,
  six failed files and six unhandled News errors. Failures: two index-based import checks
  refused by the no-Git instruction; four guide length budgets; News illustration contrast,
  capability paths and reader tests. One News test import was absent when collection ran.
  The current News contrast/capability failures were independently reproduced in
  `global-guard-diagnosis.log`. Unrelated working files were preserved.
- The earlier `task lint:frontend` stopped on a new concurrent NewsPage complexity hotspot.
  The fresh final run succeeds in full (`qualified-frontend-static.log`, exit 0): installed
  dependencies, ESLint, a11y, React-hooks, complexity and double-assertion ratchets,
  World catalogue and cold TypeScript. The concurrent News hotspot was resolved outside
  this pass. No baseline is raised and no rule is suppressed.
- The strict changed-file check requires complexity below 15. A broader exploratory check
  at that stricter ceiling also found two existing untouched functions at 15 in CinemaChoices
  and TvFilters; the project's own gate allows those. They were not changed to conceal a result.
- Full coverage is not qualified without a fresh successful global suite. The last full
  run has the failures above; concurrent News code has subsequently changed. Behavioral
  oracles were strengthened without claiming an unmeasured coverage increase.

## WebKit reload diagnosis

The previous production image reproduced the reload diagnostic in three runs. A minimal
local HTTP page, with no LIA, authentication or framework, reproduces it with request
interception both enabled and disabled: a control fetch succeeds, a fetch begun while
the replacement document is held rejects through its explicit error handler, the server
never receives that fetch, and WebKit emits an access-control `pageerror`. The replacement
document still loads (`webkit-replacement-proof.jsonl`, `reproduce-webkit-replacement.cjs`).

This is consistent with the engine lifecycle classification described in
[Playwright issue 43120](https://github.com/microsoft/playwright/issues/43120) and the
[Next prefetch report](https://github.com/microsoft/playwright/issues/42823).
The local reproduction establishes that the signature needs neither LIA nor interception;
it does not qualify physical Safari. The browser error oracle, prefetch behavior and
dependency versions remain unchanged. Such a failure remains a failed strict journey.

The earlier `final-browser` run was stopped before the final source freeze: 52 Chromium
cases passed and the TV reminder focus oracle failed; four Firefox cases passed before
interruption. It is diagnostic evidence, not the final matrix. An interim dev replay passed
the focus assertion but timed out compiling the calendar destination; its isolated replay
passed. The final matrix must use a stable production image, never HMR.

## Final candidate and verification commands

The final candidate is `lia-media-ui-qualified:20261201`, image configuration digest
`sha256:0a43723a8df29b15f0349c1416fa3a1055fd3c17fefe93c0a26eddb65ec486b6`,
manifest-list digest `sha256:ee6d840398a7b74d31f3250ca495b38f4d686ce4fbeea3e474fddec9a75a155b`.
Its no-cache Docker production build and frozen dependency installation succeeded
(`production-qualified.log`, exit 0). Eight CSS optimisation warnings concern SuperDoc's
existing `::highlight` selectors. They are retained in the log, not presented as Media
warnings or silently suppressed. The final browser server serves this image on port 3044.

The 107-file Media/source/locale/manifest proof set is `qualified-source-freeze.json`.
It differs from the first matrix's `source-freeze.json` in `CinemaFilmCard.tsx` alone:
the WebKit title correction and its module description. Concurrent areas are not claimed frozen.
No Git command, sub-agent, provider call or deployment is part of this interface pass.

Host Node commands use the existing `L11/no_git/node.cjs` subprocess guard through
`NODE_OPTIONS`; Python gates use the matching `L11/no_git` path through `PYTHONPATH`.
`NEXT_PUBLIC_API_URL` is empty for tests. Paths below are relative to `apps/web`:

```powershell
pnpm exec vitest run src/components/media/__tests__ src/components/media/ai/__tests__ src/components/media/settings/__tests__ src/hooks/__tests__/useMediaStream.test.tsx src/hooks/__tests__/useMediaQuery.test.tsx
pnpm exec tsc --noEmit --incremental false
pnpm exec tsc --noEmit --incremental false -p e2e/tsconfig.json
```

| Check on the final candidate | Result | Evidence |
| --- | --- | --- |
| Targeted component and hook behavior | 190 tests, 16 files, exit 0 | `qualified-unit.log` |
| Cold application TypeScript | Exit 0 | `qualified-cold-types.log` |
| Cold browser-test TypeScript | Exit 0 | `reviewed-e2e-types.log` |
| Changed-file ESLint, with complexity below 15 | Exit 0; final card checked again after the WebKit correction | `reviewed-changed-static.log`, `qualified-card-static.log` |
| Complete `task lint:frontend`, including all frontend ratchets and cold TypeScript | Exit 0 | `qualified-frontend-static.log` |
| Changed-source/test formatting | Exit 0 | `qualified-format.log` |
| Six-language key parity, root `task lint:i18n` | Exit 0, including the final concurrent locale additions | `qualified-i18n.log` |
| No-cache production build | Exit 0, eight vendor CSS warnings described above | `production-qualified.log` |

The final build was run from the repository root with `BUILDX_GIT_INFO=false`:

```powershell
docker build --no-cache --progress=plain -f apps/web/Dockerfile.prod -t lia-media-ui-qualified:20261201 .
```

The browser command runs from `/monorepo/apps/web/e2e` inside the isolated Playwright
container, with `E2E_BASE_URL=http://127.0.0.1:3044`, `E2E_ALL_BROWSERS=1`,
`E2E_MANAGED_SERVER=0` and
`MEDIA_PROOF_IMAGE_ROOT=/repo/tools/lia-motion/public/promo/media-stills`:

```sh
xvfb-run -a node node_modules/@playwright/test/cli.js test -c playwright.config.ts smoke/dashboard-media.spec.ts smoke/dashboard-media-stream.spec.ts smoke/settings-media.spec.ts smoke/media-home.spec.ts smoke/chat-media-cards.spec.ts --output=/repo/.superpowers/sdd/2026-12-01-media-ui/qualified-browser --reporter=list --trace=retain-on-failure --workers=2
```

No retries are enabled for this local matrix. API responses and images are controlled;
the fixtures reject unexpected network access. The photos are fictional promotional
assets already in the repository. This proves browser interaction with controlled
success, empty, disabled, stale and failed responses, not live provider availability.

The preceding complete matrix (`reviewed-browser.log`, exit 1) finished with 149 passes
and 10 failures: eight WebKit title-clamp failures, one strict reload diagnostic described
above, and one fixture `ENOMEM`/WebKit internal error while compilation and previews were
also running. The unused preview servers were stopped (the Webpack preview alone held
5.798 GiB). The final matrix runs after compilation, without those servers. No memory
failure is reclassified as a pass and no failing oracle is relaxed.

Final production captures inspected: Stream/Cinema/TV at 390px dark, Stream at 1280px
light, Stream detail at 390px and at the largest account text setting on a 320px phone,
and the complete mobile settings surface. Posters retain their framing, titles retain
full accessible names, large text reflows, offers remain distinct, and the settings use
the application's native controls. The companion's user-chosen position is not reviewed.

## Final cold review

- **Semantics and focus:** titles remain native buttons with their complete accessible
  names; clipping affects only their text layout. Search close, list removal, sheet close
  and reminder creation retain explicit keyboard destinations through the existing focus
  mechanisms. There is no custom clickable `div` or alternate keyboard-only behavior.
- **State and failures:** list scope and movie/series identity stay independent; catalogue
  view and regional context survive the relevant transitions. Loading, missing detail,
  stale offers, provider refusal, disabled AI and unknown paid outcomes remain explicit.
- **Security and resources:** new heading text is escaped by React, images keep the
  existing proxy component, and trailer links preserve `noopener noreferrer`. No secret,
  session, provider request, backend query or model call is added. Existing page bounds,
  lazy images, receipt identities and spend/registry paths are unchanged.
- **Maintainability:** shared poster geometry, headings and trailer actions remove the
  divergent rendering paths. Native application primitives remain the source of controls,
  feedback and sheet behavior. No dependency, baseline relaxation or speculative layer
  was introduced. Behavioral/geometry regression oracles lock the measured improvements;
  aggregate coverage is not claimed while the global suite is red.
- **Evidence limits:** mocked browser traffic cannot prove live catalogue freshness,
  subscription entitlement, physical iOS/Android rendering or screen-reader operation.
  Axe, keyboard, viewport and font checks are concrete evidence, not a claim that every
  possible device or accessibility interaction has been measured.

## Final browser result and verdict

`qualified-browser.log`: exit 1, **158 passed, 1 failed**, 159 executed, no retry,
10.8 minutes. This is the complete final production matrix, not a combination of replays.

| Engine | Passed | Failed |
| --- | ---: | ---: |
| Chromium | 53 | 0 |
| Firefox | 53 | 0 |
| WebKit | 52 | 1 |

The remaining WebKit case is `Stream consumes a typed deep link once and preserves its
country`. Its functional assertions finish; the strict `afterEach` rejects two RSC
access-control diagnostics for the settings/FAQ prefetches during document replacement.
The independent reproduction above establishes the same engine signature without LIA.
It remains a failed strict test; no dependency was patched, error filtered or prefetch disabled.
The native-button title defect is fixed on all three engines. The reminder focus journey
passes on all three. No `ENOMEM` recurred after the temporary previews were stopped and
the build completed before the final matrix.

An additional WebKit photographic inspection used an unchanged application and a temporary
copy of the test (`paint-diagnostic.log`, one passed case). After image decoding and two
animation frames, image and frame both measure 171 × 256.5px, the source is 512 × 768px,
`object-fit` is `contain` and no transform applies; the inspected pictures are whole.
The copy was removed from the E2E tree; its source and trace remain in the evidence directory.
No speculative product change was made from an intermediate capture alone.

**Verdict:** the identified Media interface defects are corrected and the local functional,
keyboard and responsive evidence is strong. The delivery is not labelled globally
production-qualified: one strict WebKit diagnostic remains, the last full frontend suite
has the separately documented failures, and physical-device/assistive-technology and live
provider checks are outside these controlled proofs. No unresolved Media defect found in
this review is knowingly accepted as correct. No global green result, perfect-device claim
or coverage improvement is invented.

Final workspace reconciliation: the 101 non-locale hashes are unchanged. Each of the six
locale files subsequently gained only `execution.steps.search_news` and
`execution.steps.get_news_article`; a read-only comparison against the qualified image
confirms no Media value changed (`concurrent-locales-proof.jsonl`). These concurrent edits
are preserved. The image remains the exact browser proof target, not a claim that unrelated
work in progress was frozen. Seven task-owned containers and four temporary dependency/build
volumes were stopped and removed after verification; logs, traces, captures and the image remain.
