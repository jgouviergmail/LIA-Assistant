# Companion — quality and endurance plan

The companion is the Waveshare ESP32-S3-Touch-AMOLED-1.8 (V2) running LIA's eyes and the
account's Live direct voice through the key door ([ADR-424](../architecture/ADR-424-Audio-Direct-A-Device-Key-Opens-The-Persons-Live-Direct-Session.md),
[EXTERNAL_ACCESS.md](./EXTERNAL_ACCESS.md)). From 2026-12-17 on it is used day
to day; the owner reports what goes wrong. This document keeps three things ready for that day:
what the device has proven, what it has not proven yet, and the measurement plan (task T13 of
the [firmware plan](../superpowers/plans/2026-12-15-companion-firmware-plan.md)) with
what to read in the serial log. Setting up and using the device:
[GUIDE_COMPANION_DEVICE.md](../guides/GUIDE_COMPANION_DEVICE.md); its architecture:
[COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md).

Firmware described: build `8db2ad00`, on the owner's device since 2026-12-19 night (a clean
boot: no crash on record, the person's settings, the bond kept through the restart, the network
and LIA answering in 14 s). It adds to build `01973b60` (2026-12-18 night) the memory census and
the upkeep's floor drawn from it (R4, R10) and the power at rest (R27). The measures of R13 were taken on `59cf1105`, the same eyes before
the knock on the screen (R21), the cadence's wait, the touch that cuts the voice and the card's
volume slide (R24), the five changes of the evening (R25, first on `0287182c`), the room's
hearing removed (R19) and the face's colours (R26). It adds the living eyes to build `6ca4aa0a`
(2026-12-17 night), where the card's last session and the takeover's handling were proven
(section 1); what its eyes cost is measured (R13), how they read on the panel and in a
conversation is not (R13 to R26). The upkeep restarts and the
end of a rolling cap had not yet run when this was written (R10, R11). Every build's ELF is archived outside the
repository under its SHA-256 prefix (`lia_companion-<date>-<sha8>.elf`), the one a crash's
addresses are decoded against.

## 1. Proven on the device

| Fact | Evidence (2026-12-17) |
|---|---|
| The device follows the account's Live choice over four wires: Fish Audio agents (LiveKit), ElevenLabs agents, Gemini Live (Gemini 3.8, gemini-live-1, gemini-4-live) and Fish Audio's Realtime (realtime-1-mini), the last three over a TLS WebSocket | The owner's session on each model; `voice_link: session over on <wire>: 0` |
| The 24 kHz voices no longer crash. Cause measured: the audio effects library's rate converter writes past the room it announces when its input size varies (24 → 16 kHz: 502 calls in 2,000, up to 1,827 samples; 16 → 24 kHz: 548, up to 4,267), never at a constant size | Boot self-test of builds `d502bd4e` and `f80de5c0` (removed since); the rule is in `devices/companion/config/constants.h` (`VOICE_PLAY_BLOCK_MS`) |
| The voice plays in runs, without crackle on a provider that speaks just in time | realtime-1-mini judged clean by the owner; `voice_player: voice over: N runs, M ends completed with silence, 0 pieces dropped` gave one run per answer |
| A WebSocket session gives its memory back | `main: alive:` internal RAM free ≈ 77 KB during a session, ≈ 91 KB after (largest block 40 KB), flat for 18 minutes after three sessions |
| A crash leaves no session open for long | After each of three crashes the device ended the session left open at its next start, about 14 s after the reboot (`lia_client: a session the last start left open is ended first`, then `end: done, status 200`); the provider's connection dies with the device |
| The face keeps its watchdog fed under the voice's load | During Fish agent and ElevenLabs sessions the face fell to 30 frames/s for 265 to 295 frames a minute (`main: display: … slow=`), then went back to 60; no watchdog restart. The 24 kHz WebSocket sessions stayed at 60 (`slow=0`) |
| The status card's « Dernière session » says how the last session ended and how long it listened | The owner's check on build `6ca4aa0a` (2026-12-17 night) |
| A session ended from the web app's Live screen closes on the device as « Reprise ailleurs » at its next exchange, and the next press of BOOT opens a session again | The owner's check on build `6ca4aa0a` (2026-12-17 night): before that build the door's client kept the session, and every press answered « Déjà en conversation » until a restart |
| The door's reading, the protocols, the reconnection rule, the meter, the listening | 47 host test files (`devices/companion/tools/host-test.ps1`), mutants killed on every lot (firmware plan's journal) |

## 2. Not proven yet

Each line says what it would look like in use and where the serial log shows it.

| # | Risk | In use | In the serial log |
|---|---|---|---|
| R1 | Gemini's reconnection: a connection lasts about ten minutes (`goAway`), or closes abnormally | A Gemini session that ends on « Connexion perdue » after a while | `wire_ws: the provider closes the connection in …`, then `the session resumed on a new connection` (sound) or `no fresh connection in time` (failed) |
| R2 | The silent extension of an unlimited cap: the fresh credential renews the connection | A Gemini session that ends at the first slice of its cap | `wire_ws: a fresh credential came with an extension` |
| R3 | The spend ceiling ends the session | The cost under the clock reaching the ceiling, the session going on | `companion_app: the spend ceiling is reached after N s awake`, the notice « Budget atteint » |
| R4 | Internal RAM fragmented by the LiveKit wire: after one Fish agent session the largest free block stayed at 31 KB instead of 40 KB (free memory came back). Measured with the census and a heap trace (2026-12-19, two Fish agent sessions on a measurement build, `sys/memory_census.h`): no leak per session (free 88.3 KB before the first, 84.8 KB settled after it, 84.8 KB after the second; each session's lowest about 43 KB). The first session leaves 3.1 KB of internal allocations it keeps (the audio renderer's two task blocks, the media chain's queues, SRTP's kernel, lwIP's per-thread semaphores and a TCP block in its two-minute wait, the HTTP client kept for LIA), and 406 KB of PSRAM; one of them splits the largest block, 36.9 → 31.7 KB. A second session leaves 654 bytes, re-made at new places: the free space goes from 13 to 19 pieces, the largest block does not move. Not yet known: whether many sessions drift, and the level at which an opening fails. Caught by upkeep's memory floor (R10), whose level is derived, not measured: the level at which an opening fails is unknown | A session that fails to open after many others; upkeep restarting the device for memory | `main: alive: … internal_largest=` trending down over days; `main: upkeep: restart for memory` |
| R5 | Signal messages LiveKit's SDK (a developer preview) cannot decode; present before this lot, the session works | None so far | `livekit_protocol: Failed to decode signal res` |
| R6 | The gyroscope's sign was never checked against a known motion | Marbles rolling against the tilt | `main: inputs: … peak_dps=(tip …,turn …,spin …)` |
| R7 | A hidden Wi-Fi network is never joined: the scan does not see it | The status card staying on « recherche… » | `net: wifi: network N not joined (reason 201)` |
| R8 | The USB serial link drops during long transfers (a flash and a core-dump read, twice on 2026-12-17) | A flash or a read failing midway; the device stays in download mode, its last frame frozen | esptool's `Packet content transfer stopped` or `Corrupt data`: retry once at once, else reset the board (`devices/companion/tools/serial_capture.py --reset`) |
| R9 | Days of uptime and many sessions | A reboot | At boot: `main: start: reason N … (early crashes in a row: N)` and `main: last crash: task …, pc …, cause …, build …; backtrace: …` |
| R10 | The upkeep restarts (specification § 6.10), built 2026-12-17 evening and never run on the device: once a night at rest, and at rest when the internal memory stays under its floors. A floor set wrong would restart the device at most every `UPKEEP_MEMORY_AFTER_MS`. The free memory's floor was raised on 2026-12-19 from 48 KB to a session's measured need over the internal reserve (78,088 bytes; R4's census): the device rests at 85 to 89 KB, so a session keeping more than 7 KB for good would now restart it once, at rest | A restart for memory by day or more than once a day; a night restart that lights the panel or shows « Initialisation… »; no night restart at all | `main: upkeep: restart for memory` or `for the night (internal_free=… internal_largest=…, up … s)` before, `main: start: … quiet (upkeep)` after |
| R11 | A rolling cap not extended in time now ends the session at its deadline, as the page ends it (2026-12-17 evening; before, the voice went on, billed, with no session at LIA). Never seen on the device | A session with no cap set ending on « Temps écoulé » | `companion_app: attempt over: notice N, …` after LIA's refused extension (its log: `session_expired`) |
| R12 | A session ended from the web app, or superseded, is learnt by the device at its next exchange with LIA (each exchange said, a lookup, an extension, a credential), never pushed: a silent session runs until `LISTEN_IDLE_TIMEOUT_MS`. The closing and the next opening are proven (section 1); this delay is a limit of the design, not a defect | The voice going on, silent, after the session was ended in the web app | `lia_client: LIA no longer holds the session`, then `companion_app: attempt over: notice N, …` and the end's answer |
| R13 | The face's changes too small to see wait for the next (on the device since 2026-12-18, build `59cf1105`). Proven on the host: every film pixel for pixel, a pixel never more than 58 levels of 255 off while a change waits, the eyes worked out 14 to 50 % less often (4 % during a lookup). Measured on the device, the code before against this one (section 3.H, two to five runs each): at rest the drawing takes 18.8 to 20.8 % of core 1 (four minutes) where it took 21.1 to 21.8 % (two); while LIA speaks, 30.6 to 31.6 % for 33.6 to 34.6 %; beside a voice being encoded (44 to 48 % of the core) the face keeps sixty frames a second but for 0 to 4 s in 30, where the code before spent 29 s in 30 at the slow rate, for the same share of the core (21 to 24 % against 20 to 23 %): what is gained there is the frame rate, not the share. **A real session does not show that gain yet**: in the one billed session run since (138 s on the Fish agent wire, 2026-12-18), the drawing took 25 to 35 % of core 1, 31 % on average (30 to 37 % on 2026-12-17), and 471 frames went out at the slow rate (16 s): none in its middle minute, 189 as the room was joined, 282 in the minute where the screen was touched six times in ten seconds. Tightening gives back 5 points of the core and does not swing. The cost: beside a face that keeps its rate, the encoder's longest frame took 23 to 33 ms where it took 21 to 24 (every frame encoded, none of the agent's late); the drawing task's stack has 124 to 128 bytes less left (4340 of 8192), the internal memory 1.2 KB less free at rest, its largest block 2 KB smaller (38.9 KB; the floor is 16). What takes the face to the slow rate, read on seven more sessions with the log's `display: rate to …` line (2026-12-18): one half-second window where the drawing itself takes 36 to 46 % of the core, at a change of face (the session opening, the first words after a lookup, the goodbye, once while the person speaks), never a lasting shortage; each costs three seconds at the slow rate (`DISPLAY_CADENCE_SLOW_AT_LEAST_MS`). On the Fish agent wire: five in four sessions (145 s); on the ElevenLabs wire, where the microphone is pumped (12 % of the core, half of it left idle) rather than Opus-encoded beside the drawing (25 to 35 %): one in two sessions (407 s). Since build `854b63b4` the slow rate waits until the core has been short of time for a second in a row (`DISPLAY_CADENCE_SLOW_AFTER_MS`, the owner's decision of 2026-12-18; the watchdog waits eight): proven on the host, and read in one session on the Fish agent wire (157 s, nine lookups): not one frame at the slow rate (`slow=0` each minute, no `display: rate to …`), where the five sessions before it had ten falls in 283 s; the core as busy as before (32 to 43 % left, the drawing 31 to 37 %), larger changes waiting two thirds of the time (`tight=`), one late frame. Unknown: whether a wait of half a pixel, or of one when short of time, can be seen on the panel (the owner found nothing wrong by eye, 2026-12-18, without looking for it); that rule under a shortage that lasts (none was met: the host tests alone say the face then slows after a second) | Eyes that move in visible steps when they breathe or while someone speaks; `slow=` frames for more than a few seconds a minute in a conversation | `main: display: … held=` (frames whose change waited), `outlines=` (eyes worked out), `tight=` (frames at the tight threshold), `handed=`; the `render` line of a census (section 3.H) |
| R14 | The eyes follow the voice frame by frame, read by the drawing task itself (on the device since 2026-12-18, not yet judged there), where the application told them every 100 ms. The level is measured 15 to 90 ms before the sound comes out: by how much the eyes lead was never judged | Eyes that swell before the syllable is heard | By ear and eye in a session; no figure in the log |
| R15 | The character (on the device since 2026-12-18, not yet judged there): a mood that what happens moves and that fades back in minutes, its faces at rest, its pace, the scenes it draws, reactions that depend on it, a touch that yields in a conversation. Proven on the host (rules, bounds over thirty simulated days) and looked at in the simulator; never judged on the panel nor lived with | A sulk that lasts too long or not long enough for the person's taste; a face at rest read as a fault | Nothing in the log: the simulator's mood sliders reproduce any mood; the bounds and times are `EYES_MOOD_*` in `devices/companion/config/constants.h` |
| R16 | The acting and the stage (on the device since 2026-12-18, not yet judged there): the stretch of a fast look (a third wider for its height at most, where the first face stopped at a twentieth), the jelly of a landing, of a poke and of a blink's pop, the eye that leads, the lids that trail, eyes that part as they grow (the attentive and listening faces are some six pixels wider apart than before), the wind-up and the curve of a look at rest, two scenes that leave the screen, the bands the eyes keep out of (upside down they now rest under the dot's band, lower than before). Proven on the host (shape, area, bounds, frame for frame in a conversation, not a pixel over the dot, the clock or a notice) and looked at in the simulator; never judged on the panel. Rest costs a tenth more drawing than before it (54.0 eyes worked out a second against 49.0) | A stretch or a wobble read as a glitch on the panel; an empty screen during hide and seek taken for a fault; the wider-apart listening face disliked | The simulator plays each scene and each gesture; every amount is one constant (`EYES_SQUASH_*`, `EYES_JELLY_*`, `EYES_GAZE_LEAD_*`, `EYES_GLANCE_*`, `EYES_DEPTH_SPREAD`), and 0 turns its effect off |
| R17 | The conversation's new signs (built 2026-12-18, never seen in a session): a face for each of the seven families of lookup, a mark when a lookup comes back (done, prepared, failed), the eyes that think between a lookup and its answer, « over to you » once LIA has been silent for `EYES_HAND_OVER_AFTER_MS` (1.5 s, written before any session was watched with it), three ways to follow what is said. The rules are proven on the host (words read, evidence only, a pause hands nothing over, a turn taken is not handed, each face told from every other, each lookup's film under its ceiling); what a real voice does to them is not: how long a model pauses in the middle of an answer, how soon it speaks after a lookup | « Over to you » played while LIA only breathes between two sentences, or so late that the person has long been speaking; a family shown as « any other » because the tool was never answered before in the session | Nothing in the log says which beat was played. A session with a lookup of each family, watched; the delay is one constant |
| R18 | The new gestures and motions (built 2026-12-18, done on the device by the owner the same day): a flick, a tickle, a long press that stays, the gaze that lingers, the rest after a fall, kept upside down. Their rules are proven on the host on drawn traces; their thresholds are derived from the ones already tuned on this screen (a flick is a straight swipe that went 40 px, shorter than a caress or faster than any). Read on his fingers: all recognized, but his first tickle (7 turns back in 3.4 s at 781 px a second) was taken for a caress by a rule of speed, now one of turns back a second (R25), and quick caresses above 1100 px a second were taken for flicks (left as they are: a straight swipe that fast is a flick). A knock on the table and a device set down have NO recognizer: nothing says what they read here | A flick taken for a tap that slid, a caress taken for a tickle; a « landing » that never comes because a hand never holds the device still enough | `INPUTS_LOG_TOUCHES` (on) logs each touch's figures; `INPUTS_LOG_JOLTS` (0) logs each jolt's peak, length, axis and whether the device was at rest: five minutes of knocks and set-downs recorded with it give the thresholds |
| R19 | Withdrawn. The room's sound out of a session (a sudden sound, a voice after a silence; built 2026-12-18, never switched on) is not wanted: the owner, 2026-12-18 evening, « it brings nothing interesting ». Its code is removed (a copy kept outside the repository); the microphone is the conversation's alone | — | — |
| R20 | The bond (on the device since 2026-12-18, not yet lived with): the days with the person counted once each, a hello on the first visit of a day, a reunion after days away, a rest that warms with the days and cools while they stay away, a surprise a day at most, a yawn as the night begins; the face's mood found again after a restart. The rule is proven on the host (the calendar, the days, a clock set back or unknown, the two memories read only as written); of what joins it to the device, this is seen in the log (2026-12-18): the memory a restart keeps (`RTC_NOINIT_ATTR`) came back with the face's mood after a restart through the USB link, was not read after another firmware had run in between, and a first start said « none kept »; the day's first visit was counted 1 ms after the pickup that made it, its facts kept in the flash 2 ms later. Not seen: that memory through the night's restart and a crash, the text in the flash through a power cut, what the eyes play for a greeting and how it reads, a second day and a return after days away, the good-night yawn over the dimming panel. The constants are written blind: three weeks to know someone, missed fully after six days, a reunion from three, one chance in eight a minute for the surprise, a swing of 0.22 of pleasure | A greeting that comes a second after the touch, or twice; a count that restarts at nought after the night's restart; a face that sulks at someone who came the day before; a yawn at a start in the middle of the night; a surprise that wakes sleeping eyes | The serial log says each fact with its count and nothing else: at start `bond: N days together (…)` with « kept through the restart », « from the flash » or « none kept », then `bond: first visit today, day N together`, `bond: back after days away`, `bond: the day's surprise`, `bond: facts kept in the flash`. A day of ordinary use across one night's restart, then the device unplugged for a minute; the simulator's bond slider shows the range of the rest at once |
| R21 | The knock on the screen (built and flashed 2026-12-18, build `7f764c23`, at the owner's request): a double tap whose first tap lands on a screen left alone for `INPUTS_KNOCK_CALM_MS` (2 s, counted from the finger's last lift) opens the conversation as BOOT does, and never closes one. The rule is proven on the host (the calm and its bound, play, a second double tap, a finger that stayed, each phase of the listening) and seen on the device in the owner's hands (2026-12-18): two knocks opened a conversation, one of them on a sleeping face, and three double taps did not (one during a conversation, which stayed open; two less than a second after a flick). Two quick taps that begin a game are a knock: nothing tells them from one | A conversation opened by play, unnoticed: it is billed until BOOT, or until the five minutes of silence (`LISTEN_IDLE_TIMEOUT_MS`); a double tap that opens nothing on a screen left alone | `main: input double_tap …` then `main: input knock`, then the opening's lines (`lia_client: open: …`); a double tap with no `input knock` after it was play (a touch less than two seconds before), a conversation under way, or the status card |
| R22 | The first session on a WebSocket wire after one on the LiveKit wire got no sound from the microphone (seen once, the only time it was tried, 2026-12-18: ElevenLabs after Fish agents): it ended on « Connexion perdue » after one second, and the next press opened a session that worked. Not from the living eyes' lots (their room hearing never ran, and is removed: R19); cause not established: the record direction of the I2S port is not set up in that session (`I2S_IF: STD Mode 1` is missing), and the renderer of the LiveKit session is only closed as the next one starts | « Connexion perdue » one second after the dot turns green, right after the Live model was changed in LIA from a Fish agent to another family | `voice_pump: the microphone failed after 0 chunks`, `wire_ws: the microphone stopped: the session cannot go on`, `voice_link: session over on <wire>: 3`; before them a single `I2S_IF: STD Mode 0` where a session that works has `Mode 0` then `Mode 1` |
| R23 | A request to LIA on the connection kept from the last one fails at once when that connection has died meanwhile, and is not sent again on a fresh one (seen once, 2026-12-18, while LIA's side was being updated: the cause that time): the press answers « LIA injoignable », the next one opens | « LIA injoignable » on the first press after a long rest while LIA is up, and a second press that works | `lia_client: open: unreachable, status 0, 0 bytes, 2 ms (ESP_ERR_HTTP_WRITE_DATA)` (two milliseconds: nothing was sent) |
| R24 | Two changes asked by the owner after his tests (built and flashed 2026-12-18, build `a0f17675`), proven on the host and looked at in the simulator, not yet in his hands. (1) Any finger landing on the eyes during a conversation cuts LIA's voice short, where only a tap and a held finger did; the status card is left out. (2) The status card's volume: the bar is thicker and no longer aimed at, a finger sliding sideways anywhere on the card moves the volume, the bar's length being the whole range, and any finger on the card keeps it there (his fourteen swipes and three calls of the card to go from 75 to 60 % were what the old bar cost: it took a finger within 3 mm of its line, and a touch beside it did not even keep the card) | An answer cut by a hand that only brushed the screen; a volume that moves when the card is only touched to be kept, or too fast for a small change | `voice_link: the voice cut short (told)` right after a touch's first reading; `main: volume N % (kept)` when the finger lifts from the card. Its sizes and its step are `DISPLAY_CARD_TRACK_PX`, `DISPLAY_CARD_KNOB_PX`, `DISPLAY_CARD_VOLUME_STEP` |
| R25 | Five changes the owner chose among effects that cost the device nothing (built and flashed 2026-12-18 evening, build `0287182c`), proven on the host (64 mutants, all caught), not yet judged in his hands. (1) At rest the panel's level follows the mood: up to 8 points more for a glad face, as many less for a sour or tired one, 12 more while it is surprised or startled. (2) Three ways of waking, as long as the one they replace: a stretch and two blinks; one eye first, then the other, for a sour or tired face (the night's, mostly); wide open at once when the device is shaken, lifted, dropped or twirled. (3) Two scenes of rest: a long look far away with two slow blinks and a sigh (a quiet face's), a look up at its own red light (a curious face's). (4) Playing dead: shaken again within four seconds, or as one of two answers to a landing after a fall, a cross for each eye for two seconds, then one eye opens; never in a conversation. (5) The tickle counted in turns back: four, at one and a half a second since the finger landed, however fast, once it left a tap's allowance (R18) | A light seen to pump with the mood or to step; a waking taken for a fault (one eye that stays shut); crosses taken for an error screen; caresses back and forth taken for tickles; a play dead in the middle of play that annoys | `display: brightness to N % (at rest)` once per moment, not per point; `sense: touch lifted: … N turns back` for a caress taken for a tickle; the rest scenes and the reactions by name in the simulator (`far_away`, `check_light`, `wake_grumpy`, `wake_start`, `play_dead`) |
| R27 | Power at rest (2026-12-19, at the owner's request: optimizations that change neither what the device does nor how it looks, for the day it runs on a battery; build `8db2ad00`): the processor's speed managed (80 MHz while both cores rest), the radio asleep between beacons once joined and at rest, awake through sessions and joins, the audio port resting between conversations. Proven on the device at rest, with a measurement build's profile: 61 % of the time at 80 MHz, every frame on time and the sensors' rounds too, the radio awake 5 to 17 % of the time instead of 24 to 38 %, the audio port's lock held 12 ms at the start instead of always, joins on the first try (6 in 6 awake). Not proven: a conversation under these rules (its sound, its turns, its tools), and any figure in milliamperes (no wattmeter; [COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 10 gives the datasheet's) | A voice that stutters or arrives late; a conversation slower to open; the eyes less fluid | In a session's log, the voice's own lines as before; `main: display:` with `late=0`; at each start `net: wifi: network N joined in …` without `not joined`. Each rule is undone in one place: `CONFIG_PM_ENABLE` in `sdkconfig.defaults` (the configuration guard then asks for each build's generated `sdkconfig` to be deleted, § 5), `wifi_policy_sleep` in `net`, the two `i2s_channel_disable` of the board's `audio.c` |
| R26 | The face's colours (the owner's choices, 2026-12-18 night, made on the simulator's own image): a bluish white ink for the whole face (the card and the notices with it), a white highlight high on the right of each eye that a lid takes down, red hearts each with its highlight. Proven on the host (the ink's table, every highlight and heart pixel for pixel, band by band as on the whole screen) and looked at in the simulator; not on the panel. An AMOLED renders a bluish white and a red its own way, and a highlight 16 px across (an eye at rest) at arm's length may read smaller or larger than on a monitor | Eyes that look grey or too blue; a highlight that reads as a defect of the panel; hearts that look pink or dark; a status card harder to read | The look, at the distance he keeps the device: the constants are `DISPLAY_INK_*`, `DISPLAY_GLINT_*`, `DISPLAY_HEART_*`; the drawing's cost in the minute line (`converted=`) during hearts |

## 3. Measurement plan (T13)

Run when a problem is reported, and before a firmware release. The billed parts wait for the
owner's budget; nothing billed runs unattended without it.

### A. Twenty-four hours at rest — free

- How: the device plugged into the workstation, its log recorded to a file
  (`devices/companion/tools/serial_capture.py --port COMx --seconds 86400 --out <file>`).
- Pass: no `rst:` line and no `last crash` in the log; `internal_free`, `internal_largest` and
  `internal_pieces` flat on every `main: alive:` line (`internal_lowest` there is counted since
  the start, a floor); `slow=0` on every `main: display:` line; one
  `upkeep: restart for the night` in the night's window and none for memory, the start after it
  `quiet (upkeep)`, the panel dark throughout (R10).

### B. Session cycles on each wire — billed

- How: a test build that opens and closes a short session by itself (a timer in the place of the
  BOOT button), on each wire in turn. Each session says its memory itself
  (`sys/memory_census.h`): `companion_app: before the session:`, `after the session:` (its
  `internal_lowest` is the session's own lowest: the sum of each internal region's lowest, a
  floor) and `settled after the session:` 15 s later (`COMPANION_APP_SETTLED_CENSUS_MS`: its tasks
  gone, its connections closed). A measurement build (`CONFIG_HEAP_TRACING_STANDALONE`, an
  sdkconfig of its own, never the one in use) also dumps, at the settled census, every internal
  allocation the session left with its callers, read against its ELF.
- Pass: no crash; internal free memory back to its baseline after each session;
  `internal_largest` not trending down (R4), `internal_pieces` not growing without end, no
  `upkeep: restart for memory` (or, if one comes, after which session and with what figures);
  one run per answer and no piece dropped; each session's `attempt over` line matching what was
  done.

### C. Long sessions — billed

- How: Gemini for 15 minutes or more (R1), the account's cap on « no limit » (R2); Realtime for
  10 minutes or more.
- Pass: `the session resumed on a new connection` at each `goAway`; no « Connexion perdue ».

### D. The spend ceiling — billed, a few cents

- How: a session budget of a few cents on the connector, a model the device prices (tokens or
  minutes).
- Pass: the session ends on « Budget atteint », the door's end saying `budget_reached`.

### E. The face's cadence — free, from any session's log

- How: the `main: display:` line every minute. `bins(<1,<2,<4,<8,ok,late)` is the histogram of
  the time a frame took to draw (ms), `slow=` the frames drawn at the slow rate, `tight=` those
  where larger changes waited, `held=` those where a change of the face waited, `outlines=` the
  eyes worked out, `transfers=` the bands handed to the panel; in the brackets, a frame's average
  time by part (`handed`: the panel's window commands). Each change of rate has its own line
  (builds after `59cf1105`): `display: rate to 30 Hz: the core N % idle, the drawing N %,
  state N, reaction N`, the numbers being those of `eyes_state_t` and of the scenes in
  `devices/companion/components/eyes_core/include/eyes/eyes.h`.
- Pass: no `late` frame, no watchdog restart; slow periods only under a session's load.

### F. A lookup's latency — billed with the session

- How: `lia_client: tool: done, status 200, …, N ms` is LIA's part; the voice's own part is the
  time from the question to the spoken answer.
- Pass: LIA's part under the door's tool wait (`tool_wait_s` of the opening).

### G. The gyroscope's sign — free

- How: tilt the device toward each side in turn and read `peak_dps`; compare with the axes
  measured in `devices/companion/components/board/boards/waveshare_s3_amoled_1_8/board_pins.h`.
- Pass: each tilt reads on its axis with the sign the marbles' code expects.

### H. What drawing costs — free, silent

- How: a build with `APP_T12_LOAD_PROBE` set and the voice off
  (`devices/companion/config/constants.h`): the voice's media run without a room, the speaker
  muted, the eyes playing a session's states and hearing a synthetic voice while each phase ends
  with the census of each core (at rest, the person speaks, both at once, the agent speaks). One
  encoder, as a session runs, on a synthetic voice: 44 to 48 % of core 1, 22 % on the silence of
  a closed microphone. Read the `render` share of each census and, on each minute's
  `main: display:` line, `slow=`, `tight=` and `stack_left=`. A census is often lost on the
  console, the first and the last phases' most of all (seen with two ways of reading the port):
  run the probe twice. It leaves the device at rest on the template's settings: flash the
  firmware back after it.
- Reference (2026-12-18, build `59cf1105`'s code, two runs): `render` 17.6 to 21.0 % of core 1 at
  rest, 21.3 % while the person speaks, 24.1 % with both at once, 30.6 to 31.4 % while the agent
  speaks; core 1 left idle 27 to 45 %; over the minute that holds the person's phase, `slow=` 0
  to 110 frames and `tight=` 1882 to 1962 of 3600; `stack_left=` 4372; no `late` frame, no packet
  of the agent's late. The code of 2026-12-17 under the same probe: `slow=` 860 to 874 frames
  that minute, 772 the next.
- Pass: `render` no larger than the reference at rest and while the agent speaks; `slow=` under
  300 frames a minute beside the encoder; no `late` frame, no restart; `stack_left` no lower
  than the reference; no eye seen to move in steps (R13).
- Until 2026-12-18 the probe ran a second encoder beside the capture's own: in a room that is
  not quiet the two took the whole of core 1 and the task watchdog restarted the device at the
  second phase, with the code of 2026-12-17 and with this one alike. A crash of the probe
  replaces the stored crash record (section 4).

## 4. When something goes wrong

What to note: the date and time, the Live model chosen in LIA, what was heard or seen (crackles,
silence, the eyes frozen, a reboot, a notice on the screen), what the status card's « Last
session » says (PWR, pressed), and whether LIA's page still shows the Live session open.

What the device does by itself: after a crash it reboots, and once its network and LIA answer it
ends the session the crash left open (about 14 s, measured); the provider's connection died with
the device.

How the investigation goes:

1. The serial log, recorded with the device plugged in (`devices/companion/tools/serial_capture.py`).
2. At every boot the device prints its last crash (`main: last crash: …`): task, address, cause,
   build and backtrace; the full core dump stays in flash until the next crash
   (`idf.py -p COMx coredump-info`, `--save-core` for GDB).
3. The addresses are decoded against the archived ELF of that build
   (`xtensa-esp32s3-elf-addr2line -pfiC -e <elf> <addresses>`).
4. A heap corruption is detected far from its cause: the first allocation that meets it. On
   2026-12-17 every one was in `esp_vfs_select`'s small allocations; the cause was the rate
   converter (section 1). A cause is proven before it is fixed: a boot self-test with a fence
   around the suspected buffer did it in one flash.

## 5. Rules learnt, not to be undone

- The audio effects library's rate converter is fed one block size, never pieces as they come,
  and is offered exactly the room it announces for that block (more than it produces: 448 samples
  for the 320 a 20 ms block at 24 kHz gives at 16 kHz). `voice_player.c` converts the voice,
  `voice_pump.c` the microphone (`devices/companion/components/voice_link/port/`).
- The renderer (`av_render`) is handed the speaker's 16 kHz: it then only spreads the voice on two
  channels, LiveKit's path. It never resamples PCM: it would convert the pieces as it gets them.
- A provider that speaks just in time is played in runs, as the page's player plays it: a lead
  first, fades in and out, a part block completed with silence only when the lead is spent.
- A value changed in `devices/companion/sdkconfig.defaults` reaches a build only when its
  generated `sdkconfig` is made again: ESP-IDF applies a default to an option absent from it,
  never to one it already holds, nor to a name it does not know (2026-12-19:
  `CONFIG_PM_ENABLE=y` was silently dropped by a build tree from 2026-12-17). `tools/idf.ps1`
  now refuses to build or flash with a setting of the defaults missing (`tools/sdkconfig_guard.py`,
  [GUIDE_COMPANION_DEVICE.md](../guides/GUIDE_COMPANION_DEVICE.md) § 6); proven on the device's
  build tree with a stale tree and with a misspelt name, a flash stopped each time.
- The radio never sleeps while it joins: napping through a join, with the processor's speed
  managed, gave up 4 joins in 10 without an address (`wifi_policy_sleep`).
