# Tonight on screen: useful, illustrated dashboard card

**Goal:** Help a person choose what to watch from the dashboard, with sourced pictures,
enough context to decide, and a direct route to the exact programme or film.

**Design:** Keep the existing dashboard frame, typography and theme tokens. Give a kept
film airing tonight priority, then the section's TV picks, then a clearly separate cinema
suggestion. Show one larger landscape picture and compact illustrated alternatives; use
native portrait proportions for the cinema poster. Keep text outside pictures for contrast.
Show the guide's date, channel, start/end, genre, duration and a short sourced synopsis.
Say whether a broadcast is running or finished, including when a cached card ages on screen.
Keep finished rows stable for keyboard focus and access to their details; never call them live.
Name favourite-channel selection accurately; do not imply inferred personal tastes.

**Approaches:** A cosmetic thumbnail-only change would leave the missing context and indirect
cinema click unresolved. New model recommendations would add latency and cost and duplicate
the section's established selection contract. The chosen design exposes the existing facts
and personal list, reuses their exact records, and makes navigation actionable.

**Architecture:** The briefing payload remains the authority. Its deterministic ranking and
provider reads are unchanged. Reuse `MediaImage`, media time/genre/rating helpers, the dashboard's
native links and existing detail dialogs. Extend the Media URL with a positive numeric film
identifier so the cinema pick opens itself even outside the loaded listing.

**Tech stack:** Existing React, Next.js, TypeScript, react-i18next, Vitest and Playwright.

## Constraints and review focus

- No Git operations; preserve concurrent work. No new dependency or automatic model call.
- All new interface wording in the six existing locales; no invented synopsis or illustration.
- Missing or failed images retain their frame and an appropriate glyph through `MediaImage`.
- Show a kept airing once when the same broadcast is also a general pick. Do not invent a
  count after deduplication: the kept source retains its exact/partial count contract.
- Preserve source failures, capability switch, stale data and guide timezone behavior.
- A film URL opens the requested id independently of listing order, supports loading/error
  recovery and removes the consumed parameter without closing the dialog.
- Phone layout, keyboard access, long titles, dark mode and cache aging require browser evidence.

## Implementation

- [x] Rebuild `MediaCard.tsx` and its presentation rows with source context, pictures,
  metadata, summaries, live/finished states and useful guide/list/settings navigation.
- [x] Extend `lib/media/url-state.ts`, `MediaPage.tsx` and `CinemaFilmDialog.tsx` to open a
  film by id with no fabricated preview. Keep existing broadcast links intact.
- [x] Extend behavioral tests of the card, URL parser and actual detail-page HTTP boundary.
- [x] Extend the hermetic `media-home` browser journey with images, navigation and cache aging.
- [x] Update `docs/technical/MEDIA.md` and the existing briefing documentation.
- [x] Run targeted tests, full frontend tests, frontend coverage and static gates. Record
  commands, results and any limitations below; inspect phone and desktop screenshots.

## Evidence

- Targeted behavior: `task test:frontend -- src/components/dashboard/cards/__tests__/MediaCard.test.tsx src/components/dashboard/cards/__tests__/CardItemRow.test.tsx src/components/media/__tests__/MediaPage.test.tsx src/components/media/__tests__/CinemaPanel.test.tsx src/lib/media/__tests__/url-state.test.ts`: exit 0, 5 files / 104 tests. The film identity tests were first observed failing against the previous implementation (3 failed / 25 passed).
- `pnpm --dir apps/web build`, with a dedicated `NEXT_DIST_DIR` and relative API URLs: exit 0. Production compilation, TypeScript and prerendering completed. Eight CSS optimizer warnings concern the existing native document editor's pseudo-elements; no card build error. The generated `tsconfig.json` and `next-env.d.ts` edits were compared against saved originals and restored byte for byte.
- `npm --prefix apps/web/e2e run typecheck`: exit 0.
- Production browser proof: `playwright test smoke/media-home.spec.ts`, desktop 1280 px, phone 390 px dark and narrow 320 px light, Chromium / Firefox / WebKit: 9 passed. The scenarios decode proxy images, verify the personal-list priority, timezone, partial count, keyboard access, clock-driven running/finished states and exact-film navigation against an empty cinema listing. Each includes an axe scan (no blocking violations) and overflow checks.
- Browser execution limits: separate sandbox invocations could not reach one another's loopback server. Keeping server and test runner in one invocation resolved that infrastructure failure. Firefox then crashed before loading the app on Windows sandbox registry access; the same hermetic tests passed outside that sandbox, including WebKit. Only a loopback production server and mocked APIs were used. This is browser emulation, not physical-device qualification.
- Captures are in `output/playwright/media-home-local/` (Chromium) and `output/playwright/media-home-engines/` (Firefox/WebKit). Pictures in these hermetic fixtures are synthetic gradients; actual user pictures remain exclusively the supplied guide/TMDB proxy references. Desktop and phone captures inspected.
- `task lint:docs:preview`: exit 0, including source facts, maps and document language checks.
- Initial `task lint`: exit 0, including backend/frontend checks, installed lockfile agreement, non-incremental TypeScript, i18n parity and the shrink-only ratchets, before the final document-index additions and footer-corner correction.
- Recovery behavior added after the initial targeted run: `task test:frontend -- src/components/media/__tests__/MediaPage.test.tsx`: exit 0, 10 passed, including unavailable film → retry → exact film → save control.
- Index failure characterized independently: `task test:frontend -- src/__tests__/tracked-imports.guard.test.ts`: Task exit 201 (Vitest exit 1), 1 failed / 5 passed. The sole missing indexed import is `MediaCard.tsx -> ./MediaCardItems`. Its target exists and passes compilation and the behavioral checks above; the fresh-clone guard correctly refuses it until the user's Git operation includes it.
- The full test run caught a second, actionable issue: the footer navigation's `rounded-md` violated the panel-corner vocabulary. Reproduced with `task test:frontend -- src/components/ui/__tests__/surface-radius.guard.test.ts` (Task exit 201, 1 failed / 3 passed), then changed to the existing `rounded-lg` token. No allowance or guard changed. The production/browser evidence above predates only this footer corner adjustment.
- Final targeted run: the initial five test paths plus `src/components/ui/__tests__/surface-radius.guard.test.ts`, through `task test:frontend --`: exit 0, 6 files / 109 passed. This includes the recovery test and the corrected radius guard.
- `task test:frontend`: Task exit 201 (Vitest exit 1), 1,844 files passed / 2 failed; 25,450 tests passed / 2 failed; 1,955.71 seconds. The two failures are the index guard and the radius guard measured before its correction, independently verified green above. jsdom emitted `Not implemented: navigation to another Document` before the summary; no resource warning or post-summary resource error was reported.
- Final `task lint`: exit 1 at the index-based documentation audit. Two living links in `docs/INDEX.md` point to new files outside the index: this plan and the concurrent `2026-11-30-debug-panel-simulations.md`. The latter was not edited here. The subsequent `task lint:docs:preview` passed (exit 0), including facts, maps and document language: the workspace links resolve. Per the repository rule, no link was removed to hide an index-only finding.
- Final `task lint:frontend`: exit 0 after the corner correction, including installed lockfile agreement, ESLint, accessibility/hooks/complexity/double-assertion ratchets, World catalogue check and non-incremental `tsc --noEmit --incremental false`.
- `task test:frontend:coverage`: Task exit 201 (Vitest exit 1), 1,845 files passed / 1 failed; 25,451 tests passed / 1 failed; 2,053.19 seconds. The only failure is the unindexed `MediaCardItems` import; the radius guard passed in this run. Vitest did not publish its coverage report on a failed suite, so neither the global nor scoped coverage floors are claimed validated. The same jsdom navigation notice occurred before the summary, with no reported resource warning or post-summary resource error. No Git operation is authorized or performed; the guard is not weakened.

## Critical review

The change is generic within the Media contract: no channel, country, film or language is
hardcoded in the presentation. Source ranking remains in `domains/media/tonight.py`; the card
only prioritizes the person's kept airings and removes an identical airing from the other
section. It reuses the proxy's named image frame, shared formatters and the existing detail
page. No new model call, provider query, dependency or polling request was introduced.

The richer preview deliberately keeps the dashboard's bounded, scrollable frame. A phone
first shows the personal or leading suggestion; alternatives and cinema remain available by
scrolling. This is a choice about useful first-screen information, not a claim that every pick
fits without scrolling. The source date and running/finished labels make an aging copy legible.

Relevance is based on explicit choices (kept films and favourite channels) and the existing
source ranking. It is not a learned taste profile. Missing source imagery still becomes a
glyph, not an invented picture. Browser proofs use mocked APIs and synthetic pictures: they
establish rendering, navigation and failure behavior, not current provider availability or
physical-phone qualification. No production deployment was performed.

**Verdict:** The implementation is locally complete and the changed journeys have behavioral
and browser evidence. The actionable style defect found by the full suite was fixed and
verified. Delivery qualification is not globally green: the new source and documentation
must be included by the user's Git operation, and the coverage floors still need their
published report after that index condition is resolved. No test threshold, baseline or
guard was relaxed.

