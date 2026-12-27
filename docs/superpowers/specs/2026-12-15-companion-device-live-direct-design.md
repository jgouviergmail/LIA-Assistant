# LIA Companion: a device holds a Live direct session with its key — design

- Date: 2026-12-15
- Status: approach C approved by the owner on 2026-12-15, with one amendment written into
  section 5: a settings section of its own, « External access (Audio Direct) », whose key opens
  the door, with no level and no option — « everything happens as if LIA itself held the Live
  direct session ». Nothing is built.
- Scope: one LIA evolution (a key-authenticated door on the Live direct session) and one new
  sub-project (the firmware of an ESP32-S3 companion device).

## 1. Intent

A small ESP32-S3 device with a 1.8-inch AMOLED screen becomes the body of LIA: two white eyes on
black, always moving, reacting to touch, motion, speech, waiting and idleness. A button switches a
listening mode on and off. While it listens, the person talks with LIA exactly as in a Live direct
session of the web app: the vendor's voice agent answers at once and reads the person's data
through LIA's read-only tools.

Why: a companion that feels alive on a desk, and a first reference device other LIA users can
build. The device has no other interface, so it must run for weeks without anyone touching it.

## 2. Goals, non-goals, anti-goals

Goals

- A Live direct session from the device behaves as one from the web app: same mandate, same
  personality, same tools, same registers, same end-of-session relay.
- All Live logic stays in LIA. The device is a thin client: audio, tool forwarding, transcript
  forwarding, eyes.
- The device holds one secret, its LIA key. The Fish Audio key and the agent stay in LIA.
- The eyes never freeze, whatever fails (Wi-Fi, LIA, vendor, a crashed session).
- Two user-editable files: one for settings and secrets, one for every constant.
- No regression on LIA: the new door is off by default and additive.

Non-goals (this version)

- Delegated Live sessions from a device (the plain-text door already serves requests that act).
- Providers other than Fish Audio on the device. The door is provider-neutral, the firmware is not.
- Standby and wake word, proactive speech, over-the-air updates, a second embedded application.
- Levels, options or any per-key setting on an Audio Direct key (owner decision, 2026-12-15).

Anti-goals

- A second implementation of any LIA rule on the device (tool list, prompt, authority, relay).
- A device session that can do more than a Live direct session of the web app.
- A firmware that needs a reflash to follow a change of LIA's tool catalogue.

## 3. Constraints, measured or read on 2026-12-15

Hardware (Waveshare docs, repository and BSP 2.0.3)

- The V2 board carries a CO5300 display driver and a CST820 touch controller; V1 carried SH8601
  and FT3168. The revision is detected at boot by an I2C probe (touch at 0x15 means V2, 0x38 V1);
  V2 needs a 16-pixel horizontal gap. One binary serves both.
- ESP32-S3R8: 8 MB PSRAM, 16 MB flash. Display 368 x 448 over QSPI (CS 12, CLK 11, D0-D3 4-7),
  brightness by panel command 0x51, update windows aligned on even coordinates.
- One I2C bus (SDA 15, SCL 14) shared by touch, QMI8658 IMU, PCF85063 RTC, AXP2101 PMU, ES8311
  codec and a TCA9554 expander (0x20): EXIO0 display reset, EXIO1 display power, EXIO2 touch
  reset, EXIO4 the PWR button (high when pressed), EXIO5 the PMU interrupt. Touch interrupt GPIO 21.
- Audio: ES8311 alone (I2S MCLK 16, BCLK 9, WS 45, DOUT 8, DIN 10, amplifier enable 46), powered
  by the PMU's ALDO1 rail. Its driver can return the DAC signal on the second record channel, a
  synchronous reference for echo cancellation.
- Buttons: BOOT on GPIO 0 (held at power-on it enters download mode); PWR through the expander and
  wired to the PMU, whose long press cuts power on battery.
- The display bus runs at 40 MHz on four lines: a full frame is 329,728 bytes, 16.5 ms of pure
  transfer. Sixty full frames per second are out of reach; partial updates are required.

Vendor (Fish Audio docs, `@fishaudio/agent-protocol` 1.1.0, LIA's measured notes)

- A session is created by `POST /v1/agent/sessions` and joined over LiveKit (WebRTC) only. Control
  messages travel as JSON data packets on topics `agent-event` and `client-event`
  (`client_tool.call`, `client_tool.result`, `user.activity`, `user.interrupt`, `user.hangup`,
  `client.audio_ready`, `session.ended`, `error`); transcripts as `lk.transcription` text streams.
- A blocking client tool waits at most 120 s. The agent hangs up on its own silence clock unless
  it receives `user.activity`.

Device SDK (`livekit/livekit` 0.3.12 from the Espressif registry)

- Targets ESP32-S3, needs ESP-IDF 5.4 or later, Opus both ways, data packets with topics, text
  streams, an echo-cancelling capture source. Declared « developer preview, not ready for
  production ».
- It does not decode participant attributes nor stream-header attributes
  (`protocol/protobufs/livekit_models.options`: `FT_IGNORE`). The agent's state
  (`lk.agent.state`), its readiness (`fish.agent.ready`) and the final flag of a transcription
  segment are therefore not available to the application.

LIA (code read)

- The Live service is driven by a `User`, not by a cookie: only the router's dependency
  (`get_current_active_session`) ties it to the browser (`domains/live/router.py`,
  `domains/live/service.py`).
- A direct session keeps the exchanges posted to `/turns` in its Redis record and relays them at
  the end as the person's own turn (`live/service.py::archive_turn`,
  `infrastructure/scheduler/voice_session_closing.py`).
- That relayed turn runs today with the authority of an authenticated browser session: it sets no
  `external_access_ctx` (`infrastructure/scheduler/voice_relay.py::_drive`). Words relayed by a
  voice never waive a confirmation card (`nodes/draft_standing.py::_persons_own_words`).
- A key resolves to an `ExternalPrincipal` with a level (`read`, `standard`, `full`); the
  plain-text door counts every request, observations included, in per-key windows
  (`external_access/admission.py`).
- One Live session per account: a new start supersedes the previous one
  (`live/session_start.py`).
- The six integration guides are held to every route, code, parameter and header of the device
  door (`tests/unit/domains/external_access/test_integration_guide.py`).

## 4. Approaches considered

A. Delegated through the plain-text door. A dedicated vendor agent with one tool, `send_to_lia`,
which the device runs through `POST /assistant/messages`. No LIA change, requests may act, but
every request is a whole chat turn (seconds to tens of seconds) and the prompt, the agent and its
tool are provisioned by the device. Rejected by the owner: not a direct session.

B. The device signs in as a browser. It holds the account's password and a session cookie and
calls the existing `/live/sessions` routes. No LIA change, but a password on the device, a sign-in
door that may require a challenge a device cannot answer, and private routes that move with every
release. Rejected.

C. A key-authenticated door on the Live direct session (chosen by the owner, 2026-12-15). LIA
gains device routes that resolve the key to its account and call the existing Live service. The
vendor key, the agent, the tools, the mandate, the lookups, the relay and the registers stay
LIA's. The device needs its LIA key only. This lifts the first rule of the request (« LIA is not
modified ») and extends the decision of 2026-12-11 that external access opens one text channel
(ADR-420).

D. The device creates the vendor session itself, on the tools LIA left on the agent (the owner's
question, 2026-12-15). True as far as it goes: LIA attaches its tools to the agent's PUBLISHED
version and writes nothing at an opening that finds them exact, so they stay there between
sessions. Rejected, because the tool list is the only thing that stays on the agent:

- the mandate (personality, the person's context, the clock, the « note, never act » rule) is a
  per-session override LIA renders at every opening (`fishaudio_live.py::session_request`); a
  session created without it speaks with the portal's own prompt;
- the tools are CLIENT tools: the agent holds their declarations, and each call is still run by
  LIA, which needs an open session of its own (lookup budget, accounting, discussion);
- nothing would be relayed at the end, so every noted request would be lost;
- the set on the agent is the last session's kind (a delegated browser session leaves
  `send_to_lia` alone) and may be stale after a release or a connector change, which the owner
  ruled out on 2026-11-11 (« every opening finds the tools exact »);
- the vendor key would have to live on the device.

What the question hopes for is already what an opening does: no provisioning when nothing changed,
only a verification.

## 5. Part 1 — LIA: the device's Live door

### 5.1 The Audio Direct key, its settings section, the switches

- Settings gain a section beside « External access (API) »: « External access (Audio Direct) ».
  In this version it does one thing: make the key (shown once), list it (first characters, date,
  last use), give it a new secret, revoke it. No level, no option, no switch of its own: holding
  a key is the consent, revoking it withdraws it.
- An Audio Direct key is a kind of its own (`external_access_grants.kind`), stored and hashed as
  the API keys are, with the same secret format (the existing secret scan covers it). It opens the
  Live door and nothing else; an API key opens the plain-text door and nothing else. Each door
  refuses the other kind with the same answer as an unknown key.
- New setting `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED` (default off), read with `LIVE_ENABLED`: the section
  and the routes exist only when both are on. It does not depend on the plain-text door's flag
  nor on the person's API switch: the two accesses are independent.
- At run time the door answers to both operator capabilities, `external_access` and `live`:
  closing either closes it. Making or rotating a key asks for `external_access`, as for an API
  key; a closed capability keeps the keys listed and revocable (ADR-280).

### 5.2 Routes

Under `{API_PREFIX}/assistant/live`, authenticated by `Authorization: Bearer lak_…` alone.
Requests and successful answers are JSON; a refusal keeps the device door's form (a sentence in
the person's language, its code in `X-LIA-Error`), so a device parses one error shape.

| Route | Request | Answer |
|---|---|---|
| `POST /sessions` | `provider` (required), `discussion`, `create` | the session: id, credential, connect deadline, tool wait, cap, extension policy, turn text bound, the line said when a lookup cannot be reached |
| `POST /sessions/{id}/tools` | `name`, `arguments` | `text`, `ok`, `activity` |
| `POST /sessions/{id}/turns` | `user_text`, `assistant_text`, `started_at`, `ended_at` | nothing |
| `POST /sessions/{id}/extend` | none | the new cap |
| `POST /sessions/{id}/end` | `outcome`, `detail`, `provider_conversation_id` | relay state, awake duration |

- The mode is always `direct` on this door. Credential renewal, standby and wake are not offered:
  the provider resumes nothing, and the device ends a session it cannot continue.
- `provider` is required: a device declares the wire it speaks instead of receiving a credential
  it cannot use. The start opens on that provider's connector even when the account's browser
  sessions prefer another; with no such active connector it answers `connector_missing`.
- The start answer is a subset of the browser's (`LiveSessionStartResponse`) built from it, on
  schemas of its own, so the shapes mirrored by the web types do not move.

### 5.3 What the door reuses, and where LIA changes

The door resolves the key to its account, loads the `User`, resolves the discussion with the
plain-text door's resolver (`external_access/discussions.py`) and calls `LiveService`: `start`,
`run_tool`, `archive_turn`, `extend`, `end`. Tool provisioning on the agent, the mandate, the
context block, the lookup budget, the closing card, the decision row and the relay run unchanged.

Changes inside LIA, all additive:

1. External access: the new key kind (a migration widens the kind constraint; a key of this kind
   carries no level and no answer option), its issue, rotation, revocation and listing, the
   settings routes and the web section, in six languages.
2. `LiveService.start` accepts an optional provider id; absent, the account's choice as today.
3. The session record remembers the key that opened it (grant id). A session opened by a key is
   driven by that key alone: another key, or a request for a session the key did not open, reads
   as `session_not_found`. The round-trip test of the record covers the new field.

### 5.4 Authority: as LIA's own Live direct session

Owner decision, 2026-12-15: no rule of its own. A session opened by an Audio Direct key is a Live
direct session of the account, and behaves as one opened from the web app.

- During the session the voice reads and never acts: the tools are the read-only set.
- At the end the words become the person's own turn through the existing relay, unchanged: a
  request that acts asks in the app, nothing a voice heard waives a card
  (`nodes/draft_standing.py::_persons_own_words`), and the authorizations the person granted in
  Settings › Permissions apply as they do to any of their turns.
- Consequence, stated: whoever speaks to the device while it listens is taken for the account
  holder, as whoever holds a phone running the person's shortcut is on the plain-text door.
- A revoked key is refused at its next request; the device then ends locally and the session
  expires at its cap.

### 5.5 Admission

- Start: the key's own rate windows (per key and per account, failing closed as on the
  plain-text door), the account's and the instance's ceilings, then the Live service's refusals
  in their order (connector, mint rate limit, mode, a session in progress, instance capacity,
  agent not ready).
- Tools, turns, extend, end: not counted in the per-key windows, which a conversation would spend
  in a minute; bounded by session ownership, the session's lookup budget
  (`LIVE_DIRECT_TOOL_CALLS_MAX`) and the transcript row bound.

### 5.6 Observability, registers, provider calls

- `external_access_requests_total{route,status}` gains the live route labels; refusals reach
  `external_access_refusals_total{code}`. Sessions, lookups and relays keep the Live metrics.
- Registers: unchanged. Lookups file consultation rows on the `live_session` surface under the
  session's run id; the closing files the decision row; the relayed turn is filed as a browser
  session's is. Key events (made, rotated, revoked) reach `external_access_keys_total`.
- Provider calls (ADR-414): a start costs what a browser start costs (agent reads, at most one
  publication, one session creation on the person's key); a lookup costs its tool's calls; an end
  costs one vendor record read for the bill, the relay synthesis and the relayed turn. Turns and
  extensions call no provider.

### 5.7 Latency

- Speech: LIA is not on the audio path. The device and the vendor exchange audio directly, so a
  turn that needs no lookup costs what it costs in the web app.
- A lookup: the agent asks the device, the device asks the tool door, the answer goes back. The
  browser makes the same hop. The door itself answered an agenda read in 0.23 s (measured
  2026-09-19); the device adds its own round trip, kept short by one connection held open for the
  whole session (no TLS handshake per lookup). To be measured on the device.
- An opening: the same work as a browser's Live direct opening. With the tools already exact,
  nothing is published; verifying a direct set of 63 tools took 0.8 s (measured 2026-11-18,
  `FISHAUDIO_AGENT_TOOL_READ_CONCURRENCY`). The device then joins the room.
- Later, if the lookup hop proves too long: tools declared as webhooks, which the vendor calls on
  LIA directly, as the phone line does. It needs an instance reachable from the Internet and a
  tool set of another kind on the agent, so it is not this version.

### 5.8 Documentation and guards touched

ADR-423 (the decision, with the amendment it makes to ADR-420), `docs/technical/EXTERNAL_ACCESS.md`
and `LIVE_MODE.md`, the six external-access guides and their guard, the FAQ in six languages, the
knowledge page, the environment templates, the indexes, the maps, one line in `CLAUDE.md` with its
`AGENTS.md` render. Exact list in the plan.

### 5.9 Tests

- Unit: the door's refusals and codes, provider selection, ownership by key, each door refusing
  the other kind of key.
- Integration (PostgreSQL, Redis, a fake provider): the key's life (made, rotated, revoked, the
  migration both ways); start, lookups, turns, end; the relay scheduled as for a browser session;
  a browser start superseding a device session and the reverse.
- Web: the new section (make, copy once, rotate, revoke, its refusals), in six locales; the
  hermetic journey of the settings screen.
- Existing Live and external-access suites unchanged and green: the door is additive.

## 6. Part 2 — the firmware

### 6.1 Place and footprint in the repository

`devices/companion/`, self-contained: ESP-IDF project, documentation, tools. No LIA file changes
for the firmware. Secrets live in `main/config/user_config.h`, ignored by a `.gitignore` inside
the folder; `user_config.example.h` is the committed template. Build outputs go outside the
repository tree (`idf.py -B`), and the folder ignores `managed_components/` and `sdkconfig`.
Documentation is English, with French twins named `*.fr.md`.

### 6.2 Framework and dependencies

ESP-IDF 5.5 in C, not Arduino: the LiveKit SDK is an ESP-IDF component and the audio path needs
its build options. Dependencies are pinned to exact versions with a committed lock file:
`livekit/livekit`, `espressif/esp_lcd_co5300`, the two touch drivers, `esp_io_expander_tca9554`,
`esp_codec_dev`. The IMU and the PMU are driven by small register-level modules of the project.
The Waveshare BSP is not used: it pulls a graphics library the eyes do not need.

### 6.3 Structure

| Component | Owns |
|---|---|
| `eyes_core` | The eye model, springs, expressions, the director and the renderer. Portable C, no hardware include. |
| `board` | One interface, one implementation per board: pins, display, touch, IMU, PMU, codec, buttons, revision detection. |
| `display_out` | Dirty rectangles to the panel, brightness, the status dot, text notices. |
| `inputs` | Touch gestures, motion events, button presses, each turned into an event. |
| `net` | Wi-Fi with three prioritized networks, time (RTC then NTP), the HTTP client. |
| `lia_client` | The device door: start, tools, turns, extend, end, refusal codes. |
| `voice_link` | A transport interface and its LiveKit implementation for Fish Audio. |
| `companion_app` | The state machine: modes, the listening lifecycle, events to expressions. |
| `sys` | Event bus, watchdogs, heap monitor, persistent store, logging. |

Tasks: `render` (60 Hz, core 1, allocation-free), `sense` (the only owner of the I2C bus at run
time), `app` (the state machine, one event queue), `net_worker` (blocking HTTP off the state
machine, lookups first), `supervisor`, plus the SDK's own tasks on core 0. The eyes start before
any network module and depend on none.

### 6.4 Listening lifecycle

- BOOT button: toggles listening. On: `POST /sessions`, join the room, publish the microphone,
  green dot once audio is really published. Off: `user.hangup`, leave, `POST /end`, red dot.
- While connected the device sends `user.activity` every 2 s, forwards each `client_tool.call` to
  the tool door and answers the agent with the returned text (or the held line when the door cannot
  be reached), and posts each finished exchange to `/turns`.
- The session ends on: the button; 5 minutes without speech from either side and no lookup in
  flight (`idle_timeout`); the cap when it is bounded (`expired`); the vendor closing
  (`provider_closed`); a session superseded elsewhere. A rolling cap is renewed in silence through
  `/extend`, as the browser does.
- A session id is kept in flash while it lives. After an unexpected restart the device closes that
  session first, so its words are still relayed.
- States shown by the eyes: connecting, attentive, hearing, thinking, looking up, speaking, ending.
  They are derived from real signals: microphone energy, received voice energy, tool calls and
  transcription events. The lookup's `activity` family picks the looking-up variant.

### 6.5 Eyes

- Two white shapes on pure black. Each eye is a rounded rectangle cut by straight lids (the owner's
  register, 15/12: squares and rectangles, more or less rounded, squashed, stretched or bent a
  little; never an almond, never a triangle), described by a dozen parameters; each parameter is
  a damped spring, so motion overshoots and settles, and fast motion squashes and stretches.
  Blinks are offset by 25 to 40 ms between the eyes; expressions may be asymmetric.
- Rendering: per scan line the shape is one or two spans, filled, with analytic coverage on the
  edge pixels. Only the rectangles that changed are sent, in bands rendered into small DMA buffers.
  No full-screen buffer. Gag shapes (hearts, spirals, a drop) are alpha masks generated once at
  boot and drawn with an affine blit.
- Expressions are data: a table of parameter targets (neutral, happy, curious, suspicious, angry,
  sad, surprised, sleepy, attentive, thinking and more). Gags are short keyframe sequences (laugh,
  dizzy, love, panic, wink). Adding one is adding a table entry.
- The director layers autonomous life (blinks, micro-saccades, breathing, wandering gaze, idle
  scenes drawn at random without repeating, a sleep cycle), reactions (touch, motion, buttons) and
  conversation states, with a fixed priority: reaction, then conversation, then idle.
- Reactions: the gaze follows a finger; a tap on an eye winks it, repeated pokes annoy; a slow
  stroke pleases; a shake makes dizzy for 3 s; a slight tilt is compensated by the gaze, then
  forgotten; turned on a side or upside down, the eyes fall to the low edge as things fall
  (faster and faster, a bounce), the one above onto the other, and stay there while the device
  stays turned (the owner's choice, 15/12, instead of turning the face); being picked up
  surprises; a free fall panics; lying face down sleeps.
- Colour: white. A tint per mood exists as a constant, off by default.

### 6.6 Screen protection and the status dot

- The dot (green listening, red not) is small, dimmed, slowly breathing, and moves by a few pixels
  every minute inside the rounded corner's safe area. It is the first burn-in risk.
- The whole face drifts slowly by a few pixels; brightness drops at rest and again in sleep; sleep
  closes the eyes to thin moving lines; a brightness ceiling below the panel's maximum is the
  default. Optional night hours.
- Text notices (« Écoute activée », an error's reason) are short-lived and drawn from a glyph set
  baked at build time for the configured language.

### 6.7 Buttons

- BOOT, short press: listening on or off.
- PWR, short press: reserved for switching embedded applications. While there is one, it shows a
  status card for a few seconds (Wi-Fi, LIA, last session, battery, version): the only diagnostic
  surface of the device.
- PWR, long press (2 s): clean restart. A very long press stays the PMU's hardware power-off.

### 6.8 Audio

- 16 kHz, mono, Opus. Echo cancellation from the ES8311's own reference channel; a half-duplex
  gate (microphone muted while the agent speaks) is the fallback, chosen by a constant.
- A tap on the screen while the agent speaks sends `user.interrupt`.
- The amplifier is enabled only while speaking, to avoid idle hiss and pops.

### 6.9 Configuration files

- `user_config.h`: three Wi-Fi networks in priority order, the LIA API address and key, the Live
  provider (`fishaudio`), the discussion name, interface language, time zone, volume, microphone
  gain, brightness ceiling, night hours, an optional private CA.
- `constants.h`: every other value (spring stiffness and damping, blink and saccade timings,
  gesture thresholds, the idle timeout, brightness levels, memory floors, retry delays).
- The pin map is the board's file, selected by one constant.

### 6.10 Resilience

- Watchdog on every long-lived task; a panic restarts the device; three early crashes in a row
  enter a mode without network or audio where the eyes still live and a notice says so.
- Long-lived buffers are allocated once at boot. A session's memory is released with it: the room
  object is created and destroyed per session. Free internal memory and the largest block are
  watched; under a floor, the device restarts when idle (about three seconds, eyes closing and
  opening). A periodic maintenance restart at night is a constant.
- Wi-Fi: scan, join the best-priority visible network, back off on failure, return to a preferred
  network only when idle.
- Every refusal of the door and every vendor end has a notice and an expression. Timers are
  64-bit, and the eye engine keeps no absolute clock at all (phases that wrap, ages that are
  capped); nothing wraps at 49 days.
- The microphone is captured only while a session is connected, and the dot follows the real
  publication state.

### 6.11 Security

- The key is readable by anyone holding the device: use a dedicated, revocable key. Flash
  encryption is documented as an advanced, irreversible option, not enabled by default.
- TLS is always verified against the certificate bundle; plain HTTP to a LAN address requires an
  explicit constant.
- Logs never print a key, a credential or spoken words.

### 6.12 Proof

- `eyes_core` builds on a PC: unit tests, and a simulator that runs the same C code in a browser
  page, to tune and approve expressions before flashing.
- Host tests with fixtures for the gesture recognizer, the state machine (injected clock) and the
  JSON readers (vendor token, agent events, door answers).
- On the device: build and boot logs over USB, then soak runs (session cycles with memory drift
  measured, a 24-hour idle run, frame-time histograms). What only a person can judge — the sound,
  the echo, the look on the real panel — is listed as such in each report.

### 6.13 Documentation delivered

Hardware and revisions; Windows prerequisites; LIA-side setup (switches, key, Fish Audio connector
and agent, discussion); configuration; build, flash and monitor; troubleshooting and restoring the
factory firmware; architecture.

## 7. Risks, and what is measured first on the device

| Risk | Measure, then decide |
|---|---|
| The LiveKit SDK is a developer preview: instability, memory drift across sessions | A minimal join on the real agent, then 100 session cycles with heap measured; the memory floor and idle restart are the safety net |
| Transcript segments lack their final flag (attributes not decoded) | Record what the streams deliver on a real session; choose between a grouping heuristic and a small patch exposing the attributes |
| Echo on a small open board | Listen with echo cancellation on; fall back to the half-duplex gate if the agent interrupts itself |
| Lookup latency dominated by TLS handshakes | One kept-alive connection to LIA per session; measure the door's round trip |
| 60 frames per second while audio runs | Frame-time histogram in a session; degrade to 30 if a core saturates |
| The panel's tearing signal left unused (written here as « not wired » until 2026-12-22: both boards' schematics wire it, `LCD_TE` on GPIO 13) | Judged on the panel: the owner saw the eyes torn on fast sideways motion (2026-12-22); the frames are timed by the panel's scan since ([COMPANION_FIRMWARE.md](../../technical/COMPANION_FIRMWARE.md) § 7) |
| Start latency (several vendor calls) | Measure; the connecting animation covers it |

## 8. Owner decisions, with the default taken if nothing is said

- OD1. Answered 2026-12-15: no rule of its own. A device session is a Live direct session of the
  account; its relay behaves as a browser session's (section 5.4).
- OD2. Answered 2026-12-15: a settings section « External access (Audio Direct) » that makes the
  key, with no level and no option. One deployment switch (`EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED`).
- OD3. Listening off, or five minutes of silence, ENDS the session (card and relay each time). The
  session's cap is LIA's; a rolling cap is recommended for the companion's agent.
- OD4. Device sessions live in a dedicated discussion (« Compagnon » by default), not Main.
- OD5. Documentation in English with French twins.
- OD6. White eyes; tint off.
- OD7. Answered 2026-12-15: mains first, battery later. The firmware reads the PMU from the first
  version (charging, level, low-battery behaviour); the defaults of dimming and sleep are the
  mains ones.
- OD8. Answered 2026-12-15: the microSD card is not used in this version.

## 9. Left to the builder

Exact dependency versions; the partition table (two application slots kept for later
over-the-air updates); task priorities and stack sizes from measurement; the audio tap mechanism
against the SDK's capture and render interfaces; the glyph baking tool; the final expression
tables, tuned in the simulator with the owner.

## 10. Amendment 2026-12-17 — the device follows the account's Live choice

The owner, on finding the device spoke Fish Audio whatever the account chose: « je souhaite que
le device ne code pas le choix en dur mais s'aligne sur le paramétrage actif dans LIA ». Design:
`docs/superpowers/specs/2026-12-17-companion-follows-live-choice-design.md`; LIA's side: ADR-424
amendment 2026-12-17.

- **The door's contract.** The device reads `GET /config` (without its key) before its first
  opening; `features.external_access_audio_direct_contract` from 2 means the door takes `wires`.
  The opening then declares the wires the voice link speaks (`voice_link_wires`) and LIA opens the
  account's Live choice on one of them, its answer naming the `wire`; a server publishing no
  contract gets the first form (`provider`: Fish Audio's agent). A model on none of the device's
  wires is refused before any vendor is asked: « Modèle non compatible ». The names are LIA's
  (`voice_link/wire_names.h`), held to the list LIA writes (`test_wire_names.c`); a name the
  server does not serve is left aside there, so a firmware ahead of its server still opens.
- **Four wires** behind one voice link (`port/voice_wire.h`): Fish Audio's agents in their
  LiveKit room, unchanged (`wire_fish_agent.c`); Fish Audio's Realtime API, the Gemini Live API
  and ElevenLabs' agents over a TLS WebSocket (`wire_ws.c`), each a portable protocol
  (`src/*_protocol.c`) shaped as LIA's browser transports read and write their frames. The setup
  LIA rendered is sent as it is; the provider's own conversation id goes back with the end.
- **Audio on a WebSocket wire.** The microphone is the media's source (front end, half-duplex
  gate) read directly, not through the capture (LiveKit keeps its sink in Opus), converted to the
  wire's rate; the voice is queued in PSRAM as it arrives and played through the renderer by one
  task, never blocking the socket. A touch drops what is queued; Realtime is also told
  (`response.cancel`).
- **Rate conversion in blocks of one size.** Measured on the device on 2026-12-17: the audio
  effects library's rate converter writes past the room it announces when its input size varies
  (a quarter of the calls, thousands of samples), never at a constant size. That is what crashed
  the 24 kHz voices when the renderer converted pieces as they came. The player therefore
  converts the voice itself, in blocks of 20 ms, to the speaker's 16 kHz (the renderer only
  spreads it on two channels, as for LiveKit); the microphone's pump converts blocks of 40 ms.
  Each is offered exactly the room the converter announces for its block.
- **Runs of voice**, as the page's player plays them: a run starts with 120 ms queued ahead (a
  voice produced just in time, Realtime's, has its jitter ridden out), fades in over 2 ms, and a
  part block is completed with silence, its end faded out, only once the lead, measured by the
  clock, is down to a block. Each voice's end logs its runs and completed ends.
- **Reconnection** (the page's rule, `ws_close.h`). With a resumption handle (Gemini's), a
  connection that ends — announced (`goAway`), or closed by anything but a normal close — is
  replaced: the device asks LIA a fresh credential (`/credential`) and resumes on a new connection,
  the voice still playing, three times in a row at most (counted again from each connection
  ready), then ends as `resumption_failed`. The credential a silent extension answers renews the
  connection at once, before the one it replaces expires at the former cap. Without a handle, the
  session ends with the connection. A wire's buffers keep nothing of the session once it ends (the
  mandate, the words, the voices), nor does the door's answer page.
- **The person's meter** (§ 6.8's cost, ADR-300 wave 3): the opening carries the model's tariff
  and the connector's ceiling; the device prices the provider's reports (tokens) or the time awake
  (minutes, hours), shows « 0,0450 € / 2,00 € » under the listening clock, ends the session at the
  ceiling (`budget_reached`) and says a vendor's own bill once at the end. Nothing is recorded.
- **Rulings.** No `scheduling` in a Gemini function answer (some models refuse one and the device
  is not told which): a non-blocking call's answer is read once the voice is idle.
