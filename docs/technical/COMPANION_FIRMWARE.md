# Companion firmware — architecture

> **Audience:** whoever changes the companion's firmware (`devices/companion/`).
> **Scope:** how the firmware is cut, which task owns what, how it speaks to LIA and to the voice
> providers, what keeps it standing, and how it is proven. Values are named by their constant
> (`devices/companion/config/constants.h`), never copied.
>
> **Status (2026-12-17).** Build `3638740c`. Setting up and using the device:
> [GUIDE_COMPANION_DEVICE.md](../guides/GUIDE_COMPANION_DEVICE.md). What is proven and the
> measurement plan: [COMPANION_QUALITY.md](./COMPANION_QUALITY.md). The door's side:
> [EXTERNAL_ACCESS.md](./EXTERNAL_ACCESS.md) § Audio Direct,
> [ADR-424](../architecture/ADR-424-Audio-Direct-A-Device-Key-Opens-The-Persons-Live-Direct-Session.md).
> The design it implements: [the companion's specification](../superpowers/specs/2026-12-15-companion-device-live-direct-design.md)
> and its amendment of 2026-12-17.

---

## 1. Principles

- **The face first.** The eyes start before any network module and depend on none: a device with
  no network, no LIA and no voice still lives.
- **Portable cores, thin ports.** A component keeps its logic in `src/` (portable C, built and
  tested on a PC), its ESP-IDF glue in `port/`, its interface in `include/`.
- **One owner per resource.** The `render` task alone draws; the voice link's task alone holds a
  protocol's state; the player's task alone calls the audio renderer; the door's task alone calls
  LIA. The I2C bus is shared through ESP-IDF's driver, which serializes each transaction: `sense`
  polls touch and motion, `net` writes the time back to the clock, the status card reads the
  power manager.
- **Where a value lives.** Every tunable in `config/constants.h`; the person's settings in
  `config/user_config.h` (template `user_config.example.h`, read through `user_settings.h`); the
  pin map in the board's own folder.
- **Memory.** Long-lived buffers are allocated once; the large ones (frames, setups, audio queues)
  in PSRAM; internal RAM is kept for what drivers and DMA need. A session's objects live and die
  with it.
- **Logs carry facts.** Counters, codes and ids; never a key, a credential, a setup or spoken words.

## 2. Components

| Component | Owns |
|---|---|
| `app_config` | Whether `config/user_config.h` exists, told to the compiler so that its arrival rebuilds what reads it |
| `board` | One interface, one folder per board: pins, display, touch, motion sensor, power manager, clock, codec, buttons, revision detection |
| `eyes_core` | The eye model (damped springs), expressions, scenes, the director, the rasterizer. Portable, no hardware include |
| `display_out` | The `render` task: dirty rectangles to the panel, brightness, cadence, and the layers drawn over the face (status dot, listening clock and its cost line, notices, status card) |
| `inputs` | The `sense` task: touch gestures, motion events (shake, pickup, fall, posture, spin), buttons |
| `net` | Wi-Fi over three prioritized networks, time (real-time clock, then NTP), the HTTP client |
| `lia_client` | The device door: its contract, the opening, lookups, turns, extension, credential, end; refusal codes; the session id kept in flash |
| `voice_link` | The voice: one core, the wires behind one interface, the media (microphone, loudspeaker, half-duplex gate) |
| `companion_app` | The listening's state machine, refusals turned into notices, the meter, conversation states turned into expressions |
| `texts` | The notices in six languages and their glyphs, generated from `resources/texts.json` |
| `json_lite` | A small JSON reader and writer, allocation-free, bounded |
| `sys` | The crash guard, the persistent store, the busy watch of the cores, the bond (the days with the person), the memory census, the processor's speed (section 10) |
| `livekit_trial` | The measurement probes of plan task T9 (billed when switched on): off by default (`APP_T9_*`), due for removal |

## 3. Tasks and cores

| Task | Core / priority | Does |
|---|---|---|
| `main` | ESP-IDF's main task | The start, the eyes' state for the hour, the status card, upkeep (section 9) |
| `render` | `DISPLAY_RENDER_TASK_CORE` / `_PRIORITY` | The face, its layers, the panel; the cadence protection (section 7) |
| `sense` | `INPUTS_TASK_CORE` / `_PRIORITY` | Touch, motion, buttons, polled over the I2C bus |
| `net` | `NET_TASK_CORE` / `_PRIORITY` | Wi-Fi, time |
| `lia_client` | `LIA_CLIENT_CORE` / `_PRIORITY` | The door's calls, one at a time, from one queue |
| `companion_app` | `COMPANION_APP_CORE` / `_PRIORITY` | The listening, the meter, the notices |
| `lia_check` | Unpinned / `APP_LIA_CHECK_PRIORITY` | Once the network and the time are known, checks LIA's address once for the status card's LIA line, then ends |
| `voice_link` | `VOICE_LINK_CORE` / `_PRIORITY` | The voice's core: its queue, the wire's protocol |
| `voice_ws` | `VOICE_WS_TASK_CORE` / `_PRIORITY` | The WebSocket client's own task, named and placed by `wire_ws.c`: reads the socket, gathers each message, posts it to `voice_link` |
| `voice_play` | `VOICE_PLAY_CORE` / `_PRIORITY` | A WebSocket wire's voice: blocks, conversion, runs, the renderer |
| `voice_pump` | `VOICE_PUMP_CORE` / `_PRIORITY` | A WebSocket wire's microphone: read, converted, sent |
| `voice_feed` | `VOICE_FEED_CORE` / `_PRIORITY` | Reads the codec and feeds the audio front end, whose noise suppression and gain run in that feeding (the front end's own work is placed by `VOICE_FRONT_END_*`) |
| `voice_afe` | Unpinned, its caller's priority | A short job: makes or undoes the front end on an internal-RAM stack, as Espressif's own source does |
| The LiveKit SDK's tasks | `VOICE_SDK_*` | A Fish Audio agent's room; its Opus encoder runs beside `render` |

Core 1 holds the face, the Opus encoder of the LiveKit wire and the microphone pump of the
WebSocket wires; it is the core the cadence protection watches.

## 4. Speaking to LIA (`lia_client`)

- **The contract.** Before its first opening the device reads LIA's `/config` without its key:
  `features.external_access_audio_direct_contract` (2 or more) means the door takes the wires;
  absent, the device opens the first form (`provider`: Fish Audio's agent). A 422 sends the next
  opening back to `/config`.
- **The opening** declares the wires the voice link speaks (`voice_link_wires()`, names held to
  LIA's list by `tests/host/test_wire_names.c`); the answer names the `wire`, carries the
  credential, the provider's setup, the bounds, the tariff and the spend ceiling.
- **One queue, one task, one connection.** What waits for LIA is a job of `door_queue`, served in
  this order: a fresh credential (unless the end is pending), the lookups (the voice waits in
  silence for each), the turns in the order they were said, an extension, then the end once every
  turn before it has gone. Requests go through one HTTP connection kept open; an answer is read
  whole or refused, never cut, then wiped when it carried a credential or a setup.
- **A session LIA no longer holds** (superseded, or ended from the web app): a lookup, a turn, an
  extension or a fresh credential answered `session_not_found` says so through one predicate
  (`door_session_gone`) and one callback (`on_session_gone`); the session closes as taken
  elsewhere and its end still goes to the door (`superseded`, as the page sends it): only an end's
  answer releases the client for the next opening. Nothing is pushed to the device: it learns it
  at its next exchange with LIA, or after `LISTEN_IDLE_TIMEOUT_MS` of silence.
- **A session a crash left open is ended, not billed on.** Its id is kept in flash while it lives;
  after the next start it is ended as soon as LIA answers, before any other request (the serial
  log says `a session the last start left open waits to be ended`).
- **Answers are LIA's own.** `tools/door_fixtures.py` writes the door's answers from LIA's models
  (`tests/host/fixtures/`), and `test_door.c` reads them whole or refuses them.

## 5. The voice (`voice_link`)

- **The core** (`port/voice_link.c`): one task, one queue of messages, the session's state, the
  half-duplex turn gate (`turn_gate.h`: the microphone shut while the voice is heard and for its
  tail; a touch cuts the voice). The wires sit behind `port/voice_wire.h`; a wire's own messages
  reach that wire alone.
- **Fish Audio agents** (`wire_fish_agent.c`): the agent's LiveKit room through the SDK; Opus both
  ways; the agent's events (tool calls, transcripts) read by `src/fish_protocol.c`.
- **The WebSocket wires** (`wire_ws.c`): one TLS socket, the provider's protocol in portable code —
  `src/realtime_protocol.c` (Fish Audio's Realtime, OpenAI's GA protocol), `src/gemini_protocol.c`
  (Gemini Live), `src/elevenlabs_protocol.c` (ElevenLabs agents), framed by `src/ws_frames.c`.
  The setup LIA rendered is sent as it is; a frame that ends the session ends what follows in it.
- **Reconnection** (`src/ws_close.c`, the page's rule): a session holding a resumption handle
  (Gemini's) goes on over a new connection after a `goAway` or any close but a normal one,
  `VOICE_WS_RECONNECT_ATTEMPTS` times in a row at most, asking LIA a fresh credential
  (`/credential`); the credential an extension answers renews the connection at once.
- **The microphone** (`voice_pump.c`): the media's source read directly (not through the SDK's
  capture), in blocks of one size, converted to the wire's rate.
- **The voice** (`voice_player.c`): queued in PSRAM as it arrives, gathered into blocks of
  `VOICE_PLAY_BLOCK_MS`, converted by the player to the speaker's rate, then handed to the
  renderer, which only spreads it on two channels. Played in runs: a lead first
  (`VOICE_PLAY_PREFILL_MS`), fades in and out (`VOICE_PLAY_FADE_MS`), a part block completed with
  silence only when the lead measured by the clock is spent.
- **The rate converter's rule** (measured 2026-12-17, [COMPANION_QUALITY.md](./COMPANION_QUALITY.md)
  § 5): one block size per converter, offered exactly the room it announces.

## 6. The listening and the app (`companion_app`)

- **The listening** (`src/listening.c`): idle, opening, joining, live, closing; pure code with an
  injected clock, an event in and the actions out. A session ends on the button, a long silence
  (`LISTEN_IDLE_TIMEOUT_MS`, a lookup in flight holding it), its cap, the spend ceiling, the
  provider, a lost network or a takeover. A rolling cap is extended in silence before its
  deadline and, not extended in time, ends there like a bounded one, as the page ends it (LIA
  refuses an extension past the cap). Closing waits for the voice to be gone before ending at the
  door, so that the last exchange reaches LIA first, and no wait lasts for ever
  (`LISTEN_*_MAX_MS`): an answer lost leaves the device at rest, never stuck. Back at rest, an
  attempt says once how it ended and how long the voice was there, its closing apart.
- **Refusals** (`src/refusals.c`): each door code, by family, becomes one notice; the compiler
  refuses a notice without its text.
- **The meter** (`src/meter.c`, the twin of the web page's `apps/web/src/lib/live/meter.ts`): the
  provider's usage reports priced with the tariff of the opening, or the time awake for a
  duration-billed model; a figure only when every rate it needs is declared, never a partial one;
  the line under the clock, the ceiling ending the session; a vendor's own bill said once at the
  end. Nothing is recorded.
- **The eyes in a conversation** (`src/eye_mapping.c`): connecting, attentive, hearing, thinking,
  looking up, speaking, ending — from real signals: the listening's phase, the microphone's level
  after the front end, the voice as played, the lookups in flight. A lookup is shown by its
  family, the seven of LIA's door (`ActivityFamily`: one table of words and states,
  `k_families`; a word the device does not know is « any other lookup », never a guess), and
  marked when it comes back on evidence only (`ActivityOutcome`: `succeeded`, `prepared`,
  `failed`; nothing for the rest; a blink while another still runs: `eye_lookup_mark`). After a
  lookup the agent owes its answer: the eyes think until it speaks. Once it has spoken and been
  silent for `EYES_HAND_OVER_AFTER_MS`, nobody having taken the turn, the eyes hand it over
  (`eye_hand_over`).
- **The last session** (`src/last_session.c`): what the listening said of the last attempt, packed
  into one atomic word that the app's task writes and the status card reads, written as the card
  shows it (« 2:07 — Connection lost », « Key refused »), whole characters only. Since the start:
  nothing is kept in flash.

## 7. The face (`eyes_core`, `display_out`)

- **The eyes**: every animated value goes through a damped spring (an exact closed-form step: the
  same motion at any frame rate) or a follower, so nothing jumps; the two eyes are never quite in
  step (blinks offset by `EYES_BLINK_OFFSET_*`); expressions and scenes are tables. The director
  takes the face of the moment from the first layer that has one (sleep, the conversation state's
  loop, a scene played at rest, the state itself); a reaction to touch, motion or a button takes
  its place while it plays, or for the light ones only adds its motion on top.
- **The character** (`src/mood.c`, `src/react.c`): one chain, in tables. What happens to the face
  is a *stimulus* (finer than an event: a tap on an eye is not a tap beside it; wider: a
  conversation that begins is one). Each has a row: what it does to the **mood** (the five axes
  of the web face's acting context: pleasure, arousal, dominance, curiosity, engagement), how
  fast that wears off when it repeats, and the scenes that may answer it, each from a number of
  repetitions and in a range of moods. The mood leans back to its rest on its own
  (`EYES_MOOD_*_SETTLE_MS`), its arousal following the hour once the clock is set
  (`display_out_set_hour`). At rest it shows: a face (`EYES_MOOD_SULK_*`, `_WEARY_*`,
  `_CONTENT_*`, each with a bound to take it and another to leave it), a pace (`EYES_MOOD_*_PACE`)
  and the little scenes it calls for (a weight per scene and per axis; phrases of one or two
  scenes, `EYES_SCENE_ENCORE_*`; no two performances alike, `EYES_SCENE_TEMPO_*`,
  `EYES_SCENE_REACH_*`). In a conversation it shows nothing (a state keeps its face) and a touch
  is an interruption: the eyes yield, and feel nothing. A new sense is new rows, a new way to
  answer a new scene in a row. An answer may be a gag (`GAG`): played at rest only, a
  conversation getting the next answer down. Playing dead is one (`EYES_SCENE_PLAY_DEAD`: a
  cross for each eye, still, then one eye opens to look): shaken again within the reactions'
  memory (`EYES_TAP_MEMORY_MS`), or one of two answers to a landing after a fall, never the same
  twice running.
- **Waking** (`eyes_react_wake`): sleeping eyes wake as the face is at rest, by the rule that
  gives it its face (`eyes_mood_face`): sour or weary, one eye first (`EYES_SCENE_WAKE_GRUMPY`);
  otherwise a stretch and two blinks (`EYES_SCENE_WAKE_UP`); woken by the device moved roughly
  (a shake, a pickup, a fall, a twirl), wide open at once (`EYES_SCENE_WAKE_START`). The three
  last as long. Out of rest (a conversation that begins) they wake the plain way. At night the
  application wakes them by a change of state, not by the event: they wake as the night has
  made them, mostly grumpy. Whoever comes during any of the three is greeted once they are
  awake (`eyes_scene_wakes`).
- **The bond** (`sys/src/bond.c`, pure; kept by the main task, `keep_the_bond`): three facts,
  counted in local days that begin at `BOND_DAY_STARTS_HOUR`: the days on which the person came
  (a touch, a button, the device picked up), the last of them, the day of the last surprise.
  No hour, no name, nothing of what was done. From them, and from nothing else:
  - *who comes is greeted*: the first visit of a day is `EYES_EV_HELLO`, one after
    `BOND_REUNION_DAYS` away `EYES_EV_REUNION`, each a row of the reaction table answered by the
    mood it finds (a sour face gives a look askance, one that missed its person a huff); things
    of rest, said to the face at rest only and for a touch or a hand (a button's visit is
    counted, not greeted: what it opens has the screen, and a conversation greets on its own),
    and said to sleeping eyes once they are awake, after the waking up (`eyes_t.owed`);
  - *one number to the face*, `eyes_set_bond`, -1 to 1 (`bond_warmth`): as warm as it knows
    the person (`BOND_DAYS_TO_KNOW`), turning as cold while they stay away
    (`BOND_MISSED_*_DAYS`). It moves where the pleasure leans back to (`EYES_MOOD_BOND_SWING`),
    so the casting of the rest scenes follows without a rule of its own, and opens the two
    scenes kept for someone the face knows (`EYES_SCENE_BOND_FIRST`, `k_knows` in `react.c`);
  - *a surprise a day at most* (`bond_surprise`, `EYES_EV_SURPRISE`), drawn while the person is
    about and the eyes are awake with nothing else to show.
  An hour nobody knows claims nothing: no day counted, nobody greeted, nobody missed. Two
  memories, neither trusted unless it reads as written: the one a restart keeps
  (`RTC_NOINIT_ATTR`, a mark and a check; the facts and the face's mood, noted at every turn of
  the main task, so a restart finds the face as it left it) and the flash (the facts alone, a
  short text with its layout's name and a check, written when they change and
  `APP_BOND_FLASH_EVERY_MS` apart at most). The night's sleep begins with a yawn
  (`EYES_SCENE_GOOD_NIGHT`, played by `follow_the_day` over the state that begins), never at a
  start.
- **The acting** (`src/acting.c`): pose arithmetic only, exact at any frame time. A fast look
  draws the eyes out along it and squeezes them across by as much (`EYES_SQUASH_*`, the area
  kept); an eye is jelly, and a landing, a finger or a blink gives its shape a blow it wobbles
  back from (`EYES_JELLY_*`; fallen against an edge, it keeps that side where it is); in a look
  to a side the other eye trails (`EYES_GAZE_LEAD_*`) and the lids arrive after the eye
  (`EYES_GAZE_LID_LAG_MS`); eyes an expression makes wider part (`EYES_DEPTH_SPREAD`); a look
  the face decides on its own winds up and dips on its way (`EYES_GLANCE_*`). What costs frames
  for its own sake (the pop of a blink, the wind-up, the curve) is left out of a conversation,
  whose films are played frame for frame as without it (`tests/host/test_acting.c`).
- **The stage** (`src/stage.c`): where the eyes may be. On the screen, a bent eye's reach
  counted, and out of the bands other layers occupy: the display tells the face each frame what
  the dot (wherever its walk takes it), the clock and a notice hold, with a gap
  (`present_occupied`, `eyes_set_occupied`, `DISPLAY_KEEP_OUT_GAP_PX`), because they are drawn
  « the lighter wins » and an eye over them would erase them. A scene may take the eyes off the
  screen (`EYES_STEP_OFFSTAGE`, `EYES_STEP_JUMP`, `EYES_OFFSTAGE_REACH`) by three ways out, the
  sides, the top and the bottom, each free where nothing is. No wall moves the eyes in one frame:
  a band comes and goes over a moment; a way out shuts by closing behind the eyes (as soon as
  something comes there, and all of them once the scene ends), so they come back on their own
  motion; and a look is held in the gaze's range while its way is shut (`eyes_stage_look`), so no
  eye is pressed against a wall that then opens.
- **Drawing**: each eye's outline as soft-edged coverage (one blur, worked out exactly down each
  column), band by band (`DISPLAY_BAND_LINES`); only the rectangles that changed are sent to the
  panel; no full-screen buffer. The shapes an eye cannot morph into (a heart, a spiral, a drop,
  a cross: `src/sprite.c`) are masks baked once at start, as soft as the eyes, drawn scaled and
  turned.
- **Colours** (the owner's choices of 2026-12-18 night, on the simulator's own image): the
  coverage is turned into pixels with the face's ink, a bluish white (`DISPLAY_INK_*`,
  `frame_plan_build_palette`: each colour the gamma's code times the ink's share; blue at its
  full, so the colour that wears first on an AMOLED works no more than for white). Then, as the
  dot is drawn, `src/layer_colour.c` (pure) draws what has a colour of its own: the hearts red
  (`DISPLAY_HEART_*`) as far as their mask is lit, and the highlights, a small disc of the
  panel's white, high on the right of each eye (`DISPLAY_GLINT_*`: on the eye's lit column a
  share below its lit top, `eyes_shape_column`, so a lid takes it down, smaller; none under
  `DISPLAY_GLINT_MIN_RADIUS_PX`) and of each heart (`DISPLAY_HEART_GLINT_*`, turned and grown
  with it). All of it from the pose and the shapes the band was drawn from (`eyes_pose`,
  `eyes_shapes`) and only as lit as the coverage there: band by band it is the frame of the
  whole screen, and the budget's coverage films are unchanged by it. The status card and the
  notices share the face's ink. A band no eye reaches works out no outline: the listening dot
  redrawn in its corner costs none of the eyes' work.
- **Presenting** (`src/present.c`, one door: `present_frame`): a change of the face too small to
  see waits for the next. What is on screen is never further than `DISPLAY_PRESENT_THRESHOLD_PX`
  from the face of the moment (the engine's own measure, `eyes_pending_px`), nor older than
  `DISPLAY_PRESENT_HOLD_MAX_MS` while a change waits; fast motion still goes out at every frame.
  The other layers go at the frame they change, and one drawn over an eye whose change waits
  takes the face's change with it: the panel always shows exactly a frame the engine drew. The
  same door runs in the simulator and in the host tests, where every film is checked pixel for
  pixel and held to a budget (`tests/host/test_budget.c`).
- **What the face hears**: the drawing task asks for the two sound levels at every frame
  (`display_out_set_level_source`; the application answers with the link's levels during a
  session, silence otherwise), so a voice moves the eyes frame by frame. The level is measured
  as a frame of sound is handed to the speaker, whose buffers play it 15 to 90 ms later: the eyes
  are a little ahead of the voice, never behind.
- **Cadence protection** (`src/cadence.c`): two answers to a busy core 1, in this order. Under
  `DISPLAY_CADENCE_TIGHT_BELOW` of the core left idle, larger changes wait
  (`DISPLAY_PRESENT_TIGHT_THRESHOLD_PX`, until `DISPLAY_CADENCE_EASE_ABOVE` is back): slow motion
  pays, fast motion keeps its rate. Under `DISPLAY_CADENCE_SLOW_BELOW` for
  `DISPLAY_CADENCE_SLOW_AFTER_MS` in a row, the face is redrawn at
  `DISPLAY_SLOW_FRAME_RATE_HZ` instead of `DISPLAY_FRAME_RATE_HZ` until the full rate would leave
  `DISPLAY_CADENCE_FULL_ABOVE`, so that the idle task is never starved and the watchdog never
  fires (the reason: a restart under a LiveKit session on 2026-12-17 morning). The wait lets a
  burst pass: a change of face takes the drawing to 36-46 % of the core for half a second
  (measured 2026-12-18), and the watchdog waits eight seconds. Each change of rate is logged
  (`display: rate to …`).
- **The panel's care**: the face drifts, the dot and the clock move every minute, brightness drops
  at rest and at night under a ceiling, the status card comes and goes through dark.
- **The light follows the mood** (`src/brightness.c`, pure; `brightness_face`, the one rule for
  the device and the simulator): at rest, awake and with no card in place of the face, the
  panel's level moves by `DISPLAY_BRIGHTNESS_MOOD_SWING_PERCENT` at most with the mood (gladder
  brighter; sour or tired dimmer, the two adding up; a lively face no brighter for it) and lifts
  by `DISPLAY_BRIGHTNESS_STARTLED_LIFT_PERCENT` while the face is surprised or startled. The
  effect that costs no drawing: the level is the panel's register. Never above the ceiling, a
  sour face dimmed but never put out; listening and sleep keep their levels. The log line says
  the moment (`brightness to … (at rest)`), not each point the mood moves it by.

## 8. Inputs, network, time

- **Inputs** (`inputs`): taps, double taps, a finger held (and one that stays on), strokes,
  circles, flicks (with the way they go) and tickles from the touch controller (a tickle is how
  often the finger turns back, `INPUTS_TICKLE_REVERSALS` times at `INPUTS_TICKLE_TURNS_PER_S` a
  second since it landed, however fast it goes, once it has left the tap's allowance: a finger
  trembling where it landed turns back too; one gesture per touch, so no circle after it); shake, pickup,
  free fall and the rest that follows it, face down or up, kept upside down and spin from the
  motion sensor, with the posture the eyes fall towards; the two buttons, short or held. A double
  tap whose first tap lands on a screen left alone for `INPUTS_KNOCK_CALM_MS`, counted from the
  finger's last lift, is a knock on the screen (`inputs/knock.h`): the main task asks the
  listening to open, as for BOOT, and the listening's lifecycle answers it at rest only (a knock
  never closes). A knock on the table
  and a set-down have no recognizer: their thresholds are to be read on the device first
  (`INPUTS_LOG_JOLTS`, `src/jolt.c`, logs each jolt's figures). The microphone is the
  conversation's alone: out of one it is closed (the room's sound out of a session was built,
  then left out by the owner on 2026-12-18, the code removed: COMPANION_QUALITY R19).
- **Network** (`net`): of the three networks, the highest the last scan saw that is not waiting
  after a failure; a preferred network rejoined only at rest, and only when strong enough; TLS
  verified against the public authorities or the person's own; plain HTTP only to a local address
  and only when the settings say so; the log names a network by its rank, never by its name. How
  the radio sleeps: section 10.
- **Time**: the board's clock at start, then a time server once the network answers, written back
  to the board's clock; the time zone and the night hours come from the settings.

## 9. Resilience

- **Watchdogs** on the long-lived tasks; a panic restarts the device and keeps its core dump in
  flash (`coredump` partition) until the next crash; the boot prints the last crash's summary.
- **Safe mode**: `SYS_EARLY_CRASHES_FOR_SAFE_MODE` crashes in a row, each within
  `SYS_EARLY_CRASH_WINDOW_MS` of its start, start the device with no network and no voice; the eyes
  live and a notice says so.
- **A crash ends no session silently**: the session left open is kept in flash and ended as soon
  as LIA answers after the next start, before any other request.
- **Upkeep** (`sys/upkeep`, pure; read by the main task every `UPKEEP_READ_PERIOD_MS`): the device
  restarts on its own once a night (`UPKEEP_NIGHT_*`) and when its internal memory stays under its
  floors (`UPKEEP_INTERNAL_*_FLOOR_BYTES`, `UPKEEP_LOW_READINGS` readings in a row) — only at rest,
  never within `UPKEEP_QUIET_MS` of an input, never soon after a start, so that a floor set wrong
  cannot loop, and never in safe mode, which waits for the person's restart (a restart of its own
  would light the panel each night with crashes, were the fault still there). The floors come
  from measurements (the constants' comment): the free memory's is a session's measured need over
  the internal reserve, so that a session never starts where its lowest would reach into the
  reserve; the level at which an opening actually fails is not measured yet
  ([COMPANION_QUALITY.md](./COMPANION_QUALITY.md), R4 and R10).
- **A quiet start**: an upkeep restart is clean (it counts as no crash) and asks a quiet start
  through the crash guard's memory (`crash_guard_clean_restart(…, true)`, `crash_guard_quiet`):
  the panel fades to dark, and the start after it shows no « Starting up… » and no waking eyes,
  only the state the hour wants (asleep at night: the person's last touch is taken as long ago,
  `NOBODY_SINCE_MS`, so that the minute a touch gives the eyes at night is not given by a start
  nobody asked for). A changed layout of that memory changes its mark, so that a memory another
  firmware left is never trusted.

## 10. Power and memory

Measured on 2026-12-19, at rest, plugged in; the plan's journal holds the figures
([2026-12-19 plan](../superpowers/plans/2026-12-19-companion-energie-memoire.md)).

- **Without a wattmeter**: the board's power manager reads no current (the AXP2101 gives voltages
  and a temperature). A measurement build (`CONFIG_PM_PROFILING`, in an sdkconfig fragment of its
  own, never in the firmware in use) logs every minute the time spent at each speed and the time
  each lock was held (the Wi-Fi awake, the audio port running, the panel's SPI); the milliamperes
  below are the datasheet's (ESP32-S3 v2.2, tables 5-7 and 5-9), estimates.
- **The processor's speed** (`sys/power`, `CONFIG_PM_ENABLE`): its full speed whenever either core
  runs anything, `APP_POWER_LOW_FREQ_MHZ` while both rest. ESP-IDF holds a full-speed lock for each
  core from the interrupt that wakes it to its idle task, so a frame's or a session's work is done
  as fast as without it; 80 MHz is the lowest speed still drawn from the PLL (a change then only
  changes a divider). At rest: 61 % of the time at 80 MHz, every frame on time; both cores waiting
  draw 22.0 to 36.1 mA there against 32.9 to 47.6 mA at 240 MHz. No automatic light sleep: the
  console's USB link, the 60 Hz drawing and the 100 Hz sensors stand in its way, to be measured
  first.
- **The radio** (`net`, `wifi_policy_sleep`): awake throughout a session and a join; joined and at
  rest, asleep between the access point's beacons, waking for one in `NET_REST_LISTEN_BEACONS`
  (`WIFI_PS_MAX_MODEM`). At rest the device only waits for the answers to its own rare requests,
  which wait for the next wake. Awake 5 to 17 % of the time at rest (about 70 wakes a minute),
  against 24 to 38 % in ESP-IDF's default naps, which wake at every DTIM beacon and stay up 63 to
  114 ms each time for the local network's broadcasts; the radio receiving draws 88 mA. Napping
  through a join, with the speed managed, gave up 4 joins in 10 (none in 6 awake).
- **The audio port** rests between conversations: the codec's library starts it at each opening
  and stops it at each closing, and the start leaves it stopped once the codec is configured (it
  ran from the start to the first session, its DMA and the codec's clocks for nothing).
- **The memory** (`sys/memory_census`): logged at the start and every minute (`main: alive:`),
  and around each session (`companion_app: before the session`, `after the session` with the
  session's own lowest, `settled after the session` once its tasks and connections are gone,
  `COMPANION_APP_SETTLED_CENSUS_MS` later). A lowest is the sum of each internal region's own: a
  floor. A measurement build (`CONFIG_HEAP_TRACING_STANDALONE`) also dumps, at the settled census,
  every internal allocation the session left, with its callers. On two Fish agent sessions: no
  leak; the first keeps 3.1 KB of internal allocations for good (the media chain's queues and task
  blocks, SRTP's kernel, lwIP's semaphores, the HTTP client kept for LIA) and splits the largest
  free block (37 KB to 32 KB), the second keeps 654 bytes; a session's lowest is up to 44 KB under
  its start. The upkeep's floor of free memory is that need over the internal reserve (section 9).

## 11. Proof

- **Host tests** (`tests/host/`, run in a container by `tools/host-test.ps1`): every portable
  module, compiled with warnings as errors and single-precision floats as on the device; a test
  names its sources on its first lines. The door's fixtures come from LIA's own models.
- **Mutation** on each lot: a test that cannot fail proves nothing; the plan's journal records the
  mutants each lot's tests killed.
- **A boot self-test** proves a cause before it is fixed, on the device, then is removed (the rate
  converter, 2026-12-17).
- **The simulator** (`tools/sim/`): the eye engine compiled to WebAssembly in one page, to tune
  expressions before flashing.

## 12. Build

ESP-IDF 5.5 in C. Dependencies are the ESP-IDF component manager's, pinned by
`devices/companion/dependencies.lock` (LiveKit's SDK, the display, touch, codec, WebSocket client
and audio effects components); `managed_components/` is regenerated and ignored by git. The build
tree lives outside the repository (`tools/idf.ps1`), and with it the generated `sdkconfig`:
`sdkconfig.defaults` is the configuration under version control, and `tools/idf.ps1` builds or
flashes nothing while one of its settings is missing from the generated file
(`tools/sdkconfig_guard.py`, [GUIDE_COMPANION_DEVICE.md](../guides/GUIDE_COMPANION_DEVICE.md) § 6). The firmware has a version of its own
(`PROJECT_VER` in `devices/companion/CMakeLists.txt`), independent of LIA's releases. Flash
layout: `devices/companion/partitions.csv`.
