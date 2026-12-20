---
paths:
  - "apps/web/src/lib/native/**"
  - "apps/web/src/hooks/useFCMToken.ts"
  - "apps/web/src/lib/{api-client,csp,safe-navigation}.ts"
  - "apps/mobile/**"
  - "scripts/mobile-probe/**"
---

# The web inside the native shells

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **The shells load the remote origin** (`docs/guides/GUIDE_MOBILE_{ANDROID,IOS}.md`): the Android and iOS WebViews load the remote origin, so the BFF cookie contract is what makes the shells possible at all. Never assume a full browser (`lib/native/shell.ts`): `Notification`, `PushManager` and `SharedArrayBuffer` are absent in both WebViews (measured), `navigator.serviceWorker` is absent on iOS, and `crossOriginIsolated` is false, so anything gated on them degrades rather than throws, or does not need them, like the single-threaded wake word (`isWakeWordSupported()`, ADR-329).
- **Where a shell can do more, the existing hook delegates** (ADR-246): `useFCMToken` (`hooks/useFCMToken.ts`) asks `enrolNativePush()` for a token and keeps one implementation of everything after it, never a parallel hook the settings screen would have to choose between. The trap that pattern hides: `refreshTokens` re-read `Notification.permission` after enrolment and overwrote the state it had just established, which reads `unsupported` in a shell. A refresh must not undo the thing it follows.
- **The native layer never reimplements UI**: it opens existing routes, a deep link its fixed page, a notification tap the push's dashboard `url` under the service worker's rule (`ShellLinkRules.notificationPath`, `assistant/ShellLinkRules.java`), so those contracts are load-bearing: changing the push's `url` or the dashboard's paths breaks notification taps. `/{lng}/share?title=…` is the PWA's share target; neither shell offers one.
- **ONE module per native capability**: a new one gets ONE module in `src/lib/native/` (`shell.ts`, `push.ts`) with a web and a native implementation resolved at runtime, never a second component tree. Those modules import nothing from `@capacitor/core`: they read `window.Capacitor`, which the bridge injects at document start, because a native dependency in this bundle would be paid for on every page load in every browser.
- **A behaviour that differs by platform is decided at the chokepoint the flows already share**, never per flow (ADR-246): eight OAuth departures go through `navigateToAuthorizationUrl`, so that is where « leave for the system browser » lives; sign-in briefly had its own copy, and removing it deleted code. `lib/api-client.ts` adds `X-LIA-Native` on every request in a shell for the same reason: scoping it to a list of OAuth paths would be an allowlist to keep in step with every new connector.
- **Any change to `src/lib/csp.ts` is re-measured on both engines**: `task mobile:probe:{android,ios}` imports `buildAppCsp`/`resolveCoepMode` from that very module, so the probe follows policy automatically, but only if someone runs it. The Capacitor bridge survives the strict CSP today because it is injected out of band and its bundled JS contains no `eval`; a directive change is exactly what could break that silently.
