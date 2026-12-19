# `apps/mobile` — the native shells

One published app per store, a **client for a self-hosted LIA server**: it asks
for the server address at first launch and renders that server's web app in a
native WebView. Not a build dedicated to one instance — that would demand an
Apple developer account from every self-hoster.

Full context, measurements and store procedures:
[GUIDE_MOBILE_ANDROID.md](../../docs/guides/GUIDE_MOBILE_ANDROID.md) ·
[GUIDE_MOBILE_IOS.md](../../docs/guides/GUIDE_MOBILE_IOS.md).

```bash
task mobile:test               # Node-only preparation and build contracts
task mobile:prepare:android    # regenerate android/ and lay our sources on top
task mobile:build:android      # → app-debug.apk
task mobile:build:ios          # macOS only; compilation is the Swift's only check
```

## What is versioned, and what is not

`android/` and `ios/` are **generated and gitignored**. `cap add` writes
thousands of files nobody can review, they conflict on every Capacitor upgrade,
and `task deploy:prod` rsyncs the working tree — a generated Xcode project would
ship to the Raspberry Pi.

What *is* versioned is `native/`: the handful of files that are ours.

| File | Why it exists |
|---|---|
| `native/android/.../MainActivity.java` | Points the WebView at the stored server; routes deep links, notification taps and the back gesture; flushes cookies on pause |
| `native/android/.../ServerUrlStore.java` | Where the origin lives; refuses anything but HTTPS |
| `native/android/.../LiaShellPlugin.java` | The web layer's one door into the shell: `get`, `probe`, `set`, `forget`, `restart`, `openExternal`, `registerPush`, `shareImage` |
| `native/android/.../PushRegistrar.java` | Firebase initialised with the options the user's server publishes |
| `native/android/.../ShellLinkRules.java` | Pure decisions (which address leaves, a file's name, the page a notification opens), held by JVM tests |
| `native/android/.../ShellFiles.java`, `ShellChromeClient.java` | A file the server sends, and a window a link asks for |
| `native/android/.../World*.java` | Sharing a World photo: bounded input, private cache, dedicated provider |
| `native/android/.../AndroidManifest.xml` | Permissions, the `lia://` hosts, the notification tap's action, the providers |
| `native/ios/.../MainViewController.swift` | Same jobs as `MainActivity`, plus registering the plugin |
| `native/ios/.../ServerUrlStore.swift`, `LiaShellPlugin.swift`, `PushRegistrar.swift`, `WorldImageShare.swift` | The iOS halves |
| `native/ios/.../CapacitorView.swift` | Hosts our view controller in Capacitor 9's SwiftUI app — what the 8.x template's storyboard did |
| `native/ios/.../Info.plist` | The template's, plus the usage descriptions and the `lia://` scheme |
| `www/index.html` | The setup screen |
| `www/offline.html` | What a failed navigation shows |

`scripts/prepare.mjs` regenerates, overlays, and — because an overlay hides
whatever it replaces — **reports when upstream changes a file we shadow**.
`native/upstream-baseline.json` holds those hashes; a Capacitor upgrade that
touches `MainActivity.java` or `CapacitorView.swift` says so instead of being silently
overridden for years. Fold the new template into `native/`, then re-run with
`--accept-drift`.

Preparation also owns the generated build configuration. On iOS it creates a
shared `App` scheme using the generated target's UUID, with parallel dependency
builds. A conflicting existing scheme stops preparation for review. The
simulator build uses that scheme, a generic iOS Simulator destination and
`ONLY_ACTIVE_ARCH=NO`; its signing flags remain disabled.

On Android, preparation changes no repository: Capacitor 9 wires no `flatDir`
and no Cordova module while no Cordova plugin exists (`cap add` still extracts
an unused Cordova directory that no settings file includes). It refuses a
Cordova plugin, a Cordova module wired into the settings, a `flatDir` in a
Gradle file the build evaluates, and any local JAR/AAR artifact — each stops
preparation for review. It declares the Firebase dependencies the push needs.
Edit the preparation sources, not the generated projects.

## Why the setup screen is HTML

It could have been an Android layout and a SwiftUI view. It is one bundled page
instead, so its wording, its **six languages**, its dark mode and its
accessibility live where the rest of the product's do — written once, not twice.
The setup screen needs four native calls: `get`, `probe`, `set`, `restart`.

The i18n is inline, exactly like
[`apps/web/public/offline.html`](../web/public/offline.html): this screen runs
before any server is known, so there is no app bundle to ask.

## Why the address is checked natively

The screen is served from the shell's own local origin, so calling the server
from JavaScript is a cross-origin request — and the API's `CORS_ORIGINS` names
the web app, never a shell. A JS check would have reported **every correctly
configured server** as unreachable. `LiaShell.probe` asks from the native
side, where CORS does not exist.

## What the native layer adds to a tap and a back gesture

A tapped notification opens the page its push names: Firebase builds the tap's
intent from the push's `click_action` (`OPEN_CHAT`), the manifest declares that
action, and `MainActivity` opens the push's `url` under the service worker's own
rule — a dashboard page of the stored server, the chat otherwise. Until
2026-12-18 no activity declared the action, and a tap opened nothing at all;
`apps/api/tests/unit/test_mobile_notification_action_guard.py` now holds the
server's `click_action` to the manifest.

The back gesture walks the page's history before leaving the app. Capacitor
handles no back gesture without its `App` plugin, which this shell does not
ship, so every back used to leave the app. The offline screen is the
exception: going back there would replay the failed navigation, so it leaves.


## Why push works differently on each platform

The two platforms do not have the same problem, so they do not get the same
answer (ADR-246).

**Android** initialises Firebase at runtime with options the user's own server
publishes — `PushRegistrar.java`. There is deliberately **no**
`google-services.json` in this repository: shipping one would tie every install
to a single Firebase project, the publisher's, and route every self-hoster's
notifications through it. Capacitor's generated `build.gradle` already applies
the `google-services` plugin only when that file exists, so leaving it out is the
supported path rather than a workaround.

**iOS cannot do the same.** APNs authenticates against the Apple Developer team
that owns the bundle identifier, and a `.p8` key covers every app in that team —
so a self-hosted server can never notify the published app, and the key can never
be distributed. `PushRegistrar.swift` registers with APNs natively and exchanges
the device token for an opaque handle at a **wake relay**. No Firebase SDK is
embedded on iOS at all.

Both registrations happen **natively**, and that is not an implementation
detail: the page runs on the user's own server origin, so calling a relay from
JavaScript is cross-origin, and a relay serving every self-hosted server cannot
enumerate their origins in a CORS policy. Same reasoning as the address check
above.

## Why there are two bundled pages

`www/index.html` is the setup screen, shown before any server is known.
`www/offline.html` is what Capacitor loads when a navigation to the server fails
(`server.errorPath`) — load-bearing on iOS, which has no service worker and would
otherwise show WebKit's own error page inside the app.

Both carry their own inline translations for all six languages, because neither
has an app bundle to ask. `apps/api/tests/unit/test_mobile_shell_pages_guard.py`
holds that parity: they are the only user-facing text in the repository the i18n
gate cannot see, since it compares locale files and these have none.

The offline screen offers a way to **forget** the stored server, not only a
retry. An address mistyped on first launch otherwise produces that screen on
every launch forever, with reinstalling as the only remedy.

## Verification

`task mobile:test` runs the native preparation and build contracts with Node's
built-in test runner and temporary fixtures. It checks shared-scheme ownership,
Gradle repository guards and simulator arguments without an Android SDK or Mac.

Android is verified end to end on an emulator; iOS compilation runs on
GitHub-hosted macOS runners (`mobile-shell.yml`). There is no Swift test harness.
The revised simulator build configuration still awaits qualification on Xcode
26.6 through a fresh MobileShell run. Its AppIntents extraction opt-out and the
limits of that internal setting are documented in the
[iOS build section](../../docs/guides/GUIDE_MOBILE_IOS.md#6-building-and-signing).

Platform behaviour itself — what a WebView can and cannot do under LIA's real
production headers — is measured separately by
[`scripts/mobile-probe/`](../../scripts/mobile-probe/README.md).
