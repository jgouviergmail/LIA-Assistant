# LIA Web — E2E & Accessibility Smoke (audit F031)

Hermetic end-to-end and WCAG smoke suite for the LIA web app, built on
[Playwright](https://playwright.dev) + [`@axe-core/playwright`](https://github.com/dequelabs/axe-core-npm).

## Why this is an isolated package

The dev container (`lia-web-dev`) runs **Alpine (musl)**, but Playwright ships
**glibc** browser binaries that cannot run there. So this suite lives in its own
package — **outside the pnpm workspace** (`apps/*`, not `apps/**`) — and always
runs inside the **official Playwright image** (glibc), both in CI and for local
proof. It never touches the app's `node_modules` or the root lockfile, and it
does not import app source (it drives a browser), so the isolation is natural.

## Hermetic by design

Every spec intercepts `**/api/v1/**` and serves fixed payloads (`fixtures/`), so
**no backend, LLM, or paid provider is ever contacted**. An auto fixture installs
a single lowest-priority catch-all that fails any un-mocked API call with `501`,
so a leaking request is a loud, visible failure — never a silent real hit.

The application self-hosts its full Material Symbols variable font, pinned to a
reviewed upstream commit. E2E tests read the real app server's assets without
intercepting their URLs. Their [provenance, SHA-256 and Apache 2.0 license](../public/fonts/material-symbols/README.md)
travel with the public files. Geometry and contrast scans render actual icon
glyphs without a runtime CDN download or an opaque HTTPS tunnel.

Each browser context also uses a loopback transport guard. It forwards the
page's assets and rejects HTTP API requests that escape interception with the
same explicit `501`. Opaque CONNECT tunnels and unmocked WebSocket upgrades
are refused. After each test it blocks new traffic and closes existing HTTP
forwards, before Playwright destroys the context. This
covers Chromium's detached keepalive sends, which can outlive page interception
and its offline setting. The guard stays alive until the context has closed.
The test's own request context (`page.request`) goes through it too, and gets
the same `501` for a route of the web origin under `/api/` (measured 2026-12-08:
an empty answer with no header): read such a route as the page reads it,
`page.evaluate(() => fetch('/api/…'))`, as `smoke/stale-page.spec.ts` does.

With `E2E_MANAGED_SERVER=0` on an HTTP loopback server, `fixtures/dev-hmr.ts`
relays only the fixed same-origin `/_next/hmr` development channel. Next waits
for its initial text/binary synchronization before hydrating. This bounded,
fixture-owned relay grants no API socket, CONNECT tunnel or remote destination;
it closes with the test. Managed production-server journeys do not install it.

The meeting timeline separately checks page-origin traffic and records denied
browser background probes. Its exact probe list includes Chromium's
[native autofill service](https://chromium.googlesource.com/chromium/src.git/+/b9ff62bb6ff2143fc168dff0e3392e4335de1b8a/components/autofill/core/browser/crowdsourcing/autofill_crowdsourcing_manager.cc),
which a search field can trigger without a page request event. This is a
recording exception only: CONNECT stays denied, and a page-origin request to
that host still fails the separate assertion. No proxy permission is added.

The fixture also disables further browser network access and explicitly aborts
routed API reads and SSE streams that have not received a response. The document
stays available for failure screenshots, page context and traces.
Finite mock callbacks finish before route cancellation; externally gated callbacks
observe a teardown signal so a failed test cannot leave its gate waiting forever.
[The isolation regression](smoke/api-isolation.spec.ts) uses a loopback HTTP
server to assert that no API request escapes during the whole lifecycle,
including teardown, while an unexpected request still receives the explicit 501.

- `fixtures/api-mock.ts` — catch-all + `registerRoutes` (LIFO ordering explained inline).
- `fixtures/api-network-guard.ts` — context-owned transport boundary and teardown quarantine.
- `smoke/self-hosted-icon-font.spec.ts` — real local stylesheet/font delivery and historical ligature loading.
- `fixtures/test-user.ts` — deterministic `User` factory mirroring `src/lib/auth.tsx`.
- `fixtures/dashboard-shell.ts` — type-correct mocks for the endpoints the
  authenticated shell fires on every page (config, personalities, connector
  health, psyche state, usage limits, voice ticket, RAG-space pickers).
  Installed by `authenticate` BEFORE any spec mock, so specs override freely
  (routes are LIFO); anything not listed still hits the 501 catch-all.
- `fixtures/index.ts` — extended `test` with `mockApi` and `authenticate` (mocks
  `/auth/me` + shell endpoints + seeds a session cookie, so protected pages
  render signed-in), and every page's `Date` at the suite's present (below).
- `fixtures/clock.ts` — the suite's present: `E2E_NOW`, `e2eIso`, `suiteNow` /
  `suiteIso`, `pinSuiteClock` / `joinSuiteClock`.
- `fixtures/evidence.ts` — `keepShot(page, 'name.png')`: an evidence capture kept only
  when `E2E_SHOT_DIR` names a folder. A journey's verdict never rests on a picture, and a
  journey never writes to an absolute path of its own: an ordinary run, CI included,
  captures nothing.
- `fixtures/world-session.ts` — inert World admission over a routed socket:
  movement is a kinematic echo, and an optional `commands` authority answers
  games, poses and gestures. Its receipts join the bounded rolling window the
  server keeps and its `you`/`game`/`cabinets` fields persist into every later
  snapshot; without it, those commands stay unanswered as before.
  The returned `afterSnapshots` waits on snapshots the socket sent, so a
  negative assertion covers frames the page was given, never a guessed delay.

## One instant: the suite's present

Every journey runs at ONE instant, `E2E_NOW` (`fixtures/clock.ts`: Wednesday
16 December 2026, 11:00 UTC, noon in Paris), never at the hour it is played. The
shared fixture shifts each page's `Date` there before the journey begins — a
constant offset on the real clock, so the date and the hour are E2E_NOW's and the
clock still flows. Until 2026-12-14 the journeys read the real clock and passed or
failed by the hour CI reached them: a mail dated thirty minutes before
`Date.now()` read « yesterday » at 00:01 Paris and cost a whole v7.0.0 CI round,
and the companion dozes from 22:00.

Only `Date` moves: timers, `requestAnimationFrame` and `performance.now()` stay
the browser's own. Installing Playwright's clock on every page faked them too,
and the chat's scroll logic then paginated on its own while the wide place and
weather cards failed their layout journey (measured 2026-12-15);
`smoke/suite-clock.spec.ts` proves the shift alone.

- Date a mock from the same instant: `e2eIso(offsetMs)` for a fact of the
  fixture, `suiteNow()` / `suiteIso(offsetMs)` for a server's present when a
  request arrives (the very clock the page reads).
- Measure a duration the journey itself waits with `performance.now()`.
- A journey that drives time installs Playwright's clock itself, at `suiteNow()`
  to stay at the suite's present or at an instant of its own; under that clock
  the shift steps aside (Playwright replays its clock on each document from
  `Date.now()`, and a shifted `Date` made every replay jump by the offset).
- A journey that needs the real date says why: `test.use({ realClock: '<reason>' })`.
  A worker keeps the machine's clock (no init script reaches one, and shifting it
  late races its first dates): a journey whose page compares a worker's dates with
  its own takes this way, as the Word engine's proposal journey does
  (`writing-proposal`, measured 2026-12-15).
- A spec that builds its page without the shared fixture calls
  `pinSuiteClock(context)`; a context opened by hand joins with
  `joinSuiteClock(context)`.
- Move `E2E_NOW` forward when the product's own dated content (a release, an
  article) must lie in its past — never back to the real clock.

`src/__tests__/e2e-real-clock.guard.test.ts` holds this by the AST: no
`Date.now()` or `new Date()` in the suite's Node code but in `fixtures/clock.ts`,
the one door that maps the machine's clock onto the suite's present (a callback
the page runs — `page.evaluate`, `waitForFunction`, `addInitScript` — reads the
shifted clock and stays free), no `clock.install` without an instant, no page or
context left unshifted, no real date without its reason.

## Layout

```
smoke/  public + authenticated user journeys (login, dashboard, chat, admin)
        + the landing mobile-overflow guard (375 px across the full hero
        animation cycle via the Playwright clock, per-section, 320 px reflow)
a11y/   axe WCAG 2.x A/AA scans — smoke pages + journeys (chat, settings,
        spaces, admin), public pages /faq + /demo in light AND dark (the
        theme is localStorage-driven, OS-scheme emulation does nothing),
        reflow 320 CSS px and 200 % zoom. color-contrast is BLOCKING
        (AC-002); per-node reports are archived as attachments.
```

PR scope is **Chromium** for speed. The same suite replays weekly on
Firefox/WebKit via `.github/workflows/a11y-matrix.yml`, which runs
`task test:e2e:browsers` (locally: the same task, or `E2E_ALL_BROWSERS=1`).
Chromium uses the full browser bundled with the pinned Playwright image, through
its [supported new headless mode](https://playwright.dev/docs/browsers#chromium-new-headless-mode)
(`channel: 'chromium'`). This exercises Chrome's regular rendering path with
the same accessibility rules, media scenarios and geometry assertions.
On Linux, the task runs through [the native-media wrapper](../../../scripts/browser/run-native-media.sh):
a native virtual audio sink clocks Firefox's Web Audio, and a local STUN server
lets WebKit negotiate real loopback WebRTC. The synthetic provider continuously
sends silence while idle, then the actual PCM under test; no audio or video
readiness is simulated. The wrapper provisions `pulseaudio` and `coturn` inside
the disposable official container, verifies STUN with a bounded Binding request,
and closes its services afterwards. Outside a container those packages must
already be installed. Headless Firefox creates no WebGL context without a
display, so the wrapper also starts the suite under Xvfb, where Mesa's software
renderer serves it. Chromium and Firefox keep their headless modes. On Linux,
WebKit is explicitly presented on that display: the pinned headless engine was
measured delivering trusted mouse events and timer callbacks while suspending
RAF, IntersectionObserver updates and the native input acknowledgement. The
same unchanged journeys and a passive RAF comparison progressed when presented.
This mode is chosen before execution, never as a retry after failure; all test
oracles and timeouts remain unchanged. Other operating systems retain their
existing mode.

Direct `E2E_ALL_BROWSERS=1` callers on Linux must also supply `DISPLAY` or use the
native-media wrapper. The configuration refuses a missing display; the wrapper
refuses a missing `xvfb-run` when no display was supplied. A supplied display is
validated by the browser's real native opening, which fails explicitly for an
unusable X server. Its mere presence is not treated as proof of usability.
What Playwright cannot observe
on an engine — the `Cookie` header and the file content of an intercepted
request on WebKit, a redirect fulfilment on WebKit, a download started in a
subframe outside Chromium — is asserted wherever it is observable and recorded
elsewhere as an `engine-limit` annotation ([engine-introspection](fixtures/engine-introspection.ts)),
so a report never reads a skipped check as a passed one. Card scans load the selected account theme before the
first paint and require the history cards before geometry measurements.

The workbench upload journey proves the delivered file on every engine with
`apiNetworkGuard.captureMultipartUpload`, rather than reading Playwright's
multipart projection. The guard's own loopback origin serves the real app's
SSR/assets with its CSP unchanged and receives only the registered exact POST.
Other API routes, origins, methods, queries and opaque transports retain the
guard's refusal. The real browser constructs and sends the body unchanged;
the test checks the received file bytes, name, MIME type and destination folder.
The receiver bounds fixture bodies to 1 MiB, records parsing failures without
publishing an upload, and its owner closes sockets and awaits pending readers.
The native Node transport checks run in `npm run test:transport` before E2E.

The resting-face oracle pauses the clock before navigation and pins the random
gesture delay beyond its measurement interval. Detail captures keep the audited viewport and let
locator screenshots perform their own scroll, avoiding duplicate WebKit work.
Paused-clock demonstrations poll their stable step and chooser DOM.
The retained-result check jumps its idle wait; each reveal phase still runs
through its animation frames and keeps its geometry assertions.
Service workers are blocked for every engine: once the production build's
offline worker controls a page, WebKit sends the requests it hands back by a
path `page.route` never sees. The manual NVDA/VoiceOver campaign protocol is
versioned at `docs/a11y/AT_CAMPAIGN.md`; the token-level contrast contract at
`docs/a11y/CONTRAST_TOKENS.md`.

## Reproducible dependencies (audit F054)

`package.json` pins **exact versions** (no `^`/`~` ranges) and
`package-lock.json` (v3) is **committed**. Always install with `npm ci` — it
fails when the manifest and the lock diverge, which is the drift guard. After
changing a dependency, regenerate the lock inside the official image
(`npm install --package-lock-only`) and commit both files together.

`npm ci` also applies the version- and SHA-256-checked
[axe transport patch](scripts/patch-axe-transfer.cjs) to both module formats.
Large partial results travel in chunks of at most 1,048,576 UTF-16 code units;
each chunk carries its length and an FNV-1a hash, checked in the browser before
appending.
A changed character fails explicitly even when the JSON remains valid, and the
consolidation page closes on failure. All rules, frames and results are retained.
The [regression tests](scripts/patch-axe-transfer.node.cjs) run before E2E scans.
An axe upgrade or unfamiliar package source requires review of this exact patch.

## Running locally

Use an HTTP production server in the existing dev container on a separate port,
as shown below. The suite defaults to `http://127.0.0.1:3000`; `E2E_BASE_URL`
selects the local proof server. HTTPS targets are refused before context creation
because their opaque tunnels cannot enforce the API transport boundary.

The WHOLE repository is mounted, not `e2e/` alone: some specs read their fixtures
outside the package (`smoke/chat-contact-photos.spec.ts` the API's contact-card
corpus, `smoke/dashboard-radio.spec.ts` the station's music under `public/`).
On Git Bash, prefix Docker with `MSYS_NO_PATHCONV=1` to preserve mount paths.

### Production server

`next dev` is unsuitable as a proof target: beyond the cache-corruption trap
below, a page can stay **unstyled forever** (the CSS chunk never applies on a
fresh browser context, ~half of the scans on a loaded server) — the scan guard
then aborts loudly, but the run is red for a server reason, not an app reason.
For a stable local proof, build and serve a PRODUCTION bundle inside the dev
container on a separate port (separate `NEXT_DIST_DIR`, so the running
`next dev` and its `.next` are untouched — `NODE_ENV=production` is required:
the dev container exports `NODE_ENV=development`, under which `next build`
fails prerendering with `useContext` null errors):

The app builds with `output: standalone`, and **`next start` does not work
with standalone output** (Next says so explicitly; symptoms range from refusal
to public-pages-only). Serve the traced `server.js` instead — the exact layout
`Dockerfile.prod` ships (standalone excludes `.next/static` and `public/` by
design, copy them in):

```bash
docker exec -u node -e NODE_ENV=production -e NEXT_DIST_DIR=.next-e2e -e NEXT_PUBLIC_API_URL= \
  -e NEXT_PUBLIC_PRODUCT_TELEMETRY= -e NEXT_PUBLIC_PUBLIC_SHOWROOM_VARIANT= \
  -e NEXT_PUBLIC_BUILD_STAMP=e2e -e NODE_OPTIONS=--max-old-space-size=4096 \
  lia-web-dev sh -c "cd /monorepo/apps/web && pnpm build"
docker exec -u node lia-web-dev sh -c "cd /monorepo/apps/web \
  && rm -rf .next-e2e/standalone/apps/web/.next-e2e/static .next-e2e/standalone/apps/web/public \
  && cp -r .next-e2e/static .next-e2e/standalone/apps/web/.next-e2e/static \
  && cp -r public .next-e2e/standalone/apps/web/public"
docker exec -d -u node -e NODE_ENV=production -e LANDING_MEDIA_BASE_URL= lia-web-dev sh -c \
  "cd /monorepo/apps/web && PORT=3100 HOSTNAME=0.0.0.0 node .next-e2e/standalone/apps/web/server.js \
  > /tmp/e2e-standalone.log 2>&1 & echo \$! > /tmp/e2e-standalone.pid; wait"

docker run --rm --network container:lia-web-dev -e E2E_BASE_URL=http://127.0.0.1:3100 \
  -v "//d/Developpement/LIA:/repo" -w /repo/apps/web/e2e \
  mcr.microsoft.com/playwright:v1.64.0-noble \
  sh -c "npm ci --no-audit --no-fund && npx playwright test --reporter=list"
```

The build writes into no tracked file: `next build` reads
`apps/web/tsconfig.build.json`, which extends `tsconfig.json`, and Next never
writes into a configuration that extends another, so the `.next-e2e` type
globs it used to append to `tsconfig.json` no longer appear.
`scripts/audit/tsconfig_dist_dirs.py` still refuses any dist dir but `.next`
there, in the pre-commit hook (on the file the commit carries) and in the
backend unit suite.

**Build under the CI's heap, never a larger one.** The CI runner gives
`next build` V8's default heap, about 4 GB, and the build type-checks the
shipped code only (`tsconfig.build.json`). The dev container exports
`NODE_OPTIONS=--max-old-space-size=2048` for `next dev`, which a production
build exceeds: pass `-e NODE_OPTIONS=--max-old-space-size=4096` to the build's
`docker exec`, not more. A larger heap hid, on 2026-12-19, a type check the CI
could no longer hold (it died at 4 GB in the E2E job and in the production
image; 2.8 GB once the tests left it). Next's own invocation, from `apps/web`
on the host: `node --max-old-space-size=4096 node_modules/typescript/bin/tsc
--project tsconfig.build.json --noEmit`.

**One e2e build directory: `.next-e2e`.** Build into it and reuse it — rebuild
it in place when the app changed — never into a `.next-e2e-<topic>` or another
dist dir of your own: each one weighs several gigabytes the folder's sync
uploads, and on 2026-12-14 six of them held 25 GB of the tree. `task
clean:local` lists what sessions left behind (`-- --apply` deletes it, links
never followed, anything written in the last 30 minutes skipped as possibly in
use).

A subset runs by naming its files after `npx playwright test`, as the showroom
recipe below does. To keep the host's own install (Windows `.cmd` shims and
all) out of the container's `npm ci`, mount a named volume over the package's
`node_modules`, for example `-v lia-e2e-nm:/repo/apps/web/e2e/node_modules`.
On a Windows host the application's packages need a Linux copy too: a spec
that imports an application module resolves its packages from
`apps/web/node_modules` (the world specs reach `zod` and `clsx` through
`src/lib`), and the host's pnpm junctions do not resolve inside a Linux
container, so the whole run stops at collection. Give the run the packages the
build used, the dev container's own: its `lia_web_node_modules` volume, and a
copy of its root virtual store (refresh the copy after a dependency change):

```bash
docker volume create lia-e2e-root-nm
docker exec lia-web-dev tar -C /monorepo -cf - node_modules \
  | docker run -i --rm -v lia-e2e-root-nm:/dst alpine:3.22 tar -C /dst --strip-components=1 -xf -
# then, on the docker run above:
#   -v lia_web_node_modules:/repo/apps/web/node_modules:ro -v lia-e2e-root-nm:/repo/node_modules:ro
```

Under Git Bash, prefix both commands with `MSYS_NO_PATHCONV=1`, or `/monorepo`
becomes a Windows path. `npx playwright test --list` proves the collection in a
minute before the long run. Wait for the server to answer before the specs start:
once the volume is warm, `npm ci` takes a second and the first specs would meet
`ECONNREFUSED`. The same refusal on every spec mid-run means the dev container
was recreated under the run: start the server again in the new container.

`127.0.0.1`, not `localhost`: the standalone server binds IPv4-only
(`HOSTNAME=0.0.0.0`), and `localhost` may resolve to `::1` first (connection
refused — the recurring IPv6-first trap on this codebase).

Keep the server's `HOSTNAME=0.0.0.0`, even in a container of its own: bound to
`127.0.0.1`, Next reads the proxy's locale rewrite (`/changelog` →
`http://localhost:<port>/fr/changelog`) as an EXTERNAL one, the request comes
back as `/fr/changelog`, which redirects to `/changelog`, and every unprefixed
public page loops on 301 (`net::ERR_TOO_MANY_REDIRECTS`, measured 2026-12-14).

`task test:e2e` also runs `npm run typecheck`; run that step on the HOST
(`node node_modules/typescript/bin/tsc --noEmit` in `apps/web/e2e`), never in
this container. The specs import `../src/…`, whose `react`, `zustand` and
`next` resolve through the host's `apps/web/node_modules` — on Windows, pnpm
junctions the Linux container cannot follow — so the container reports some
125 resolution errors for a tree that typechecks clean (measured 2026-10-22).

`NEXT_PUBLIC_API_URL=` (blank) at build time, as `task test:e2e` sets it: a
`NEXT_PUBLIC_*` value is baked into the bundle, and the dev container exports
an absolute API host — measured 2026-09-20, ten chunks carried it, so browser
traffic would leave the origin the suite intercepts on.

`NEXT_PUBLIC_PRODUCT_TELEMETRY=` and `NEXT_PUBLIC_PUBLIC_SHOWROOM_VARIANT=` (blank)
at build time too, as `task test:e2e` sets them (both read blank as absent): the dev container exports the dev stack's values, and a bundle built
with telemetry on posts `/product/events` from every page — measured 2026-10-17,
four settings journeys failed on their network guard for a reason that was not
in the code. The guided showroom is built by its own tasks.

`NEXT_PUBLIC_BUILD_STAMP=e2e` at build time, as `task test:e2e` sets it: a
production build stamps itself (`Dockerfile.prod`), and `smoke/stale-page.spec.ts`
reads the stamp from the real server before it makes the server name another
build. A bundle built without it compares nothing, and that spec fails on its
first assertion rather than pass over an inert watch.

`LANDING_MEDIA_BASE_URL=` (blank) on the SERVER, as `task test:e2e` sets it:
the server reads it at request time, and a dev container may export the
operator's real media host — measured 2026-10-03, every desktop landing load
then streamed the real clip for 15 s before `networkidle`, and the six-locale
header journey ran past its 90 s budget. The specs that need a video declare
their own (`smoke/landing-video.spec.ts`).

If the build dies while generating static pages on `ENOMEM: not enough memory,
write` — with memory and disk to spare — the Windows bind mount is giving way
under Next's default parallelism (one worker per host core writing `.next-e2e`
at once). Add `-e NEXT_BUILD_CPUS=4` to the build's `docker exec`: the knob
`next.config.ts` already reads for emulated builds caps the workers and adds a
retry margin (measured 2026-09-24: three failures in a row at 15 workers, then
410/410 pages in 24 s at 4).

Stop the production server afterwards with
`docker exec lia-web-dev sh -c 'kill "$(cat /tmp/e2e-standalone.pid)"'` (or
restart the container). Not `pkill -f 'server.js'`: Next renames its process to
`next-server (v…)`, so the pattern matches nothing, the old server keeps the
port and the next start dies on `EADDRINUSE` while every spec times out on a
shell stuck at « Chargement… » (measured 2026-09-20 — the served HTML named the
NEW build's chunks, which the OLD server answered with 404). CI does the
equivalent via `E2E_MANAGED_SERVER=1` (same build → copy → `node server.js`
sequence, wired in `playwright.config.ts`).

### `next dev` stability (why local runs use ONE worker)

Parallel workers make `next dev` compile routes on demand concurrently, which
corrupts the webpack dev cache: HTTP 500, `SyntaxError: Unexpected
non-whitespace character` (`JSON.parse`), `ENOENT … 0.pack.gz` — and the server
**stays broken afterwards** until you purge its cache:

```bash
docker exec lia-web-dev sh -c "rm -rf /app/.next" && docker restart lia-web-dev
```

The config therefore pins `workers: 1` for non-managed (dev-server) runs; the
CI managed server is a production build and runs 2 workers fine. The production
bundle of the recipe above compiles nothing either, and the pin reaches it
through `E2E_BASE_URL`: pass `--workers=4` there, or the whole suite takes over
an hour on one worker.

A second dev-server trap: a page can be **interactive before the app
stylesheet is applied** (style chunks compile on demand). Scanning that
unstyled window produces phantom `color-contrast` violations — every `<a>`
falls back to Chromium's dark-UA link color (`#9e9eff`) over the default white
canvas, implicating the palette for a server hiccup. `a11y/scan.ts` therefore
waits for the design-system tokens to resolve before every scan and aborts
with an actionable error if they never do.

### Showroom suites from a Windows host

`task test:e2e:showroom` works in CI (Linux) but NOT from the Windows host:
the e2e `node_modules` are typically installed from a Linux container (no
`.cmd` shims, so `npx playwright` is "not recognized"), and the managed
server spawns `PORT=3000 node …`, an inline env assignment cmd.exe cannot
parse. The proven local sequence is the production-server recipe above with
the showroom build flags, then the suite in the official image:

```bash
docker exec -u node -e NODE_ENV=production -e NEXT_DIST_DIR=.next-e2e \
  -e NEXT_PUBLIC_API_URL= -e NEXT_PUBLIC_PUBLIC_SHOWROOM_VARIANT=guided \
  -e NEXT_PUBLIC_PRODUCT_TELEMETRY=false -e NEXT_PUBLIC_WEB_VITALS_SAMPLE_RATE=0 \
  lia-web-dev sh -c "cd /monorepo/apps/web && pnpm build"
# then the static/public copy + PORT=3100 server start, as above, and:
MSYS_NO_PATHCONV=1 docker run --rm --network container:lia-web-dev \
  -e E2E_BASE_URL=http://127.0.0.1:3100 -e E2E_SHOWROOM=1 \
  -v "//d/Developpement/LIA:/repo" -w /repo/apps/web/e2e \
  mcr.microsoft.com/playwright:v1.64.0-noble \
  sh -c "npm ci --no-audit --no-fund && npx playwright test \
    smoke/public-demo-showroom.spec.ts a11y/axe-public-demo-showroom.spec.ts --reporter=list"
```

## Public screenshots

The README and landing share three application capture campaigns:
`public/screenshots/manifest.json` (dashboard and general views),
`public/screenshots/proof/manifest.json` (advanced workflows and native cards), and
`public/screenshots/proof/extended-manifest.json` (additional feature views and Tools journeys).
The Tools mail, context menu, summary, calendar, tasks, contacts, files and lights
views are generated by the extended campaign. `tools-manifest.json` mirrors its
mail image for already deployed landing bundles. The real World canvas is
captured by `capture/run-world-screenshot.mjs` with an inert session authority.
The gallery's application views are inventoried in
[`captures.ts`](../src/lib/landing/captures.ts).
The capture programs render the current Docker
UI with handwritten examples in the `capture/*screenshot-data.ts` and
`capture/landing-proof-data.ts` modules: no login,
account, production API or credential file is read. No inference or provider call
runs during browser capture. The real Google Maps backgrounds and walking-route
data were prepared once outside the browser in three bounded requests; their
public source, hashes and attribution are in `fixtures/maps/provenance.json`.
API requests are
fulfilled locally; unknown API and external requests fail the campaign. Public
font requests use the canonical self-hosted assets. Voice WebSockets
are simulated locally and service-worker registration is disabled.
The Weekend Budget Studio is a fictional custom skill example: the output of
`capture/render_trip_budget.py`, served the way the API serves a user skill's
frame and displayed in the native sandboxed `SkillAppWidget` iframe. Its controls
calculate locally; example prices are not booking quotes.

`capture/render_native_cards.py` generates `fixtures/native-cards.json` through
the backend's production `HtmlRenderer.render("events")` and `render_multi` for
documents, emails and appointments, plus the native weather and geographic card renderers. The capture fixtures reuse the emitted HTML
unchanged, so appointment and source cards show the exact backend rendering.
The studio's stdout goes through `parse_skill_stdout` and `build_skill_app_output`
there too, so its frame carries the content policy and the auto-resize bridge and
fits its content as it does for a person.

From PowerShell at the repository root, with Docker dev running:

```powershell
./scripts/capture_public_screenshots.ps1
# Inspect every PNG in output/playwright/public-screenshots, then:
./scripts/capture_public_screenshots.ps1 -Publish
```

The script builds a separate production bundle (`.next-public-screenshots`) in Docker, uses a disposable
official Playwright container, and leaves the dev server running. The CLI is pinned in this package and invoked offline after `npm ci`. `-WebContainer`
and `-Port` select the local runtime; `-SkipBuild` reuses an already current bundle; `-ReadySeconds`
(180 by default) bounds the wait for the isolated server's first page, which a cold start answers after about 30 s.
Browser requests use a fake session cookie, a fixed demonstration clock, English
labels and the light theme. No account configuration is changed.
The floating BIP uses the maximum `xl` preset. Motion is enabled so real pointer
movements can direct its gaze towards the content before capture. The native hide control may minimize the floating companion when it would obscure the demonstrated content; native mobile
avoidance can compact it where no unobstructed placement exists.

The capture fails on browser errors, unexpected requests, untranslated fixture
labels, visible failure states, credential-like strings or non-demo email domains.
Visual review remains required for layout, chronology and cropped content.
After inspecting every final PNG, create a `visual-review.json` in each campaign
directory (the output root, `proof/` and `extended/`) with
`reviewedAt`, `method` and an `images` array. Every image entry contains its
`file`, exact `sha256` from `capture-report.json`, `approved: true` and
`avatarPainted` matching what is visible in the PNG. Approval records are tied
to those pixels: regenerate them after any retake. Dashboard and FAQ views
minimize the companion through its native control to keep the content readable.
Publication validates all three reports and PNG hashes, synchronizes README, landing,
legacy `v2` images and both dashboard formats, aligns PWA preview dimensions,
then generates the three application manifests. Grafana captures and their
manifest are separate: `capture/run-landing-grafana.mjs` captures the provisioned dashboards. Set `LANDING_GRAFANA_DEMO=1` only on an isolated Grafana with fictional query responses; no production telemetry is read. Each manifest's
content revision invalidates landing image caches when images change without an
application version bump. Rebuild the frontend after publication to include that
revision in the deployed bundle.

## Running in CI

The `e2e-frontend` job runs in the same Playwright image. It sets
`E2E_MANAGED_SERVER=1`, so Playwright builds and serves the app itself and
runs the smoke against it — no dev container, no backend. Because the app
builds with `output: standalone` (`next start` refuses that mode), the managed
command is: `next build`, copy `.next/static` and `public/` into
`.next/standalone/apps/web/` (standalone excludes them by design — same layout
as `Dockerfile.prod`), then `PORT=3000 HOSTNAME=0.0.0.0 node
.next/standalone/apps/web/server.js`. See `.github/workflows/ci.yml`.

## Environment variables

| Var                  | Default                 | Purpose                                         |
| -------------------- | ----------------------- | ----------------------------------------------- |
| `E2E_BASE_URL`       | `http://127.0.0.1:3000` | HTTP production server under test.              |
| `E2E_MANAGED_SERVER` | unset                   | `1` → Playwright builds + serves the app (CI).  |
| `CI`                 | unset                   | Enables retries, GitHub reporter, `forbidOnly`. |

## World journeys

The World smoke specs drive the shipped UI by role and translated name, with
the World socket routed by `fixtures/world-session.ts`. The arcade, gesture and
seated-dashboard journeys (`smoke/world-arcade.spec.ts`, `world-emotes.spec.ts`,
`world-seated-dashboard.spec.ts`) answer their commands with a small
deterministic authority; the photo journey (`world-photo.spec.ts`) proves its
preview, download and share never leave the page unasked. Each runs on a
desktop and a phone viewport and scans the surface it opens with axe. Real
SQL/Redis authority, two independent browsers and native accounts stay in
`native/`, which runs only against an explicit disposable proof host
(`task test:e2e:world-native`).

## World artwork regression

`smoke/world-art.spec.ts` stays inside the hermetic browser harness. It checks
real canvas pixels for colour/mask agreement and clipping across the authored
home motif catalogue, human facings/walk phases/public palettes, the six-place
camera gallery, night/weather rendering and the decoded texture budget.
`fixtures/world-art.ts` bundles only trusted local art modules into its isolated
same-origin oracle. It adds no production debug API and refuses external module
imports. Captures require visual review; viewport and CPU emulation do not
certify physical phone or Raspberry Pi performance.
