# Guide: the Android app — build, configure, ship, operate

> **Audience:** whoever builds and maintains LIA's Android client.
> **Scope:** what the app is, every setting it needs, how it is published and
> updated, what recurs every year, and the platform behaviours that were
> **measured** rather than assumed.
>
> **Status (2026-12-19).** Authored shell sources and regeneration/build tasks
> exist in `apps/mobile/`. Historical sections marked *(planned)* retain their
> release-design scope; source or preparation success is not proof of store
> publication or physical-device behavior. The World sharing qualification below
> states which checks ran and which still require platform hosts and devices.
>
> iOS counterpart: [GUIDE_MOBILE_IOS.md](./GUIDE_MOBILE_IOS.md).

---

## 1. What the app is — and what it is not

It is **a client for a self-hosted LIA server**, in the sense Home Assistant,
Nextcloud and Jellyfin are: **one app published once**, which asks for the
server URL at first launch. It is not a build dedicated to one instance, and it
is not a second frontend.

- **One source of truth.** The UI is `apps/web`, served by the user's own LIA
  server. The app renders it in a native WebView and adds what the web cannot do.
- **The WebView loads the REMOTE origin.** This is not a preference: the API
  accepts nothing but its session cookie
  ([apps/api/src/core/session_dependencies.py](../../apps/api/src/core/session_dependencies.py)),
  so the page must run on the same origin the browser would use. A locally
  bundled build would lose the session entirely.
- **A LIA release ships nothing to the store.** Deploying the server updates all
  surfaces at once. An app submission is needed only when the *native* layer
  changes — see [§8](#8-maintenance-what-actually-recurs).

### The decision, and its price

`WKAppBoundDomains` on iOS would restore Service Workers there, but it is a
static list frozen at build time and therefore incompatible with a server URL
typed by the user. **One published app wins over a Service Worker on iOS** —
otherwise every self-hoster would need their own Apple developer account. Android
is unaffected: Service Workers work here unconditionally (measured).

---

## 2. What is measured on this engine

Android 17 / WebView 145 with Capacitor 9.2.0 (2026-12-19), and Android 16 /
WebView 133 with Capacitor 8.7.1 (2026-12-18), on emulators, under LIA's **real
production headers** — the probe imports them from
[apps/web/src/lib/csp.ts](../../apps/web/src/lib/csp.ts) rather than copying them.

| Behaviour | Result |
|---|---|
| Capacitor bridge under the strict CSP (no `unsafe-eval`) | **works** — injected out of band, and its bundled JS contains no `eval` |
| httpOnly session cookie readable from JavaScript | **no** — the BFF contract holds |
| `credentials:'include'` carries the session cookie | **yes** |
| Cross-origin credentialed call to a separate API origin | **yes** |
| Server-Sent Events | **yes** — the chat rail works |
| Service Worker (offline shell, ADR-146) | **yes**, scope `/` |
| Notifications / Push API | **absent** → push must be native |
| `crossOriginIsolated` / `SharedArrayBuffer` | **absent**, even under COEP `require-corp` — no longer a loss: the wake word does not need them (ADR-329) |
| The wake word's engine (ONNX Runtime Web, single-threaded WASM in a module worker, ADR-329) | **yes** — measured 2026-12-18 on the emulator: `wake_runtime` ok (5 frames, 0.6 ms for one stage of one 80 ms chunk); the engine needs neither `SharedArrayBuffer` nor isolation. Not yet measured on a physical device |
| `getUserMedia`, `MediaRecorder`, geolocation | **yes** — the API exists; an actual capture also needs `RECORD_AUDIO` + `MODIFY_AUDIO_SETTINGS` in the manifest overlay (`apps/mobile/native/android/…/AndroidManifest.xml`), which Capacitor checks before granting the WebView's `AUDIO_CAPTURE` request. The bench only measures presence. |
| `getUserMedia({ video })` — the camera a live session may show a model that sees (ADR-299 amendment 2026-12-04) | **declared, measured on the emulator** — on 2026-12-18 the real debug shell, with `CAMERA` and `RECORD_AUDIO` held, answered `getUserMedia({ video })` and `({ audio })` with live tracks; not yet measured on a physical device. The overlay declares `CAMERA` (Capacitor grants a WebView's `VIDEO_CAPTURE` request only then) with `android.hardware.camera` not required. Its cost, accepted: a file input's photo, which went to the camera app with no prompt while `CAMERA` was undeclared, now asks for the permission first — Android refuses that intent to an app that declares the permission without holding it. Reaches users with the next store release. |
| Outbound WebSocket to the live provider under the production `connect-src` (ADR-299) | **leaves the page** — measured 2026-12-18: `external_websocket` = `error`, the provider refusing a handshake without a credential, which is the expected answer; `blocked:*` would mean the policy or the engine refused the socket before it left the page |
| A WebRTC offer with a data channel (the GPT-Live wire, ADR-300) and an AudioWorklet module from a `blob:` URL (the live PCM player) under the production CSP | `task mobile:probe:*` reports `webrtc_offer` (`offer` expected) and `audio_worklet_blob` (`loaded` expected) — **measured on Android 2026-09-19: `offer` and `loaded`** |
| A WebRTC session to GPT-Live (ADR-300): `getUserMedia` handed to a peer connection, the `oai-events` data channel, remote audio on a track | **to measure** — no CSP directive governs a peer connection, so the policy is not the question; the WebView's WebRTC support and the microphone permission plumbing are. Measured on desktop Chromium only |

Two consequences worth stating plainly:

- **Push is native, and it stays yours** (ADR-246, delivered). The Push API
  does not exist in a WebView on either platform, so the shell asks Firebase
  directly. What matters is *which* Firebase: the app initialises it **at
  runtime** with options your own server publishes, so notifications come from
  the Firebase project **you** own. Nothing passes through the app's publisher
  — unlike iOS, which has no such option (see the iOS guide).
- **The wake word no longer depends on isolation** (ADR-329). The previous
  engine required cross-origin isolation, which the WebView never grants — even
  under `require-corp`, measured twice — so the shell fell back to tap-to-speak.
  The current engine runs single-threaded WebAssembly in a worker and needs no
  shared memory; the probe's `wake_runtime` measured it running in this
  WebView on the emulator (2026-12-18), not yet on a physical device. A live session asleep
  hears its phrase only while the page is visible.

Re-measure at any time:

```bash
task mobile:probe:android          # needs a booted emulator or device
```

Two limits of the WebView, measured on Android 16 with Capacitor 8.5.3 (2026-11-04), reached the
Tools section. The shell lifts both (`ShellFiles`, `ShellChromeClient`, `ShellLinkRules`), measured
again on the real debug APK against a stand-in server on 2026-11-05; a shell already installed keeps
them until its store update, and says so through `capabilities` (`serverFiles`, `frameLinks`):

- **A download landed nowhere.** A same-origin `Content-Disposition: attachment` was answered and
  dropped: no file in `Download`, no error, because neither Capacitor nor the shell set a
  `DownloadListener`. On another origin (production's API) Capacitor handed the address to the system
  browser, which holds no session. Now the file reaches the download manager with the cookie of the
  host that set it, the API on a sibling host stays in the WebView, and an `UTF-8` name keeps its
  accents. Before Android 10 it lands in the app's own folder, reached from its notification. A
  `blob:` download (a file the page built itself) still lands nowhere.
- **A link in a sandboxed frame opened nothing with `target="_blank"`**: the frame of a mail's
  original layout. `_self` navigates the frame itself, Capacitor's interception does not see it, so
  it is no way out. Now it reaches `onCreateWindow` and the system browser. Only a gesture of the
  person opens a window, and only `http`, `https` and `mailto` leave: an unasked `window.open`
  started nothing.

The download manager trusts the system store alone, so a bench needs its authority there, in a
throwaway emulator: the APK stays the one that ships.

The engine probe measures what the WebView can do; a second bench holds the
REAL shell to its own guarantees — setup screen, HTTPS refusal, the offline
screen on an unreachable server, deep-link routing and refusal, the "forget"
escape hatch, the back gesture and notification taps — by driving the debug build over the WebView devtools
socket, serverless by design (`scripts/mobile-probe/README.md`, shell bench
section, including the two live defects its first runs caught):

```bash
task mobile:verify:android         # builds the debug APK, drives the real app
```

---

## 3. Prerequisites

| Tool | Why | Note |
|---|---|---|
| JDK 21 | Gradle toolchain | Android Studio ships one under `jbr/` |
| Android SDK, platform-tools | build + `adb` | |
| Platform for the target API | compile SDK | API 37 = Android 17 (`platforms/android-37.0`) |
| Android command-line tools | installing platforms and emulator images | `cmdline-tools/latest`; since version 24, `sdkmanager` hands over to the Android CLI (`android sdk …`, metrics off with `--no-metrics`) |
| An emulator image or a device | measurement and manual testing | x86_64 on a PC; the ARM images will not boot |
| Google Play Console account | publishing | one-off 25 USD |

The measurement harness needs `ANDROID_HOME` (or `ANDROID_SDK_ROOT`) set; it
writes `local.properties` itself, with forward slashes — a backslash-escaped
Windows path makes Gradle fail with an opaque "syntax of the file name … is
incorrect" during dependency resolution.

---

## 4. Creating the project

The native project is **generated and gitignored**. Committing an Android project
would add thousands of unreviewable files and freeze the very thing that must be
re-measured; worse, `task deploy:prod` rsyncs the working tree — untracked files
included — so a stray build could reach production.

```bash
task mobile:prepare:android
```

[`prepare.mjs`](../../apps/mobile/scripts/prepare.mjs) owns generation, native
overlays and generated Gradle adjustments. Since Capacitor 9 it changes no
repository: the template wires no `flatDir` and no Cordova module while no
Cordova plugin exists (`cap add` still extracts a `capacitor-cordova-android-plugins`
directory, `flatDir` included, that no settings file includes — Gradle never
evaluates it). Preparation refuses what would bring a local repository back: a
Cordova plugin, the Cordova module wired into `settings.gradle` or
`capacitor.settings.gradle`, a `flatDir` in a Gradle file the build evaluates,
and any file in `android/app/libs` but a `.gitkeep` (the app module compiles
`fileTree(include: ['*.jar'], dir: 'libs')`). It writes nothing to check this.
Change the preparation sources, not the generated Gradle files.

Run `task mobile:test` for the Node-based preparation and build contracts,
including these refusal paths; it needs no Android SDK. Native compilation
remains a separate check through `task mobile:build:android`.

Two Capacitor plugins **must stay disabled**, and their defaults already are
(`pluginConfig.getBoolean("enabled", false)`):

- **`CapacitorHttp`** replaces `window.fetch` and `window.XMLHttpRequest` for the
  whole application. Enabling it would change cookie handling, streaming and
  cancellation semantics on every LIA API call.
- **`CapacitorCookies`** replaces `document.cookie`. It does not leak the
  httpOnly cookie on Android (the getter returns the original descriptor), but it
  moves cookie handling out of the browser for no benefit here.

A test asserts both stay off.

The shell also **allows no Android backup** (`android:allowBackup="false"`, v6.2.0): the WebView's
data holds the session cookie, and a restored copy would carry it to another device. After a
reinstall, the person types the server address again and signs in. On Android 12 and later this
stops cloud backups, not the device-to-device transfer of a new phone's setup, which would need
`dataExtractionRules` proven on a device first.

---

## 5. Configuration

### The server URL is chosen at runtime — delivered

`BridgeActivity.load()` calls `bridgeBuilder.setConfig(config).create()` and
`config` is a **protected** field, so `MainActivity` builds one from the stored
value before delegating:

```java
// apps/mobile/native/android/.../MainActivity.java
CapConfig declared = CapConfig.loadDefault(this);
this.config = new CapConfig.Builder(this)
        .setServerUrl(serverUrl)
        .setErrorPath(OFFLINE_ERROR_PATH)
        .setLoggingEnabled(declared.isLoggingEnabled())
        .setInitialFocus(declared.isInitialFocus())
        .create();
super.load();
```

The Builder starts from nothing: it does not read `capacitor.config.json`, so
every `server.*` value the file declares is carried by hand (`errorPath` was
lost that way once, and the offline screen with it). Its own defaults differ from
the file's too, read in Capacitor 8.7.1 and 9.2.0: it logs every plugin call
WITH its data in release builds (an OAuth address, a push configuration, a photo
in base64), and leaves the WebView unfocused. Both are read from the parsed file
(`CapConfig.loadDefault`), which resolves them the way the unconfigured state
does. `apps/api/tests/unit/test_mobile_shell_pages_guard.py` holds all three.

`ServerUrlStore.normalise` refuses anything that is not a usable HTTPS origin,
and the setup screen additionally **probes** the address natively before storing
it (`LiaShell.probe`). Both matter: a typo saved silently produces an app that
never loads.

Two escape hatches exist for when it happens anyway. The offline screen
(below) offers "use a different server", which calls `LiaShell.forget` and sends
the next launch back to setup. Without it, reinstalling is the only remedy.


### Push notifications — your Firebase project, not the publisher's

Delivered in ADR-246. The app carries **no** `google-services.json`: it
initialises Firebase at runtime with options your server publishes, so
notifications originate from the Firebase project **you** own.

Set these three on your server (they are not secrets — every Android build
ships them inside its APK; find them in your project's `google-services.json`):

```bash
FIREBASE_ANDROID_APP_ID=1:123456789:android:abcdef   # mobilesdk_app_id, NOT the package name
FIREBASE_API_KEY=AIza...                             # current_key of the Android client
FIREBASE_SENDER_ID=123456789                         # project_number
FIREBASE_PROJECT_ID=your-project                     # already existed
```

Register `com.lia.assistant` as an Android app in that Firebase project, and
keep `FIREBASE_CREDENTIALS_PATH` pointing at the same project's service account
— the client options and the sending credentials must name **one** project.

**All four, or none.** Firebase refuses to initialise on a partial set, so
`GET /notifications/push-config` publishes `android: null` unless every value is
present, and the shell then tells the user push is unavailable rather than
registering a token nothing will ever send to.

Android 13+ makes notifications a runtime permission. The shell asks
(`POST_NOTIFICATIONS`), and a refusal is reported as a refusal — distinct from
"this server has no push configured", because the two send the user to different
places.

### The offline screen

`server.errorPath` in `capacitor.config.json` points at a bundled
`www/offline.html`, which Capacitor loads when a main-frame navigation fails.
Android *does* run the ADR-146 service worker, so this is belt and braces here —
it is load-bearing on iOS, which has no service worker at all.

It offers a retry that **rebuilds the bridge** (reloading would reload the local
page) and a way to forget the stored server.

### The launcher icon is ours, in every form Android asks for

Until 2026-09 the APK shipped **Capacitor's own logo** — the overlay simply had
no icon, so the template's placeholder survived all the way to a device. What is
there now is the PWA icon (`apps/web/public/icon-512.png`) rebuilt as layers, so
the app on the home screen is the one users already know from the web:

| Resource | Why it exists |
|---|---|
| `mipmap-anydpi-v26/ic_launcher{,_round}.xml` | The adaptive declaration: background, foreground, monochrome |
| `drawable/ic_launcher_background.xml` | The brand gradient, `#2C4BDB → #6D3DEA`, measured out of the source rather than picked again |
| `mipmap-*/ic_launcher_foreground.png` | The white disc, at 62.5 % of the 108dp canvas — its own share in the source, and inside the 66dp safe zone |
| `mipmap-*/ic_launcher_monochrome.png` | Android 13 themed icons: a solid disc with the wordmark knocked out, because the system paints the opaque pixels |
| `mipmap-*/ic_launcher{,_round}.png` | Pre-Oreo devices, which apply no mask |

Two layers rather than one raster is what lets the launcher's own mask shape the
icon — a superellipse on OneUI, a circle elsewhere — instead of framing it in a
white container. The legacy rasters carry the disc at **86 %** of the tile, not
the 62.5 % of the adaptive canvas: there the launcher crops to the central 72dp,
so the disc already fills 94 % of what is seen. Using one number for both would
show a visibly smaller mark depending on the Android version.

### Deployment constraint to document for users

On **iOS**, WebKit's ITP blocks cross-**site** cookies, so an instance whose API
lives on a different registrable domain cannot authenticate. Android permits it
(Capacitor turns on third-party cookies unconditionally), but a self-hoster
should still be told: **keep the API on the same site as the web app** —
`lia.example.com` and `lia-back.example.com`, not `lia-api.other-domain.net`.

### Android 17 (API 37) behaviour changes that reach this app

Since Capacitor 9 (2026-12-19) the shell targets API 37 — `minSdk` 26 (Android
8.0; Android 7.x devices are no longer served), `compileSdk` and `targetSdk` 37,
read on the built APK. From the
[official behaviour-changes page](https://developer.android.com/about/versions/17/behavior-changes-17)
for apps targeting it:

- **Certificate Transparency is enabled by default.** Certificates from public
  CAs (Let's Encrypt included) are logged. A private or internal CA was never an
  option for this shell anyway: it declares no network security configuration,
  so it trusts the system store alone, never a user-installed CA.
- **ECH is used for TLS connections**, tunable per domain through the
  `<domainEncryption>` element of the network security configuration.
- **The local network needs a runtime permission** — next section.

### A server on the local network: `ACCESS_LOCAL_NETWORK`

An app targeting API 37 starts blocked from every local network address, and
["traffic originating from Android Webviews … inherit[s] permission state from
the host app"](https://developer.android.com/privacy-and-security/local-network-permission):
a LIA served on the person's own network would never load. Measured on the
Android 17 emulator (2026-12-19) against a stand-in HTTPS server the emulator
reaches as `10.0.2.2`: without the permission a WebView `fetch` hung with no
connection reaching the server; granted, the TCP connection and the TLS
handshake reached it at once.

The manifest declares `ACCESS_LOCAL_NETWORK`, and it is asked for only when the
configured server's address is local (`LocalNetworkAccess`,
`ShellLinkRules.isLocalNetworkAddress`: the private IPv4 ranges, link-local,
100.64.0.0/10, IPv6 unique-local and link-local, or a `.local` name — the
platform's page lists no ranges, so these are the ones a self-hosted server is
found on):

- **at setup**, by `LiaShell.probe`, before it connects. The probe runs whatever
  the answer, and names a refusal only when the connection then fails
  (`reason: "local_network_denied"`, which the setup screen explains in six
  languages). Measured: prompt shown; refused, the probe answered
  `local_network_denied` after its connect timeout;
- **at launch**, by `MainActivity`, for a server stored before the shell
  targeted API 37 (`INTERNET` granted the access implicitly then) or after a
  revocation. Measured: the prompt is shown over the app; granted, the activity
  is rebuilt and the server retried.

A server reached on a public address (a domain behind a tunnel, a public IP) is
not affected.

---

## 6. Building and signing *(planned)*

```bash
./gradlew assembleDebug        # local testing
./gradlew bundleRelease        # the AAB Play Console expects
```

Signing keys belong in the CI secret store, never in the repository. Losing the
upload key means losing the ability to update the listing — enrol in Play App
Signing so Google holds the app signing key and the upload key stays replaceable.

---

## 7. Distribution

> Le pas-à-pas complet de la publication — comptes, signature, clé APNs,
> formulaires des consoles, risque de review et mises à jour — vit dans
> [GUIDE_MOBILE_PUBLICATION.md](GUIDE_MOBILE_PUBLICATION.md).

**Play Store** is the primary channel: one listing, every self-hoster. Review is
substantially more permissive than Apple's, and a client for a self-hosted server
is a long-established category.

**Direct APK** remains available and costs nothing extra — the same artifact,
downloadable from a release. Useful for users who avoid stores, and for testing.
Android does not expire sideloaded builds, unlike TestFlight on iOS.

---

## 8. Maintenance: what actually recurs

The shell's version is **decoupled from LIA's**. Do not add it to
`scripts/release/version_surfaces.py`: that would tie it to the LIA version and
force a store submission on every release, which is exactly what this
architecture avoids.

| Recurrence | Task |
|---|---|
| Every LIA release | **nothing** — the server serves the new UI |
| 2–4× a year | Submit an update when the native layer changes |
| Yearly | Play Store `targetSdk` deadline |
| Yearly-ish | Capacitor major upgrade → re-run the probe on both engines |
| On any CSP/COEP change | Re-run the probe — it imports the real builders |

---

## 9. Traps measured on this platform

### The cookie flush window

**Android WebView writes its cookie store to disk on a ~30 s timer, and Capacitor
calls `CookieManager.flush()` nowhere in its lifecycle** — the only flush lives
inside the disabled `CapacitorCookies` plugin. Measured: a restart 28 s after the
session cookie was set **loses it**; the same restart at 60 s keeps it.

A user who signs in and leaves the app within that window is signed out — the
most likely moment for someone to background an app. **The shell calls
`CookieManager.getInstance().flush()` on pause** (`MainActivity.onPause`).
Reproduce the hazard on demand:

```bash
task mobile:probe:android -- --settle 25000
```



### Every OAuth departure leaves for the system browser, not only sign-in

Google refuses OAuth from an embedded webview (`disallowed_useragent`), and that
applies to the ten connectors and to MCP servers exactly as it does to sign-in.
All of them go through `navigateToAuthorizationUrl` in the web app, which is
where the decision is made — once (ADR-246).

The return trip is a `lia://` deep link whose HOST names the flow:

| Host | Where the shell puts the user |
|---|---|
| `auth-callback` | `/native-auth` — spends the sign-in handoff code |
| `connector-callback` | `/dashboard/settings` |
| `mcp-callback` | `/dashboard/settings` |

The paths are fixed in the shell, never carried in the link: a deep link that
named its own destination would let whoever claims the custom scheme choose
where the WebView goes next.

Adding a fourth flow means adding its host in **three** places — the server's
`NativeDeepLinkHost`, both shells' maps, and (on Android) the manifest's
intent-filter. `apps/api/tests/unit/test_mobile_deep_link_hosts_guard.py`
compares all four declarations, because the failure is otherwise silent: the
user comes back from the browser to a screen that never changes.

### The offline screen also catches HTTP errors, not only network failures

Capacitor's `errorPath` redirects on `onReceivedError` **and**
`onReceivedHttpError` for the main frame. A server answering 404 to a
main-frame navigation therefore shows "your LIA is unreachable", which is a
misleading diagnosis.

In practice the shell only navigates to routes that exist — the server root and
`/native-auth`. The one way to reach this is a **shell newer than its server**:
tapping a sign-in deep link against a server that predates that route. It was
observed exactly once, during lot 2b, when production answered 404 to
`/native-auth` because the route lived only in the branch.

Capacitor offers no granularity here, and the alternative is worse: without
`errorPath`, a genuine network failure shows the engine's own error page inside
the app. The trade is deliberate — recorded so the next person does not
rediscover it as a bug.

### OAuth cannot run inside the WebView

Google refuses OAuth from embedded webviews (`disallowed_useragent`, enforced
since 2023-07-24) — `android.webkit.WebView` explicitly. This breaks Google
sign-in **and every connector**.

**The API side is implemented.** `GET /auth/google/login?native_challenge=…`
stores the challenge in the flow's server-side state; the callback returns
`lia://auth-callback?code=…` instead of setting a browser session; and
`POST /auth/native/callback` exchanges that code plus the verifier for the
session cookie — in the WebView's own jar. See
[apps/api/src/domains/auth/native_handoff.py](../../apps/api/src/domains/auth/native_handoff.py).

**The shell side is implemented too.** `LiaShell.openExternal` hands the
authorization address to the system browser (an `ACTION_VIEW` intent, not a
Custom Tab), the manifest registers the `lia://` hosts, the web layer draws the
verifier and keeps it (`apps/web/src/lib/native/shell.ts`), and `MainActivity`
puts the WebView on the page the deep link names — on a cold start too, when
the system browser reclaimed the shell during the sign-in.

**Connectors need none of this.** Their callbacks are stateless — the user id
travels in the server-side OAuth state — so they already succeed without a
cookie. They only need the return trip.

### A tapped notification opened nothing

Firebase builds the intent of a tapped notification from the push's
`click_action` — `new Intent("OPEN_CHAT")`, restricted to this package
(`CommonNotificationBuilder.createTargetIntent`) — and copies the push's data
into its extras. Until 2026-12-18 no activity declared that action: the tap
resolved to nothing (`unable to resolve Intent { act=OPEN_CHAT … }`, measured on
the merged manifest) and the notification simply disappeared.

The manifest overlay now declares `OPEN_CHAT`, and `MainActivity` opens the
push's `url` under the service worker's rule (`ShellLinkRules.notificationPath`):
a dashboard page of the stored server, the chat otherwise — never another host.
The tap's intent is consumed like a deep link's, because `recreate()` replays
the launch intent. `apps/api/tests/unit/test_mobile_notification_action_guard.py`
holds every `click_action` the server writes to the manifest, and the shell bench
fires the tap warm, cold, and with a foreign address.

The presentation is still Firebase's defaults: the push names a `reminders`
channel the shell never creates, so notifications land in Firebase's
« Miscellaneous » channel, and no small icon is declared.

### Back left the app

Capacitor handles no back gesture without its `App` plugin, which this shell
does not ship (no `OnBackPressedCallback` anywhere in its core): every back left
the app, whatever page the person was on. `MainActivity` now walks the WebView's
history first (`WebView.goBack()`), and leaves the way the platform would at its
start. The offline screen leaves at once — going back there would replay the
failed navigation — and `/native-auth` replaces its own history entry, so a code
already spent is never stepped back onto.

Measuring it has a trap: Chromium skips, on back, the history entries a page
added before any user activation (the history manipulation intervention). A
`pushState` driven over devtools with no click before it creates entries no back
reaches; the bench presses the page first.

### The notification switch stayed off on an enrolled phone

Measured 2026-12-19 on a phone: the shell had registered its FCM token (the
server listed the device, active), yet the settings switch showed notifications
off. A WebView has no `Notification`, so the page had no permission to read: in a
shell `useFCMToken` answered `default` until an enrolment in the SAME hook
instance said otherwise — and the enrolment dialog is another instance than the
settings screen. In a shell the device list was not even read on mount, since
that read waited for a `granted` that never came.

`LiaShell.get()` now states the permission in the page's own vocabulary,
`permissions.notifications`: Android answers `granted` when
`NotificationManagerCompat.areNotificationsEnabled()`, `default` otherwise
(`registerPush` can still ask, and says `permission_denied` when Android
refuses); iOS answers from `UNUserNotificationCenter`, `denied` included, since
iOS never asks twice (written, not compiled here: the macOS CI compiles it). The
hook asks on every refresh, in each instance, and reads the device list once
mounted. A shell older than this states nothing: the page then reads `granted`
when an active device of the platform is registered — the fact the settings
screen already reads as « this device ».

The repair is the page's: once deployed, an enrolled device shows enrolled with
any shell. An updated shell makes the answer exact, notifications switched off in
Android's settings included. The shell bench reads the permission granted, then
withdrawn (`pm revoke android.permission.POST_NOTIFICATIONS`).

### Location stayed inactive although a position was obtained

Measured 2026-12-19 on a phone: location permission granted, a position obtained
at 15 m, and the page's `navigator.permissions.query({name: 'geolocation'})` still
answered `prompt` — so the location setting read « inactive », and the position
was never refreshed at launch or on return, both of which wait for `granted`.
Capacitor's `BridgeWebChromeClient` answers the WebView's geolocation prompt with
`callback.invoke(origin, true, false)`: allowed, never RETAINED, and the WebView's
Permissions API answers `granted` only for an origin it kept a grant for.

`ShellChromeClient` keeps the grant Capacitor gives (`retain` = `allow`; a
refusal is never kept), and `MainActivity` aligns the WebView's grants with the
app's Android permission after the load and on every resume: the stored server's
origin is allowed while a location permission is held — a permission granted by
an older shell, or in Android's settings while LIA was away, reads `granted` at
once — and every kept grant is cleared when none is held. Without that clearing a
kept grant outlives the permission: measured `granted` read and the position
refused (`POSITION_UNAVAILABLE`) after `pm revoke`.

Measured on the Android 17 emulator against a real server's sign-in page: held
and never asked → `granted`; revoked (Android kills the process) and restarted →
`prompt`; granted again in the background, then back in the same process →
`granted`. The shell bench holds the kept grant, its survival across a restart
and its clearing on the setup screen; it has no server, so no page of the
configured origin ever loads there. iOS is not measured.

### Emulator images

The ARM system images will not boot on an x86_64 host ("CPU Architecture 'arm' is
not supported by the QEMU2 emulator"). Install `system-images;android-NN;google_apis;x86_64`.

---

## 10. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Page never loads | Server URL wrong, unreachable, or plain HTTP | Validate at entry; require HTTPS |
| Signed out on every launch | Cookie flush window | The native `flush()` on pause |
| Google sign-in shows `disallowed_useragent` | OAuth attempted inside the WebView | System browser + deep link + session handoff |
| TLS refused on API 37 | Certificate not CT-logged | Use a publicly-trusted, CT-logged certificate |
| Voice mode has no wake word | No model for the interface language, or the engine failed to load (`wake_runtime`) | The badge offers tap-to-speak; check the language and the probe's `wake_runtime` |
| No push | Web push does not exist in a WebView | Native FCM, `device_type='android'` |
| A server on the local network never loads | Android 17 blocks the local network until `ACCESS_LOCAL_NETWORK` is granted | Allow it when asked, or in the app's settings (Nearby devices) |
| Tapping a notification does nothing | A shell older than 2026-12-18: no activity declared `OPEN_CHAT` | Update the app |
| Back closes the app from any page | A shell older than 2026-12-18: no back handling | Update the app |
| The notification switch stays off on an enrolled phone | A web app older than 2026-12-19 cannot read a shell's permission | Deploy the web app; an updated app states its permission instead of letting the page infer it |
| Location reads « inactive » although a position was obtained | A shell older than 2026-12-19: Capacitor never keeps the WebView's grant | Update the app |

---

## 11. Related

- [scripts/mobile-probe/README.md](../../scripts/mobile-probe/README.md) — the measurement harness and its evidence
- [GUIDE_MOBILE_IOS.md](./GUIDE_MOBILE_IOS.md) — the iOS counterpart and its different trade-offs
- [GUIDE_FCM_PUSH_NOTIFICATIONS.md](./GUIDE_FCM_PUSH_NOTIFICATIONS.md) — the existing push path this app reuses
- [ADR-146](../architecture/ADR-146-Offline-PWA.md) — the offline shell the Service Worker provides
- [ADR-210](../architecture/ADR-210-Un-Intent-Consomme-Ne-Se-Rejoue-Pas.md) — deep-link intents, which notifications reuse

## World photo sharing

The authored `LiaShell.shareImage` receives only an already-previewed bounded JPEG.
Its positive capability is returned by `get`; older binaries retain the browser
preview/download path. The dedicated `.worldshare` provider exposes only the
private World photo cache with temporary read access. It preserves the existing
camera/upload provider and adds no storage permission. Input and cache guards
are exercised by authored JVM tests, now run by `mobile:build:android` before
packaging. See [World qualification](../superpowers/qualification/2026-10-27-world-interactions-and-play.md)
for actual commands, the installed-tool override used locally and physical-device
checks still required. A chooser result means offered, never published.
