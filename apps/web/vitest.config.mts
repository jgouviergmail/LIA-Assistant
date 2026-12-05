import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import { availableParallelism } from 'node:os';
import { fileURLToPath } from 'node:url';

import { LOGIC_FREE_PRIMITIVES } from './coverage-exclusions.mjs';

export default defineConfig({
  // Each checkout owns its cache even when node_modules is a shared junction.
  cacheDir: fileURLToPath(new URL('../../.tmp/vite-cache', import.meta.url)),
  plugins: [react()],
  // Force development mode for React (required for act() in tests)
  define: {
    'process.env.NODE_ENV': '"test"',
  },
  test: {
    // Bound jsdom and coverage instrumentation contention on shared hosts.
    maxWorkers: Math.min(4, Math.max(1, availableParallelism() - 1)),
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/__tests__/setup.ts'],
    // Under heavy parallel load (50+ jsdom files) a fork worker occasionally
    // needs more than the 10s default to tear down its jsdom environment,
    // producing an intermittent "Timeout terminating forks worker" warning
    // (tests still pass). The teardown is slow, not stuck — give it margin so
    // the warning never turns into a flaky CI signal.
    teardownTimeout: 30000,
    // Same reasoning, one level down. Vitest's per-test default is 5 s, which
    // is a framework default nobody here calibrated. The settings mega-forms
    // drive real `userEvent` typing on controlled inputs (~29 ms per keystroke,
    // measured), and under full-suite parallelism WITH coverage instrumentation
    // that stretches roughly 5x: the heaviest creation test ran 1.0 s alone and
    // timed out past 5 s in the full run — a green test reported as a failure.
    // Measured worst case across the suite is ~3.3 s, so 15 s keeps ~4x headroom
    // while still catching a genuinely hung test quickly. Raise this only from a
    // fresh measurement, never to silence one slow test.
    testTimeout: 15000,
    include: ['src/**/*.{test,spec}.{js,mjs,cjs,ts,mts,cts,jsx,tsx}'],
    coverage: {
      reporter: ['text', 'json', 'html'],
      include: ['src/**/*.{ts,tsx}'],
      exclude: [
        'src/**/*.d.ts',
        'src/**/__tests__/**',
        // Primitives with no logic of their own, each with its reason. The
        // claim is CHECKED by src/__tests__/coverage-exclusions.guard.test.ts:
        // no decision point, no hook (audit AC-040 — ten of fourteen did hold
        // one and re-entered the measure on 2026-10-23).
        ...LOGIC_FREE_PRIMITIVES.map(entry => entry.file),
      ],
      // Ratchet doctrine, one rule for the backend and the frontend:
      // docs/guides/GUIDE_TESTING.md, section « Doctrine des planchers de
      // couverture ». The global floor below is quoted there, held by doc_facts.
      // NOTE (verified empirically on vitest 4.1): the global floor is
      // computed over the WHOLE include set — glob-matched files are NOT
      // subtracted from the global pool here.
      thresholds: {
        // News identity, paid commands, reading races and owned invalidation: 92.77/87.03/95/97.87.
        'src/{lib/news/*,hooks/{useNewsJob,useNewsMutation}}.ts': {
          statements: 90,
          branches: 85,
          functions: 93,
          lines: 95,
        },
        // Paid-gesture identities, recovery and monotonic waiting: 95.80/89.28/100/98.63.
        'src/lib/media/{stream-clock,ai-session,ai-request}.ts': {
          statements: 93,
          branches: 87,
          functions: 98,
          lines: 96,
        },
        // Native selection, lifecycle, command projection and view-only zoom: 98.06/92.36/100/100.
        'src/{lib/writing/native-{selection,formatting,host,build},hooks/{useWritingNativeDraft,useNativeWordZoom}}.ts':
          {
            statements: 96,
            branches: 90,
            functions: 98,
            lines: 98,
          },
        // History comparisons and source formatting: 100/93.93/100/100 and 97.59/94.52/94.73/100.
        'src/lib/writing/{text-changes,formatting}.ts': {
          statements: 94,
          branches: 91,
          functions: 94,
          lines: 98,
        },
        // A proposal reviewed in the reader and decided: 92.81 / 89.03 / 90.78 / 95.98.
        'src/{lib/writing/{text-proposal,native-proposal},hooks/useProposalReview}.ts': {
          statements: 90,
          branches: 87,
          functions: 88,
          lines: 93,
        },
        // Generated-document import, retry and account switch measured 96.29 / 90 / 100 / 100.
        'src/hooks/useOpenGeneratedInWriting.ts': {
          statements: 94,
          branches: 88,
          functions: 98,
          lines: 98,
        },
        // Private Live closure and meter recovery: 89.43 / 83.49 / 88.88 / 90.17.
        'src/lib/live/training-session.ts': {
          statements: 87,
          branches: 81,
          functions: 86,
          lines: 88,
        },
        // Keyboard pan, fixed/client origins and viewport fallback: 100/94.87/100/100.
        'src/{hooks/useSelectionMenuPosition,lib/selection-position}.ts': {
          statements: 98,
          branches: 92,
          functions: 98,
          lines: 98,
        },
        // Native selection ownership and bounded SSE: adversarial boundary
        // measurement 92.74 / 89.07 / 100 / 94.54; retain >=2 points.
        'src/lib/selection-assist/**': {
          statements: 90,
          branches: 87,
          functions: 98,
          lines: 92,
        },
        // Native touch ownership and source invalidation: 97.53/90.36/100/99.28.
        'src/hooks/useSelection{AssistTarget,TargetValidity}.ts': {
          statements: 95,
          branches: 88,
          functions: 98,
          lines: 97,
        },
        // Click-only recording and synchronous retirement: 98.73/91.48/100/100.
        'src/components/selection-assist/{FieldDictation,DictationAct}.tsx': {
          statements: 96,
          branches: 89,
          functions: 98,
          lines: 98,
        },
        'src/lib/native/photo.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Private still projection, bounded encoding, cancellation and preview URL lifetime.
        'src/features/world/{photo-*,usePhotoPreview}.ts': {
          statements: 95,
          branches: 88,
          functions: 96,
          lines: 96,
        },
        'src/features/world/WorldPhotoPanel.tsx': {
          statements: 100,
          branches: 95,
          functions: 100,
          lines: 100,
        },
        // Freeze measured arcade consent/transport coverage without relaxing other floors.
        'src/features/world/{game-client,useWorldArcade,useWorldArcadeActivity}.ts': {
          statements: 89,
          branches: 87,
          functions: 90,
          lines: 92,
        },
        // Legal coordinates, keyboard focus, explicit pass and authoritative status.
        'src/features/world/games/*.{ts,tsx}': {
          statements: 89,
          branches: 81,
          functions: 90,
          lines: 95,
        },
        'src/features/world/WorldArcade{Panel,Content}.tsx': {
          statements: 89,
          branches: 83,
          functions: 87,
          lines: 93,
        },
        // Participant-only game contract: measured 100% on all four axes.
        'src/features/world/game-protocol.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Authored cabinet/rule correspondence and reachable approaches: measured 100% throughout.
        'src/features/world/game-catalogue.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Socket event timing/projection: 100% statements/functions/lines; branches above 92%.
        'src/features/world/{emote-timeline,emote-presentation}.ts': {
          statements: 98,
          branches: 91,
          functions: 98,
          lines: 98,
        },
        // Native gesture menu: measured 92.59/84.21/100/100.
        'src/features/world/WorldEmoteControls.tsx': {
          statements: 90,
          branches: 82,
          functions: 98,
          lines: 98,
        },
        // Authored presets/civil seasons: measured 100% on all four axes.
        'src/features/world/{avatar-presets,season}.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Local cosmetic cancellation, bounded cooldowns and closed authored bindings.
        'src/features/world/cosmetic-effects.ts': {
          statements: 100,
          branches: 96,
          functions: 100,
          lines: 100,
        },
        'src/features/world/cosmetic-interactions.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Current visible targets, photo projection, cancellation and painted picking.
        'src/features/world/cosmetic-scene.ts': {
          statements: 100,
          branches: 95,
          functions: 100,
          lines: 100,
        },
        'src/features/world/cosmetic-controller.ts': {
          statements: 97,
          branches: 93,
          functions: 95,
          lines: 100,
        },
        // Native preset/season forms: measured 96.77/77.27/100/96.15 combined.
        'src/features/world/{WorldAvatarPresets,WorldSeasonControls}.tsx': {
          statements: 94,
          branches: 75,
          functions: 98,
          lines: 94,
        },
        // Confirmed seat offers: measured 100% on every axis in the full suite.
        'src/features/world/seat-dashboard-intent.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Typed activity families, permission gates and atomic seating lifetime.
        'src/features/world/{activity-entry,useWorldActivityState}.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Native dashboard adapter: 94.28/85.36/100/100 in the full suite.
        'src/components/dashboard/DashboardNavigation.tsx': {
          statements: 92,
          branches: 83,
          functions: 98,
          lines: 98,
        },
        // Paid text and private invalidation lifetimes: 96.47/88.28/96.87/98.64.
        'src/hooks/useBriefing.ts': {
          statements: 94,
          branches: 86,
          functions: 94,
          lines: 96,
        },
        // Private experience parsing: 100% on all four axes (2026-10-28, after the
        // retired discovery and introduction modules left with their tests).
        'src/features/world/experience-protocol.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Explicit seat/table bindings: 100 / 92.85 / 100 / 100.
        'src/features/world/seat-context.ts': {
          statements: 98,
          branches: 90,
          functions: 98,
          lines: 98,
        },
        // Prediction reconciles authoritative corrections and replacement epochs:
        // 98.11 / 90.27 / 100 / 100. Retain the established two-point margin.
        'src/features/world/shared-simulation.ts': {
          statements: 96,
          branches: 88,
          functions: 98,
          lines: 98,
        },
        // g30: asynchronous room sound policy and recipient-only notification lifecycle.
        'src/features/world/audio/{catalogue,message-chime,soundscape,sound-preference}.ts': {
          statements: 97,
          branches: 94,
          functions: 96,
          lines: 99,
        },

        // g29 bounded sky / indoor-outdoor lighting: measured 100 on all four axes.
        'src/features/world/art/{lighting,stars}.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // g28 explicit public wire projection: measured 100 on all four axes.
        'src/features/world/public-message-protocol.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Shared native-clock/input guard: measured 91.67 statements / 94.74 branches.
        'src/features/world/message-input.ts': {
          statements: 90,
          branches: 90,
          functions: 100,
          lines: 90,
        },

        // g27 owner-local speech lifecycle: measured 95.79 / 93.25 / 100 / 97.87.
        'src/features/world/speech.ts': { statements: 94, branches: 90, functions: 100, lines: 96 },

        // g26 finite public style + bounded cache: measured 100 on all four axes.
        'src/features/world/avatar-protocol.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        'src/features/world/art/sprite-cache.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Per-renderer layout lifetime, including selective invalidation and both bounds.
        'src/features/world/art/sprite-layout-cache.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Coverage parity, pixel-read fallback and failed crop destination.
        'src/features/world/art/sprite-trim.ts': {
          statements: 96,
          branches: 96,
          functions: 98,
          lines: 98,
        },
        // Owner fence measured 92.5 / 81.81 / 85.71 / 93.93.
        'src/features/world/useWorldOwnerPreferences.ts': {
          statements: 90,
          branches: 80,
          functions: 85,
          lines: 92,
        },

        // g25 optional device navigation: measured 100/96.29/100/100.
        'src/features/world/WorldJoystick.tsx': {
          statements: 100,
          branches: 94,
          functions: 100,
          lines: 100,
        },
        'src/features/world/useJoystickPreference.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // g23 private thread projection: measured 100/96.77/100/100;
        // retain two branch points of margin after the ordering regressions.
        'src/features/world/conversation-directory.ts': {
          statements: 100,
          branches: 94,
          functions: 100,
          lines: 100,
        },
        'src/features/world/{home-preview,home-projection}.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Finite precipitation and cached tree geometry: shelter, quality bounds,
        // every authored family and balanced canvas state exercised in g22.
        'src/features/world/art/{precipitation,trees}.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Ambient sprite compositing: phase ordering, full physical bounds,
        // neutral fast path, context loss and balanced state restoration.
        'src/features/world/art/lighting.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Confirmed seat actions and owner-qualified session arrivals: measured
        // 100% on every axis in the complete 2026-10-25 suite. These pure
        // authority/lifetime contracts must not silently lose their edge cases.
        'src/features/world/{seat-activity-intent,device-inbox}.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Owner-local signal projection, native reads and evidence-driven acting.
        // Floors keep at least two points below the retained complete lot-4 run.
        // Conversation framing: measured 100% across all four instruments.
        'src/features/world/conversation-layout.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        'src/features/world/private-signal-projection.ts': {
          statements: 98,
          branches: 96,
          functions: 98,
          lines: 98,
        },
        'src/features/world/world-acting.ts': {
          statements: 94,
          branches: 93,
          functions: 98,
          lines: 98,
        },
        'src/features/world/useWorldPrivateSignals.ts': {
          statements: 93,
          branches: 88,
          functions: 98,
          lines: 95,
        },
        'src/features/world/useWorldSignalReads.ts': {
          statements: 94,
          branches: 80,
          functions: 98,
          lines: 98,
        },
        'src/stores/companionActivityStore.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        'src/features/world/useWorldActingSource.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        'src/features/world/useWorldSignalHost.ts': {
          statements: 98,
          branches: 93,
          functions: 98,
          lines: 98,
        },
        // Contextual scene intent: measured 100% across all four metrics.
        'src/features/world/scene-interactions.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Pointer affordances and bounded social pursuit: 100/96.72/100/100
        // in the complete 2026-10-27 suite; branches rise 92 -> 94.
        'src/features/world/{scene-pointer,social-approach}.ts': {
          statements: 98,
          branches: 94,
          functions: 98,
          lines: 98,
        },
        // Local world geometry, collision/routes and deterministic actors.
        // Measured 98.27 / 94.89 / 100 / 99.31; retain two points of margin.
        // Rendering/input remain in the global pool and have real-browser journeys.
        'src/features/world/{geometry,navigation,route-smoothing,simulation,occlusion,minimap-geometry,art/actor-direction,art/labels}.ts':
          {
            statements: 96,
            branches: 92,
            functions: 98,
            lines: 97,
          },
        // Bounded art families and private/mask cache isolation: exhaustive pure contracts.
        'src/features/world/art/prop-style.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Re-measured 2026-10-15 on the complete Accueil integration tree:
        // 87.05 / 81.17 / 84.69 / 88.55. Lock statements 84 -> 85 and
        // branches 78 -> 79, preserving the established two-point margin.
        // Re-measured 2026-10-11 on the complete suite: statements 86.64 /
        // branches 80.65 / functions 84.27 / lines 88.14. The established
        // floor(measured - 2) rule keeps global floors at 84/78/82/86.
        // Reducers retain their separate 100% thresholds.
        // Re-measured 2026-09-30 after the Markdown export of HTML answers
        // (ADR-177 amendment 2026-09-30): statements 83.38 / branches 78.21 /
        // functions 80.97 / lines 84.29. `statements` rises 80 -> 81,
        // `branches` 75 -> 76 and `lines` 81 -> 82 (floor(measured - 2));
        // `functions` does not cross a step.
        // Re-measured 2026-09-29 after JEV lots 1-8: statements 82.78,
        // branches 77.84, functions 80.50, lines 83.65. Floors 80/75/78/81
        // retain >=2 points; no axis crosses another whole-point step.
        // Re-measured 2026-09-25 after ADR-319..322 (a kept file and its
        // cards, the chat merged with the server page, the e-mail share
        // dialog, the routine studio's one clock — ~150 new tests):
        // statements 82.21 / branches 77.20 / functions 79.95 / lines 83.03.
        // `statements` rises 79 -> 80, `branches` 74 -> 75 and `lines`
        // 80 -> 81 (floor(measured - 2)); `functions` does not cross a step.
        // Re-measured 2026-09-24 after ADR-312..316 (the broadcast history
        // table, the prompt-enhancement switch, the image-share dialog, button
        // and gallery controls, the peers error codes — ~60 new tests):
        // statements 81.78 / branches 76.70 / functions 79.53 / lines 82.58.
        // `functions` rises 76 -> 77 and `lines` 79 -> 80 (floor(measured - 2));
        // `statements` and `branches` do not cross an integer step.
        // Re-measured 2026-09-22 after contextual companion direction,
        // volume and ambience: 81.17 / 76.33 / 78.65 / 81.97 across the full
        // include set. Statements rises 78 -> 79; every axis keeps >= 2 points.
        // Re-measured 2026-09-21 on the full current tree after grouped OAuth
        // connection tests: statements 80.95 / branches 76.02 / functions
        // 78.44 / lines 81.76. Keep at least two points of margin on each axis.
        // Raised 78/73/75/78 -> 78/74/76/79.
        // Global floor — re-measured 2026-09-05 after the meeting job resilience
        // amendment (ADR-258: the processing panel's attempt/stale states, the
        // shared error label; ~5 new tests): statements 78.73 / branches 73.99 /
        // functions 76.02 / lines 79.46. `functions` rises 73 -> 74
        // (floor(measured - 2)); the other three axes stay put.
        // Global floor — re-measured 2026-09-04 after the transparency
        // registers (ADR-263 lot 4: the shared register hook and body, the
        // consultation journal with its day sections and its fold, the two
        // export surfaces and the administrator's extraction — ~60 new tests):
        // statements 78.39 / branches 73.73 / functions 75.57 / lines 79.12.
        // `lines` rises 76 -> 77 (floor(measured - 2)); the other three axes do
        // not cross an integer step and stay put.
        // Global floor — re-measured 2026-09-03 after the meeting recording
        // lot (ADR-258: the recorder state machine under fakes, the ordered
        // uploader and its settled count, the two audio sources' pure parts,
        // the banner, the provider's coarse context, the editors, the
        // read-only view, the settings section and both pages — ~330 new
        // tests):
        // statements 77.39 / branches 72.78 / functions 74.40 / lines 78.14.
        // Unchanged 75/70/72/76 (floor(measured - 2) per axis — no axis
        // crosses an integer step; the margin fell under two points on three
        // axes mid-lot and the detail page and view suites restored it).
        // Global floor — re-measured 2026-09-02 after the execution-trace
        // head+tail retention lot (ADR-257 Lot C: capTraceSteps shared by the
        // reducer and the hydration path, the omitted-steps count, and the
        // disclosure stating the true total):
        // statements 77.42 / branches 72.69 / functions 74.47 / lines 78.05.
        // Unchanged 75/70/72/76 (floor(measured - 2) per axis — no axis
        // crosses an integer step this time).
        // Global floor — re-measured 2026-08-31 (second pass) after the mouth
        // and the speech bubble (ADR-252: the signed mouth curve and its
        // derived arc, the speaking flap, the comic bubble and its geometric
        // clearance guard):
        // statements 77.41 / branches 72.56 / functions 74.34 / lines 78.01.
        // Raised 75/70/72/75 -> 75/70/72/76 (floor(measured - 2) per axis —
        // lines alone crosses an integer step this time).
        // Global floor — re-measured 2026-08-31 after the expressive-eyes
        // animation rig (ADR-252: the analytic spring integrator, the channel
        // table, the pose/style/script tables, the tape and loop mechanisms,
        // the shared frame clock, the DOM writer, the brow and pupil organs,
        // the matter layer and the CSS boundary guards — ~250 new tests):
        // statements 77.39 / branches 72.52 / functions 74.33 / lines 77.98.
        // Raised 74/70/71/75 -> 75/70/72/75 (floor(measured - 2) per axis —
        // statements and functions cross an integer step this time).
        // Global floor — re-measured 2026-08-30 after the settings group-tone
        // lot (twelve fixed `--color-settings-*` tokens measured across the 15
        // palettes, the tone applied by the overview cards and the rail, and
        // one distinct glyph per section):
        // statements 76.82 / branches 72.08 / functions 73.92 / lines 77.46.
        // Unchanged 74/70/71/75 (floor(measured - 2) per axis — no axis
        // crosses an integer step this time).
        // Global floor — re-measured 2026-08-24 after the native push lot
        // (ADR-246: the shell enrolment path inside useFCMToken, the
        // platform-agnostic push config boundary, and the relay handle the
        // iOS shell registers instead of an FCM token):
        // statements 76.77 / branches 72.08 / functions 73.84 / lines 77.41.
        // Raised 74/69/71/75 -> 74/70/71/75 (floor(measured - 2) per axis —
        // branches alone crosses an integer step this time).
        // Global floor — re-measured 2026-08-22 after the RAG fusion lot
        // (ADR-242: the shared RetrievalSettingsBar extracted from the two
        // injection sections, the recalibrated relevance tiers, the threshold
        // tick wired onto every score bar and the RAG section's settings /
        // empty-result contract):
        // statements 76.49 / branches 71.65 / functions 73.55 / lines 77.15.
        // Unchanged 74/69/71/75 (floor(measured - 2) per axis — no axis crosses
        // an integer step this time).
        // Global floor — re-measured 2026-08-20 after the prod-log remediation
        // lot (SSE superseded handling in useNotifications + BroadcastProvider
        // with visibility-driven resume, the live-demo CTA telemetry):
        // statements 75.71 / branches 70.98 / functions 72.62 / lines 76.35.
        // Unchanged 73/68/70/74 (floor(measured - 2) per axis — no axis
        // crosses an integer step this time).
        // Global floor — re-measured 2026-08-19 after evolution-program Lots
        // 1-4 (ADR-234..237: the activity timeline feed + hook, the habit
        // streak block, the initiative-motivation reducer branches, the
        // psyche-tinted typing acknowledgment):
        // statements 75.57 / branches 70.89 / functions 72.50 / lines 76.19.
        // Unchanged 73/68/70/74 (floor(measured - 2) per axis — no axis
        // crosses an integer step this time).
        // Global floor — re-measured 2026-08-19 after the tabular import/export
        // lot (ADR-228: the workbook hook, the import state machine and the
        // preview dialog with its issue/diff/apply oracles) plus the browser
        // journey of the whole round trip:
        // statements 75.53 / branches 70.81 / functions 72.45 / lines 76.17.
        // Raised 72/68/69/73 -> 73/68/70/74 (floor(measured - 2) per axis —
        // branches alone does not cross an integer step this time).
        // Global floor — re-measured 2026-08-18 after the capability-map /
        // settings-hub lot (ADR-229: the shared capability↔section table and
        // its derived reverse, the hub status line with its four silences,
        // the landing release band and the shared changelog key builders,
        // plus the single-form SettingsSection contract):
        // statements 74.89 / branches 70.51 / functions 71.54 / lines 75.53.
        // Raised 72/68/68/72 -> 72/68/69/73 (floor(measured - 2) per axis —
        // functions and lines cross an integer step this time).
        // Global floor — re-measured 2026-08-17 after the time-slot LLM
        // pricing lot (ADR-223: the slot editor and its pure helpers —
        // validation mirror, payload builder, UTC-offset label — plus the
        // windowed-tariff branches of the pricing modal):
        // statements 74.16 / branches 70.15 / functions 70.84 / lines 74.76.
        // Raised 71/67/68/72 -> 72/68/68/72 (floor(measured - 2) per axis —
        // statements and branches cross an integer step this time).
        // Previous re-measure 2026-08-07 after the demonstrator's
        // security audit and the removal of the legacy live showroom (the
        // server-side proxy routes, its adapter and its hook: code the suite
        // covered thinly and that no longer exists):
        // statements 73.77 / branches 69.83 / functions 70.33 / lines 74.41.
        // Raised 71/67/67/71 -> 71/67/68/72 (floor(measured - 2) per axis —
        // functions and lines cross an integer step this time).
        // Previous re-measure 2026-08-05 after the production-log
        // remediation (the dashboard shell no longer mounts for an account
        // awaiting activation, which is what kept two EventSources retrying a
        // 403 five times each):
        // statements 73.33 / branches 69.4 / functions 69.5 / lines 73.93.
        // Raised 70/67/67/71 -> 71/67/67/71 (floor(measured - 2) per axis —
        // only statements crosses an integer step this time).
        // Previous re-measure 2026-08-05 after the intent-replay lot
        // (ADR-210: the consumed-intent ledger, the replay branch of
        // useDeepLinkParams, the extracted resolveInitialMessage, the
        // UsageStatistics disclosure test):
        // statements 72.79 / branches 69.12 / functions 69.11 / lines 73.35.
        // Raised 70/66/66/71 -> 70/67/67/71 (floor(measured - 2) per axis —
        // only branches and functions cross an integer step this time).
        // Previous re-measure 2026-08-05 after the debug-panel
        // overhaul (ADR-209: the tone foundation and its node families, the
        // shared ScoreBar/legend, the 30 execution-ordered sections, the
        // presence/anomaly derivations, the entry header and pipeline strip,
        // and the schema detector):
        // statements 72.66 / branches 68.76 / functions 68.98 / lines 73.22.
        // Raised 68/62/64/69 -> 70/66/66/71 (floor(measured - 2) on every
        // axis — the ~110 debug-panel tests moved all four floors at once).
        // Previous re-measure 2026-08-05 after the design-system
        // consistency lot (the shared field plumbing behind `Input`/`Textarea`,
        // the localised spinner, the decorative skeletons, the shared
        // `EmptyState` and its seven call sites, and the focus/`aria-current`
        // fix on the language and timezone pickers):
        // statements 70.77 / branches 64.91 / functions 66.61 / lines 71.35.
        // 68/62/64/69 HOLDS — every axis gained ground, none crosses an integer
        // step while keeping the 2-point margin, so nothing to raise.
        // Previous re-measure 2026-08-04 after the visual-consistency lot
        // (`status-tone` and its three call sites, the design-system Button on
        // the relation and hub actions, the tinted hub pill, the coloured
        // contact icons and the clickable memories):
        // statements 70.76 / branches 64.88 / functions 66.60 / lines 71.33.
        // 68/62/64/69 HOLDS — branches gained again but no axis crosses an
        // integer step while keeping the 2-point margin.
        // Previous re-measure 2026-08-04 after the hub-counts lot (the
        // aggregated badge read and its gate-keeper, the two repository
        // counters now delegating to ONE filter, the peer avatar and the two
        // mobile-withheld blocks):
        // statements 70.76 / branches 64.86 / functions 66.60 / lines 71.33.
        // 68/62/64/69 HOLDS — every axis gained ground but none crosses an
        // integer step while keeping the 2-point margin.
        // Previous re-measure 2026-08-04 (the capability constellation:
        // the angular figure, the deterministic backdrop, the token-scope
        // guard that would have caught the black SVG, and the "no invented
        // tally" helper shared by the chart and the list):
        // statements 70.72 / branches 64.78 / functions 66.53 / lines 71.29.
        // 68/62/64/69 HOLDS — every axis gained ground but none crosses an
        // integer step while keeping the 2-point margin, so nothing to raise.
        // Previous re-measure 2026-08-03 after the review pass (the
        // dependency publication, the atomic results aggregate, ownership at
        // the service layer, the localized untitled event, the surrogate-safe
        // trim, the unknown-priority and unknown-suggestion guards, and their
        // two backend-symmetry tests):
        // statements 70.42 / branches 64.31 / functions 66.26 / lines 71.01.
        // Raised lines 68 -> 69 (floor(measured - 2)); the other three hold —
        // no integer step admits the 2-point margin there yet.
        // Previous re-measure 2026-08-03 (ADR-196→199: the eleven
        // proactivity switches and the history behind them, the grounded
        // starter rail and the results block, occurrence rendering in the
        // routine's own clock, the device-scoped haptic preference, reminder
        // cancellation, and the gallery keyboard/lightbox contract):
        // statements 70.38 / branches 64.26 / functions 66.20 / lines 70.97.
        // Raised 68/61/63/68 -> 68/62/64/68 (floor(measured - 2); statements
        // and lines hold — no integer step admits the 2-point margin there).
        // Previous re-measure 2026-08-01 night (ADR-193: the merge panel
        // and its undo list, the merge/split hook and its refusal paths, plus
        // the touch-target fixes):
        // statements 70.14 / branches 63.89 / functions 65.77 / lines 70.73.
        // 68/61/63/68 HOLDS — every axis gained ground but none crosses an
        // integer step while keeping the 2-point margin, so nothing to raise.
        // The gains are locked per-directory instead, on the relations glob.
        // Previous re-measure 2026-08-01 late (ADR-190: the full contact
        // card and its date/label rendering, the 360° scope selector and its
        // draft/commit hook, plus the header-button removal):
        // statements 70.02 / branches 63.59 / functions 65.57 / lines 70.61.
        // Raised 67/61/63/68 -> 68/61/63/68 (floor(measured - 2); branches,
        // functions and lines hold — no integer step admits the 2-point margin
        // there yet).
        // Previous re-measure 2026-08-01 (landing gallery: the shared
        // LandingCarousel with its keyboard/swipe/live-region contract, the two
        // tab inventories, the disclosure open by default, Tabs.defaultTabId):
        // statements 69.98 / branches 63.57 / functions 65.55 / lines 70.57.
        // Raised 67/61/62/68 -> 67/61/63/68 (floor(measured - 2); statements,
        // branches and lines hold — no integer step admits the 2-point margin
        // there yet).
        // Previous re-measure 2026-07-31 late (Bloc B + Bloc C:
        // discovery by address, the provider-backed 360° sections, plus the
        // refetch/focus regressions and their guards):
        // statements 69.58 / branches 63.20 / functions 64.90 / lines 70.18.
        // Raised 67/60/62/68 -> 67/61/62/68 (floor(measured - 2); statements,
        // functions and lines hold — no integer step admits the 2-point
        // margin there yet).
        // Previous re-measure 2026-07-31 (Relations CRM enrichment,
        // ADR-185: relayed peer messages, exact aggregate counts, progressive
        // disclosure, the LIA connection block, dormancy + sort/filters, quick
        // actions, plus the useRelationDetail hook tests):
        // statements 69.49 / branches 62.95 / functions 64.77 / lines 70.10.
        // Raised 67/60/62/67 -> 67/60/62/68 (floor(measured - 2); statements,
        // branches and functions hold — no integer step admits the 2-point
        // margin there yet).
        // Previous re-measure 2026-07-30 (LIA Cosmos swap: `/` and the
        // whole public space carry the identity, preview routes deleted, page
        // tests migrated to the real routes + app adjustments wave):
        // statements 69.25 / branches 62.75 / functions 64.43 / lines 69.86.
        // Raised 66/60/61/67 -> 67/60/62/67 (floor(measured - 2); branches
        // and lines hold — no integer step admits the 2-point margin there).
        // Previous re-measure 2026-07-30 (LIA Cosmos Lot A: cosmic
        // primitives, planetarium, pinned day, count-up, preview pages):
        // statements 68.58 / branches 62.38 / functions 63.65 / lines 69.17.
        // Raised 65/60/60/66 -> 66/60/61/67 (floor(measured - 2); branches
        // hold — no integer step admits the 2-point margin there yet).
        // Previous re-measure 2026-07-30 (peers Lot 7: chat quick
        // actions, tinted bubbles, own-name block, discovery status badge):
        // statements 67.94 / branches 62.07 / functions 62.90 / lines 68.51.
        // Previous re-measure 2026-07-29 late (339 files / 4,201 tests,
        // peers program Lot 2: hook + 7 section components at 98.7/86.9/100/100):
        // statements 67.85 / branches 62.01 / functions 62.79 / lines 68.42.
        // Branches raised 59 → 60 (floor(measured - 2)); the other three stay —
        // the 2-point margin doctrine does not admit another integer step yet.
        // Previous re-measure same day (329 files / 4,072 tests):
        // statements 67.60 / branches 61.82 / functions 62.46 / lines 68.16.
        // Raised to 65/59/60/66 for the ADR-177 rich-HTML wave (sanitize
        // vocabulary, rich-components rendering, html-plain-text flattener,
        // message-clipboard dual-flavor, search-highlight ligature guard) —
        // floor(measured - 2) per the doctrine, >= 1.8 points of margin held.
        // Previous lock 2026-07-28 (296 files / 3,491 tests): 66.40 / 60.13 /
        // 60.52 / 66.96, floors at 64/58/58/65.
        // Raised twice in one pass: first for the API-error-contract wave
        // (api-error, api-server, settings server actions, the i18n middleware,
        // the connector hooks — was 62/56/56/62), then for the localized wind
        // card plus ADR-152, which took 861 lines of orphan code out of the
        // denominator. Set just under, raise as coverage grows, NEVER lower.
        //
        // How it got here (audit F010, chantier "couverture par le risque"):
        // the hook wave and component Lots 1-4, then the F057 builder
        // remediation, then the admin sections, the settings mega-forms taken
        // past their loading/empty states, the chat/companion/connector-hook
        // wave, the data-layer wave that stopped mocking the hooks out, and
        // finally the voice/push chain (WS transport, push-to-talk state
        // machine, FCM enrolment). Deliberately NOT covered here and left to
        // other lanes: App Router pages (hermetic E2E) and the Web-Audio
        // module `audio-queue`, which jsdom cannot simulate without the test
        // degenerating into a test of its own mocks. The wake word's WASM
        // runtime is held by a node-environment test against the real models
        // (`wake-word/__tests__/parity.test.ts`), not by jsdom.
        // Re-locked 2026-08-20 (473 files / 6,012 tests) after the
        // expressive-eyes waves (engine matrix + idle life + performances +
        // touch toolbar): measured 76.20 / 71.39 / 73.20 / 76.85 →
        // statements joins branches and functions one point up
        // (floor(measured - 2)); lines already sits at its doctrine floor.
        // Global floor — re-measured 2026-09-03 after the meeting template
        // library (ADR-259: library page with its batches, the reformat dialog
        // and pending panel, the banner format picker, the recorder control,
        // the knowledge-space document batches on the shared selection bar):
        // statements 78.07 / branches 73.38 / functions 75.25 / lines 78.82.
        // Raised 75/70/72/76 -> 76/71/73/76 (floor(measured - 2) per axis —
        // lines stays at 76, its margin being 2.82).
        // Global floor — re-measured 2026-09-05 after the routines' week view
        // (ADR-265: the chronological numbering and grid helpers, the week
        // query and first-load flag in the hook, the memoised grid with its
        // five chip states, and the section's rank, fold and navigation —
        // ~90 new tests):
        // statements 78.72 / branches 74.00 / functions 75.99 / lines 79.45.
        // Raised 76/71/73/77 -> 76/72/73/77 (floor(measured - 2) per axis —
        // branches alone crosses an integer step this time).
        // Global floor — re-measured 2026-09-10 after the workboard cold
        // review (ADR-276: the run-failure sentences and their two surfaces,
        // the due-date helpers and the two controls that write them, the
        // phone column that empties under the reader, the holder a peer list
        // cannot name yet, and the search bound the API declares):
        // statements 79.12 / branches 74.59 / functions 76.24 / lines 79.84.
        // Raised 76/72/74/77 -> 77/72/74/77 (floor(measured - 2) per axis —
        // statements alone crosses an integer step this time).
        // Global floor — re-measured 2026-09-11 after the habits × proactive
        // audit (ADR-214 c: the habit row naming the usual request through the
        // intent vocabulary, the chat-suggestion caption, the translated
        // explanation thresholds, the two newest source glyphs — ~10 new
        // tests): statements 79.40 / branches 74.91 / functions 76.53 /
        // lines 80.12. Raised 77/72/74/77 -> 77/72/74/78 (floor(measured - 2)
        // per axis — lines alone crosses an integer step this time).
        // Re-measured 2026-09-17 after ADR-294 (the face that never plays the
        // same thing twice — generated speech, warped beats, the sketch clock,
        // ~30 new tests): statements 79.76 / branches 75.24 / functions 76.97 /
        // lines 80.50. `branches` rises 72 -> 73 (floor(measured - 2)); the
        // other three axes do not cross an integer step.
        // Re-measured 2026-09-18 after ADR-298 (the sandbox network: the
        // three-answer egress card, the grants section and its hook — ~50 new
        // tests): statements 80.04 / branches 75.39 / functions 77.29 /
        // lines 80.80. `statements` rises 77 -> 78 and `functions` 74 -> 75
        // (floor(measured - 2)); `branches` and `lines` do not cross a step.
        // Re-measured 2026-09-28 with the JEV administration and cost paths:
        // 82.75 / 77.76 / 80.44 / 83.62. Functions advances with >=2 pt margin.
        // Re-measured 2026-10-03 after the card display, source previews and
        // shared HTTP reader qualification: 85.14 / 79.54 / 82.66 / 86.26.
        // Raise each axis to floor(measured - 2), retaining the same margin rule.
        // Full-suite measurement 2026-10-11: 86.68 / 80.74 / 84.26 / 88.15.
        // Lock floor(measured - 2), preserving the existing shrink-only rule.
        // Complete 2026-11-09 suite: 88.81 / 83.45 / 86.74 / 90.27.
        // Advance every floor by one, retaining at least two points of margin.
        statements: 86,
        branches: 81,
        functions: 84,
        lines: 88,
        // Continuous avatar PCM and exclusive phrase routing, measured inline:
        // 99.24 / 95.45 / 100 / 100; retain a two-point margin on each axis.
        'src/lib/voice-output/*.ts': {
          statements: 97,
          branches: 93,
          functions: 98,
          lines: 98,
        },
        // Hot JEV switches: confirmed writes, failures, refresh and OFF recovery.
        // Measured 93.94 / 85.19 / 100 / 93.94; preserve a margin per axis.
        'src/components/settings/AdminJevSection.tsx': {
          statements: 91,
          branches: 83,
          functions: 98,
          lines: 91,
        },
        // Native diagnostics: measured 100 / 98.73 / 100 / 100, cache details
        // and polling hook fully covered. Keep a two-point margin per axis.
        'src/components/debug/components/sections/JevDebugSection.tsx': {
          statements: 98,
          branches: 96,
          functions: 98,
          lines: 98,
        },
        'src/components/debug/components/sections/JevCachedResults.tsx': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        'src/hooks/useJevDebug.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Authorization classification and private result provenance are fully covered.
        'src/components/debug/{access.ts,components/sections/JevObservedResult.tsx}': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Comparison filters, client identities and live updates: 97.92/90.53/94.74/98.80.
        'src/components/debug/{ExecutionMeasures,ExecutionOverview}.tsx': {
          statements: 95,
          branches: 88,
          functions: 92,
          lines: 96,
        },
        // Replay of 35 native calls, delayed stages and both retention limits covers every axis.
        'src/components/debug/jev-live.ts': {
          statements: 98,
          branches: 98,
          functions: 98,
          lines: 98,
        },
        // Passive diagnostics core, including operation attribution and usage measures.
        // Partial receipts and per-task attribution: 94.55 / 89.50 / 95.79 / 97.24.
        'src/components/debug/{archive,contract,frames,journey,measurements,operations,outcomes,state,transport}.ts':
          {
            statements: 92,
            branches: 87,
            functions: 94,
            lines: 95,
          },
        // Chat state machine — fully covered, keep it that way (2026-07).
        'src/reducers/**/*.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // SSE handler pipeline — fully covered, incl. backend contract
        // symmetry (see sse-handlers/__tests__/sse-symmetry.test.ts).
        'src/lib/sse-handlers/**/*.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // Zustand stores — fully covered (2026-07).
        'src/stores/**/*.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // The expressive-eyes animation rig (ADR-252). Measured 2026-08-31:
        // `components/eyes` 95.24 / 88.31 / 97.29 / 97.62 and its `rig`
        // subtree 99.78 / 98.11 / 100 / 100. The rig is pure and clock-driven,
        // so its behaviour is testable frame by frame — which is exactly why
        // it must stay near-total: the motion IS the feature, and a regression
        // there is invisible to every other gate. Re-measured 2026-09-17 after
        // ADR-294: 95.68 / 91.45 / 97.23 / 97.19 — `branches` rises 86 -> 89
        // (floor(measured - 2)); the other three axes hold their step.
        // Re-measured 2026-09-22: 95.98 / 92.09 / 97.66 / 97.46. Branches
        // rises 89 -> 90; the other axes cannot rise with two points of margin.
        'src/components/eyes/**/*.{ts,tsx}': {
          statements: 93,
          branches: 90,
          functions: 95,
          lines: 95,
        },
        // UI primitives with real logic/variants — chantier couverture frontend
        // Lot 1 (2026-07-15), re-measured 2026-07-19 after the lightbox focus
        // trap. Measured over the 14 non-trivial components (the trivial
        // re-exports are in coverage.exclude): statements 90.4 / branches 86.3 /
        // functions 86.2 / lines 91.3. Set just under; raise as more UI
        // behaviour is pinned, never lower.
        'src/components/ui/**/*.tsx': {
          statements: 88,
          branches: 84,
          functions: 84,
          lines: 89,
        },
        // Connector components (settings/connectors/*.tsx) — F010 risk-first
        // extension: connector cards, preference dropdown, the credential forms
        // (Apple, Hue, API key, telephony) and LocationSettings.
        //
        // These numbers used to come from the WHOLE directory aggregate, which
        // still carried the then-uncovered .ts provider hooks — a floor set
        // from the wrong population, 14.7 points below what this glob actually
        // measured on functions. Now that the hooks carry their own lock below,
        // this is measured on the .tsx subset itself: 86.0 / 75.6 / 72.7 / 86.8.
        // Set just under, never lower.
        'src/components/settings/connectors/**/*.tsx': {
          statements: 84,
          branches: 73,
          functions: 70,
          lines: 84,
        },
        // CRM Relations components — the 360° card, its provider sections, the
        // scope selector and the merge panel. Measured 2026-08-01 on the glob
        // itself: statements 93.3 / branches 93.2 / functions 94.9 / lines 94.2.
        // Locked here because this surface carries decisions a user cannot undo
        // by reloading (a merge) and claims they must be able to trust (exact
        // counts, who someone is). Set just under, never lower.
        'src/components/relations/**/*.tsx': {
          statements: 91,
          branches: 91,
          functions: 92,
          lines: 92,
        },
        // Connector provider hooks — F010 risk-first extension. These were
        // systematically mocked out by the component tests (three of them sat
        // at 0 %): the Hue pairing state machine, the bulk-OAuth queue that
        // survives a redirect, and the optimistic preference save + rollback
        // are now driven directly. Measured 83.9 / 72.1 / 83.7 / 84.1; set just
        // under, never lower.
        'src/components/settings/connectors/hooks/**/*.ts': {
          statements: 82,
          branches: 70,
          functions: 80,
          lines: 82,
        },
        // Companion presence — F010 risk-first extension: the floating avatar
        // owns an SSE subscription and a poll that MUST go quiet off-page.
        // Measured 98.5 / 90.9 / 94.1 / 100; set just under, never lower.
        'src/components/companion/**/*.tsx': {
          statements: 96,
          branches: 88,
          functions: 92,
          lines: 98,
        },
        // Voice components — F010 risk-first extension (VoiceOverlay +
        // VoiceModeBadge state machine / long-press). Measured 71.8 / 65.6 /
        // 88.2 / 71.8; set just under, never lower.
        'src/components/voice/**/*.tsx': {
          statements: 68,
          branches: 62,
          functions: 86,
          lines: 68,
        },
        // FAQ page — chantier couverture Lot 5. Driven by a controlled
        // dictionary (the global i18n stub echoes keys, which would make every
        // assertion vacuous). Measured 90.7 / 95.0 / 85.2 / 91.5.
        'src/components/faq/**/*.tsx': {
          statements: 88,
          branches: 92,
          functions: 83,
          lines: 89,
        },
        // Chat SSE transport — the whole conversation rides on it, so it is
        // driven for real over a stubbed fetch (status→i18n mapping, frame
        // reassembly, cancellation). Measured 94.9 / 84.9 / 100 / 94.9.
        'src/lib/api/chat.ts': {
          statements: 93,
          branches: 83,
          functions: 98,
          lines: 93,
        },
        // Session boundary (BFF): the mount-time check skipped on the public
        // auth pages, the logout that must land even when the API refuses, the
        // reference-stable refresh, and — since the shells — the native
        // handoff and the sign-in that must leave for the system browser
        // instead of navigating a WebView Google refuses. Measured
        // 100 / 94.11 / 100 / 100; floor raised from 88 with the branch
        // coverage those paths added.
        // The one door every OAuth flow leaves through — connectors, MCP, bulk
        // connect, reconnection, sign-in. It guards a navigation primitive
        // against `javascript:` URLs (SEC-002) AND decides whether the URL goes
        // to the system browser instead of the WebView (ADR-246). Two
        // load-bearing decisions in eleven lines, and a regression in either is
        // invisible until it is a security hole or eight broken flows.
        // Measured 100 / 100 / 100 / 100 — locked there.
        'src/lib/safe-navigation.ts': {
          statements: 100,
          branches: 100,
          functions: 100,
          lines: 100,
        },
        // The native-shell boundary — the only code in the bundle that changes
        // behaviour based on WHERE it runs, and the hardest to notice breaking:
        // nothing in a browser exercises it, and nothing in CI runs a WebView.
        // Measured 97.22 / 91.66 / 100 / 100 (the one uncovered branch is the
        // SSR guard, which jsdom cannot enter).
        'src/lib/native/**/*.ts': {
          statements: 95,
          branches: 89,
          functions: 98,
          lines: 98,
        },
        // The `.md` an answer leaves the chat as (Download, Send by e-mail, a
        // kept answer's export — ADR-177 amendment 2026-09-30): a regression
        // here ships an unreadable file nobody sees until it is sent.
        // Measured html-markdown 96.07 / 87 / 94.8 / 97.73, message-markdown
        // 100 / 100 / 100 / 100; floors keep two points of margin.
        'src/lib/{html-markdown,message-markdown}.ts': {
          statements: 94,
          branches: 85,
          functions: 92,
          lines: 95,
        },
        'src/lib/auth.tsx': {
          statements: 98,
          branches: 92,
          functions: 98,
          lines: 98,
        },
        // Admin broadcast provider — three arrival doors (unread fetch, SSE,
        // FCM) that must produce one modal per announcement, plus the
        // cross-tab sync. Measured 100 / 89.6 / 92.6 / 100.
        'src/lib/broadcast.tsx': {
          statements: 98,
          branches: 87,
          functions: 90,
          lines: 98,
        },
        // Voice WebSocket transport — ticket (BFF), backoff that only fires on
        // an unexpected close, and a budget that resets on a successful retry.
        // Measured 99 / 84.4 / 95.6 / 99; set just under, never lower.
        'src/lib/voice-input-service.ts': {
          statements: 98,
          branches: 83,
          functions: 95,
          lines: 98,
        },
        // Attachment pipeline — validation, XHR progress, and the abort +
        // Object-URL revocation discipline. Measured 100 / 83.9 / 100 / 100.
        'src/hooks/useFileUpload.ts': {
          statements: 98,
          branches: 82,
          functions: 98,
          lines: 98,
        },
        // Chat/voice hooks — measured 2026-07, remaining branches are
        // structurally unreachable in tests (NODE_ENV block compiled to
        // 'test' by `define`, unmount-during-async-setup guards).
        'src/hooks/useChat.ts': {
          statements: 91,
          branches: 88,
          functions: 96,
          lines: 91,
        },
        // Pending HITL synchronization — measured 2026-10-06:
        // 100 / 83.33 / 100 / 100; keep the two-point ratchet margin.
        'src/hooks/usePendingHitlSync.ts': {
          statements: 98,
          branches: 81,
          functions: 98,
          lines: 98,
        },
        // Default companion placement, measured 2026-10-11 over both files:
        // 98.67% statements / 88.68% branches / 100% functions.
        'src/components/eyes/{eyes-placement,useEyesAvoidance}.ts': {
          statements: 96,
          branches: 86,
          functions: 98,
          lines: 96,
        },
        'src/hooks/useConversation.ts': {
          statements: 98,
          branches: 91,
          functions: 100,
          lines: 98,
        },
        'src/hooks/useVoiceMode.ts': {
          statements: 95,
          branches: 88,
          functions: 76,
          lines: 97,
        },
        // « Tools » (ADR-369), measured 2026-10-31 on the full suite, each axis
        // locked at floor(measured - 2): the screens' pure model
        // 95.53 / 86.72 / 97.56 / 96.64, the screens 84.45 / 77.45 / 77.11 / 86.12
        // (the writes — sending, deleting, filters, drafts, tasks — proven by mutants),
        // and their data hooks 87.41 / 78.40 / 82.42 / 90.91.
        'src/lib/workbench/**': {
          statements: 93,
          branches: 84,
          functions: 95,
          lines: 94,
        },
        'src/components/workbench/**': {
          statements: 82,
          branches: 75,
          functions: 75,
          lines: 84,
        },
        'src/hooks/useWorkbench*.ts': {
          statements: 85,
          branches: 76,
          functions: 80,
          lines: 88,
        },
      },
    },
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
});
