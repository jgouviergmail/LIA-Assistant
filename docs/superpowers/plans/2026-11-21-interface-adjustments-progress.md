# Interface adjustments — 2026-11-21

Owner-requested adjustments to the dashboard, weather, SMS, knowledge spaces,
Workboard, practice workspaces and health surfaces. Reuse LIA's native colours,
controls, actions and account-scoped data readers. Preserve concurrent work;
no Git operations or deployment.

## Scope

- Dashboard: enrich the weather summary and enlarge its illustration, keep the
  hourly heading at the first viewport boundary; enlarge health dials and icons,
  remove their visible headings; replace mail archive with trash; add SMS reply.
- Chat cards: centre the mobile weather date, match the location's size without
  bold; use the standard muted background around the cards in "Show details",
  and on "See more". Remove the weather header's tinted background.
- SMS: use the existing native display search, which accepts partial names and
  message fragments (including word prefixes), like the other native lists.
- Knowledge spaces: an Active filter alongside Managed by LIA.
- Weather page: weather icons on the hour axis, rain percentages above bars,
  remove the duplicate detail strip below the plot.
- Workboard: header actions like SMS/Meetings; remove the matching-ticket count.
- Focus, Theatre and Languages: separated tabs with normal surfaces; filled
  theme filter buttons in the language catalogue.
- Health: settings retain ingestion and assistant controls; a dedicated header
  destination contains statistics, charts and data management.
- Personal development: remove the Habits menu entry.
- Icons: filled weather artwork in both coloured styles, generated from the
  owned recipes; shared Brain artwork for personal development, respecting
  the selected icon style and accessible names.

## Verification

Local implementation is complete. The weather card adds only measures received
from the existing provider response; older cached payloads remain readable. The
mail action moves to the provider's trash. SMS reply opens the existing composer
with the source message and recipient, including when embedded in World; it does
not send anything. Health settings and the health page read only the data each
surface displays. All new wording is translated in the six locales.

### Passed checks

- `task lint:frontend`: exit 0, including installed-lockfile verification, ESLint,
  accessibility, hooks, complexity and assertion ratchets, and non-incremental
  TypeScript checking. The complexity baseline shrinks by the removed settings
  hotspot; no threshold was relaxed.
- `task lint:backend`: exit 0; Ruff and Black pass, MyPy passes on the application
  and the explicitly typed tests.
- `task lint:mypy-debt lint:observability lint:cycles lint:cc lint:hygiene
  lint:lockfiles lint:ci-parity lint:wake lint:deps`: exit 0.
- `task lint:i18n`: exit 0.
- `node scripts/icons/generate.mjs --check`: exit 0.
- `node --test scripts/icons/source-inventory.test.mjs
  scripts/icons/lia-concepts.test.mjs`: exit 0, 7 tests passed.
- Targeted frontend batches: 311 tests in 24 files, then 226 tests in 3 other
  files, all passed. They cover the cards and actions, navigation, SMS, spaces,
  Workboard, the three practice workspaces, health settings/page and scoped data
  reads, weather plots, icon geometry and settings search.
- After the final changes, the following command passed all 297 tests in 10
  files, including every file that failed in the initial whole-frontend run:

  ```powershell
  task test:frontend -- src/components/dashboard/__tests__/MobileNavMenu.test.tsx src/components/dashboard/__tests__/DashboardHeaderNav.test.tsx src/components/sms/__tests__/SmsWorkspace.test.tsx src/lib/__tests__/settings-search.test.ts src/components/dashboard/cards/__tests__/WeatherCard src/hooks/__tests__/useHealthMetrics.application.test.tsx src/components/health_metrics/__tests__/HealthMetricsPage.test.tsx
  ```

- From `apps/api`, the following passed all 43 tests:

  ```powershell
  .venv/Scripts/python -m pytest tests/unit/domains/briefing/test_weather_section.py tests/unit/domains/briefing/test_weather_card_fetch.py tests/unit/domains/briefing/test_weather_environment_enrichment.py tests/unit/domains/briefing/test_weather_page.py tests/unit/domains/briefing/test_weather_error_classification.py tests/unit/domains/sms/test_display_index.py -q --no-cov
  ```

- Final `pnpm type-check` from `apps/web` and `npm run typecheck` from
  `apps/web/e2e`: exit 0. ESLint also passed on the three files adjusted after
  the complete frontend lint run.

### Browser evidence

Chromium ran against an isolated HTTP Next development server on port 3016,
with `E2E_BASE_URL=http://127.0.0.1:3016` and `E2E_MANAGED_SERVER=0`. The normal
network guard remained enabled; API responses were simulated. The latter flag
is required for the existing bounded development HMR transport.

- Chat cards, SMS archive and weather page journeys passed, including mobile
  layout, keyboard hour selection, axe scans, date alignment and typography.
- Health passed at 390 and 1440 pixels: visible statistics/charts, confirmed
  deletion followed by fresh readings, no ingestion-token read, no page error,
  no horizontal overflow and no blocking axe finding.
- Focus and Theatre header journeys, the full first-learner Language journey,
  and Workboard desktop/mobile journeys passed.
- The final home checks passed all four cases: SMS open/reply at 390 and 1280
  pixels, and weather preview at 1440 and 1920 pixels. Reply shows the original
  sender in the composer without an outgoing request. The complete hourly
  heading remains above the card's scroll boundary and its plot begins below.

The final home command was:

```powershell
npm --prefix e2e exec -- playwright test --config e2e/playwright.config.ts smoke/sms-home.spec.ts smoke/weather-page.spec.ts --project=chromium --grep 'SMS home|home weather opening'
```

The other selected browser files were `chat-place-weather-cards.spec.ts`,
`sms-archive.spec.ts`, `health-page.spec.ts`, `focus-session-layout.spec.ts`,
`theatre-layout.spec.ts`, `language-quarter.spec.ts` and `workboard-board.spec.ts`.
The runner emits its existing `NO_COLOR`/`FORCE_COLOR` environment warning.

### Whole-suite limits

- `task test:frontend`: the initial full run finished with 23,705 passed and 15
  failed tests in four files. The failures were old menu/endpoint expectations
  and a stale health settings search description. All four files were fixed
  and passed the final 297-test batch above. The whole suite was not rerun after
  those corrections; the targeted result is not a claim of a clean full run.
- `task test:backend:unit:fast`: 61,262 passed, 30 skipped, 2 failed, 4 errors.
  One failure is the documentation index condition below. Outside the modified
  application files, the run reports a route-accounting timeout assertion, a
  portrait measurement script importing the removed `unlink_quietly` symbol,
  and three tests caught by the external-network isolation guard (diagnostics,
  response skill execution and semantic-pivot preparation). These were not
  changed as part of the interface work.
- `task lint` stops on the new journal's link from `docs/INDEX.md`: the ordinary
  documentation audit reads the Git index, and this new document is not staged.
  `task lint:docs:preview` passes on the working files. No staging or other Git
  operation was performed.
- Browser evidence is local Chromium with simulated APIs, not a production,
  physical-device or live-provider qualification. No deployment was performed.

## Follow-up: the outer card group background

The owner's screenshot exposed a missed surface: the first change affected the
inner "See more" trigger, while `AssistantMessageBody` still rendered the outer
"Show details" disclosure with the same `card` background as its children.
The browser confirmed that both resolved to the same color in light mode.

The entire card group now uses the application's standard `bg-muted` class,
including its header and the space around the cards. Cards retain `card`.
The inner "See more" trigger uses the standard `muted` background and `accent`
on hover. The owner's final screenshot identifies the unwanted background as
the tinted weather header behind the temperature and date. Its gradient is
removed, leaving the normal card surface. No new palette or shared disclosure
behavior was introduced.

Fresh verification for this correction:

- `task test:frontend -- src/components/chat/__tests__/AssistantMessageBody.test.tsx src/components/ui/__tests__/disclosure.test.tsx`:
  exit 0, 22 tests passed in two files.
- `pnpm exec prettier --check src/components/chat/AssistantMessageBody.tsx src/styles/lia-cards.css`
  from `apps/web`: exit 0. The final check also included
  `src/styles/lia-cards-world.css`: exit 0.
- The existing `chat-answer-actions.spec.ts` keyboard/axe card-group journey
  passed in Chromium. A temporary visual probe used the backend's weather
  corpora after prose, so it exercised the outer disclosure as well as the
  card. Desktop/mobile, light/dark and actual OLED captures confirm the group
  resolves to `muted`, distinct from the card surface, with
  no horizontal overflow. Enter opens the group and Space closes it.
- The final four visual cases passed after removing the weather header
  gradient (exit 0). The `after-weather-*` captures and computed colors verify
  no background color or image on that header, with `muted` still applied to
  the outer group and inner trigger. These captures supersede all intermediate
  versions of this correction.
- OLED was verified with `theme: 'oled'` in the mocked account and a check for
  the real `data-oled` attribute. The initial local-storage-only selection was
  overwritten by the mocked account's dark preference; those initial captures
  are not OLED evidence.
- `task lint`: exit 1 on three documentation links whose targets are absent
  from the Git index: this journal and the two concurrent World resource
  analysis/plan documents. `task lint:docs:preview`: exit 0 on the working
  files. The documentation failure interrupts the aggregate task, so its
  partial output does not establish a clean frontend gate.
- The separate `task lint:frontend` completed with exit 0, including ESLint,
  accessibility/hooks/complexity/assertion ratchets and non-incremental
  TypeScript checking. The final documentation preview also passed (exit 0).

The temporary probe and before/after captures are kept under
`.tmp-codex/interface-adjustments/disclosure/`, outside the test suite. The
isolated browser server was stopped and its automatic TypeScript configuration
changes were reverted. No Git operation or deployment was performed.

## Follow-up: weather readings and the personal-development icon

The weather readings no longer have table rules around them or between them.
They are separate icon/text groups with sentence-case labels and whitespace;
narrow cards retain their readable icon/label/value rows. Existing theme colors
and card backgrounds are retained. The shared navigation icon registry now
uses `Brain` for personal development, covering the desktop trigger, menu
heading and mobile menu. Following the owner's color clarification, the shared
Brain complement has filled pink/violet hemispheres beneath its original
contours: soft gradients in Fluent, solid surfaces in Flex. Lucide keeps its
original line geometry. The generator changes only the two Brain artwork
definitions; other generated files retain their previous hashes.

Fresh verification:

- `task test:frontend -- src/styles/__tests__`: exit 0, 171 tests in eight files.
- `task test:frontend -- src/components/dashboard/__tests__/DashboardHeaderNav.test.tsx src/components/dashboard/__tests__/MobileNavMenu.test.tsx src/components/dashboard/__tests__/offered-destinations.test.ts`:
  exit 0, 47 tests in three files.
- `task test:frontend -- src/lib/icons/__tests__/catalogue.test.ts src/components/icons/__tests__/app-icons.test.tsx src/components/icons/__tests__/semantic-complements.test.tsx src/lib/__tests__/dashboard-nav-icons.test.tsx`:
  exit 0, 1,863 tests in four files, including chromatic paint and source-geometry
  checks on the regenerated artwork.
- `node scripts/icons/generate.mjs --check`: exit 0. The existing Node tests
  for source inventory, concepts and native chromatic artwork also passed
  (11 tests, exit 0).
- Prettier checking passed for `lia-cards-world.css` and `dashboard-nav-icons.ts`.
- Chromium: all eight weather cases passed (three existing place/weather
  journeys and five visual captures, including 320 px, light, dark and OLED).
  The six brain-icon cases passed too: each icon style at desktop and phone
  widths, verifying the selected Brain artwork and opening the named menu.
  All six cases passed again on the final filled artwork, checking its two
  colored surfaces in Fluent and Flex.
  No horizontal overflow was observed. The runner retains its existing
  `NO_COLOR`/`FORCE_COLOR` environment warning.
- `task lint` stopped with exit 1 on Ruff import-order findings in the
  concurrently edited backend files `domains/rag_spaces/reindex.py` and
  `domains/rag_spaces/retrieval.py`. Neither file was modified here.
- The separate `task lint:frontend` passed with exit 0, including the cold
  TypeScript check on the regenerated artwork. Documentation preview passed.

The `after-readings-*` and `brain-filled-*` captures under the same local evidence
directory record the final appearance. The temporary probe is outside the
test suite; the isolated server is stopped and its automatic configuration
changes are reverted. No Git operation or deployment was performed.

## Follow-up: mobile weather date and location

On narrow HTML weather cards, the date/location group now precedes the
temperature and condition. The date remains first within its group, followed
by the horizontally centered location. The location stretches across the
available width so that centering applies to the card rather than an
intrinsically sized block at its left edge. Desktop composition is unchanged.

Verification:

- `pnpm exec prettier --check src/styles/lia-cards-world.css`: exit 0.
- `task test:frontend -- src/styles/__tests__`: exit 0, 171 tests in eight files.
- Chromium: eight cases passed, including the existing place/weather journeys
  and mobile geometry checks for date-before-location-before-reading, horizontal
  centering, and no overflow. The phone cases cover 320/390 px and light/OLED;
  the desktop cases cover light/dark. Captures use `after-mobile-heading-*`
  under the existing local evidence directory.
- `task lint` reached the same three unstaged-document links in the index-based
  documentation audit; its aggregate result is not a clean static gate.
- Two additional Chromium cases passed at 320/390 px with the long location
  `Saint-Rémy-en-Bouzemont-Saint-Genest-et-Isson`; wrapping preserves the order
  and horizontal centering. Captures use `after-mobile-heading-long-*`.
- `task lint:docs:preview` passed with no broken living-document links.

The temporary browser probe is archived with the local evidence. The isolated
server is stopped and its automatic configuration changes are reverted.

## Follow-up: desktop weather composition and missing GPS place

The current dev assistant card was checked read-only in PostgreSQL: its archived
HTML already lacked `lia-weather__city`. The weather calls in the dev log used
browser/last-known coordinates. The coordinate branch of `GoogleWeatherClient`
returns no place name, and the tool previously forwarded the missing address.
This was a missing data enrichment, not a dev/prod CSS visibility difference.
The production card's original input was not inspected.

`weather_point` now uses the existing cached `resolve_city_name` when the shared
location resolver supplies coordinates without an address. Known addresses and
explicitly geocoded places are preserved. A failed city lookup keeps the weather
available without inventing a place. The existing Google spend registry now names
the chat accountant for this additional reader of the shared geocoding helper.
The change applies to current, daily and hourly weather through their shared point.
Archived answers keep their original content; new cards receive the resolved city.

On desktop, the weather icon sits beside temperature and condition, with smaller
header padding and tighter spacing before the secondary readings. The header
keeps the normal card surface. On phones, date and centered place still come first.

Initial verification:

- New coordinate-only regression: 2 failed / 3 passed before the fix; the empty
  name reproduced the missing place for browser and last-known sources.
- Targeted weather, registry/card, cached geocoding and spend-registry suites:
  exit 0, 158 passed.
- Black and Ruff on the touched Python files: exit 0. CSS Prettier check: exit 0.
- Chromium: 8 cases passed, including desktop light/dark, 320/390 px mobile and
  OLED. Geometry confirms a 14 px gap between icon and temperature and an
  approximately 114 px header for the ordinary reading. Screenshots use
  `after-desktop-compact-*` in the existing local evidence directory.
- The aggregate `task lint` still reports three links absent from the Git index;
  independent frontend/backend gates and the broader suites are recorded below.

The owner explicitly requested `task deploy:prod` after verification. Deployment
will use the repository's existing script and its readiness/rollback mechanism.

Additional verification: three long-location browser cases passed at 1280, 390
and 320 px. Documentation preview passed with no living-link or fact drift.
The temporary probe is archived outside the suite, the isolated browser server
is stopped, and its generated TypeScript configuration changes are reverted.
A read-only production preflight found an already-running detached deployment;
its API readiness was healthy. No second deployment is started while its lock
is held.

General checks completed so far:

- `task lint:backend`: exit 0 (Ruff, Black, production MyPy and strict typed tests).
- Strict MyPy on the new location regression module: exit 0; its final five
  tests passed after the explicit type-narrowing assertion.
- `task test:backend:unit:fast`: task exit 201 (pytest exit 1), 61,283 passed, 30 skips, one
  failure in `test_repository_doc_audit_has_no_living_broken_links`. It reports
  the same three index-only links; the corresponding docs preview passes.
- The previous production deployment has released its lock.

- task lint:frontend: exit 0, including installed-lockfile parity, all ratchets and non-incremental TypeScript.

- `task test:frontend`: exit 0, 1,734 files and 23,722 tests passed.
- All code checks and the docs preview are complete. The known index-only
  documentation failure remains the sole failing general check.

The explicitly requested `task deploy:prod` is now started after checking that
no previous deployment owns the remote lock and that the local bundle target
is the repository's ordinary `PROD` directory.

Production deployment completed on 2026-11-21:

- `task deploy:prod`: exit 0. The task built both images, switched the services,
  passed its readiness gate and completed the final cleanup. The backup is
  `~/lia-backups/backup-2026-11-21_161001`.
- After completion, `/ready` reports production ready with healthy PostgreSQL
  and Redis; the web route `/fr` returns HTTP 200. API, web, PostgreSQL, Redis
  and scheduled database backups are healthy, with no container restarts.
- The two changed Python files in the running API and the deployed CSS source
  match the three validated SHA-256 hashes. The running web image's compiled
  CSS contains the new icon/temperature/description grid.
- The remote deployment lock is released and the local `PROD` bundle is removed.
- Evidence: `weather-desktop-deploy.log`, `weather-desktop-prod-after.log`,
  `weather-desktop-prod-final.log` and `weather-desktop-source-hashes.json` under
  `.tmp-codex/interface-adjustments/`.

The deployment uses the working tree; the release manifest's existing commit
identifier alone does not identify these uncommitted changes. Source hashes
above verify the delivered correction. No Git operation was performed. The
index-only documentation gate limitation recorded above remains unchanged.
