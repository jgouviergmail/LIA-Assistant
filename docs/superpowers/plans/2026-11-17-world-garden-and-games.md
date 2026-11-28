# World Garden and Games Implementation Plan

> **For agentic workers:** Use superpowers:subagent-driven-development for scoped
> implementation and independent review. User approval already authorizes execution.

**Goal:** Deliver the approved garden of small discoveries and crafted arcade.

**Architecture:** Retain the Canvas scene, finite sprite families and shared
geometry catalogue. Ambient life remains a pure function of scene and time.
React game interfaces render server-confirmed positions with bounded transitions.

**Tech Stack:** Existing TypeScript, React, Canvas, Vitest and Playwright.

**Spec:** [Approved design](../specs/2026-11-17-world-garden-and-games-design.md).

## Global Constraints

- No Git operations, deployment, new dependencies or shared-service restart.
- Preserve concurrent work. File ownership is partitioned below; baseline copies
  and hashes are in `.tmp/world-garden-games-20261117/before/` and `before.json`.
- Six tree silhouettes, finite texture combinations, anchored trunks, clear paths.
- Existing clocks, quality and reduced-motion rules own all decorative motion.
- Game commands, legality, results and clocks retain their existing authorities.
- Keep existing typography/theme chrome; translate new copy into all six locales.
- No lowered thresholds, raised baselines or weakened test oracles.
- Fresh relevant static, behavioural, visual and performance evidence is required.

## Review Focus

1. Broad crowns clip or pick incorrectly: exercise all species and seasons against
   sprite bounds, culling and mask keys in Task 1.
2. Planting obstructs entrances or seats: test route and pose reachability in Task 1.
3. Reconnect presents historical moves as new: test initial/round/revision changes,
   including multi-cell computer responses, in Task 3.
4. Motion teleports or runs without rest: sample cycle boundaries, safe anchors,
   reduced motion and finite budgets in Task 2.
5. Narrow screens lose input/close controls: exercise all boards at 320/390 pixels,
   long names, zoom and keyboard in Task 4.

## Task 1: Authored landscape and tree families

**Files:** `apps/web/src/features/world/types.ts`, `tree-catalogue.ts` (new),
`garden-planting.ts` (new), `house-garden.ts`, `definition.ts`,
`art/trees.ts`, optional focused tree drawing module, `art/prop-style.ts`,
`scripts/world-catalogue.cjs`, generated World catalogue, corresponding tests.

**Interfaces:** Optional typed `WorldProp.tree` presentation; exported
`treeStyleOf(prop: WorldProp)` resolves explicit finite species/maturity/variant
for painting, texture identity and leaf accents. Preserve legacy props through a
bounded deterministic default. Publish exact resolved shape before Task 2 uses it.

- [x] Add behavioural coverage for distinct families, cache reuse, bounds,
  seasonal identity, natural composition and entrance/pose circulation; observe failures.
- [x] Author irregular groves and gaps, approximately half again the baseline
  planting with exact count tuned to composition and routes; recompose lamp positions.
- [x] Paint six distinct silhouettes, variable finite scales, rooted material
  details and coherent seasons. Preserve ground footprint and visual bounds together.
- [x] Wire finite keys and explicit compiler dependencies, increment current scene
  version, regenerate catalogue and verify freshness.
- [x] Run focused Vitest art/navigation tests and touched-file lint/format checks.

## Task 2: Ambient vignettes

**Files:** `world-life.ts`, `art/ambient-life.ts`, `art/pond-motion.ts`,
`art/garden-motion.ts`, relevant cat artwork, focused new pure motion module if needed,
and existing/new ambient tests. Do not edit tree geometry or arcade files.

**Interfaces:** Preserve `ambientLifeAt`, `lifeBudget`, `catAt` callers. Optional
bounded phase/pose metadata may accompany `AmbientAgent`; paint and pick still
share positions. Read the Task 1 tree resolver for seasonal leaf accents only.

- [x] Add cycle/rest/finite-position/quality/reduced-motion tests; observe failures.
- [x] Implement birds landing and looking, butterflies settling, fish pause/turn,
  rooted reed motion and occasional leaves; give existing cat a rest/stretch cycle.
- [x] Preserve shared clock and budget, deterministic anchors and no new timers.
- [x] Run ambient, cosmetic, rendering and relevant art tests; lint touched files.

## Task 3: Crafted arcade interfaces

**Files:** `WorldArcadePanel.tsx`, `WorldArcadeContent.tsx`, `games/*`, new
`arcade.css`, the six `apps/web/locales/*/translation.json` arcade sections,
focused arcade tests and hermetic arcade browser scenarios.

**Interfaces:** Preserve `GameBoardProps`, `WorldGameClient` and existing native
panel lifecycle. Add a pure confirmed-board difference helper and a focused hook
if needed, keyed by generation/round/revision; initial/rejoined states settle.
Coordinate any necessary shared-host change with the controller first.

- [x] Add behavioural tests for confirmed changes, refusal, initial/rejoin/round
  boundaries, multi-cell updates and focus preservation; observe failures.
- [x] Build stable player/status/clock/board/action hierarchy and informative lobby.
- [x] Implement engraved Tic-tac-toe, upright Four in a row and felt Reversi,
  non-colour piece distinctions, legal cues and restrained confirmed transitions.
- [x] Translate concise lobby/result copy and preserve neutral error/uncertainty text.
- [x] Extend hermetic scenarios to all three boards and narrow/reduced-motion states.
- [x] Run arcade/client/clock/localization suites and touched-file lint/format checks.

## Task 4: Materials, integration and qualification

**Files:** `art/floors.ts`, `art/terrain-edge.ts`, lamp painting in `art/props.ts`
or focused module, `art/atmosphere.ts` only if necessary, art browser fixture
dependency list as required, documentation and qualification artifacts.

**Interfaces:** Existing paint APIs, lamp texture reuse and scene geometry from
Task 1. Keep edits separate from the other task owners until they report.

- [x] Improve grass seam continuity and clustered ground detail, refine lamp
  material/contact/vitrage within bounded baked artwork; preserve paths and halos.
- [x] Inspect running before/after views, adjust composition and materials from
  actual pixels, record motion and all three games.
- [x] Run complete World tests, fresh frontend static gate and frontend coverage,
  targeted backend catalogue/navigation tests and disposable native proof as feasible.
- [x] Run all applicable repository static checks without forbidden Git operations;
  record exact gates that require index semantics rather than claiming equivalence.
- [x] Inspect 320/390 desktop/landscape, keyboard, themes, seasons, weather,
  reduced motion/photo, cold/warm frame timing and retained texture bytes.
- [x] Obtain independent code/spec review, fix material findings and rerun affected checks.
- [x] Update World documentation, index and this progress record with measured
  results, limits and locations; preserve source baselines and evidence.

## Execution decisions

The owner's approval covers implementation; no additional process approval is
required. The no-Git instruction overrides skill worktree/commit helpers. Scoped
independent implementers may run concurrently under the active delegation policy;
the controller owns cross-task integration and reviews. No task publishes changes.

## Qualification record

The first tree artwork was rejected during implementation and replaced from the
rendered evidence. The current design has continuous curved crowns, bark, rooted
trunks and uneven mixed groves. Ambient review replaced the cat's sprite crossfade
with one interpolated mesh shared by painting and picking. The arcade panels were
refined at desktop, narrow and landscape sizes; cross-browser tests also repaired
initial keyboard focus and Firebase initialization on unsupported browsers.

The final World suite passes 846 tests. Native PostgreSQL/Redis integration
passes 118 tests, and the disposable native browser proof passes the three games
plus simultaneous cabinets across five browser processes. Authenticated garden
captures followed a hash-verified synchronization of the World sources and locales
at capture time; they precede the later focus, Firebase and lobby refinements.
Chromium, Firefox and WebKit each passed the eight hermetic arcade scenarios;
Firefox predates the last focus/Firebase repairs. The final tree raster check
covers 360 combinations without sprite-edge clipping. Comparative animation-frame
measurements and retained texture counts are recorded with their headless-host
limitations; no physical-phone or owner aesthetic acceptance is inferred.

The detailed local evidence is under `.tmp/world-garden-games-20261117/`, including
`verification.md`, command logs, source baselines and inspected captures. The full
frontend run passed 22,548 tests; one uncovered spring-palette branch was then
covered by a test-only extension. The final World coverage run meets the original
100% tree/precipitation threshold; no production input changed between those runs.
Frontend static checks and cold TypeScript pass. Repository-wide checks expose
unowned backend formatting/complexity and ADR-033 link/map findings.
The no-Git instruction prevents index-based documentation validation; the separate
filesystem audit is recorded as such, not as an equivalent gate.
