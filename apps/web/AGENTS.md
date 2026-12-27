# AGENTS.md

<!-- GENERATED FILE — do not edit.
     Source: CLAUDE.md. Regenerate with `task docs:sync-agents`.
     Verified by `task lint:docs`. -->

This file provides guidance to coding agents working in this repository. It is a
generated mirror of [CLAUDE.md](CLAUDE.md), which is the single source: the two
must never be edited separately.

Always check the available plugins/skills at session start and use the ones
relevant to the current task.

## Stack & validation

- Next.js 16 (App Router), React 19, TypeScript strict, Tailwind, react-i18next, vitest.
- Tests: `task test:frontend` (or `pnpm test` from `apps/web/`). Lint/format: `task lint:frontend` / `task format:frontend`.
- **Never validate runtime behavior with a local `pnpm build`/`pnpm dev` outside the workflow** — runtime validation goes through the Docker dev container (`lia-web-dev`). Static validation uses `task lint:frontend`; when types, tests, `tsconfig`, or generated declarations change, also run the clean host check `pnpm type-check` (non-incremental, so a stale cache cannot mask diagnostics; it declares a 6 GB heap, the whole tree measuring over Node's default since 2026-12-20). The pre-commit hook runs `eslint`, `tsc` and the i18n parity check from the host.
- Change dependencies on the host: development mounts the root workspace inputs read-only and its entrypoint repairs stale packages with a frozen install (root `CLAUDE.md` → Dev Container Pitfalls #1). `task lint:frontend` refuses a host `node_modules` that differs from the lockfile (`pnpm lockfile:installed`); `pnpm install --frozen-lockfile` from the root re-aligns it.

## Audit quality gates (security excluded)

The root audit-derived gates apply in full. This section adds the frontend-specific contract; it introduces no security criterion.

- **Accessible interaction is correctness**: prefer native `button`, `a`, `label`, and form controls; give every control a stable translated programmatic name. Test keyboard activation, focus order/visibility/return, disabled/error states, dialogs, and announcements by role/name. Never replace native semantics with a generic key handler or suppression.
- **Shared primitives localize every user-facing string**: never hardcode `sr-only` content, `aria-label`, `title`, placeholders, empty-state text, or fallbacks. Resolve each string from the active locale. A shared primitive with a programmatic name requires a direct accessible-name test in at least English and French, plus six-locale key parity.
- **Tests stay type-safe and behavioral**: builders take `Partial<Props>` and return `Props` without `as any`, double assertions, `as never`, or ignored diagnostics; mocks preserve public signatures. Assert visible state, data transitions, requests, cancellation, and recovery. CSS selectors, snapshots, and fully mocked hooks cannot be the sole oracle for business behavior.
- **Ratchets are shrink-only**: coverage, `a11y`, React-hooks, complexity and double-assertion (`as unknown as`) baselines may only improve. Never exclude business code, disable a rule, relocate branches, or raise a baseline to pass. A touched violation should decrease before its baseline is updated.
- **A key minted in the page uses `generateUUID()`** (`@/lib/utils`): `crypto.randomUUID` exists in a secure context only, and the plain-HTTP LAN install the installer offers has none. ESLint refuses the call.
- **Keep React logic explicit**: reducers are pure; derive state during render; effects synchronize external systems; clean up timers/listeners/streams and abort requests. Extract hotspots into typed state machines, hooks, decision tables, and pure functions — never a god-hook.
- **A refresh is not a first load** (ADR-206 amendment 2026-11-26): `loading ? <Spinner/> : content` unmounted a section's subtree on every post-mutation refetch, wiping typed input and results (`PeerConnectionsSettings`, 2026-07-31). The read door now says it itself: `useApiQuery`'s `loading` is true only while the current request has nothing to show (no answer, no stated failure), a re-read is `refreshing` (announce it with `aria-busy`, never gate content on it), and an error stays said until a read lands.
- **A value that only re-reads the same request is `refreshOn`, never `deps`**; a hook that also exposes a first-load flag keeps its `loading` as `loading || refreshing`. A re-read after a change (`useApplicationResourceSync`) keeps what is on screen until its answer lands and withdraws it only when the read FAILS, never a visible reload, on any screen (owner rules 2026-10-21 and 2026-11-26, guard `refresh-in-place.guard.test.ts`); a confirmed change shows at once, the re-read only orders and filters.
- **A busy control is not a removed one**: putting `disabled` on a control **while it holds focus** makes the browser blur it and drop it from the tab order, so a keyboard user lands back on `<body>`; use `aria-disabled` plus a guard in the handler (the guard, not the attribute, is what prevents the double submit). A list or a switch saving its own change takes `busy` (`ui/select.tsx`, `ui/switch.tsx`), which does both; `disabled` stays for what cannot be changed at all.
- **Both cost a real user their place, and neither shows in a snapshot test**: they need a focus or value oracle. How a list keeps the keyboard across re-reads, and how a control that leaves hands the focus on, loads with the UI code (`.claude/rules/areas/web-ui.md`).
- **Coverage follows risk**: prioritize localized App Router pages, chat/SSE reconnect/cancel, settings, connectors, Journals, spaces/uploads, voice/audio, retries, partial failures, cache invalidation, i18n, and timezone boundaries over trivial wrappers.
- **Browser assurance stays hermetic**: intercept controlled API/SSE traffic; never contact production, a real backend, or a paid provider. Changed critical journeys cover success, their highest-risk failure/retry, and keyboard/focus. Keep PR Chromium smoke fast; extend periodic evidence to Firefox/WebKit, zoom/reflow, contrast, and NVDA/VoiceOver. Every journey runs at ONE instant, `E2E_NOW` (`e2e/fixtures/clock.ts`): a mock is dated from it, never from the machine's clock (guard `src/__tests__/e2e-real-clock.guard.test.ts`).

From the repository root, run the complete local frontend gate after any behavioral change:

```bash
task lint:frontend
cd apps/web
pnpm type-check
pnpm test:coverage
pnpm a11y:ratchet && pnpm react-hooks:ratchet && pnpm cc:ratchet && pnpm double-cast:ratchet
```

Run the affected Playwright scenarios when a user journey changes; run the full hermetic E2E package when shared routing, API interception, accessibility infrastructure, or global layout changes.

## Security invariants (do not weaken)

- **BFF auth**: authentication is a HTTP-only session cookie sent via `credentials: 'include'` in `src/lib/api-client.ts`. **Never** store tokens/secrets in `localStorage`/`sessionStorage`; never add an `Authorization` header; never expose session material to JS.
- **XSS boundary**: any dynamic content (LLM output, API data, user input) is rendered either as React children (auto-escaped) or through the ReactMarkdown pipeline, whose plugin order is a contract (`src/lib/markdown-sanitize-schema.ts`): everything after sanitize is sanitize-exempt on purpose, and each exemption keeps the XSS posture. The order and its reasons load with that code (`.claude/rules/areas/web-chat.md`).
- `dangerouslySetInnerHTML` is reserved for **app-controlled static content compiled from the repo** (blog/FAQ/guides markdown, JsonLd SEO). It is **never** used for LLM output, API payloads, or anything user-derived — when in doubt, render as children.
- MCP App / Skill App HTML renders **only** inside the sandboxed widget iframe (sentinel → widget), never through markdown.
- **CSP is per-document and test-pinned** (ADR-098): both policies live in `src/lib/csp.ts` and every feature-bearing directive is pinned by `src/lib/__tests__/csp.test.ts` — change policy and test together, never the header strings inline in `next.config.ts`. MCP App widgets render through the airlock shell (`public/widget-frame.html`, permissive CSP, sandbox = the real isolation); the shell's sandbox/lock logic must never be weakened (an unsandboxed shell executing a payload = XSS under the app origin). Skill `frame.html` widgets stay on `srcDoc` on purpose.

## Conventions

- **The companion has one motion owner** (ADR-252, ADR-294, ADR-425): `components/eyes/rig/` computes, ONE writer shows (`rig/apply.ts`, or a 3D model's `model/writer.ts`), and no CSS declares or transitions a `--rig-*`. Code elsewhere meets it at two doors: every voice output taps its sound into `lib/audio/voice-envelope.ts`, and a screen the face should look at declares it with `gazeTargetProps`. The rest loads with its code (`.claude/rules/areas/web-companion.md`).
- **Whatever feeds the face feeds it evidence** (`stores/eyesSignalsStore.ts`, ADR-294): a plan, a requested call, a draft, an unknown outcome or a replay never proves an accomplished action, and archive hydration never replays a performance.
- **Anything the person drags across the screen floats through ONE mechanic**, `hooks/useFloatingDrag.ts` (ADR-277): the settings dock, the companion's widget and the avatars' window share it.
- **API access**: components never call `fetch` directly — use the typed hooks `useApiQuery`/`useApiMutation` (which wrap `api-client`). New feature → new hook in `src/hooks/use{Feature}.ts`.
- **An answer is read at the door** (ADR-411): a schema goes to `useApiQuery` as `decode`, or the answer through `readAnswer` (`lib/server-answer.ts`; `tryReadAnswer`/`tryReadPart` for a caller that falls back, `jsonText` for a card's JSON attribute), and a part a component draws through `useAnswerPart` (`useAnswerItems` for a list read item by item; the render reads, an effect says), naming its reader (`part`; shared origins in `lib/answer-origins.ts`).
- **A refused 2xx is said**: a typed `AnswerRefused` for the caller and a report to the server, where a `schema.parse(await …)` in a hook fails in silence behind a 200. Every `parse`/`safeParse` left outside the door is declared in `lib/__tests__/server-answer.guard.test.ts` with its count, kind and reason; a test that fakes `useApiQuery` honours `decode` (`__tests__/decoded-query.ts`). A page opened before a deployment says so itself (`lib/page-freshness.ts`, `PageFreshnessWatch`): never add a reload of your own.
- **A closed form names its source** (ADR-411): a `z.enum`, a `z.discriminatedUnion` or a strict object refuses the WHOLE answer on one member or key it does not list, so each is declared against its server shape in `apps/api/tests/unit/test_web_closed_lists_guard.py` or `test_web_strict_objects_guard.py` (a Pydantic model the server builds from, never a hand-written `dict`), and a test fixture mirrors what the server sends, never what the schema accepts (two production defects, 2026-12-08).
- **A `--lia-*` token read with no fallback exists** (`styles/__tests__/css-tokens.test.ts`): `var(--missing)` raises nothing, it silently drops the declaration (a focus ring never drawn, measured 2026-11-05).
- **No `translate`, `rotate` or `scale` before a `transform` the minifier can read, in one rule**: Lightning CSS reads `transform` as their shorthand and drops them from the production build, so the element is placed in development and misplaced in production (measured 2026-12-13: the night moon, the fallback scarf). Write `transform: initial` for `none`, or fold the translate into the transform (`styles/__tests__/transform-longhands.guard.test.ts`).
- **A field is never under 16 px on a touch screen**: iOS zooms into it and stays zoomed, so the rule is `globals.css`'s, outside any layer (`expectNoZoomOnFocus`).
- **Routing**: all pages live under `app/[lng]/` — every route is localized.
- **A URL the BROWSER follows goes through the API origin, never a relative path.** `apiEndpointUrl` (a link, a `window.open`, a download navigation) and `apiResourceUrl` (a wire URL the API emitted: `/api/v1/attachments/{id}`, `/api/v1/connectors/…`) both resolve against `NEXT_PUBLIC_API_URL`, and both fall back to the relative path when no origin is configured, so nothing changes for a deployment whose reverse proxy re-routes `/api/v1/*`. The typed hooks already do this; anything that builds a URL by hand must too.
- **A relative URL only works BECAUSE of that proxy**, which is exactly why the defect is invisible in production and total elsewhere: the dev API serves HTTPS only (`uvicorn --ssl-certfile`), a Next rewrite refuses its self-signed certificate (`DEPTH_ZERO_SELF_SIGNED_CERT`, where the app's own `fetch` accepts it), so the rewrite has no working target at all. It has cost two incidents: the account export 404'd (2026-08), then every generated document, generated image, browser screenshot, three exports and every markdown place photo or static map answered 500 (2026-09-09).
- **i18n**: keys in `locales/{lng}/translation.json`, 6 languages (en, fr, de, es, it, zh), **strict key parity enforced by the pre-commit hook** (`en` is the reference). zh has no CLDR plural form: duplicate the value to `_one` so parity passes. Backend contracts should ship structured data + `label_key`s resolved client-side — never pre-translated strings baked into API payloads.
- **A number, a date or a size shown to the reader is written in the APP's language, never the browser's**: `formatDate`, `formatNumber`, `formatCompactNumber`, `formatEuro`, `formatFileSize` (`lib/format`, the ONE size door) with `languageOf(i18n.language)`; a `toLocale*String()` without a locale is refused (`lib/__tests__/locale-formatting.guard.test.ts`).
- **Bundle discipline**: heavy components are lazy-loaded via `next/dynamic` (follow `McpAppWidget`, `SkillAppWidget`, `CodeBlock`/Prism, `MermaidDiagram`). Don't import them statically from shared paths.
- **TypeScript discipline**: `@ts-ignore`/`@ts-expect-error` are effectively forbidden (2 occurrences across 438 files — keep it that way); every `eslint-disable` carries a justification comment.
- **Nothing generated lives in `apps/web/`, and nothing discovers its sources**: Tailwind reads an explicit `@source` bounded to `src/`, `tsconfig.json` an enumerated `include`, and `next build` checks `tsconfig.build.json`, the shipped code, under the CI's 4 GB heap. The measures, and the dev loop's polling, load with that code (`.claude/rules/areas/web-build.md`).
- **This app also runs inside a native WebView** (ADR-246, `docs/guides/GUIDE_MOBILE_{ANDROID,IOS}.md`), which loads the remote origin: never assume a full browser (`Notification`, `PushManager` and `SharedArrayBuffer` are absent in both WebViews, `navigator.serviceWorker` on iOS, and nothing is cross-origin isolated), so what is gated on them degrades rather than throws. A native capability is ONE module of `src/lib/native/`, and the shells' contracts load with that code (`.claude/rules/areas/web-native.md`).
- **Controls, panels, titles, badges, row actions and states speak ONE vocabulary**, drawn by the primitives of `components/ui/` (the design system: `.claude/skills/lia-design/readme.md`); its rules load with the UI code (`.claude/rules/areas/web-ui.md`).
- **Timers/aborts**: prefer `AbortSignal.timeout()` over manual `setTimeout` + `AbortController`; always clean up timers and subscriptions in effects.
- **API reads belong to an effect lifetime**: `useApiQuery` defers the initial read to a microtask so Strict Mode cleanup cancels it before it reaches the server. Cleanup and superseding reads abort their transport; late responses cannot publish data/errors or finish a newer read's loading state. Retained mutation callbacks cannot refetch an obsolete endpoint or restart a disabled/unmounted query. Callback changes alone do not trigger reads; caller signal identity does. Shared bookmark state uses this same lifecycle.

<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->
