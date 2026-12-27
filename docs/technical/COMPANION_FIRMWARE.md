# Companion firmware — architecture

> **Audience:** whoever changes the companion's firmware (`devices/companion/`).
> **Scope:** how the firmware is cut, which task owns what, how it speaks to LIA and to the voice
> providers, what keeps it standing, and how it is proven. Values are named by their constant
> (`devices/companion/config/constants.h`), never copied.
>
> **Status (2026-12-23).** Build `7fb73cee` (version 0.2.0, the full-duplex trial on; on both
> boards as `add986c5`, the same code built with the owner's settings of that day): one
> firmware for both boards (the 1.8
> and the round 1.75C: section 2, first built as `a243e560`), with the battery and the power key
> (section 10), the double tap that closes as it opens, PWR that closes the status card, the
> card's microphone bar (those as `8db0575b`, 2026-12-21), and since 2026-12-22 a cheaper face,
> a conversation that holds its breath, a bus freed at start (section 9; those as `30154cb8`),
> eyes that keep their height and frames timed by the panel's own scan (section 7; those as
> `aaf8f59a`), an end LIA never answered sent again before the next opening (section 4), a
> session's end that lets its sound go (section 5), and since 2026-12-23 the corrections of a
> cold reading: a call that met no answer is no answer (section 4), an address judged in one
> spelling (section 8), the sound's level summed in whole numbers (section 7). The 1.75C carries
> `69360cc9` since that night (21 h 16), which adds the hour and the date at the top of the
> screen, the status card's two pages with its bar for the panel's light (section 7) and the
> battery's journal (section 10). Since 2026-12-24 the 1.75C's processor sleeps while the eyes
> do, on the battery (section 10): a trial build first (`c8a4440a`, 04 h 44;
> COMPANION_QUALITY.md, R41), then the firmware itself, `cd56e882` (22 h 37; R42). The night of
> 2026-12-25 both boards took `59706341`, which adds the picture of a start (section 7; R43):
> the 1.75C from 00 h 08, the 1.8, still on `add986c5` until then, from 00 h 22. Both took
> `7a38ff1d` that evening (the 1.75C at 19 h 07, the 1.8 at 20 h 00), which adds ten scenes and
> a draw that remembers them (section 7; R44). Both carry `965c5bd3` since the night of
> 2026-12-27 (the 1.75C from 01 h 26, the 1.8 from 02 h 12): a voice that holds on a network
> that fails (section 5; R45 to R47), the strongest of the networks in reach (section 8; R48), a
> network too weak to listen, known before LIA is asked (sections 6 and 8; R49), and a network
> that comes back as fast as it was (section 8; R50).
> Setting up and using the device:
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
  `config/user_config.h` (template `user_config.example.h`, read through `user_settings.h`); each
  board's pins in its profile (`components/board/boards/`), what it is made of in
  `components/board/src/board_models.c`.
- **Memory.** Long-lived buffers are allocated once; the large ones (frames, setups, audio queues)
  in PSRAM; internal RAM is kept for what drivers and DMA need. A session's objects live and die
  with it.
- **Logs carry facts.** Counters, codes and ids; never a key, a credential, a setup or spoken words.
  That holds for the libraries' lines too: the SDK's tags that print relay credentials and
  session descriptions are kept to warnings (`wire_fish_agent.c`), and ESP-IDF's WebSocket
  transport (LiveKit's room is opened with it), whose one line on a failed opening request prints
  that request whole (the session's credential in it), says nothing at all (`voice_link_init`).

## 2. Components

| Component | Owns |
|---|---|
| `app_config` | Whether `config/user_config.h` exists, told to the compiler so that its arrival rebuilds what reads it |
| `board` | One interface for every board the firmware knows: which board it is (below), its profile (pins, panel start, sound path, the power manager's rails), the drivers of its display, touch, motion sensor, power manager (configured, read and turned off: section 10), clock, codecs and buttons, the microphone's level (`mic_level.c`), its bus freed at start (`i2c_bus_clear.c`, section 9), the pads it leaves unused made no inputs (`board_pads.c`, section 10) |
| `eyes_core` | The eye model (damped springs), expressions, scenes, the director, the rasterizer. Portable, no hardware include |
| `display_out` | The `render` task: dirty rectangles to the panel, brightness, cadence, and the layers drawn over the face (status dot, the hour and the date or the listening clock and its cost line, notices, the status card's two pages); before the face's first frame, the picture of a start (section 7) |
| `inputs` | The `sense` task: touch gestures, motion events (shake, pickup, fall, posture, spin), buttons |
| `net` | Wi-Fi over three networks and what the one in use carries, time (real-time clock, then NTP), the HTTP client |
| `lia_client` | The device door: its contract, the opening, lookups, turns, extension, credential, end; refusal codes; the session id kept in flash and the end still owed for it (`door_orphan`), and the last voice's name (`lia_client_last_wire`) |
| `voice_link` | The voice: one core, the wires behind one interface, the media (microphone, loudspeaker, half-duplex gate) |
| `companion_app` | The listening's state machine, refusals turned into notices, the meter, conversation states turned into expressions |
| `texts` | The notices in six languages and their glyphs, generated from `resources/texts.json` |
| `json_lite` | A small JSON reader and writer, allocation-free, bounded |
| `sys` | The crash guard, the persistent store, the busy watch of the cores, the bond (the days with the person), the memory census, the processor's speed and its sleep, the rule that lets it sleep, the battery's watch and its journal (section 10) |
| `livekit_trial` | The measurement probes of plan task T9 (billed when switched on): off by default (`APP_T9_*`), due for removal; written for the 1.8's codec, they refuse to run on another board. And the probes of the full duplex study, free, without a session: the echo canceller's cost (`APP_E0_AEC_COST_PROBE`, silent, either board) and the sound bench of the 1.75C (`APP_E1_ECHO_PROBE`, `src/echo_bench.c`: which place of a frame carries which input, the speaker's echo in the microphones volume by volume, what each mode of the canceller leaves of it and what a voice detector makes of that; its heard part starts on BOOT; its sums, its voice and its places are portable and held by the host tests): [2026-12-22 study](../superpowers/plans/2026-12-22-companion-full-duplex-175c-etude.md) |

### The boards

One binary runs on the Waveshare ESP32-S3-Touch-AMOLED-1.8 (V1 and V2) and the round
ESP32-S3-Touch-AMOLED-1.75C ([GUIDE_COMPANION_DEVICE.md](../guides/GUIDE_COMPANION_DEVICE.md)
§ 2), with nothing chosen at build time. The pure part (`components/board/src/`, held by the host
tests) decides and maps; the port probes and drives:

- **Which board** (`board_models.c`): the I2C bus first, on the pins both share, freed before its
  first exchange of a chip that a restart left in the middle of a reading (section 9), and the
  AXP2101's audio rail (both carry one; the 1.75C's microphone converter answers with it). Then what answers
  before any reset: the 1.8's I/O expander, or the 1.75C's ES7210 and CST9217; both at once, or
  neither, is no board the firmware knows, and nothing but the bus is driven (the face never
  starts, the log says « board not recognised »). Only then are the other pins driven: GPIO 11 is
  the 1.8's display clock and the 1.75C's touch interrupt. The 1.8's revision follows from which
  touch controller answers once its expander has reset it.
- **What it is made of** (`board_model_facts`): the screen's size and shape and the panel's first
  visible column, the touch controller (its address, how it reports, its axes against the
  screen's), the motion sensor's axes in the screen's words (`board_axes_apply`, measured on each
  board), the size of a pixel against the 1.8's (`touch_scale`).
- **How a touch reads** (`touch_report.c`): the CST820 and FT3168 by their five bytes, the
  CST9217 by ten from a sixteen-bit register, acknowledged (a frame without it is no report: it
  has one about every 30 ms during a contact, and the sense task counts none as a failure).
- **Its profile** (`boards/*.c`, private to the port): its pins, its panel's start, its resets and
  its PWR button (the power manager's key on both, read through the 1.8's expander, on a GPIO of
  the 1.75C), the power manager's rails it uses (DCDC1 and ALDO1 on both: their schematics wire
  no other), its sound path: the 1.8's ES8311 plays and records (its preamplifier put back after
  each opening, `AUDIO_1_8_MIC_PREAMP_DB`); on the 1.75C the ES8311 plays and an ES7210 records
  its two microphones (`AUDIO_1_75C_MIC_GAIN_DB`), the capture reading the first.
- **The microphone's level** (`mic_level.c`): the person's 0-100 around the gain each board was
  tuned at (50), `MIC_LEVEL_DB_PER_POINT` a point, rounded to the converter's
  `MIC_LEVEL_STEP_DB` and held within its range (`AUDIO_ES7210_GAIN_MAX_DB`,
  `AUDIO_1_8_PREAMP_MAX_DB`). Both take a new level at once; the 1.8's preamplifier is written
  again at each opening of the microphone, where its driver sets its own.

The rest of the firmware asks the board, never a pin or a model: its screen's size
(`board_display_width`, `_height`), whether it is round (`board_display_round`), its touch scale,
its clock (`ESP_ERR_NOT_SUPPORTED` on the 1.75C, which has none: the time comes from the network).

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
| `voice_ws` | `VOICE_WS_TASK_CORE` / `_PRIORITY` | The WebSocket wires' connection (`port/voice_socket.c`), one at a time and never blocked by the network: opens it, writes what waits to leave, reads and gathers each message, and hands it to `voice_link` once there is room for it |
| `voice_play` | `VOICE_PLAY_CORE` / `_PRIORITY` | A WebSocket wire's voice: blocks, conversion, runs, the renderer |
| `voice_pump` | `VOICE_PUMP_CORE` / `_PRIORITY` | A WebSocket wire's microphone: read, converted, sent |
| `voice_feed` | `VOICE_FEED_CORE` / `_PRIORITY` | Reads the codec and runs the microphone's front end, its stages called one by one (`port/front_end.c`): the noise suppression and the gain in half duplex, the echo canceller while the agent's voice sounds when the microphone stays open. Nothing else is made for it: a stop undoes what a start made, in the task that asks |
| The LiveKit SDK's tasks | `VOICE_SDK_*` | A Fish Audio agent's room; its Opus encoder runs beside `render` |

The stacks of `companion_app` and of the five `voice_` tasks are in PSRAM, which cannot be reached
while the flash is: none of them reads nor writes the store (`sys/store.h`), which refuses them
(COMPANION_QUALITY.md, R51).

Core 1 holds the face, the Opus encoder of the LiveKit wire and the microphone pump of the
WebSocket wires; it is the core the cadence protection watches. A session that leaves the
microphone open swaps the microphone's two works: the feeding, which then carries the echo
canceller, runs beside the face and below it (`VOICE_FEED_OPEN_*`), the encoder where the
feeding was (`VOICE_SDK_ENCODER_OPEN_CORE`). Which of the two holds is asked when a session's
tasks are made, of what this board's sessions do (`voice_capture_keeps_open`): the same
firmware on a board with no speaker's signal keeps the half duplex where it was measured.

## 4. Speaking to LIA (`lia_client`)

- **The contract.** Before its first opening the device reads LIA's `/config` without its key:
  `features.external_access_audio_direct_contract` (2 or more) means the door takes the wires;
  absent, the device opens the first form (`provider`: Fish Audio's agent). A 422 sends the next
  opening back to `/config`.
- **The opening** declares the wires the voice link speaks (`voice_link_wires()`, names held to
  LIA's list by `tests/host/test_wire_names.c`); the answer names the `wire`, carries the
  credential, the provider's setup, the bounds, the tariff and the spend ceiling. It waits for
  that answer longer than any other call (`LIA_OPEN_WAIT_MS`): on a weak link the network
  stack goes on sending a request again once the call has given up, and an opening given up
  at ten seconds reached LIA all the same, which opened a session for nobody
  ([COMPANION_QUALITY.md](./COMPANION_QUALITY.md) § N). The stack sends again after a first wait
  it measures on the link, then after ever longer ones (`NET_TCP_TICK_MS`):
  `tests/host/test_resending.c` holds the wait to those instants, whatever the link.
- **One queue, one task, one connection.** What waits for LIA is a job of `door_queue`, served in
  this order: a fresh credential (unless the end is pending), the lookups (the voice waits in
  silence for each), the turns in the order they were said, an extension, then the end once every
  turn before it has gone. Requests go through one HTTP connection kept open, looked at before
  each (`net/port/http.c`): one the other end has closed since is made again, an opening having
  one attempt. An answer is read whole or refused, never cut, then wiped when it carried a
  credential or a setup.
- **What a call came to is one rule** (`door_call_status`, portable, `test_door.c`): done when
  LIA's signed answer was read whole, refused by its HTTP status, unreadable when it is not the
  door's or too long, and unreachable whenever no HTTP status was read at all, whatever the
  connection says of the exchange. The connection itself says « no answer » as soon as no
  header comes (`net/port/http.c`): the HTTP client's marks are then the answer before's, and
  an end that met its deadline after a turn was once read on them as answered, its session
  forgotten while LIA held it ([COMPANION_QUALITY.md](./COMPANION_QUALITY.md) § P).
- **A session LIA no longer holds** (superseded, or ended from the web app): a lookup, a turn, an
  extension or a fresh credential answered `session_not_found` says so through one predicate
  (`door_session_gone`) and one callback (`on_session_gone`); the session closes as taken
  elsewhere and its end still goes to the door (`superseded`, as the page sends it): only an end's
  answer releases the client for the next opening. Nothing is pushed to the device: it learns it
  at its next exchange with LIA, or after `LISTEN_IDLE_TIMEOUT_MS` of silence.
- **A session a crash left open is ended, not billed on.** Its id is kept in flash while it lives;
  after the next start it is ended as soon as LIA answers, before any other request (the serial
  log says `a session the last start left open waits to be ended`).
- **Nor one whose end LIA never answered** (2026-12-22, after the owner had to end from LIA's
  page a session that kept the device out). An end that stays unanswered after its tries leaves
  the session's id where it is, in memory as in flash, and the next opening ends it first (its
  close code `device_end_unanswered`), as a restart does: the session may still hold the
  account's one voice slot at LIA, and the opening would be refused beside it. An opening LIA
  grants clears what was owed, the id kept being the new session's from there on. The rule is
  `lia_client/door_orphan` (pure, `test_door_orphan.c`, its mutants in
  `tests/host/mutants/2026-12-22-door-orphan.json`); the door's task only carries it out
  (played on the device against a stand-in of the door, 2026-12-23:
  [COMPANION_QUALITY.md](./COMPANION_QUALITY.md) § P). What
  the device cannot end is a session whose opening was granted but whose answer never reached
  it (it knows no id): there LIA's own rule answers, a device's start closing the session the
  account holds ([EXTERNAL_ACCESS.md](./EXTERNAL_ACCESS.md) § Audio Direct, ADR-424 amendment
  2026-12-22). Not exercised on the device yet: it takes a network that fails at the right
  instant.
- **Answers are LIA's own.** `tools/door_fixtures.py` writes the door's answers from LIA's models
  (`tests/host/fixtures/`), and `test_door.c` reads them whole or refuses them.

## 5. The voice (`voice_link`)

- **The core** (`port/voice_link.c`): one task, one queue of messages, the session's state, the
  half-duplex turn gate (`turn_gate.h`: the microphone shut while the voice is heard and for its
  tail; a touch cuts the voice). The wires sit behind `port/voice_wire.h`; a wire's own messages
  reach that wire alone.
- **Fish Audio agents** (`wire_fish_agent.c`): the agent's LiveKit room through the SDK; Opus both
  ways; the agent's events (tool calls, transcripts) read by `src/fish_protocol.c`.
- **The microphone's encoder** (2026-12-22): the SDK's pipeline opens Opus with the library's
  defaults, its voice mode, which cost 40 % of a core on a voice and 19 % on silence; opened in
  Opus's low-delay mode at the same rate it costs 11 to 13 % and 9 %
  (`VOICE_ENCODER_LOW_DELAY`, `port/voice_media.c`: the encoder's opening is wrapped at link
  time, as the decoder's stream already was, and only the pipeline's own encoder is changed,
  known by its thread). Measured setting by setting
  ([COMPANION_QUALITY.md](./COMPANION_QUALITY.md) § J), then in a session: the encoder's thread
  at 12 to 18 % of its core where it took 22 to 35 %, the owner understood as before.
- **A full-duplex trial** (`VOICE_FULL_DUPLEX_TRIAL`, off in use; the study and its journal:
  [the full-duplex study](../superpowers/plans/2026-12-22-companion-full-duplex-175c-etude.md)):
  on a board that gives the speaker's own signal beside its microphones (the 1.75C: profile
  `echo_reference`, `board/record_format`), a session leaves the microphone open while the agent
  speaks, whatever its wire, and the provider decides who speaks. ESP-SR's echo canceller is
  called directly (`port/front_end.c`: the one whose double talk a session judged, three cuts
  by the voice out of three), and works only while the speaker sounds the agent's voice, its
  tail included (the half duplex's own gate, `src/turn_gate.c`): with no voice in the speaker
  there is no echo, the canceller rests and the microphone goes as it is. The face is held at
  its slow rate for that same while and no other (`voice_link_cancelling`, asked at every tick
  of `companion_app`): the canceller takes 42 to 47 % of the face's core then, and the voice
  redraws both eyes at every frame. The microphone's two works change cores (§ 3). Measured:
  [COMPANION_QUALITY.md](./COMPANION_QUALITY.md) § K (what each stage costs), § L (sessions
  through ESP-SR's all-in-one front end, since removed: it kept 31 KB of a session's memory)
  and § M (the stages called one by one: the memory given back, the same samples, the load).
  A trial's session says where it stands every few seconds (`VOICE_TRIAL_REPORT_EVERY_MS`),
  who begins to speak, when the agent's voice is heard, and which of the agent's messages the
  device does not act on (their type alone). A trial's build, never the default: the session
  that judges this front end is still to be played.
- **A microphone that does not start, or that stops being given anything** ends its session
  (`voice_capture_failed`, read at every tick of the link; `VOICE_LINK_END_NO_MICROPHONE`): the
  screen says « Voice unavailable », where a session once stayed open before someone it could
  not hear. The capture library reads neither failure.
- **A session's end lets its sound go** (`voice_media_rest`, called where a session is declared
  over, whatever the wire): the renderer is reset and the speaker's device closed, the
  microphone already stopped. The speaker's device is never closed between
  (`port/voice_speaker.c`): the port it shares with the microphone is kept by the codec's
  library, which lost the port's clock when a speaker was closed and opened again while the
  microphone ran, and the third session after a start heard nobody
  ([COMPANION_QUALITY.md](./COMPANION_QUALITY.md) § O).
- **A door that is busy is asked again** (`companion_app/src/listening.c`): LIA keeps an
  account's slot while it closes the last session's books (a direct session's words leave as a
  turn of the chat: 17 to 28 s measured), and refuses a start meanwhile; the device then asks
  by itself, `LISTEN_REOPEN_FIRST_MS` after the first refusal and every
  `LISTEN_REOPEN_EVERY_MS` after, `LISTEN_REOPEN_TRIES` times at most, within what one key may
  ask the door in a minute. The line says « Hold on… », or « Finishing the last one… » when
  LIA says so itself (`session_closing`, a LIA that tells the two apart). A press during the
  wait gives the attempt up. Seen on the device (2026-12-23, build `7fb73cee`): a start pressed
  3 s after a session's end met `session_closing` three times and was granted at its fourth
  asking, 26 s after the press ([COMPANION_QUALITY.md](./COMPANION_QUALITY.md) § O). What stays out of the device's reach: a session LIA opened whose
  answer never arrived holds the slot until LIA runs the rule that lets a device's start close
  it ([EXTERNAL_ACCESS.md](./EXTERNAL_ACCESS.md)).
- **The WebSocket wires** (`wire_ws.c`): one TLS socket, the provider's protocol in portable code —
  `src/realtime_protocol.c` (Fish Audio's Realtime, OpenAI's GA protocol), `src/gemini_protocol.c`
  (Gemini Live), `src/elevenlabs_protocol.c` (ElevenLabs agents), framed by `src/ws_frames.c`.
  The setup LIA rendered is sent as it is; a frame that ends the session ends what follows in it.
- **Their socket** (`port/voice_socket.c` over `src/ws_framing.c`, 2026-12-25) is the firmware's
  own, as a browser gives its page one: what is sent is queued (`VOICE_WS_BACKLOG_BYTES`, the
  microphone's share `VOICE_WS_MIC_BACKLOG_BYTES`) and never waits for the network, what arrives is
  told as whole messages, and the end is told once, with how it came. ESP-IDF's client did
  neither: its sending gave the connection up as soon as the network took nothing for its wait,
  and a frame half received held its task, and whoever closed it, for good. One task carries the
  connection and never blocks, a name's resolution apart: a press ends a conversation at once on
  a network that has stopped. An opening refused at once is tried again while it is young
  (`VOICE_WS_OPEN_AGAIN_MS`).
- **A network that stops** costs nothing it gives back in time. Past `VOICE_WS_SLOW_MS` with
  something waiting to leave and nothing moving either way, the person is asked to wait
  (« Hold on… », `voice_link_stalled`), as often as it lasts; past `VOICE_WS_STALL_MS` the
  connection is given up, the session ends on « Connection lost », and the next press opens
  another. What still comes counts as much as what leaves: a provider may read nothing while it
  writes a long answer. A network gone nine seconds is outlived whatever the link
  (`tests/host/test_resending.c`).
- **A network that is slow, or that loses**, is what these voices suffer from most: they must
  deliver everything, in order. A connection carries at each round trip what the stack may leave
  unanswered, and waits, whole, for what is sent again. Both are set in `sdkconfig.defaults`,
  each with its measure (`CONFIG_LWIP_TCP_SND_BUF_DEFAULT` and `CONFIG_LWIP_TCP_WND_DEFAULT`;
  `CONFIG_LWIP_TCP_TMR_INTERVAL`): with ESP-IDF's own values the person was heard in pieces, or
  not at all, from a round trip of about a tenth of a second.
- **What there is no room for waits at the provider's**: a message is read off the connection only
  once the link's queue (`VOICE_LINK_QUEUE_KEPT` places kept for what the application asks) and
  the voice's (`VOICE_PLAY_RING_BYTES`) can take it. Neither a burst of messages nor an answer
  longer than the memory loses a piece. An answer sent at once is taken in by steps of
  `VOICE_AHEAD_MS`, one more each time core 0 has run out of other work (`src/read_ahead.c`,
  `test_read_ahead.c`): the device's other tasks keep their turn, and the voice still comes as
  fast as the core is free, what the provider says after it (a cut) not far behind.
- **How a session ended is told to LIA** with its end (`detail`: the link's own words, a code and
  the provider's reason, the Wi-Fi's level, the internal memory left at its lowest, the loudest
  the microphone and the voice were, how many of the microphone's chunks found the network too
  late), so that a conversation held far from a serial cable can be explained from LIA's log.
  Never a word spoken, nor an address.
- **Reconnection** (`src/ws_close.c`, the page's rule): a session holding a resumption handle
  (Gemini's) goes on over a new connection after a `goAway` or any close but a normal one,
  `VOICE_WS_RECONNECT_ATTEMPTS` times in a row at most, asking LIA a fresh credential
  (`/credential`); the credential an extension answers renews the connection at once.
- **The microphone** (`voice_pump.c`): the media's source read directly (not through the SDK's
  capture), in blocks of one size, converted to the wire's rate. The port it shares with the
  speaker keeps one format for both, without a lock, in the codec's library: the two are opened
  and closed one after the other, never together (`board_audio_open`, `board_audio_close`).
- **The voice** (`voice_player.c`): queued in PSRAM as it arrives, gathered into blocks of
  `VOICE_PLAY_BLOCK_MS`, converted by the player to the speaker's rate, then handed to the
  renderer, which only spreads it on two channels. Played in runs: a lead first
  (`VOICE_PLAY_PREFILL_MS`), fades in and out (`VOICE_PLAY_FADE_MS`), a part block completed with
  silence only when the lead measured by the clock is spent. A cut drops what waits, here and in
  the renderer; a renderer that holds nothing is asked nothing (it has no task before a session's
  first frame).
- **The rate converter's rule** (measured 2026-12-17, [COMPANION_QUALITY.md](./COMPANION_QUALITY.md)
  § 5): one block size per converter, offered exactly the room it announces.

## 6. The listening and the app (`companion_app`)

- **The listening** (`src/listening.c`): idle, opening, joining, live, closing; pure code with an
  injected clock, an event in and the actions out. A session ends on the button, a long silence
  (`LISTEN_IDLE_TIMEOUT_MS`, a lookup in flight holding it), its cap, the spend ceiling, the
  provider, a lost network or a takeover. A rolling cap is extended in silence before its
  deadline and, not extended in time, ends there like a bounded one, as the page ends it (LIA
  refuses an extension past the cap). A network that stops under a conversation is said while it
  lasts, and holds no silent session open. Closing waits for the voice to be gone before ending at the
  door, so that the last exchange reaches LIA first, and no wait lasts for ever
  (`LISTEN_*_MAX_MS`): an answer lost leaves the device at rest, never stuck. Back at rest, an
  attempt says once how it ended and how long the voice was there, its closing apart.
- **A network too weak for the voice** launches nothing, and the screen says so
  (`NOTICE_WIFI_WEAK`): at the press, by what the last voice opened asks
  (`voice_link/voice_need.h`, that voice kept across restarts: `lia_client_last_wire`); then,
  once LIA has said which voice the account has now, by that one's: its room is never joined and
  the session ends at the door, an error « never joined » in LIA's books. What the network said
  last may be `NET_LINK_EVERY_MS` old, and at the edge of its reach it changes sooner: at a press
  one that looked strong enough is asked again, and LIA only once it has answered. An answer that
  does not come within `LISTEN_NETWORK_MAX_MS`, or an access point that never gives any, holds
  nothing back. After a press held back the network is asked again at once, and another within
  `LISTEN_WEAK_AGAIN_MS` asks LIA all the same: the person may have chosen a lighter voice there.
  At rest the red dot blinks for as long as it is so (`layer_dot_blink`). What the network
  carries, and when it is believed: section 8.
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
  answer a new scene in a row. An answer may be a gag (`GAG`, and `GLAD_GAG` for a glad face):
  played at rest only, a conversation getting the next answer down. Playing dead is one
  (`EYES_SCENE_PLAY_DEAD`: a cross for each eye, still, then one eye opens to look), with the
  ghost (`EYES_SCENE_GHOST`), when the device is shaken again within the reactions' memory
  (`EYES_TAP_MEMORY_MS`); a landing after a fall draws among a sigh of relief, those two and
  stars; a pickup startles, or bursts the eyes out of their skin (`EYES_SCENE_BIG_TAKE`); never
  the same answer twice running.
- **The draw of the scenes at rest** (`eyes_cast_scene`, `src/react.c`, since 2026-12-25). The
  weight the mood gives a scene (`k_casting`, held between a floor and a ceiling) is multiplied by
  how much of itself the scene has back since it last played: nothing for the next
  `EYES_SCENE_HELD_BACK` scenes, then the square of its share, whole after `EYES_SCENE_MEMORY` of
  them. Every scene of a face at peace weighs about the same, but for the two that are seldom by
  nature (a sneeze, a ghost). Before, the eleven oldest scenes took four fifths of the draw and
  only the last three were held back. A visit in which the device is played with outlasts that
  memory: two or three of its twenty scenes come back (COMPANION_QUALITY.md, R44). The bench that tunes the
  weights replays the draw alone; the tests hold it on a hundred thousand draws a mood, and hold
  one film of the engine to the same figures (`test_react.c`).
- **Acts of its own** (`own_act_of`, `src/director.c`): the day's surprise and the battery that
  runs low (`EYES_EV_BATTERY_LOW`) are not things done to the face. They wake nobody, do not count
  as someone being there, and are nothing out of rest. Asleep, the surprise is missed; the
  battery's agony (`EYES_SCENE_AGONY`) is kept for whoever wakes the eyes (`eyes_t.owed`). The
  application says the battery in words first, always: a gag never stands alone for a state of
  the device.
- **A gag's own motion** (`eyes_step_t.flags`, since 2026-12-25): a step may burst
  (`EYES_STEP_SNAP`: a spring that rings, `EYES_SNAP_SPRING_*`), melt (`EYES_STEP_OOZE`: one that
  takes seconds, `EYES_OOZE_SPRING_*`) or hold its pose without a breath (`EYES_STEP_HOLD`: a
  held pose costs nothing). Every gag stays under what a face that speaks asks of the display, in
  outlines, bytes and bands a second (`test_budget.c`,
  `no_gag_costs_more_than_a_voice_that_speaks`).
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
  eye is pressed against a wall that then opens. On a round screen (`eyes_config_t.screen_round`)
  the pair is also kept in the disc: each eye by its rounded box, the pair brought back towards
  the middle by the least move that puts both in, onto the arc (`keep_pair_in_disc`; a scene that
  leaves opens the disc as it opens the edges); and gravity's falls are worked out on the disc
  (`eyes_stage_round_rooms`), so the eyes land on the arc at `EYES_GRAVITY_FLOOR_PX` from it and
  bounce off it, as off an edge of the 1.8.
- **The eyes keep their height** (the owner's rule, 2026-12-22: « sauf scène ou tête en bas,
  laisser les yeux bien centrés verticalement »; `gravity_pull` in `eyes.c`): what the device
  feels rolls the two eyes across the screen, as marbles, and flings them apart in a twirl, but
  no tilt, lift, push or twirl moves the pair up or down, standing or lying flat. One posture
  does: upside down, they fall to the top edge, from `EYES_UPSIDE_DOWN_FROM_G` of gravity
  towards it and not before (`upside_down_of`), so a device lying on a desk that leans towards
  its top edge, or taken in hand from there, keeps its eyes where they are (the postures the
  owner's device felt that day are the test's: 0.13 g towards the top edge on the desk, 0.80 g
  towards the bottom one in the hand). Until then a flat device was a tray the eyes rolled down
  every way, and the pair sat above its place on that desk.
- **The screen's shape** (`display_out/src/screen_layout.c`, one door read by the device, the
  simulator and the tests): a rectangle keeps every default; a round screen has no corner, so
  the dot glows at its top, in the middle, the face looking for its light there
  (`eyes_config_t.light_on_top`: the scene `EYES_SCENE_CHECK_LIGHT` plays its variant for the
  top, and the status still names it), and the notice sits higher, fitted to the disc's chord at
  its lowest row (`DISPLAY_NOTICE_ROUND_*`). The eyes keep their size in pixels on both screens,
  their centre line `EYES_CENTER_ABOVE_MIDDLE_PX` above the middle.
- **Drawing**: each eye's outline as soft-edged coverage (one blur, worked out exactly down each
  column), band by band (`DISPLAY_BAND_PIXELS` a band: a screen's width decides its lines, the
  internal memory it takes the same on both boards); only the rectangles that changed are sent to
  the panel; no full-screen buffer. The shapes an eye cannot morph into (a heart, a spiral, a drop,
  a cross, a star: `src/sprite.c`) are masks baked once at start, as soft as the eyes, drawn scaled
  and turned.
- **An eye's corners** (`src/outline.c`) are rounded by a disc rolled inside its shape. The disc
  goes from point to point and to the last places it can take between two of them, against each
  side and into each sharp corner, its radius changes evenly, and the outline says where its light
  begins and ends to a part of a pixel (`x_from`, `x_to`). Kept to whole points and whole steps
  (until 2026-12-25), the tip of an eye cut to a point waited for a lid that moves slowly, then
  jumped a column: up to 139 levels of 255 at one pixel for a change under half a pixel, now 62
  (`test_outline.c`, `test_raster.c`). Where the two eyes meet (a cyclops, a periscope) a pixel
  takes the more lit of the two, never their sum: they are one eye.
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
  redrawn in its place costs none of the eyes' work.
- **Presenting** (`src/present.c`, one door: `present_frame`): a change of the face too small to
  see waits for the next. What is on screen is never further than `DISPLAY_PRESENT_THRESHOLD_PX`
  from the face of the moment (the engine's own measure, `eyes_pending_px`), nor older than
  `DISPLAY_PRESENT_HOLD_MAX_MS` while a change waits; fast motion still goes out at every frame.
  The other layers go at the frame they change, and one drawn over an eye whose change waits
  takes the face's change with it: the panel always shows exactly a frame the engine drew. The
  same door runs in the simulator and in the host tests, where every film is checked pixel for
  pixel and held to a budget (`tests/host/test_budget.c`).
- **By the panel's scan** (2026-12-22, after the owner saw the eyes torn on fast sideways
  motion). The panel redraws itself from its own memory, row after row; rows written while that
  scan crosses them show the new image on one side of the crossing and the old one on the other
  for one redraw. The panel says when a scan ends: its tearing signal, on GPIO 13 of both boards
  (`LCD_TE` on their schematics; the panel's start turns it on). `board/port/panel_sync.c` stamps
  each change of that line in an interrupt and keeps a few for the drawing task
  (`board_display_sync_take`); `scan_clock` (portable, `src/scan_clock.c`) follows the scans'
  rhythm from them, whichever level is the short one, through instants served late or lost, and
  trusts nothing that is not a panel's (a rate a tenth off the frames', no short level, noise,
  silence). The drawing task then makes its frames at the panel's own rhythm (59.0 redraws a
  second on the 1.75C, not 60), each started so that what comes before its sending is done as the
  scan leaves the face's rows; it sleeps to that instant on a timer and sends its rectangles in
  the order the scan will meet them (`frame_plan_order`): every row then shows the new image at
  the same redraw. A frame never goes for the redraw of the one before, and a frame of the other
  layers alone (the dot that breathes) leaves the rhythm to the face. Without the signal the
  frames come by the clock and go as soon as they are ready, as they did; the log says which
  (`panel scan followed`, `no tearing signal from the panel`), and a line a minute counts the
  frames the scan crossed (`display scan:`). `DISPLAY_SCAN_GATE` 0 builds the measurement that
  counts without waiting ([COMPANION_QUALITY.md](./COMPANION_QUALITY.md), R32). A line whose
  edges come faster than any panel's (noise, a panel that would pulse at every row) is left alone
  for good and said once: `board/sync_watch` (portable) judges how fast the edges came, the ones
  the full store lost included, so a drawing task that was held up and finds the store full is
  no reason to leave a panel's line.
- **What a frame works out once** (2026-12-22, measured section by section with
  `EYES_PROFILE_SECTIONS`): what depends on the time between two frames and on a setting alone
  is kept from one frame to the next while both stay the same (`eyes_kept_steps_t`): the step of
  each kind of spring, of the eye that trails and of the mood, and the share of every follower,
  one for each time in use (`eyes_follow`; none has to be declared). The drawing task gives the
  face a whole number of periods for a frame that came within `DISPLAY_CADENCE_STEP_SLACK_US` of
  one (`cadence_step_us`; what a whole step took or left is owed to the next frame, so the
  face's clock stays the frames' own). On the round screen the rooms of a fall are read off
  their closed form, and whether the pair fits is the disc's own answer, as for any pose
  (`eyes_stage_round_rooms`, `eyes_stage_in_disc`).
- **What an eye costs, and what is spared** (2026-12-22, measured on the 1.75C part by part,
  `EYES_DRAWN_*`): preparing an eye then drawing it takes about 1.7 ms (sampling its shape 380 µs,
  its cells 235, the blur across columns 90, its soft rows 900, its whole rows and blocks 160),
  with no single hot spot: the shape is some 500 cycles a column, twice a column. Two things are
  spared, to the same picture: a column whose soft rows are its neighbour's (a straight edge, a
  lid cut flat) is laid from what the neighbour kept (`eyes_column_t.alike`), and an eye with no
  bend, no arched lid and no curved cheek is spared the division that says how far across it a
  column is (`eyes_shape_column`). Tried and taken back out the same night: tables of each
  cell's soft edge, which cost in preparing an eye what they saved in drawing it once someone
  speaks.
- **A conversation holds its breath** (the owner's decision, 2026-12-22): at rest the face
  breathes, seen; in a conversation the last breath dies away in under a second and the pose is
  held between two beats (a glance, a blink, a nod, the voice), which sends nothing to the
  screen. On the host's films the eyes are worked out 21.7 times a second while it listens in
  silence (51.1 before), 22.0 while it thinks (47.4); 92.7 while it speaks (96.0), where the
  voice moves the face. Measured on the 1.75C by the silent load probe the same day, the
  drawing still takes 21 % of its core while the person speaks and 36 % while the assistant
  does: what remains is the voice's own animation, the next thing to rework.
- **What the face hears**: the drawing task asks for the two sound levels at every frame
  (`display_out_set_level_source`; the application answers with the link's levels during a
  session, silence otherwise), so a voice moves the eyes frame by frame. The level is measured
  as a frame of sound is handed to the speaker, whose buffers play it 15 to 90 ms later: the eyes
  are a little ahead of the voice, never behind. Both levels are one function's
  (`voice_link/src/pcm_level.c`, portable): the squares summed in whole numbers, one root and
  one logarithm a frame, on a processor whose double arithmetic is software
  ([COMPANION_QUALITY.md](./COMPANION_QUALITY.md), R36).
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
  at rest and at night under a ceiling, the status card comes, goes and turns its page through
  dark.
- **The light follows the mood** (`src/brightness.c`, pure; `brightness_face`, the one rule for
  the device and the simulator): at rest, awake and with no card in place of the face, the
  panel's level moves by `DISPLAY_BRIGHTNESS_MOOD_SWING_PERCENT` at most with the mood (gladder
  brighter; sour or tired dimmer, the two adding up; a lively face no brighter for it) and lifts
  by `DISPLAY_BRIGHTNESS_STARTLED_LIFT_PERCENT` while the face is surprised or startled. The
  effect that costs no drawing: the level is the panel's register. Never above the ceiling, a
  sour face dimmed but never put out; listening and sleep keep their levels. The log line says
  the moment (`brightness to … (at rest)`), not each point the mood moves it by.
- **The person's level** (`brightness_config_set_level`, `brightness_level_of`): the light bar
  of the status card sets the level while the companion listens, from
  `DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT` to the person's ceiling. Rest, sleep and what the mood
  moves are the template's, at their share of that level, so that listening stays brighter than
  rest and rest than sleep; at `DISPLAY_BRIGHTNESS_ACTIVE_PERCENT`, where a device starts,
  every level is the template's own. The render task follows the bar frame by frame while a
  finger moves it (`layer_card_bar_moving`); the main task keeps the level once the finger
  lifts (`light` in the store) and gives it back at the next start (`display_out_set_light`).
  A card is read: with the status card in place of the face the light is rest's, never the
  dim one of closed eyes, whatever the eyes behind it do, so that the bar can be found again
  with the level at its lowest.
- **The hour and the date** (`src/layer_clock.c`, `texts_date`): while nothing is counted, the
  hour (« 14:24 ») and the date in the person's language (« 23 déc. », « Dec 23 »,
  « 12月23日 »: one pattern a month in `resources/texts.json`) stand in the middle of the top,
  `DISPLAY_CLOCK_DATE_GAP_PX` apart, and move with the dot each minute: nothing stays still.
  On the round screen, where the dot is in the middle of the top, the hour is on its left and
  the date on its right. A session's count takes their place through a fade, never beside
  them; no hour while the time is not known, nor at night (the eyes sleep, the panel is at its
  dimmest). The main task writes them when the minute changes (`tell_the_hour`). A line is
  looked up only by the bands that reach it: the face's bands pay nothing for it (measured:
  COMPANION_QUALITY R38).
- **The status card** (`src/layer_card.c`): two pages in place of the face, in a round PWR
  drives (the owner, 2026-12-23: « clic 1 page state, clic 2 les barres, clic 3 écran et de
  manière cyclique »). PWR shows its rows, alone on the first page; pressed while they are
  there it turns to the second, the bars (volume, microphone, light); pressed again it gives
  the face back (`layer_card_next`, the one door after the showing; a card with no bar has
  one page, and the second press takes it away). The page turns through dark as the card
  itself comes and goes (`LAYER_CARD_TURNING`: the panel dims, the whole screen is redrawn,
  the panel comes back); a press while it turns takes the card away, so three quick presses
  are the whole round. Left alone it leaves by itself from either page, and comes on its rows
  the next time. A finger on the card holds it there; only one that lands on the bars moves a
  bar: a finger down on the rows when the page turns, or put down while it turns, has none on
  the page that comes. Two dots at the bottom say which page is shown; a card with no bar has
  no dot. A bar keeps within its bounds and its length is its range, so its knob goes from one
  end of the track to the other; a bound that is no step is a value too. The bars are as long
  as each other, on the round screen across the shortest chord of their page. Its rows and
  bars are built in static memory, and the function that fills them is kept out of the main
  task's entry, as the one that writes the hour is: folded into it, what they hold stood on
  that task's stack for the device's whole life (COMPANION_QUALITY R37).
- **The picture of a start** (`src/layer_splash.c`, pure; `show_the_picture`; the owner,
  2026-12-24: « au démarrage, possible d'avoir un splashscreen […] ? », « rond comme l'écran du
  1.75C et laisser carré pour le 1.8 »): before the face's first frame, a picture fades in,
  stays and fades out (`DISPLAY_SPLASH_*`), as bright as a face at rest at the person's level.
  It sits in the middle of the screen, black around it; on the round screen it is cut round,
  no pixel lit that is not wholly on the disc. The firmware carries one picture for each
  screen it knows, as wide as it is (`resources/splash_<side>.rgb565`, the panel's own pixels,
  baked from `resources/splash.png` by `tools/splash/bake.ps1`; what a colour loses in 16 bits
  is spread over its neighbours, for a dark gradient not to show as bands), and shows the
  largest the screen holds whole. Short on purpose, a still picture being what marks an AMOLED
  panel; it delays nothing but the face, the network being joined meanwhile. What the other
  tasks tell the display is taken as it shows, their queue being short; a restart or a turning
  off asked then ends it. None on a start the device made on its own (an upkeep restart shows
  nothing of its own), nor in the safe mode, which starts as little as it can.

## 8. Inputs, network, time

- **Inputs** (`inputs`): taps, double taps, a finger held (and one that stays on), strokes,
  circles, flicks (with the way they go) and tickles from the touch controller (a tickle is how
  often the finger turns back, `INPUTS_TICKLE_REVERSALS` times at `INPUTS_TICKLE_TURNS_PER_S` a
  second since it landed, however fast it goes, once it has left the tap's allowance: a finger
  trembling where it landed turns back too; one gesture per touch, so no circle after it); shake, pickup,
  free fall and the rest that follows it, face down or up, kept upside down and spin from the
  motion sensor, with the posture the eyes fall towards; the two buttons, short or held. A double
  tap whose first tap lands on a screen left alone for `INPUTS_KNOCK_CALM_MS`, counted from the
  finger's last lift, is a knock on the screen (`inputs/knock.h`): the main task hands it to the
  listening, whose lifecycle takes it as a press of BOOT in every phase (it opens, and closes;
  2026-12-21, at the owner's request). A button found held when the inputs start is no press
  until it has been let go (`inputs/buttons.h`): the press that turned the device on is not one.
  PWR pressed while the status card is there takes it on (`display_out_next_card`: from its
  rows to its bars, from its bars away at once, a finger on the card no longer holding it:
  section 7). A knock on the table
  and a set-down have no recognizer: their thresholds are to be read on the device first
  (`INPUTS_LOG_JOLTS`, `src/jolt.c`, logs each jolt's figures). The gestures' distances and
  speeds are written in the 1.8's pixels and scaled by the panel's pixel size
  (`gesture_config_scale` with `board_display_touch_scale`): the same motion of a finger reads
  alike on both screens; their times are not scaled. The microphone is the
  conversation's alone: out of one it is closed (the room's sound out of a session was built,
  then left out by the owner on 2026-12-18, the code removed: COMPANION_QUALITY R19).
- **Network** (`net`, `src/wifi_policy.c`): of the three networks, the strongest the last scan saw
  that is not waiting after a failure; one alone in reach is joined whatever its strength, two as
  strong as each other in their order in the settings, and one that could not be joined gives way
  to the next strongest. Joined, the device looks around every `NET_WIFI_LOOK_EVERY_MS` of rest,
  never in a conversation, and leaves for another only when that one is at least
  `NET_WIFI_MOVE_GAIN_DB` stronger; one it could not join then is left alone longer and longer, up
  to `NET_WIFI_MOVE_RETRY_MAX_MS`. A change takes about eight seconds without a network, and the
  connection kept with LIA is closed with it (`drop_if_over`): the next call opens another. The
  signal alone is judged, not what the network leads to. The radio does without the 802.11b
  rates, the slowest: with them, a network that had failed for a moment stayed too slow for a
  voice, at the same signal, until the device joined it again (COMPANION_QUALITY.md, R50). An
  access point may take no device without them: one that keeps refusing is tried with them once
  in `NET_WIFI_OLD_RATES_TRY` joins (`wifi_policy_old_rates`), some twenty-five seconds later. TLS
  verified against the public authorities or the person's own; plain HTTP only to a local address
  and only when the settings say so, an address being judged in the one spelling the device
  reads as the network stack does (four decimal numbers, none with a leading zero: the stack
  reads `010.1.1.1` as 8.1.1.1 and `0x08080808` as 8.8.8.8, and neither is local,
  `src/url_policy.c`); the log names a network by its rank, never by its name. How
  the radio sleeps: section 10. What the transport security does not do: a certificate's dates
  are not checked (ESP-IDF's default, `CONFIG_MBEDTLS_HAVE_TIME_DATE` unset; set, a device that
  does not know the hour yet, the 1.75C before the time server answers, would reach nobody), and
  no certificate is revoked for it. Not decided either way: read on 2026-12-23.
- **What the network carries** (`src/link_probe.c`, `src/link_watch.c`, pure;
  `port/link_echo.c`): the signal alone does not tell, so the device asks. `NET_LINK_ECHOES`
  echoes (ICMP) of one full frame each go to the network's gateway, `NET_LINK_WINDOW` at most on
  their way at once; what came back over the time it took, `NET_LINK_LOSS_COST_MS` counted for
  each one lost, is what it carries each way. It is asked `NET_LINK_FIRST_MS` after a join or a
  conversation, then every `NET_LINK_EVERY_MS` of rest, as soon as the signal moves by
  `NET_LINK_SIGNAL_STEP_DB`, and at a press, before LIA is or once it was held back; never in a
  conversation, whose air it would take: one that begins cuts it short. What each voice asks is
  worked out from its protocol's own frames, and held to them by `test_voice_need.c`. A press is
  held back on a certainty, never on a doubt, since a device that refuses to listen on a good
  network is the worse failure: under `NET_LINK_PLENTY_BYTES_PER_S`, little more than the most
  demanding voice asks since a press waits for the answer, it is asked twice and the better one
  kept; a gateway that never answered says nothing; at `NET_LINK_STRONG_DBM` or more a slow answer is
  taken for the gateway's own pace, and further away only one under half that pace is believed;
  without a network at all, only after `NET_LINK_GRACE_MS`, since a change of network takes some
  seconds. It reads the way to the gateway, not the internet beyond it.
- **Time**: the board's clock at start, then a time server once the network answers, written back
  to the board's clock; the time zone and the night hours come from the settings. The 1.75C has
  no clock: its time comes from the network alone, and until then the night hours are unknown.

## 9. Resilience

- **Watchdogs** on the long-lived tasks; a panic restarts the device and keeps its core dump in
  flash (`coredump` partition) until the next crash; the boot prints the last crash's summary.
- **Safe mode**: `SYS_EARLY_CRASHES_FOR_SAFE_MODE` crashes in a row, each within
  `SYS_EARLY_CRASH_WINDOW_MS` of its start, start the device with no network and no voice; the eyes
  live and a notice says so.
- **A crash ends no session silently**: the session left open is kept in flash and ended as soon
  as LIA answers after the next start, before any other request.
- **A task held beyond its deadline restarts the device** (`VOICE_LINK_BUSY_MAX_MS` for the
  voice's): the last net, which a network that stops must never reach. Nothing in the voice waits
  for the network without a bound, and no task that ends asks for memory to do so (`voice_feed` is
  deleted by whoever stops it: ESP-IDF restarts the device when a task made with its own memory
  deletes itself and none is left).
- **A restart that cuts an exchange with a chip** (`board/i2c_bus_clear.c`, pure; `free_i2c_bus`
  in the port): a restart may fall anywhere, and a chip that was being read goes on sending: it
  holds the bus's data line low for as long as nobody clocks it (the power manager held it through
  a whole flash). No exchange can begin on a held line, and the first one a start makes asks the
  power manager who it is: lost, the session ran with neither battery nor power key until the
  next restart (seen once in some 185 starts on 2026-12-22, then played on purpose, section 11).
  So before the bus's driver takes the two pins, the board reads the data line: held, it pulses
  the clock until the chip lets go (`I2C_BUS_CLEAR_CLOCKS` at most: a byte and the
  acknowledgement the chip then waits for), closes the exchange with a stop, and says so
  (`board: i2c: a chip held the data line … freed in N clocks`); a line nobody holds gets no edge
  at all, since a chip cut while it was written to holds nothing and would take a clock for one
  bit more. A power manager that does not start is said with its cause
  (`board: power manager not started: …`).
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
([2026-12-19 plan](../superpowers/plans/2026-12-19-companion-energie-memoire.md)). The battery
and the power key (2026-12-21) follow the AXP2101's datasheet and both boards' schematics
([2026-12-21 plan](../superpowers/plans/2026-12-21-companion-amoled-175c-plan.md)); a real
cell's first whole discharge, the eyes asleep, was read on 2026-12-24 (COMPANION_QUALITY.md,
R40), the first of the firmware whose processor sleeps with them on 2026-12-25 (R42); its
life awake and in a conversation is still to be measured (R29).

- **The power manager, set at start** (`board_power_configure`, `port/pmu_axp2101.c`; the values
  computed by `src/axp2101.c`, held by the host tests): the rails the board's profile names and no
  other (DCDC1 and ALDO1 on both boards); the cell charged at half `COMPANION_BATTERY_MAH`
  (`axp2101_charge_ma_for`, the register's step at or under it, a slow 100 mA for an unknown
  capacity), to 4.2 V, ending at 25 mA, with a 50 mA precharge; the gauge and the battery's
  voltage and temperature read; the charge light's pin, wired to nothing, left out; the power
  key's times (`BATTERY_POWER_ON_PRESS_MS` to turn on, `BATTERY_POWER_CUT_PRESS_MS` for the
  power manager's own cut, a cut and not a restart); the power-off voltage
  (`BATTERY_CUTOFF_MV`, against the chip's 2.6 V, too deep for a LiPo cell); the cell cut from
  the board while it is off (the datasheet's 40 µA).
- **The temperature** (`meet_the_sensor`): both boards carry a 10 kΩ thermistor on TS. Read once
  at start with its 50 µA source; when it reads as a sensor, it guards the charge with the JEITA
  profile at the datasheet's default thresholds (no charge under about 0 °C or over about 55 °C,
  half the current under about 10 °C, 4.1 V over about 45 °C; the profile's default comes from
  each chip's eFuse, so it is written, and read back into the log). Otherwise TS is left out of
  the charge, which an open pin would stop.
- **The battery's watch** (`sys/battery_watch`, pure; read by the main task every
  `BATTERY_READ_PERIOD_MS`): « battery low » once at the gauge's `BATTERY_LOW_PERCENT`, re-armed
  over `BATTERY_REARM_PERCENT` or plugged in; turned off cleanly once the voltage stays at or
  under `BATTERY_EMPTY_MV` for `BATTERY_EMPTY_READINGS` readings (a voltage not read is no empty
  cell, one dip under a conversation's draw is not the end), never on USB.
- **The battery's journal** (`sys/battery_journal`, pure; fed by the same reading): the serial log
  is read on USB, where nothing discharges, so what the gauge says on the battery is noted in the
  flash's memory and said at the next start (`battery: journal: …`, the oldest line first; on
  USB, restarting the device is how the journal is read). A line,
  `run;seconds;hhmm;percent;mv;doing;light;supply;slept`, at once when the supply changes and at
  the first reading of a start on the battery; on the battery, when what the device does changes
  (`r` at rest, `s` the eyes asleep, `t` a conversation) and every `BATTERY_JOURNAL_PERIOD_MS`, no
  two such lines closer than `BATTERY_JOURNAL_MIN_GAP_MS`; a last one (`o`) as the device turns
  off. Its last field is the share of the time since the line before that the processor slept
  (`battery_journal_slept_percent`; a line noted before 2026-12-24 has eight fields): the sleep
  is held off whenever the network is not joined, so a dip of it while the eyes sleep tells of a
  network lost. Plugged in, nothing is noted and nothing is written. The lines go round a ring of
  `BATTERY_JOURNAL_LINES` places (`sys/battery_journal_keep`, a text each in the key-value
  partition, the oldest overwritten). The flash is not written while a conversation runs
  (clearing a page of it holds every task for tens of milliseconds): its lines, the first
  `BATTERY_JOURNAL_WAITING_LINES`, wait for its end. Nothing in the safe mode. A gauge's percent is
  1 % of the cell: a state's share reads over tens of minutes, not over one.
- **Turning off** (`power_off_cleanly`, PWR held `INPUTS_BUTTON_PWR_LONG_MS` or the cell at its
  end): a session under way is ended at LIA (`APP_POWER_OFF_END_WAIT_MS` at most), the bond's
  facts written and the journal's last line, the panel faded, then, the finger off PWR
  (`APP_POWER_OFF_RELEASE_WAIT_MS` at most: the datasheet does not say whether a press under way
  when the firmware cuts would turn the device on again), the soft power-off; where it fails, a
  clean restart instead.

- **Without a wattmeter**: the board's power manager reads no current (the AXP2101 gives voltages
  and a temperature). A measurement build (`CONFIG_PM_PROFILING`, in an sdkconfig fragment of its
  own, never in the firmware in use) logs every minute the time spent at each speed and the time
  each lock was held (the Wi-Fi awake, the audio port running, the panel's SPI); the milliamperes
  below are the datasheet's (ESP32-S3 v2.2, tables 5-7 and 5-9), estimates. What a state costs
  for real is read on the battery, from its journal (above): the gauge's points and the cell's
  voltage over time, against the first whole discharge read (COMPANION_QUALITY.md, R40).
- **The processor's speed** (`sys/power`, `CONFIG_PM_ENABLE`): its full speed whenever either core
  runs anything, `APP_POWER_LOW_FREQ_MHZ` while both rest. ESP-IDF holds a full-speed lock for each
  core from the interrupt that wakes it to its idle task, so a frame's or a session's work is done
  as fast as without it; 80 MHz is the lowest speed still drawn from the PLL (a change then only
  changes a divider). At rest: 61 % of the time at 80 MHz, every frame on time; both cores waiting
  draw 22.0 to 36.1 mA there against 32.9 to 47.6 mA at 240 MHz.
- **The processor's sleep** (`sys/power`, `CONFIG_FREERTOS_USE_TICKLESS_IDLE` and the settings
  beside it in `sdkconfig.defaults`; since 2026-12-24): on its cell, its eyes asleep, the device
  sleeps too. ESP-IDF's automatic light sleep stops the processor whenever both cores rest for
  `CONFIG_FREERTOS_IDLE_TIME_BEFORE_SLEEP` ticks, and the firmware holds it off with a lock of
  its own (`power_let_sleep`) except when its rule lets it (`sys/sleep_rule`, pure): on the
  battery, the eyes asleep, out of a conversation, the network joined, in the normal mode
  (`let_the_device_sleep`, asked at each turn of the main task). The face is then drawn at its
  slow rate (`display_out_rest_slowly`), the sensors keep their rhythm; the touch controller's
  line wakes the processor by its level (`touch.c`: a sleeping processor sees no edge); the
  console's USB link holds it awake while a computer is there
  (`CONFIG_USJ_NO_AUTO_LS_ON_CONNECTION`). Measured on the 1.75C, a cell from full to 6 %, the
  eyes asleep: the processor asleep 69 % of that time, two thirds of what the same hours cost
  without it (COMPANION_QUALITY.md, R41).
- **The pads through a sleep** (`board/board_pads`, pure; `switch_off_the_unused_pads`): every
  pad keeps its state. ESP-IDF's default on this chip, once it sleeps, cuts every pad off for
  each sleep's time (its workaround of a restart at waking when a pad that only reads takes an
  electrostatic pulse): the panel's bus, the amplifier's enable and the resets would float a
  hundred times a second, so it is left out, and the board answers that restart pad by pad.
  What it uses ends at a chip or at a button and keeps its state; what it leaves unused has its
  input switched off for good, once, as the board is recognised (the pads of the USB link, of the
  flash and of the extra memory are never among them): no pad is an open input, asleep or awake.
- **The tick clock while it sleeps** (`sys/power.h`): no clock. ESP-IDF stops its own tick
  counter for the sleep alone, then steps FreeRTOS's tick count by what the whole call to sleep
  took: the time the chip takes to enter a sleep and to leave it, through which that counter ran,
  is caught up a second time by the tick routine, and the ticks run ahead of the time (6 % while
  the eyes slept, R41; read in `pm_impl.c`, `sleep_modes.c` and `port_systick.c`, and the same in
  its later versions, whose documentation gives the compensation for exact; no setting changes
  it). What must come on time is counted on the timer (`esp_timer`, `now_ms`): the frames, the
  journal, the watches, every delay the firmware measures itself. What is paced in ticks (a
  task's round, a time-out) comes a little early while the device sleeps, and the log's time
  stamps, which count ticks, no longer tell the time since the start. `main: sleep: …` says each
  minute what the processor slept (what the chip takes to enter and to leave included), in how
  many sleeps, how many the chip refused (something to wake for being there already), how far the
  ticks ran ahead, and the networks joined since the start.
- **The radio** (`net`, `wifi_policy_sleep`): awake throughout a session and a join; joined and at
  rest, asleep between the access point's beacons, waking for one in `NET_REST_LISTEN_BEACONS`
  (`WIFI_PS_MAX_MODEM`). At rest the device only waits for the answers to its own rare requests,
  which wait for the next wake. Awake 5 to 17 % of the time at rest (about 70 wakes a minute),
  against 24 to 38 % in ESP-IDF's default naps, which wake at every DTIM beacon and stay up 63 to
  114 ms each time for the local network's broadcasts; the radio receiving draws 88 mA. Napping
  through a join, with the speed managed, gave up 4 joins in 10 (none in 6 awake). With several
  networks set, a look around takes the radio for 2.8 to 2.9 s (read on the 1.75C, 2026-12-26):
  1 % of the time at one every `NET_WIFI_LOOK_EVERY_MS`; with one alone there is none.
- **The audio port** rests between conversations: the codec's library starts it at each opening
  and stops it at each closing, and the start leaves it stopped once the codec is configured (it
  ran from the start to the first session, its DMA and the codec's clocks for nothing).
- **The stacks**: what the deepest turn of each long-lived task left of its stack is said every
  minute, the drawing's and the sensing's in their own lines (`stack_left=`), the main task's
  after `main: alive:` (`main: main task: stack_left=`, since 2026-12-23: it makes the board,
  the network and the voice, and writes the flash, on ESP-IDF's default stack, and had no
  figure; its first reading and what is left to read:
  [COMPANION_QUALITY.md](./COMPANION_QUALITY.md), R37), the application's at each session's
  end.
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
- **Mutants** (`tools/mutants.py`, lists in `tests/host/mutants/`): what a lot claims its tests
  hold is shown by changing the source and seeing the named test go red; a mutant the test
  survives is a claim the test does not hold, and one the compiler refuses proves nothing (its
  test never ran): it is said apart, since 2026-12-24, when twenty-four of the lists' were found
  to have been counted as killed that way; written so that they build, their tests kill them,
  and every other one of the 479 as well. The tool keeps each original before it
  touches a source, writes with retries and reads back, refuses a second run beside the first,
  requires each test green before its mutants, and ends by comparing every source with its
  original; `--check` says which mutants a rewritten source no longer has, `--recover` puts back
  what a run that died left changed (it happened once, 2026-12-22, by hand). One run at a time,
  and no build or test meanwhile.
- **The bench of a cut exchange** (`APP_BUS_CUT_PROBE`, `tools/restart_cut.py`): the probe build
  says whether each start found its power manager, then reads every chip of the bus in turn
  without a pause and starts nothing else (the panel stays dark); the tool restarts it at
  instants taken at random, so that the restart falls in the middle of a reading, and reads the
  start that follows. It passes when no start missed its power manager and the board freed a held
  line at least once (a run that met none proved nothing). On the 1.75C, 2026-12-22, its five
  chips read: missed at 43 of 150 starts with the bus clear taken out, at none of 300 with it,
  the line freed at 91 of them, in one to eight clocks. The clearing itself is held on the host
  against a chip that behaves as the I2C-bus specification says one does
  (`test_i2c_bus_clear.c`: cut on every 0 of every byte of a reading, cut while it acknowledges,
  a line held for good, a free bus left without an edge, no start made of the stop). The tool's
  header also records how the USB Serial/JTAG controller reads the port's control lines on a
  port kept open.
- **The bench of the battery's journal** (`APP_BATTERY_JOURNAL_PROBE`): on USB, where the log is
  read, the journal notes nothing; the probe build makes it believe the device runs on its cell
  and note a line at every reading, one a second, so that the lines, the ring going round, the
  flash's pages cleared and what a write costs are read in minutes. Its rules are held on the
  host (`test_battery_journal.c`); what it read on the 1.75C:
  [COMPANION_QUALITY.md](./COMPANION_QUALITY.md), R40. Its lines stay in the journal under their
  run's number. The sleep's rule believes the probe too: once the eyes sleep the face goes to
  its slow rate, and what the rule would do is said (`main: sleep: the rule would let it`); the
  processor itself is never let try on USB. ESP-IDF's watch of the console's link lets go of the
  processor for a moment whenever ticks were held back, as a write of the flash holds them
  (`usb_serial_jtag_connection_monitor.c`: the host's frame has three ticks to show, and ticks
  held back are handled at once); the chip refuses the sleeps tried then, but each try switches
  off, then on again, the PLL the link's clock comes from (`rtc_clk_cpu_freq_set_xtal`), and the
  link was lost for it until the cable was pulled out and put back (2026-12-24, R42).
- **The simulator** (`tools/sim/`): the eye engine compiled to WebAssembly in one page, to tune
  expressions before flashing, on either board's screen (`sim_board`: the boards' facts, the
  screen laid out through the same door as the device). It plays any scene by its name, those of
  the device and no other: the six throwaway gags its build alone carried from 2026-12-22 to
  2026-12-25 (`EYES_TRIAL_GAGS`) are gone, written for good into the engine with four more. The
  landing's film is made from that same build (`render-video.mjs`) and shows every scene of it.
- **The round screen** (`tests/host/test_round_screen.c`): no pixel the face or a layer lights
  is ever off the disc, through every film, every scene, every way the device is turned and a
  finger all round; the falls' place touches the arc at the floor; every notice fits whole, in
  every language; the status card's two pages fit the disc, a long network name and the longest
  power line on the first, every label whole in every language (each row is laid in its own
  room, the disc's chord along it, and a value too long gives way in its row), its three bars
  on the second, as long as each other and each at its margin from the disc's edge; the hour
  and every date of the year beside the dot, wherever its walk takes it. The 1.8's rectangle
  is held by the other tests, unchanged.
- **The WebSocket voices against a network that fails** (2026-12-25): what a frame, an upgrade and
  a message cut anywhere are is held on the host (`test_ws_framing.c`), what a session does of an
  end too (`test_ws_close.c`); the socket's task, the queue and the player, which no host test
  reaches, were played whole in Espressif's emulator of the chip, against a scripted provider and
  a cable that loses, delays or stops: [COMPANION_QUALITY.md](./COMPANION_QUALITY.md) § 3.Q.
- **The power** (`test_axp2101.c`, `test_battery_watch.c`, `test_mic_level.c`): every register
  value the power manager is given (charge, key, power-off voltage, the sensor's table, the
  charger's state), the battery's warnings and its end, the microphone's level on each stage. What
  only the chip can say (the charge, the key, the sensor, the cut) is read on the device: the
  start's `pmu:` lines, then the owner's checks with a cell (COMPANION_QUALITY.md, R29).

## 12. Build

ESP-IDF 5.5 in C. Dependencies are the ESP-IDF component manager's, pinned by
`devices/companion/dependencies.lock` (LiveKit's SDK, the display, touch, codec, WebSocket client
and audio effects components); `managed_components/` is regenerated and ignored by git. The build
tree lives outside the repository (`tools/idf.ps1`), and with it the generated `sdkconfig`:
`sdkconfig.defaults` is the configuration under version control, and `tools/idf.ps1` builds or
flashes nothing while one of its settings is missing from the generated file
(`tools/sdkconfig_guard.py`, [GUIDE_COMPANION_DEVICE.md](../guides/GUIDE_COMPANION_DEVICE.md) § 6).
Two things it carries are baked beforehand, in the host image, and their results kept under
version control: the texts and their glyphs (`tools/glyphs/bake.ps1`) and the picture of a start
(`tools/splash/bake.ps1`); a host test goes red when either no longer matches its source. The
firmware has a version of its own
(`PROJECT_VER` in `devices/companion/CMakeLists.txt`), independent of LIA's releases. Flash
layout: `devices/companion/partitions.csv`.
