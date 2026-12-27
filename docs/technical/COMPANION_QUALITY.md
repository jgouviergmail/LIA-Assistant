# Companion — quality and endurance plan

The companion is a Waveshare ESP32-S3 AMOLED board, the 1.8 (V2) and since 2026-12-21 the round
1.75C, one firmware for both (R28), running LIA's eyes and the account's Live direct voice
through the key door ([ADR-424](../architecture/ADR-424-Audio-Direct-A-Device-Key-Opens-The-Persons-Live-Direct-Session.md),
[EXTERNAL_ACCESS.md](./EXTERNAL_ACCESS.md)). From 2026-12-17 on it is used day
to day; the owner reports what goes wrong. This document keeps three things ready for that day:
what the device has proven, what it has not proven yet, and the measurement plan (task T13 of
the [firmware plan](../superpowers/plans/2026-12-15-companion-firmware-plan.md)) with
what to read in the serial log. Setting up and using the device:
[GUIDE_COMPANION_DEVICE.md](../guides/GUIDE_COMPANION_DEVICE.md); its architecture:
[COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md).

Firmware described: build `8db2ad00`, on the owner's 1.8 since 2026-12-19 night (a clean
boot: no crash on record, the person's settings, the bond kept through the restart, the network
and LIA answering in 14 s); build `a243e560`, the same firmware for both boards and the round
screen (R28), on the 1.75C since 2026-12-21 evening, the 1.8 not flashed with it yet; build
`8db0575b` on the 1.75C since 2026-12-21 night, which adds the battery and the power key (R29),
the double tap that closes as it opens (R21), PWR that closes the status card and the card's
microphone bar (R24); build `30154cb8` on the 1.75C since 2026-12-22 morning, which adds the
cheaper face and the conversation that holds its breath (R30) and the bus freed at start (R31).
Build `8db2ad00` adds to build `01973b60` (2026-12-18 night) the memory census and
the upkeep's floor drawn from it (R4, R10) and the power at rest (R27). The measures of R13 were taken on `59cf1105`, the same eyes before
the knock on the screen (R21), the cadence's wait, the touch that cuts the voice and the card's
volume slide (R24), the five changes of the evening (R25, first on `0287182c`), the room's
hearing removed (R19) and the face's colours (R26). It adds the living eyes to build `6ca4aa0a`
(2026-12-17 night), where the card's last session and the takeover's handling were proven
(section 1); what its eyes cost is measured (R13), how they read on the panel and in a
conversation is not (R13 to R26). The upkeep restarts and the
end of a rolling cap had not yet run when this was written (R10, R11). Build `7fb73cee`
(version 0.2.0, the microphone left open on the 1.75C: § 3.L to 3.O), on the 1.75C since
2026-12-23 noon (as `add986c5` from 14 h: the same code, built with the owner's settings of
that afternoon), adds the corrections of a cold reading (R35, R36); the 1.8 carried
`add986c5` too from that afternoon (`465ffd28` before it, which has R35's fault). Build
`d7b9d7d4`, on the 1.75C from 2026-12-23 16 h, adds the hour and the date at the top of the
screen (R38); build `2b29fee1`, on the 1.75C that evening, adds the status card's two pages
and its bar for the panel's light (R39), and takes back the stack the hour had cost the main
task (R37); build `d1026707`, on the 1.75C from 19 h 45, draws a bar's track over what it
lights alone (R39); build `69360cc9`, on the 1.75C since 21 h 16, adds the battery's journal
(R40); a trial build of that code, `c8a4440a`, on the 1.75C from 2026-12-24 04 h 44, lets its
processor sleep while the eyes do, on the battery (R41); build `cd56e882`, on the 1.75C from
22 h 37 that day, makes that sleep the firmware's own (R42); build `59706341`, on the 1.75C
from 2026-12-25 00 h 08, adds the picture of a start (R43) and counts the refused sleeps
apart. The 1.8 went from `add986c5` to that same build at 00 h 22 that night, its settings and
its days with the person kept. Build `7a38ff1d`, on the 1.75C since 19 h 07 that day and on
the 1.8 since 20 h 00, adds ten scenes and the draw that shows them (R44). On 2026-12-26 the
1.75C went on alone, the 1.8 keeping that build: `8e36238d` from 06 h 09, a voice that holds on
a network that fails (R45 to R47); `b65cfa48` from 19 h 31, the strongest of the networks in
reach (R48; as `7323201b` from 19 h 52, the same code built with the owner's new settings);
`1846298d` from 21 h 40, the network too weak to listen (R49); `833cfa94` from 23 h 23, the
network asked again at the press (R49); since 01 h 26 on 2026-12-27, `965c5bd3`, the radio
without its slowest rates (R50) and a start a past conversation no longer stops (R51). The 1.8
took that same build at 02 h 12 that night, its settings and its days with the person kept.
Every build's ELF is archived outside the repository under its SHA-256 prefix
(`lia_companion-<date>-<sha8>.elf`), the one a crash's addresses are decoded against.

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
| R21 | The knock on the screen (built and flashed 2026-12-18, build `7f764c23`, at the owner's request): a double tap whose first tap lands on a screen left alone for `INPUTS_KNOCK_CALM_MS` (2 s, counted from the finger's last lift) opens the conversation as BOOT does, and never closed one until 2026-12-21: since build `8db0575b` (the owner's request) a knock is a press of BOOT in every phase, so it closes a conversation too, opening, listening or speaking (proven on the host, `a_knock_does_what_a_press_does_in_every_phase`, its mutant killed; not yet in the owner's hands). The rule is proven on the host (the calm and its bound, play, a second double tap, a finger that stayed, each phase of the listening) and seen on the device in the owner's hands (2026-12-18): two knocks opened a conversation, one of them on a sleeping face, and three double taps did not (one during a conversation, which stayed open; two less than a second after a flick). Two quick taps that begin a game are a knock: nothing tells them from one | A conversation opened by play, unnoticed: it is billed until BOOT, or until the five minutes of silence (`LISTEN_IDLE_TIMEOUT_MS`); a double tap that opens nothing on a screen left alone; a conversation closed by a double tap meant as play | `main: input double_tap …` then `main: input knock`, then the opening's lines (`lia_client: open: …`); a double tap with no `input knock` after it was play (a touch less than two seconds before), a conversation under way, or the status card |
| R22 | The first session on a WebSocket wire after one on the LiveKit wire got no sound from the microphone (seen once, the only time it was tried, 2026-12-18: ElevenLabs after Fish agents): it ended on « Connexion perdue » after one second, and the next press opened a session that worked. Not from the living eyes' lots (their room hearing never ran, and is removed: R19); cause not established: the record direction of the I2S port is not set up in that session (`I2S_IF: STD Mode 1` is missing), and the renderer of the LiveKit session is only closed as the next one starts. Most likely the fault of § 3.O, read five days later and corrected since: a port the codec's library believes driven has no clock, and its first read gives up after one second, which is what this session did | « Connexion perdue » one second after the dot turns green, right after the Live model was changed in LIA from a Fish agent to another family | `voice_pump: the microphone failed after 0 chunks`, `wire_ws: the microphone stopped: the session cannot go on`, `voice_link: session over on <wire>: 3`; before them a single `I2S_IF: STD Mode 0` where a session that works has `Mode 0` then `Mode 1` |
| R23 | A request to LIA on the connection kept from the last one fails at once when that connection has died meanwhile, and is not sent again on a fresh one (seen once, 2026-12-18, while LIA's side was being updated: the cause that time): the press answers « LIA injoignable », the next one opens | « LIA injoignable » on the first press after a long rest while LIA is up, and a second press that works | `lia_client: open: unreachable, status 0, 0 bytes, 2 ms (ESP_ERR_HTTP_WRITE_DATA)` (two milliseconds: nothing was sent) |
| R24 | Two changes asked by the owner after his tests (built and flashed 2026-12-18, build `a0f17675`), proven on the host and looked at in the simulator, not yet in his hands. (1) Any finger landing on the eyes during a conversation cuts LIA's voice short, where only a tap and a held finger did; the status card is left out. (2) The status card's volume: the bar is thicker and no longer aimed at, a finger sliding sideways anywhere on the card moves the volume, the bar's length being the whole range, and any finger on the card keeps it there (his fourteen swipes and three calls of the card to go from 75 to 60 % were what the old bar cost: it took a finger within 3 mm of its line, and a touch beside it did not even keep the card) | An answer cut by a hand that only brushed the screen; a volume that moves when the card is only touched to be kept, or too fast for a small change | `voice_link: the voice cut short (told)` right after a touch's first reading; `main: volume N % (kept)` when the finger lifts from the card. Its sizes and its step are `DISPLAY_CARD_TRACK_PX`, `DISPLAY_CARD_KNOB_PX`, `DISPLAY_CARD_BAR_STEP`. Since 2026-12-21 (build `8db0575b`, the owner's request) the card has a second bar, the microphone's level, under the volume's: the bar nearest the finger moves (`main: microphone N % (ESP_OK, kept)`), each bar within the round screen's disc, and each row within its own chord of it (the second bar raised the rows towards the disc's narrow top and cut three languages' longest label, seen in the simulator, now whole in every language); and PWR pressed while the card is there takes it away at once. Proven on the host (two bars laid out and moved, the card closed, every label whole, round and rectangular, mutants killed) and looked at in the simulator on both screens; not yet in the owner's hands |
| R25 | Five changes the owner chose among effects that cost the device nothing (built and flashed 2026-12-18 evening, build `0287182c`), proven on the host (64 mutants, all caught), not yet judged in his hands. (1) At rest the panel's level follows the mood: up to 8 points more for a glad face, as many less for a sour or tired one, 12 more while it is surprised or startled. (2) Three ways of waking, as long as the one they replace: a stretch and two blinks; one eye first, then the other, for a sour or tired face (the night's, mostly); wide open at once when the device is shaken, lifted, dropped or twirled. (3) Two scenes of rest: a long look far away with two slow blinks and a sigh (a quiet face's), a look up at its own red light (a curious face's). (4) Playing dead: shaken again within four seconds, or as one of two answers to a landing after a fall, a cross for each eye for two seconds, then one eye opens; never in a conversation. (5) The tickle counted in turns back: four, at one and a half a second since the finger landed, however fast, once it left a tap's allowance (R18) | A light seen to pump with the mood or to step; a waking taken for a fault (one eye that stays shut); crosses taken for an error screen; caresses back and forth taken for tickles; a play dead in the middle of play that annoys | `display: brightness to N % (at rest)` once per moment, not per point; `sense: touch lifted: … N turns back` for a caress taken for a tickle; the rest scenes and the reactions by name in the simulator (`far_away`, `check_light`, `wake_grumpy`, `wake_start`, `play_dead`) |
| R26 | The face's colours (the owner's choices, 2026-12-18 night, made on the simulator's own image): a bluish white ink for the whole face (the card and the notices with it), a white highlight high on the right of each eye that a lid takes down, red hearts each with its highlight. Proven on the host (the ink's table, every highlight and heart pixel for pixel, band by band as on the whole screen) and looked at in the simulator; not on the panel. An AMOLED renders a bluish white and a red its own way, and a highlight 16 px across (an eye at rest) at arm's length may read smaller or larger than on a monitor | Eyes that look grey or too blue; a highlight that reads as a defect of the panel; hearts that look pink or dark; a status card harder to read | The look, at the distance he keeps the device: the constants are `DISPLAY_INK_*`, `DISPLAY_GLINT_*`, `DISPLAY_HEART_*`; the drawing's cost in the minute line (`converted=`) during hearts |
| R27 | Power at rest (2026-12-19, at the owner's request: optimizations that change neither what the device does nor how it looks, for the day it runs on a battery; build `8db2ad00`): the processor's speed managed (80 MHz while both cores rest), the radio asleep between beacons once joined and at rest, awake through sessions and joins, the audio port resting between conversations. Proven on the device at rest, with a measurement build's profile: 61 % of the time at 80 MHz, every frame on time and the sensors' rounds too, the radio awake 5 to 17 % of the time instead of 24 to 38 %, the audio port's lock held 12 ms at the start instead of always, joins on the first try (6 in 6 awake). Not proven: a conversation under these rules (its sound, its turns, its tools), and any figure in milliamperes (no wattmeter; [COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 10 gives the datasheet's; the battery's journal, R40, is how what each state costs will first be read) | A voice that stutters or arrives late; a conversation slower to open; the eyes less fluid | In a session's log, the voice's own lines as before; `main: display:` with `late=0`; at each start `net: wifi: network N joined in …` without `not joined`. Each rule is undone in one place: `CONFIG_PM_ENABLE` in `sdkconfig.defaults` (the configuration guard then asks for each build's generated `sdkconfig` to be deleted, § 5), `wifi_policy_sleep` in `net`, the two `i2s_channel_disable` of the board's `audio.c` |
| R28 | The 1.75C (2026-12-21, at the owner's request: one firmware for both boards, build `a243e560`). Proven on the host: which board each signature tells, each board's facts and axes, the CST9217's reports (its acknowledgement, a lift, an edge, its axes turned round), the round screen (no lit pixel off the disc through every film, scene, way the device is turned and finger all round; the place of a fall on the arc at its floor; every notice whole in six languages), the gestures scaled, the 1.8 unchanged (every test from before, its films pixel for pixel); 20 mutants killed. Proven on the 1.75C: its bench (2026-12-21: the panel, the touch's axes, the motion sensor's axes and turns, PWR, both microphones, the loudspeaker), then this firmware: recognised, the face at sixty frames a second (`late=0`), the touch, the motion sensor, the sound path, Wi-Fi and LIA answering, a session opened by the owner. Not proven: the round layout judged on the panel (the dot at the top, a notice, a fall on the arc: looked at in the simulator only); a whole conversation and its sound both ways (the microphones' gain, `AUDIO_1_75C_MIC_GAIN_DB`, brought to the 1.8's working level from the bench's figures, provisional; the bench's beep at volume 70 read weak by the owner); the gestures on his fingers (scaled by the pixels' nominal size; the CST9217 reports about every 30 ms, where the 1.8's controller every 10); the Wi-Fi in the aluminium case (-77 to -88 dBm where the 1.8 reads -61 to -70; the owner, 2026-12-21: « on verra plus tard pour le wifi si c'est un problème »); the 1.8 under this build (not flashed yet) | A voice the provider hears badly, an answer too quiet; a tap taken for a stroke or the reverse; Wi-Fi drops or « LIA injoignable »; on the 1.8, anything that changed | At start `board: signature: …` then `board: model=… touch=… codec=…`, `board_audio: es8311 and es7210 ready: … microphone +N dB`; `net: wifi: network N joined in … ms, -NN dBm`; each touch's figures (`INPUTS_LOG_TOUCHES`) |
| R29 | The battery and the power key (2026-12-21 night, before the owner's cells arrive: « assure toi que la gestion de l'alimentation et que la consommation soient optimales et minimales sans pour autant dégrader le fonctionnel »; build `8db0575b`). Both boards' AXP2101 set alike at start ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 10): the rails their schematics wire and no other, the cell charged at half `COMPANION_BATTERY_MAH` to 4.2 V under the JEITA profile on the board's thermistor, the power key's times, the power-off voltage; the battery watched (« battery low », then a clean turning off held over several readings); PWR held turns off cleanly, once the finger leaves it. Proven on the host: every register value, the watch's rules, the card's bars and its closing, the knock, the card's layout row by row (24 mutants, all killed). Proven on the 1.75C on USB, without a cell: the configuration read back at start (`pmu: sensor on TS: 358 mV, 34.2 C: it guards the charge (JEITA on)`, then the rails, the charge and the key), the face, the sound and the network as before. Read since on a cell (2026-12-24, R40): the turning off at the cell's end, and how long a cell lasts with the eyes asleep. Not proven: what else only a cell decides (the charge's current, its end and « charged »; the gauge, which learns the cell over its first cycles and was not even over its first whole one; « battery low » said; turning off and on with PWR; how long a cell lasts at rest and in a conversation, with no wattmeter); a temperature read by the board's thermistor, not the cell's; the 1.8 under this build (its unused rails turned off as its schematic says, its microphone's level now applied at once: not flashed yet) | A cell that does not charge, or reads « charging » for hours; a percentage that jumps; the device turning off long before or long after « battery low »; PWR held that turns it on again at once, or restarts it; on the 1.8, a dark screen or a mute microphone after the flash | At start `pmu: sensor on TS: …` and `pmu: rails …`; each minute `main: battery: N %, N mV, <state>, N C` (charging, charged, on mains or discharging); `main: battery low: …`, `main: battery empty: …`, `main: power off: …` (with `waiting for PWR to be released` when the finger stayed) |
| R30 | A cheaper face (2026-12-22, at the owner's request: « l'optimisation maximale des ressources pour avoir une chance de faire fonctionner le full duplex sur 1.75C »; build `30154cb8`, on the 1.75C since that morning). What a frame works out once is kept ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 7): the rooms of a fall on the round screen by their closed form, held to the disc's own answer; the springs' and the mood's steps and every follower's share kept while the time between frames stays the same; a whole step for a frame on its time, with what it took or left owed to the next; a column of an eye laid from its neighbour's soft rows when they are the same; the division across the eye spared to an eye with no curve. A conversation holds its breath (the owner's decision of the same night). Proven on the host: the rooms touch the arc to two hundredths of a pixel; a face that forgets its steps at every frame plays the same film bit for bit; the face's clock stays the frames' own to a millisecond, frames late, early or uneven; a frame drawn whole and drawn in bands one pixel wide is the same picture; sparing the division changes no column of 100 000; every film of `test_budget.c` under its ceiling, those of a conversation lowered (31 mutants, all killed). Measured on the 1.75C: with `EYES_PROFILE_SECTIONS`, the face's computation 752 then 583 µs a frame awake, 670 then 514 asleep, no late frame; with the silent load probe of § 3.H (two runs on 2026-12-22, the voice path off, nothing heard), the drawing takes 21 to 23 % of its core while the person speaks, 27 % while both do, 35 to 36 % while the assistant does, beside an encoder that takes up to 48 % of the same core, no frame late, no packet refused. **The aim of 15 % in a conversation is not reached**: while someone speaks it is the voice that moves the face, frame after frame, and the held breath spares only where nobody speaks (listening in silence, 21.7 eyes worked out a second on the host's films, 51.1 before; thinking, 22.0, 47.4 before). Not proven: the held face judged by the owner (a visible change); the 1.8 (its screen has no disc: the kept steps and the drawing apply, the rooms do not; it keeps `8db2ad00`); a whole waking day; a real session (the probe plays the heaviest road without a room) | Eyes that move in steps, or that seem to run slow or fast for a moment; a face that lags behind its sound; a face too still while it listens | Each minute `main: display:` : `late=`, `avg_us=` and `moved=` (about 150 µs lower a frame than under `8db0575b` at rest); `cpu: core 1: … render N%`; in a measurement build, `display: profile, us a frame …` every ten seconds (`gains` near 7: the kept step holds; near 50: it is worked out at every frame) |
| R31 | A restart that cuts an exchange with a chip (2026-12-22, met while the final build was flashed: one start in some 185 had no power manager). A chip that was being read when the restart fell goes on sending and holds the bus's data line until it is clocked; the first exchange of the next start, which asks the power manager who it is, was lost, and the session ran with neither battery nor power key. The board now frees the bus before its first exchange, says so, and says why a power manager did not start ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 9). Proven on the 1.75C by the bench of § 11 (`APP_BUS_CUT_PROBE`, `tools/restart_cut.py`: its five chips read without a pause, the restart falling in the middle of a reading): the power manager missed at 43 of 150 starts with the bus clear taken out, at none of 300 with it, the line freed at 91 of them in one to eight clocks; on the host against a chip that behaves as the I2C-bus specification says (`test_i2c_bus_clear.c`, 11 mutants, all killed); build `30154cb8`, in use, then found its power manager at 40 of 40 restarts sent while it ran. Not proven: the 1.8 (not plugged in that night: its expander, its touch controllers and its clock go through the same door, and the bench is to be replayed on it); a chip that would hold the clock line, which no master can free; a restart in the field, where the bus is busy a few percent of the time (the bench makes it busy all the time) | A status card with no battery and a PWR button that does nothing until the next restart (before `30154cb8`) | At start: `board: i2c: a chip held the data line … freed in N clocks` (the case met and handled: nothing to do); `board: i2c: the data line stays low after 9 clocks` (a chip or the board at fault); `board: power manager not started: <cause>` then `board: model=… pmu=0` |
| R32 | A face torn by the panel's scan (2026-12-22, seen by the owner: « quelques petites déchirures légères lors de mouvements horizontaux rapides »). The frames went as soon as they were ready, while the panel redraws itself from its own memory row after row: what the scan crossed showed half new, half old for one redraw. Both boards wire the panel's tearing signal (GPIO 13 on their schematics) and their panels were already told to drive it; the frames are now timed by it ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 7). Measured on the 1.75C: its panel redraws itself every 16.94 ms (59.0 a second, not the frames' 60), with 0.6 ms between two scans; with `DISPLAY_SCAN_GATE` 0 (the scan followed and the frames counted, but sent as before) the scan crossed 18 to 27 % of the frames sent (62 of 230, 690 of 2 859, 475 of 2 590, 640 of 2 948, 582 of 2 912, 598 of 2 850, 630 of 2 944); with the wait, build `aaf8f59a`, none of 8 178 in three minutes, one frame a redraw (3 541 to 3 545 a minute), none late, 4.1 to 4.3 ms a frame, the wait 0.7 to 0.9 ms a frame sent. Proven on the host (`test_scan_clock.c`, `test_frame_plan.c`): the rhythm followed whichever level is the short one, through instants late, early, lost or out of order, a panel a little off its rate, one that restarts at other instants or drifts away, noise; a frame sent from its gate written whole wherever the scan was, never two for one redraw, the rectangles in the order the scan meets them. Read cold the same day, four corrections, each with a failing test first: a bounce just behind an end served early no longer loses a rhythm that was trusted (it cost some nine redraws of frames sent as they came); the widest settings fit the clock's 32-bit arithmetic (a hold of 32 redraws at the most, a guard no taller than the panel, held by a static assertion); the count of scans is compared as a counter that wraps (it overflowed after some 420 days without a restart); and the tearing line is left alone on how fast its edges come, not on a store found full (`board/sync_watch`: a drawing task held up no longer costs a panel its line for good). `test_scan_clock.c` 6 903 checks, `test_sync_watch.c` 30; 56 and 8 mutants, all killed; on the 1.75C as build `27802ea7` since 17:45 that day: the scan followed from the start (a redraw every 16 931 us), none of the frames crossed nor late at rest (2 625 sent in the first minute), and in the owner's two voice sessions that followed 0 to 2 crossed of 2 700 to 3 100 sent a minute, 0 or 1 late. Not proven: the owner's eye on the device; the 1.8 (not plugged in: the same pin by its schematic, never run); a frame as tall as the screen, or eyes so tall that the second is started after the scan is back, which no wait keeps whole at the link's speed (the count says how often) | A face cut across for an instant while its eyes cross the screen | Each minute: `display scan: redraw_us=… sent=… crossed=…` (crossed above a few a minute); at start `display: panel scan followed: …`, or `no tearing signal from the panel: frames go as they are ready` (the line is silent: the frames go as before 2026-12-22), or `panel_sync: the tearing line changes more often than a panel's: left alone` |
| R33 | Eyes that keep their height (2026-12-22, the owner: « sauf scène ou tête en bas, laisser les yeux bien centrés verticalement. Notamment quand le device est posé à plat et que je le prends en main »). The device's tilt rolls the eyes across the screen and no longer up or down it: taken in hand from a desk the pair keeps its height; it falls to the top edge only once the device is well upside down (`EYES_UPSIDE_DOWN_FROM_G`), and a scene still places it as it wishes ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 7). Proven on the host: the two postures logged on the owner's desk and in their hand (`test_director.c`: less than a pixel of height between them, the roll across kept), the fall to the top by steps past the threshold, settings out of range, an eye that opens around its middle while the device lies a little head down (`test_acting.c`); 7 mutants, all killed. On the 1.75C since the bench's build `5d7518fa`, in use as `aaf8f59a`. Not proven: the owner's eye. Given up on purpose: on a tray held flat the eyes no longer roll towards the person or away, and a twirl no longer lifts the pair | Eyes that drop or rise when the device is picked up | None: judged on the screen |
| R34 | A session left open that keeps the device out (2026-12-22, lived by the owner: an opening LIA granted at 14:52:34 UTC was never ended by the device, its next two openings were refused beside it, and it took LIA's page to end it; « le démarrage d'une écoute ferme systématiquement toute session d'écoute en cours (sur le device ou ailleurs). Le device est prioritaire »). LIA holds one voice session per account. Two answers, either enough alone: LIA lets a device's start close the session the account holds (ADR-424 amendment 2026-12-22, `live/session_start._retire_and_open`, three unit tests; it acts once deployed), and the device, whose end stayed unanswered, keeps the session's id and ends it before its next opening ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 4; `test_door_orphan.c`, 11 mutants, all killed). The device's answer was played on the 1.75C against a stand-in of the door (2026-12-23, § 3.P): an end left unanswered at each of its tries, owed, then sent before the next opening and answered. Not proven: either in a session (it takes a network that fails at the right instant; the production log has no line from the device for that session, so which of the two happened is not known: the opening's answer lost, or the end's three tries lost on a Wi-Fi at −78 dBm); what the vendor bills for a session whose holder left without LIA being told | « Already talking » at each press, until the session is ended from LIA's page or reaches its cap | On the device `lia_client: end: LIA did not answer, owed before the next opening`, then at the next press `open: a session left open is ended first (device_end_unanswered)`; at LIA `live_session_superseded` beside a device's opening |
| R35 | A call that met no answer, read as one (found 2026-12-23 by a cold reading of the device's code, then in its own log of 2026-12-22: `end: refused, status -1, 0 bytes, 10006 ms (ESP_OK)`). The HTTP client's mark « sent in chunks » stays as the answer before left it, and an answer with no body (a turn's 204) leaves it set; the device read a failed fetch of headers on that mark, so a deadline, or a connection that died, right after a turn went on as an answer with no status: a refusal. An end read so counted as answered, its session's id was forgotten, and LIA kept the session: « Already talking » at the next presses, the very case the owed end of R34 was written for, which it then never saw. A turn read so was dropped where it is tried again. Corrected in two places (§ 3.P): no header is no answer, whatever the client's marks say; and an exchange that read no HTTP status reached nobody (`door_call_status`, held by `test_door.c`). Proven on the host, by the red test first, against ESP-IDF's source, and on the 1.75C against a stand-in of LIA on the device itself (§ 3.P: the fault met again with the reading before, gone with this one; then the road after it, an end tried again, owed, and sent before the next opening); on the 1.75C in use as build `7fb73cee` since 2026-12-23. Not proven: the same in a session, through TLS (it takes a LIA that keeps silent after a turn, or a link cut at that instant). The 1.8 carries the corrected build since the same afternoon (its benches of § M and § O replayed on it; no session there yet) | « Already talking » after a session whose end came on a weak link; a session that LIA's page still shows open | `lia_client: end: unreachable, status 0 … (ESP_FAIL)` then `end: LIA did not answer, owed before the next opening` (after the correction); before it `end: refused, status -1 … (ESP_OK)` and `companion_app: session ended at the door: -1` |
| R36 | The speaker's level summed in whole numbers (2026-12-23, found by reading the code against the sessions' logs). The level of every frame played was summed in double, on a processor whose double arithmetic is software: read in the archived build `a9c5d1fd`, three calls into it for every sample of every frame, in the speaker's own thread, which took 4.2 to 5.0 % of its core while the agent's voice played in the silent load probe (§ 3.H: `cpu: core 0: … ARender`, eleven runs of 2026-12-22 and 23 on both boards), on the core a session leaves 12 to 17 % idle at its worst; the microphone's side already summed in whole numbers. Both now ask one portable function (`voice_link/src/pcm_level.c`). Proven on the host: the very number the sum in double gave, to the last bit, over 200 frames of every loudness and length (`test_pcm_level.c`), so no turn of a conversation is decided on another frame than before; read in the new build: no call left in the loop. Measured on the 1.75C with that probe (build `125d44de` against `f83c8ae1`, the same probe on the code before): while both speak, the speaker's thread takes 2.0 and 2.3 % of its core (two runs) where it took 4.8 %, and that core is left 15.7 % idle where it had 13.8 %; nothing else moved (the feeding, the face, the frames taken and encoded, no packet late). In a session the thread works only while the agent speaks and is seldom among the six shares a census lists: once in the logs kept from before the change (2.2 % of five seconds), never in the owner's three sessions of 2026-12-23 on build `7fb73cee`, whose worst five seconds left that core 14.0 % idle (12.3 % in his three sessions on `465ffd28`: two sets of sessions, not one measure). On a 1.8 the same day (the same two builds, half duplex there): 2.2 and 2.3 % while both speak where it took 4.5 %, and 2.1 % while the agent speaks alone where it took 4.9 %. Not measured: the phase where the agent speaks alone on the 1.75C (4.5 % before; its census was lost on the console both times) | None expected; a voice level that no longer moves the eyes, or a microphone that stays shut under the agent's voice, would be this (neither in the three sessions of 2026-12-23) | The load probe's census (§ 3.H): `cpu: core 0: … ARender N%` while the agent's voice plays, against 4.2 to 5.0 % before; a session's census lists the thread only when it is among the six largest shares of its core |
| R37 | The main task's stack (first read on 2026-12-23, the 1.75C, build `7fb73cee`: the figure did not exist before). The task that makes the board, the network and the voice, and writes the flash, runs on ESP-IDF's default stack (`CONFIG_ESP_MAIN_TASK_STACK_SIZE`): its deepest turn so far, within eight seconds of a start, left 736 bytes of it, and the figure did not move in five minutes at rest. In the owner's three sessions of the same day it read 704 bytes from the first on, the same after the third: a session takes that task 32 bytes deeper than its start, once. What moves it is the entry function's own frame, which stands under every turn of that task: the compiler folds into it each function it calls once, with what that function holds. Read in each build's ELF (the `entry` instruction of `app_main`): 528 bytes in `add986c5`; 560 in `d7b9d7d4`, the function that writes the hour folded in (712 bytes left at rest); 592 in `27bf87cf`, the status card's function folded in once its rows and bars were static (664 left at the start); 528 again in `2b29fee1`, both kept out of the entry (`NOINLINE_ATTR` on `tell_the_hour` and `show_status_card`), where 720 bytes are left at the start and after two rounds of the card, whose function holds 208 bytes of that stack while it runs (896 before). A function called once from the entry that holds more than a few words must be kept out of it the same way. No stack overflow in any log kept. The figure also moves from one start to the next with nothing changed: two starts of one build (`cd56e882`, 2026-12-24, the entry's frame still 528 bytes) read 732 and 684 bytes left within their first eight seconds, 684 being the lowest read with that frame. Not decided: a larger stack, which would come out of the internal memory a session has least of | A restart during a session or at its end | `main: main task: stack_left=N` each minute, lower after a session than before it; at the next start `main: last crash: task main, …` |
| R38 | The hour and the date at the top of the screen (2026-12-23, the owner: « afficher discrètement la date et l'heure en haut des écrans sans que cela coûte trop en ressource et batterie »). While nothing is counted they stand in the middle of the top, the hour then the date, beside the dot and moving with it; a session's count takes their place ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 7). What they cost was read on the 1.75C at rest, on each minute's `main: display:` line. Before them (build `add986c5`): `drawn=` 893 to 1 041 µs a frame, `render` 20.6 to 23.1 % of its core. The first build flashed (`99ad51b2`, ten minutes on the device) looked up every character of the two words for every band sent, the face's own too: `drawn=` 1 589 and 1 707 µs, `render` 30.0 %. With a line skipped by the bands that do not reach it (build `d7b9d7d4`): `drawn=` 937 to 1 000 µs over three minutes with the hour shown, `render` 21.7 to 22.6 %, no `late` frame, the scan crossed by none: nothing left to measure. Proven on the host: the hour and every date of the year in the six languages beside the dot at each place of its walk, on both screens and in the disc; never the count and the hour together; a new minute redrawn once; drawn band by band, the same picture (`test_layer_clock.c`, `test_text.c`, `test_layer_dot.c`, `test_round_screen.c`; 23 mutants, all killed). Not seen yet: the 1.8's screen (it runs there since 2026-12-25), a night (no hour then, by design), a day's use; how it reads is the owner's to judge | An hour that is stale, wrong, or over the dot; a face that slows at rest | `main: display: … drawn=` at rest no higher than the figures above; `net: clock: from the time server, …` before any hour shows |
| R39 | The status card in two pages, and a bar for the panel's light (2026-12-23, the owner: « un réglage de la luminosité sur la page de state », then, a swipe between two pages having been built and tried the same evening, « clic 1 page state, clic 2 les barres, clic 3 écran et de manière cyclique »). PWR shows its rows; PWR again its bars, the volume, the microphone's level and the panel's light, which the panel follows while a finger moves it and the device keeps; PWR again the face, each through dark ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 7). Proven on the host and in the simulator (`test_layer_card.c`, `test_brightness.c`, `test_round_screen.c`: the round and its turn through dark, three quick presses, a press while it leaves, what a finger does before, during and after the turn; each bar within its bounds, its length its range; both pages whole on either screen in the six languages; band by band, the same picture; a long random life of cards with fingers on them; the person's level taking rest and sleep with it, and leaving them as they were at the template's level; a card never lit as closed eyes are; the track of a bar as thick as said and round at its ends; rows that reach where the disc narrows, each in its own room; 80 mutants, all killed, three of them only once that last test was written: alone on their page the device's own rows no longer reach the narrow of the disc, and the rules that lay a row in its own room had gone unproven). The card's rows and bars no longer stand on the main task's stack (R37), at the price of 1 128 bytes of static memory (the `.dram0.bss` section of builds `d7b9d7d4` and `2b29fee1`). Read on the 1.75C that evening, in the owner's hands. With the swipe (build `27bf87cf`): three pages turned, the light set to 80 then to 40 % and kept (`main: light 40 % (kept)`), the screen at 30 % at rest for it. With the round (build `2b29fee1`): two rounds of three presses, the level kept through the flash and the restart (`settings: … light 40 %`, then `display: brightness to 30 % (at rest)` from the start), and of that minute's frames only the six whole redraws late, each in the dark (`late=6 (unseen 6)`). A bar's redraw was never timed before this lot, and it is longer than a frame on the round screen: each step of a bar is one late frame with the panel lit. Read on `2b29fee1`, the light slid from 40 to 20 %, four steps: `late=7 (unseen 3)`, the three whole redraws in the dark and four frames lit; on `27bf87cf`, the light slid twice: `late=55 (unseen 11)`. The track was drawn over every pixel of the knob's height all along the bar, each with a square root; it is now drawn over what it can light, with a root only past its two ends (some 60 % fewer pixels looked at, and a few hundred roots where there were eleven thousand), to the same picture, pixel for pixel, in the simulator's films of both screens before and after. Read on the 1.75C with it (build `d1026707`), the light slid from 20 to 50 %, six steps: `late=3 (unseen 3)`, the three whole redraws in the dark and no frame late with the panel lit; the longest frame of that minute, a whole redraw, 44.6 ms where it took some 70. Not seen yet: the 1.8's bars (its card came on its rows at a press of PWR, 2026-12-25; the board was unplugged before the next); a session with the level changed; whether the card can be read at the bar's lowest (`DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT`, where rest, the card's own light, is lower still: the floor is a guess until seen) | A screen set too dim to read the card that would brighten it; a bar that lags under the finger | `main: light N % (kept)` after a slide on the third bar; `display: brightness to N % (at rest)` at the level set; `main: display: … late=N (unseen M)` with N above M in a minute a bar was slid; `main: main task: stack_left=N` no lower after a press of PWR than before it |
| R40 | The battery's journal (2026-12-23 night, the owner: « vois tu des axes d'optimisation de la consommation sans dégrader technique ni fonctionnel ? »; nothing the device draws had ever been measured, the power manager reading no current and the log being read on USB, where nothing discharges: the instrument first, on his « ok »). On the battery the device notes what its gauge and its cell's voltage say, with the time, what it does and the panel's light, when the supply or what it does changes and at a period, in a ring of the flash's memory it says at each start; nothing while plugged in, no write while a conversation runs ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 10). Proven on the host (`test_battery_journal.c`: nothing noted plugged in; a line at once at each change of supply and at a start on the battery; a change of state said once the gap has gone by, a state gone and back within it never; no two such lines closer than the gap through an hour of flicker; a night at the period within the ring; each field's bounds and what is not known said so; the longest line whole in one text of the memory, none ever cut; the ring going round, read the oldest first, found again after a restart, started again from a place that is none; the lines that wait taken in their order, the newest lost beyond their room; 67 mutants, all killed). Read on the 1.75C with the probe that notes a line at every reading on USB (`APP_BATTERY_JOURNAL_PROBE`, build `829ab911`): 323 lines in 330 s, none refused; the start that followed said the last 72 in their order, each one second after the one before (`journal: 72 lines kept …; memory: 223 entries used, 407 free`, the ring full); the main task's stack as before, 720 bytes left at the start and at each minute (a write, and a page cleared, are shallower turns than its start's); and what a write costs the drawing, measured for the first time: nothing while the memory still had clean pages (the first minute, 60 lines, `late=0`, the longest frame 13 ms), then a late frame when it cleared a page, the drawing held 34 to 40 ms (`late=1` in each of three minutes at one line a second, some 1.4 pages a minute; none in the minute the eyes slept). A page holds 42 lines: at the journal's own period that is at most one such frame in seven hours on the battery, none on USB, and none in a conversation, which is why its lines wait. The journal's functions are kept out of the main task's entry (R37: its frame unchanged, 528 bytes; 160 while a reading is journaled); 176 bytes of static memory (`.dram0.bss` of builds `d1026707` and `829ab911`). Build `69360cc9`, in use on the 1.75C from 21 h 16: the journal said at the start (the bench's lines, runs 2 and 3, until real ones overwrite them), nothing noted in eighty seconds plugged in, every frame on time, the network and LIA joined. **Read on the battery for the first time** (2026-12-24: the owner's 1.75C, full, its cable taken away at 21 h 32 the night before and the device left to itself, the person's level of light at 50, the cell said to hold 450 mAh): 42 lines of that one start, none missing and none out of its place among the 30 of the bench the ring still held: the line of the cable leaving at once; each change of state once (the eyes falling asleep, three wakes of 70 to 92 s in the night); 33 lines at the period, to the second (one over at most); the last one as the device turned itself off, the gauge at 1 % and the cell at 3348 mV, at or under `BATTERY_EMPTY_MV` as R29's rule asks (that turning off, seen at last). A start's number is kept with a line only: the starts that note nothing, plugged in, say the same number again. **What it measured**: 6 h 07 min from full to that turning off, the eyes asleep 97.7 % of that time, no conversation: 16 % of the cell an hour, some 70 mA were the cell to give what it is said to hold (62 to 74 mA for 85 to 100 % of it; no current is read and the cell's true capacity is not known); the datasheet's figures, at the shares of time measured at rest on USB (§ 10), put 29 to 49 mA of them on the processor and the radio, an estimate, and leave the rest to the panel, the memories, the sensors and the regulators, which nothing splits yet. The gauge is not even over time under that even load (its first whole cycle of this cell, R29): reckoned for a load of even power, it read up to 3 points over what was left through the first half, then up to 13 under (21 % said with a third of the cell left; « battery low » said with a quarter left, 1 h 27 min before the end); the voltage, noted beside it to the millivolt, is the finer witness, and this discharge its reference curve for the next ones (`1.75c-journal-69360cc9-after-discharge-read.txt`, archived with the builds). Not seen yet: what a state other than sleep costs (at rest 8 min 35 s in all that night, nothing a gauge that counts in points of the cell can tell; a conversation, none); a conversation's lines waiting for its end and written after it (no session opened: billed, the person's alone); the line of the cable coming back (the device was off when it did, and a start on USB notes nothing) | The eyes held for a twentieth of a second, once in hours on the battery; a setting of the status card that no longer keeps (the memory full) | At each start `battery: journal: <line>` for each line kept, then `battery: journal: N lines kept (run;seconds;hhmm;percent;mv;doing;light;supply), this start is run N; memory: N entries used, N free`; `battery: journal: noted <line>` at each write; `battery: journal: not kept in the flash: …`, `battery: journal: too many lines wait for the flash, lost: …`; `main: display: … late=N` in the minute of a write |
| R41 | The processor's sleep, a trial (2026-12-24, on the owner's « ok », once the first whole discharge was read: 6 h 07 min, asleep, where the device works as it does awake, R40; a build of its own, `c8a4440a`, never the configuration in use). On the battery, the eyes asleep, out of a conversation and the network joined, the processor may sleep between two things to do (ESP-IDF's automatic light sleep, held off everywhere else by a lock of the firmware's own), the face drawn at its slow rate meanwhile and the sensors at their own; the touch controller's line wakes it; what it slept goes into the battery's journal, a ninth field of each line ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 10). Read on the 1.75C on USB, where the console's link holds the processor awake. With the journal's probe, which makes the rule believe the device runs on its cell (build `d7abbe0a`, 370 s): the eyes asleep after 61 s, the rate held at the slow one at once and the sleep let a second later (`power: sleep: let`); four minutes at that rate, 1780 to 1782 frames each, none late; the touch controller never read with no finger on it (its level's interrupt stays quiet); 353 lines of the journal with their ninth field (0: nothing sleeps on USB), none refused; the main task's stack as before (724 bytes left). The trial build itself, plugged in: nothing of the trial at work (the face at its full rate asleep, no line noted, the sleep held off), every frame on time. What it costs: 2.3 KB of code in internal RAM and about 3 KB less free at rest (87.2 to 87.6 KB against 90.3 to 90.5 KB: 9 KB over `UPKEEP_INTERNAL_FREE_FLOOR_BYTES`, 12 before); the main task's entry unchanged (528 bytes); the ordinary build of the same tree has the internal code of the build in use, to the byte (`.iram0.text` of `e8016fa9` and `69360cc9`). A first build with the sleep's code in internal RAM cost 9.8 KB there and was not kept. Not proven on USB: the sleep itself, which only happens off the cable (read since, below): that the device lives through it (the panel, the radio, the sensors' bus), that a finger and a move still wake the eyes, that the network stays joined, and what it spares, to be read from the journal against the reference discharge (R40) between the same two voltages, by the time each took: the reference's night is no yardstick for an hour, a cell under an even power giving up its charge faster as its voltage falls (that discharge cost 15 % of the cell an hour over its first hour, 16 % over the night: an hour set against the night's figure would read 8 % better having spared nothing). One hour tells a gain of a tenth or more (the voltage falls some 1.4 mV a minute there, read to a few millivolts); less takes a night. The journal does not note the network: the sleep is held off whenever it is not joined, so a dip of the ninth field while the eyes sleep is what tells of it, and the status card's first row says it at the time of a press. **Read off the cable that same day** (the owner's, 13 h 21 to 21 h 47; the journal's run 7, 56 lines on the battery, none missing, its period kept, 600 to 605 s): from a full cell (100 %, 4 148 mV) to 6 % (3 475 mV) in 8 h 25 min 19 s, the eyes asleep 94.9 % of it, the processor asleep 69 % of that time (68 to 72 % in every span but the first after the cable left, 43 %, its cause not read). The reference took 5 h 36 min 33 s between the same two voltages (5 h 31 min 52 s from the second line): **two thirds of its draw, 66 to 67 %**, a whole cell in some 9 h 15 min where it lasted 6 h 07 min; the gauge says the same (11.2 points an hour against 16.3). The panel's light was the same in both (its level while the eyes sleep is one, by day or by night; the trial's day also lit the hour and the date, the reference's night did not). The first hour alone read half the reference's draw (49 to 53 %) and is not relied on: at the top of the curve a few millivolts weigh most. The last line, noted as the cable came back, reads the charger's voltage and is left out. The device lived through it: one start from the flash to the cable's return (17 h 03 min by the journal's seconds; the crash told at the next start is still an older build's), the memory as at its start (`internal_free=87223`, its lowest 43 476), the main task's stack 724, the eyes awake four times after the first and asleep again some four and a half minutes later (the processor asleep 0 to 2 % of those spans, as the rule has it), the network joined and LIA answering at the next start. Found: **the tick clock runs ahead while the processor sleeps**. At the cable's return the log's time stamp, which counts FreeRTOS ticks, read 63 134 s where the timer read 61 410 s, and the wall clock agrees with the timer: 1 724 s in 28 771 s asleep, 6 %. ESP-IDF steps the tick count by what each sleep took (`vTaskStepTick`, `pm_impl.c`) and its tick routine also catches up every tick its own counter went through (`SysTickIsrHandler`, `port_systick.c`): what that counter ran through around each sleep would be counted twice (read in the two sources, not measured). What is paced in ticks (the sensors' round, the main task's second, the time-outs) then runs some 6 % short while the processor sleeps; what is paced by the timer (the frames, the journal, the watches) does not, and the log's time stamps no longer tell the time since the start. Not seen: frames late on the battery (no log off the cable), the network's joins (not journaled), a conversation after hours of sleep, the 1.8. For the lot proper: the tick clock, the pins' isolation, the options in the configuration in use | On the battery: the face starting again by itself (« Initialisation… »), a screen that stays dark or still, eyes that no longer wake at a touch, a status card slow to come. Plugged in, nothing may differ from `69360cc9` | At start `power: 80 to 240 MHz, sleep possible and held off: ESP_OK`; `power: sleep: let` and `power: sleep: held off` as the rule changes; `display: rate held at the slow one` and `display: rate let go` as the eyes fall asleep and wake on the battery; in each line of the journal a ninth field, the percent of the time since the line before that the processor slept |
| R42 | The processor's sleep, the firmware's own (2026-12-24 night, on the owner's « ok » to the trial's reading, R41). The trial's code without its switch: the settings are in `sdkconfig.defaults` and the sources have one path. The rule that lets the sleep is a pure one (`sys/sleep_rule`): on the battery, the eyes asleep, out of a conversation, the network joined, in the normal mode. The journal's line has its ninth field for good (the share of the time since the line before that the processor slept, `battery_journal_slept_percent`), in a room of 40 bytes where eight fields took 32: a line of a start numbered in two digits, a day into it, lost the field in the trial; a line now takes three entries of the flash's memory where it took two. The pads: every one keeps its state through a sleep, ESP-IDF's cutting of all of them at each sleep staying out; the pads a board leaves unused have their inputs switched off instead, once, at start (`board/board_pads`: eleven on the 1.75C, fourteen on the 1.8, never the USB link's nor the memory's), so that no pad is an open input ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 10). **The tick clock is not corrected, and cannot be from the firmware**: ESP-IDF steps it inside its own sleep code by the whole of each call to sleep, and its tick routine counts a second time what the chip took to enter the sleep and to leave it; no setting changes it, and its later versions do the same, on a compensation their documentation gives for exact. Read through instead: all the firmware times itself is on the timer (the frames, the journal, the battery's and the upkeep's watches, the bond); what is counted in ticks is each task's round and the time-outs of the network's stack, some 6 % early while the eyes sleep on the battery, and the log's time stamps. The lead is now said each minute (`main: sleep: …`), with what was slept, the sleeps and the networks joined: read at the cable's return, it gives the lead for each sleep, which R41 could only give for the whole. Proven on the host (`test_sleep_rule.c`: each « never », and of the thirty-two moments there can be, the one alone; `test_battery_journal.c`: the share over the time since the line before, rounded down, never over 100, nothing told of a time or a count that went back, a day of it without loss, the longest line of nine fields whole; `test_board_pads.c`: the chip's own pads never among them, what a board uses never switched off, each board's list). Read on the 1.75C on USB. With the probe (build `ff7c2de6`, 420 s): `board: pads: the 11 unused are no inputs`, and the panel, the touch controller, the sensors, the codec and the network as before; the eyes asleep at 234 s, the rate at the slow one at once and the sleep let 0.3 s later; two minutes at 1 781 frames, none late; 357 lines of nine fields, none refused. **That build's count of its sleeps was wrong**: it took each try for a sleep, and the chip refuses one when something to wake for is there already (`esp_light_sleep_start` returns its refusal, and the time the try took is told all the same). The refused are counted apart since, out of the time slept: on USB, 26 tries in the six seconds after the sleep was let, 26 refused (build `1e2bf607`). The trial's share (69 %, R41) holds the time its refused tries took and what the chip takes to enter and to leave each sleep: less was truly slept, and what the trial spared, read from the cell's voltage, does not change. The build in use (`cd56e882`, on the 1.75C from 22 h 37): nothing of the sleep at work plugged in (no sleep, none refused), no line noted, every frame on time and the sensors' rounds on time after the start's; its first start gave the network up five times before joining (five starts in sixteen did on this board before this lot, at −77 to −85 dBm), its second joined at the first try in 6 s, LIA answering. What it costs over the build before the trial (`69360cc9`): 2.3 KB of code in internal RAM, 192 bytes of static memory, and some 2.7 KB less free at rest once LIA has answered (87.5 KB against 90.2); the main task's entry unchanged (528 bytes; its stack: R37). **A try to sleep on USB can take the console with it**: under the probe `1e2bf607`, whose rule believed the battery, the log stopped 102 s after the start and nothing more was heard of the board for twenty-eight minutes, until the cable was pulled out and put back. It had lived all along, and never slept: a reset sent through the cable had reached it (its start 12 began then), and in the twenty-five minutes of that start it had counted 1 806 tries to sleep, every one refused, its tick clock within two milliseconds of the timer. What a try does is read in ESP-IDF: it moves the processor to the crystal and switches off, then on again, the PLL the link's clock comes from (`rtc_clk_cpu_freq_set_xtal`), refused or not; that one of those cuts lost the link is inferred, not seen. The probe no longer lets the processor try, it says what the rule would do; the firmware in use tries nothing plugged in, by its own rule (the supply read every `BATTERY_READ_PERIOD_MS`): build `59706341`, on USB, its eyes asleep, `0 ms in 0 sleeps (0 refused)`. Not met yet: the cable plugged in while the eyes sleep, when the tries go on until the supply is read. And a risk read in Espressif's later documentation: a sleep that outlasts its plan by a tick is an assertion failure of the kernel (`vTaskStepTick`), a restart; its version 6.0 has an option against it, 5.5 has none; none in the trial's eight hours and a half. **Read off the cable the night after** (build `59706341`, 2026-12-25, 0 h 16 to 9 h 35; the journal's run 14, 58 lines of nine fields, none missing, 605 to 611 s apart while the eyes slept): the first whole discharge of the firmware that sleeps, from a full cell (100 %, 4136 mV) to its turning itself off (1 %, 3349 mV), in **9 h 17 min 46 s**, the eyes asleep 98.9 % of it. The reference took 6 h 04 min 31 s between the same two voltages: **65 % of its draw**, where the trial had read 66 to 67 %. The person's light stood at 40 where both others had 50, and the closed eyes are dimmed in proportion: what of those two points is the panel's is not known. The processor slept 70 to 73 % of every span from the third on, the unused pads off; one start for the whole night; the eyes awake once, four minutes at 7 h, and the processor asleep again with them; « battery low » 2 h 11 min before the end. Not explained: for some seventeen minutes after that start on the battery the eyes slept and the processor did not (0 % of the first span, 23 % of the second), as for some four minutes in the trial once the cable had left (R41). The rule holds the sleep off while the network is not joined, and the journal does not note the network: that would do it, nothing shows that it did. **Not proven**: the tick clock's lead for each sleep (the counters went with the device as it turned off), a conversation after hours of sleep. On the 1.8 (build `59706341`, from 2026-12-25 00 h 22), which runs from the cable without a battery, the processor never sleeps; what else of the lot reaches it was read there at rest: its touch line, now read by its level, quiet with no finger on it (no reading in twenty minutes, none failed) and followed without a gap under the owner's (five taps, then a tickle of 1.9 s, 190 samples, the longest gap 10 ms; the closed eyes opened at the first touch), its fourteen unused pads no inputs, nineteen minutes at rest without a late frame, 88.2 KB of internal RAM free where `add986c5` left 92.5 | As R41's: on the battery the face starting again by itself (in the journal, a new run number in the middle of a discharge), a screen dark or still, eyes that no longer wake at a touch; and a log whose time stamps run ahead of the time after hours off the cable | At start `power: 80 to 240 MHz, sleep possible and held off: ESP_OK` and `board: pads: the N unused are no inputs (0x…)`; `power: sleep: let` and `power: sleep: held off` as the rule changes; `display: rate held at the slow one` and `display: rate let go`; each minute `main: sleep: N ms in N sleeps (N refused), ticks ahead by N ms, network joins=N`; a ninth field in each line of the journal |
| R43 | The picture of a start (2026-12-24 night, the owner: « au démarrage, possible d'avoir un splashscreen […] ? », then « découper pour que ce soit rond comme l'écran du 1.75C et laisser carré pour le 1.8 »). Before the face's first frame a picture fades in, stays and fades out, two seconds and a half in all, cut round on the round screen, square with a black band above and under it on the 1.8 ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 7). Three things it could have broken were met before the flash: the display's queue of commands holds sixteen, and nothing took them while the picture showed (a hand on the device can fill it, and the face's state would have been dropped with the rest): they are taken as at any frame; a restart or a turning off asked meanwhile would have waited for the picture's end: it ends it; and the pictures, raw pixels with no zero byte in their first eight thousand, could have been taken by git for a text and their line endings rewritten: `.gitattributes` says they are binary. Proven on the host (`test_layer_splash.c`: on the round screen every pixel wholly on the disc is the picture's and no other is lit; on the tall one the square is whole in the middle; band by band, the same picture, nothing written beside a band; the largest picture the screen holds whole, none when none fits; up, held, down, never a jump; each board's screen has a picture of its own width, of the size its name says; the pictures were baked from `resources/splash.png` as it is; 37 mutants, all killed by the test). Read on the 1.75C (build `1e2bf607`): `display: splash: 466 x 466 at 36 % for 2512 ms`, the face lit 23 ms after, every frame on time, the network joined 11.4 s after the start as without it; the same on the build in use (`59706341`), whose first start gave the network up twice before joining, as starts did on this board before (R42). What it costs: 705 KB of the binary (43 % of its slot left, 54 before), 32 bytes of code in internal RAM and 16 of static memory; the drawing task has more of its stack left (4 748 bytes, 3 968 before: the function that takes the commands, called twice now, is no longer folded into it). **Not seen by a test: how it looks on the panel** (its colours, its dark gradient, which 16 bits a pixel would show in bands and a spread error should hide), the owner's to judge, on both boards. On the 1.8 the same build reads `splash: 368 x 368 at 50 % for 2512 ms`, the face lit 22 ms after; two frames late in its first minute, 17 ms the longest, the flash having taken the day's first visit in it | A start whose picture is garbled or off its colours; a face that comes late or in a wrong state after it; the picture shown again and again (a device that restarts) | At each start `display: splash: W x H at N % for N ms`; `display: splash: no picture for a screen of W x H`; `display: splash: the panel refused a band, shown for N ms`; none of the three on an upkeep restart or in the safe mode |
| R44 | The new scenes and the draw that shows them (2026-12-25, build `7a38ff1d`, on the 1.75C since 19 h 07 and the 1.8 since 20 h 00; the owner, that afternoon: « je n'ai pas l'impression que les nouvelles scènes ou animations se jouent...toujours les mêmes qui reviennent »). He was right, twice. The six cartoon gags of 2026-12-22 were in the simulator alone, waiting to be judged, and in no firmware; and of the scenes the device did have, the eleven oldest took 80 % of the draw. Measured on the device's engine, a thousand visits and more played (a touch, then left alone until it dozes off, some four minutes and a half; a week's bond): 13.6 scenes a visit of which 3.4 had been seen in it already, the later ones once in two to nine visits. Now: 12.8 scenes, 12.3 of them different, 0.5 seen again; each of the six new scenes of rest once in 1.7 to 1.9 visits, the ghost in 3.8, and 1 visit in 100 without any. Four more answer what happens: the great start (a pickup), the wolf (back after days, or the day's surprise), stars (a flick again, a fall), the agony (the battery low). What it needed: the draw's memory, springs that burst and melt, a pose held without a breath, a star's mask, and an outline whose tips move evenly (section 7 of [COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md)). Proven on the host: `test_gags.c` (what starts each, what it shows, none in a conversation, none asleep but the agony kept for the waking, each ends on two open eyes), `test_react.c` (a hundred thousand draws a mood, and a film of the engine held to the same figures), `test_round_screen.c` (nothing lit off the disc), `test_budget.c` (each gag under what a face that speaks asks of the display); 37 mutants of it, and the 254 older ones of the face, all killed by their test. An older fault met on the way and corrected, its test first: in a third of the places an eye can take (35 % of 4,000 drawn at random, none now) it lost a pixel of its right side, its last column being worked out a hair outside it. Read on the 1.75C the same evening, three visits, 67,751 frames, none late, the longest 16.9 ms, the internal RAM free at rest as before: in his hand for three minutes, then left until it slept, 32 answers (the great start four times, stars three, the ghost once) and 18 scenes at rest of which 5 had been seen already; left alone from a start, twice, 11 scenes and 12, one seen again in each (the second time the yawn it dozes off on). The 1.8, left alone after its flash: 12 scenes, the same yawn alone seen again, one of the six new ones among them (the periscope), 14,359 frames, none late, the longest 11.1 ms. Tennis, periscope, sheep and the innocent air came at rest; the melting, the wolf and the agony have not been seen on a device yet. Five in 18 is a poor draw, not another draw: the one read in the flashed binary is the source's, table and settings, and his own gestures replayed on the engine 1,600 times give 2.8 seen again in 20 (8.9 in 22 with the former draw), five or more in one visit out of nine (in about one in a hundred of those as short as his). **What the first figure hid: a visit in which it is played with shows some twenty scenes, more than the draw remembers**, and there are 24 at peace to draw from. Tried on the engine: remembering 20 gives 2.2; holding the last eight back as well gives 1.5, but the mood no longer shows as `test_react.c` asks (a curious face's own scenes 1.3 times as often as at peace, 1.6 today), and a stronger pull to make up for it would bring the same five curious scenes after every play. Left as it is; the memory of 20, which costs the mood nothing, is for the next build. **Not proven: how the scenes look on the panels, and whether he finds them well spread and funny**, his to judge in use | The same scenes again and again; a scene cut short, or eyes left out of place after one; a jerk in a gag | `display: scene: <name>` as each begins (§ E): in an evening's log no name comes back within three, most within a visit are different; `main: display:` with no `late` frame in the minutes a gag plays |
| R45 | The WebSocket voices on a network that fails (2026-12-25 evening, the owner on the 1.75C, on its battery: « c'est complètement instable », then « l'application doit être robuste, fiable et résiliente »). The first evening these wires were used since the microphone is left open on this board: eleven sessions, ten of Fish Audio's Realtime and one of ElevenLabs, three ended by a failed connection, and four Realtime ones in which LIA received not one word of either side; over the seven days to it, 56 of the 61 sessions of the Fish agents' wire (LiveKit) were ended by the person. The device had neither crashed nor restarted. Played off the device against a network and a provider that fail on demand (§ 3.Q), the build in use lost a conversation to a network that carried nothing for three seconds, never ended one that stopped in the middle of a message (a press then held the voice's task beyond its deadline, which restarts the device), and lost pieces of a long answer. On a network that loses nothing but is slow, it let through one of the microphone's chunks per round trip, whatever the rest: on Fish Audio's Realtime, whose chunks last 40 ms, 14 of 30 s of the person's voice at a round trip of 80 ms, 7 at 160, 4 at 300; one frame lost in a hundred ended it within 20 s. Four faults, each corrected ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 5): ESP-IDF's WebSocket client, replaced on these wires by a socket of the firmware's own, whose task never waits for the network; the network stack's own settings, which carried these voices whole over 88 ms at most and waited 1.5 s before they sent again what was lost; a voice thrown away when it came faster than it was heard, which now waits at the provider's; and the microphone and the speaker, which set the port they share each from its own task, without a lock (found by reading alone, no failure of it seen: nothing of it can be played off the device). The microphone left open under LIA's voice, the owner's direction, is no fault and stays on every wire. A network that stops is said on the screen, a phone call of LIA's that keeps the door shut has its own notice, and how each session ended is told to LIA with its end. The same conversations now hold, all three wires alike, in the emulator and on the 1.75C itself, its network's losses made on purpose (§ 3.Q); a session takes 24 KB of internal memory where it took 33 KB, 20 of them the echo canceller's (read in the emulator, where nothing of the Wi-Fi's own is counted). A fifth fault was the correction's own, met by the bench on the board before anybody used it: an answer of 75 s sent at once now came in five times as fast as it is heard, the two tasks that take it in kept their core busy until the queue was full, and the hardware watchdog restarted the device. It is taken in by steps, as the core has the time (`src/read_ahead.c`). Proven on the host too (`test_ws_framing.c`, `test_ws_close.c`, `test_listening.c`, `test_refusals.c`, `test_feed_pace.c`, `test_read_ahead.c`; 32 mutants, all killed; `test_resending.c` holds the device's waits to the instants the stack sends again). Build `8e36238d`, on the 1.75C since 2026-12-26, 6 h 09; the 1.8 keeps the one before. **Not proven: a conversation at a provider's own.** **The four sessions without a word: the likeliest cause is the frames the Wi-Fi lost that evening, and it cannot be proven after the fact.** LIA's counters hold them so (forty turns told that evening, all accepted, none by those four), and they were ready (a voice never ready ends by itself after 17 s). Played for thirty seconds on a link that loses four to six frames in a hundred, six times, the build in use lost the session three times, after 2 to 12 s, and let through 3 to 7 s of the microphone, in pieces, the three others: sessions without a word, some of them cut, as that evening's were (three of eleven ended by a failed connection, one of them without a word); the corrected one lost none and let 15 to 29 s through. The device then read -77 to -88 dBm. Ruled out: words lost on their way to LIA; the internal memory (the evening played again with the device's own, on both builds, then over memory left dirty: every session heard); what a long session leaves behind; the board itself (the same eleven sessions, in the same order, played on it the same night with the build in use, on a network that lost nothing: eleven whole, its microphone alive in each); the battery, the processor's sleep and the radio's rest (a session never lets it sleep, `wifi_policy_sleep`); the microphone's level (80 for the first of the four and for the four around it that heard, 90 then 70 for the others and for the last two, which heard: read in the device's own settings, whose memory keeps what it held before). Not ruled out: a microphone that never started. Nothing on the device notices one that gives silence alone, and by reading its driver one write lost as it is put to sleep would leave it so for the whole next session; no such write was ever seen to fail. Each end now tells LIA the microphone's chunks that found the network too late, and the loudest it heard: the next such session will say which. **And a limit that stays**: these voices carry 43 to 64 KB a second each way, ten to sixteen times what an Opus voice takes, over a connection that must deliver everything in order: on a poor network the conversation holds, but part of what the person says does not leave in time | « Connection lost » in the middle of a conversation; « Hold on… » said again and again in one; a session that hears nobody | `voice_socket: … after N ms: … bytes in, … out, the longest wait to leave N ms` at each end (its cause first), in LIA's log, the end's `detail`: the Wi-Fi's level, the internal memory at its lowest, the loudest microphone and voice, `N of M microphone chunks lost`, the cause |
| R46 | A restart when the person speaks just before LIA's first word (2026-12-26, met by the bench on the 1.75C, § 3.Q; in the build in use until then). The provider then cuts an answer of which nothing was heard yet: the voice's queue was emptied and the renderer asked to flush what it held, which was nothing. Before a session's first frame it has no task yet, its flush waits for none, and ESP-IDF answers that by an assertion, which restarts the device. The renderer is now asked only while it holds something (`flush_renderer`, `voice_player.c`). Played in the emulator on the three wires, the person heard 0, 1 and 4 tenths of a second before the voice, and on the board: the build in use restarted at both its starts, the corrected one goes on | The picture of a start in the middle of a conversation, as LIA is about to answer | `assert failed: xEventGroupWaitBits event_groups.c` before the restart, then `main: last crash: task voice_play` |
| R47 | A press that fails on a connection closed meanwhile (2026-12-26, met by the same bench; in the build in use until then). The connection to LIA is kept from one call to the next, and what stands before LIA closes one that rests: the call that found it so failed at once, and an opening has one attempt. The kept connection is now looked at before it is used, and made again when it is over; one whose answer said it would close is closed with it (`components/net/port/http.c`). In the emulator, on the three wires: the call failed in 4 ms, it now goes through. On the board, a call to LIA every three seconds beside the voice: 13 of 26 failed, then none of 71 | « LIA unreachable » at a press, the next one working | `lia_client: open: unreachable, status 0 … (ESP_FAIL)` a few milliseconds after the press |
| R48 | The strongest of the networks in reach (asked by the owner on 2026-12-26; until then the first of the settings came back at rest, even weaker). The rule is pure code, held by its host tests and by sixteen seeded faults. Played on the 1.75C, where one network alone is in reach: that one named twice in a bench build, and each name weakened in turn by 20 dB. Twenty-two looks around: the scan and the connection never read one signal more than 3 dB apart, 0.9 on average, so the margin asked for a change (`NET_WIFI_MOVE_GAIN_DB`) is not reached by chance; no change between two as strong as each other, both changes made at the first look after the signals crossed, 9.5 s without a network for the one that joined; one it could not join asked for less and less, the other joined again each time; no look during the time played as a conversation; LIA's first answer after each of the five joins, on a new connection. Not proven: two real networks, from one to the other, in a home; and what the rule does not read, a strong network that leads nowhere | A conversation through the phone's plan where the home's network was in reach; « LIA unreachable » at a press made during a change | `net: wifi: on network … dBm; around: …` at each look, `… is clearly stronger, leaving network …` before a change |
| R49 | A press on a network too weak to listen (asked by the owner on 2026-12-26: the red dot blinks, and a press launches nothing and says « Wifi faible »). Until then such a press opened a conversation heard in pieces: four of that day's eight. The signal does not tell it, the same for the four others, so the device asks its access point by a burst of echoes ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 8). The rules are pure code, held by their host tests and by forty-one seeded faults. Played on the 1.75C, what the echoes said held against the conversation that followed, with a stand-in of the providers and at several powers of the radio: thirteen conversations, twelve judged right (seven held back, five let go), none that went whole held back, one let go that was cut for 4 s in its middle; 181 KB/s or more said before those that went whole, 9 or less before the others. The same evening showed that an answer does not keep: at one same signal the link went from 279 to 5 KB/s within a minute, carried nothing for some five minutes at full power, then 400 KB/s again, no voice and no restart between (R50). The network is therefore asked again at the press itself, and LIA only after. That part was played on a computer, the firmware's own application and network task on an air made to fail on demand: LIA called 0.2 s after the press on a good network and 1.4 s on one that barely carries the voice, never on one that failed since its last answer (said after 3.5 s, where the build before called LIA); 246 presses among failures drawn at random, no burst beside a call to LIA, no press left without an end. Then on the 1.75C, its power cut on purpose: LIA called 0.1 to 0.2 s after the press on the usual network, never on one that had just failed (said after 3.6 s), called all the same when pressed again at once; three conversations whole beside. Not proven: a real conversation at a provider on a network judged so; a network that fails once the voice is there, which nothing holds back; the internet beyond the access point | The red dot blinking, « Wifi faible » at a press where the network works for other devices; or a conversation in pieces without either | `net: wifi: network …: … echoes back, … lost, … ms: … KB/s`, `companion_app: the network is too weak for this voice` (or `strong enough`); in LIA's log, `device, wifi … dBm (… KB/s)` at each conversation's end |
| R50 | A Wi-Fi that stayed slow once it had failed for a moment, its signal unchanged (2026-12-26, met on the 1.75C while R49 was played there; corrected the night after, on the owner's « ok »). Made on purpose, the radio's power put at its least for 20 s, then back to full: the device carried 0 to 45 KB/s where it had carried 240 to 330, at the same signal, four times of four, until it joined the network again; where it was first met it had lasted a quarter of an hour. The radio now gives up the 802.11b rates, the slowest (`esp_wifi_config_11b_rate`): the device is taken to have stayed at them. Fourteen conversations with a stand-in of the providers were played on the 1.75C, seven with these rates and seven without, in turn. The power cut before the conversation, three times each way: with them, 0 to 10 KB/s once it was back and 0 to 7 % of the voice heard; without, 143 to 312 KB/s within seconds, at the same signal, and 70 to 99 % heard. The link cut for 2 s in the middle of the conversation, four times each way: with them the voice came back once, 26 to 88 % heard; without, four times of four, 2.4 to 4.1 s later, 84 to 100 % heard. An access point may take no device without these rates: one that keeps refusing is tried with them once in `NET_WIFI_OLD_RATES_TRY` joins (a rule held by its host test and four seeded faults; on a false air, such an access point is joined after some twenty-five seconds). A weak network refuses in a row too: one of the 127 joins read on the 1.75C would have been made so, and would have kept these rates, and this risk, until the next. Not proven: that these rates put four conversations of 2026-12-26 in pieces (they had passed 8 to 32 KB/s, at the signal of the four others); what starts the slow state in use; that each network in the settings takes a device without them (the one in reach does); what the reach loses at its far edge. A signal that is truly lost still stops the voice for its time | The red dot blinking, « Wifi faible », or a conversation in pieces, at a place where the device usually listens well, until it joins the network again | `net: wifi: network …: … KB/s` under 60 for minutes, at the usual signal; `net: wifi: radio on, with the 802.11b rates` before the join |
| R51 | A start that a past conversation stopped (met on the 1.75C on 2026-12-27, as R50's correction was written; corrected at once, `965c5bd3`). What the last voice asks of the network (R49) was read from the flash by `companion_app`, whose stack is in PSRAM: ESP-IDF restarts the device there, since the PSRAM is out of reach while the flash is read. A name never kept is answered without the flash, so nothing showed until a first conversation had kept one: from then on every start crashed, and after `SYS_EARLY_CRASHES_FOR_SAFE_MODE` of them the safe mode had neither network nor voice. `1846298d` and `833cfa94` had it, on the 1.75C from 21 h 40 to 00 h 46: no start fell in it before the one read as the next build was written, `4e52851c`, which had it too. The voice is now read once, by the main task, as the door is made ready; and the store refuses, at every call and whatever is kept, a task whose stack is in PSRAM: the first call shows the fault in the log, and nothing restarts. Every other caller of the store was read against its task: the main task or the door's, their stacks in internal RAM. Proven on the emulated board, a task in PSRAM asking the store: the same crash with the sources before, a refusal with those after; and on the 1.75C, with the flash that stopped it: two starts of two. No test of the repository holds it (the host has no such stack), and the benches had missed it: each stood in for the door's client whole | The safe mode's notice after a restart, the eyes alive and nothing else | `assert failed: spi_flash_disable_interrupts_caches_and_other_cpu`; `store: refused to …: its stack is in PSRAM` |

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
- What the face plays at rest has its line as it begins (since 2026-12-25): `display: scene:
  <name>`, followed by ` (an answer)` when something that happened called for it. Which scenes
  come, and how often, is counted there (R44); in a conversation nothing is said of it.
- Pass: no `late` frame, no watchdog restart; slow periods only under a session's load.

### F. A lookup's latency — billed with the session

- How: `lia_client: tool: done, status 200, …, N ms` is LIA's part; the voice's own part is the
  time from the question to the spoken answer.
- Pass: LIA's part under the door's tool wait (`tool_wait_s` of the opening).

### G. The gyroscope's sign — free

- How: tilt the device toward each side in turn and read `peak_dps`; compare with the axes
  measured on each board in `devices/companion/components/board/src/board_models.c` (the 1.75C's
  turns were read on its bench, 2026-12-21).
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

### I. The echo, heard and cancelled — free, with sound

- How: a build with `APP_E1_ECHO_PROBE` set and the voice off
  (`devices/companion/config/constants.h`), on the 1.75C; no session, nothing leaves the device.
  Its first part is silent (the amplifier held off): which place of a frame carries which input,
  found by raising each input in turn, and the speaker's own signal at each volume. Then, on
  BOOT, four and a half minutes with sound (BOOT held ends them): a synthetic voice at each
  volume with no canceller, then each mode of the echo canceller on the echo alone and with the
  person speaking over it, a voice detector on what comes out, and two minutes of echo alone. It
  says each part's figures as it goes, and all of them again every minute once done. The voice is
  off in that build: no listening, and BOOT belongs to the bench.
- Read: the `e1:` lines. The places of a frame; the speaker's signal « taken before the
  amplifier »; for each part the level at each place, what the canceller gives out (`out`), the
  frames a detector called a voice, the canceller's time a chunk and its chunks late.
- Measured (2026-12-22, at the owner's settings: volume 90 %, microphone 60 %): a frame's four
  places are the speaker's signal, the first microphone, an input left unused, the second
  microphone. The echo reaches the first microphone at -46 dBFS at volume 40 %, -39 at 70 %, -32
  at 90 %, -30 at 100 % (peaks -14.5: nothing clips). The linear modes (« recognition ») take 23
  to 25 dB off it: -55 to -57 dBFS left, for 15 % of a core, and a plain voice detector hears a
  voice in that for 45 % of two minutes (5 % at its strictest). The mode that also suppresses
  what is left (« communication », economical) gives out -77.5 dBFS and not one detection in 174
  frames, for 35 % of a core and 21 KB of internal memory. No chunk late, no frame of the face
  late beside any of them.
- The person's voice through the canceller (second run the same day, `APP_E1_ECHO_PROBE` 3, the
  cue written on the screen, the owner counting aloud over the bench's voice): in the
  « communication » mode the echo goes from -32 dBFS at the microphone to -74.5 out, steadily
  over two minutes, and the person comes out at -65, the same with the bench's voice playing as
  alone: nothing of the voice is lost while both speak. The two stand 9.5 dB apart on average, 6
  to 7 on their loud frames. A plain voice detector on the device does not tell them apart well
  enough: it calls a voice 9 to 11 % of the person's frames (the voice reaches the microphone
  low at that setting) and 1.25 % of the echo's over two minutes, in runs of 120 ms at most
  against 180 to 270 for the person. 36 % of a core, no chunk late, no frame of the face late.
- Not measured: what the provider makes of that signal with the microphone left open while the
  voice speaks, which is how the question is settled (a real session, at the owner's
  initiative); the same at volume 70 %. A first reading of the first run (« not at the volume in
  use ») judged the linear mode alone, against a voice level taken from another day, and was
  withdrawn the same afternoon
  ([the study](../superpowers/plans/2026-12-22-companion-full-duplex-175c-etude.md), § 7, § 11
  and § 12).

### J. What the microphone's encoder costs — free, silent

- How: a build with `APP_E3_OPUS_COST_PROBE` set and the voice off
  (`devices/companion/config/constants.h`, `livekit_trial/src/opus_cost_probe.c`); no codec is
  opened, nothing leaves the device, some four minutes. Each setting of the Opus encoder is
  opened in turn and encodes six seconds of a voice (the bench's own), of a faint noise and of
  silence, one frame after the other on core 0, free at 95 % with no session: the time elapsed
  around a frame is the processor's own, and its middle value against the frame's length is the
  share of a core the setting takes at its real pace. Twice: on a stack in PSRAM, where a
  session's encoder runs, then in internal memory.
- Read: the `e3_opus:` lines, one for each setting and sound, and the stack left unused at the
  end of each pass.
- Measured (2026-12-22, 1.75C, complexity 0, 16 kHz mono, 20 ms frames unless said), share of a
  core on a voice / a faint noise / silence:

  | Setting | Voice | Faint noise | Silence |
  |---|---|---|---|
  | Voice mode, 24 kbit/s | 40.0 % | 38.5 % | 19.7 % |
  | Voice mode, 32 kbit/s (the load probe's of 2026-12-18) | 41.8 % | 39.0 % | 18.7 % |
  | Voice mode, 64 kbit/s | 42.8 % | 39.9 % | 19.0 % |
  | Voice mode, 16 kbit/s | 30.6 % | 28.1 % | 16.7 % |
  | Voice mode, 12 kbit/s | 24.5 % | 22.0 % | 13.7 % |
  | Voice mode, 24 kbit/s, frames of 40 ms | 32.5 % | 34.5 % | 17.8 % |
  | Voice mode, 24 kbit/s, frames of 60 ms | 28.3 % | 25.8 % | 17.3 % |
  | Voice mode, 24 kbit/s, variable rate | 23.0 % | 21.6 % | 17.8 % |
  | Voice mode, 24 kbit/s, silence not sent | 40.8 % | 38.4 % | 18.4 % |
  | Voice mode, 24 kbit/s, complexity 3 | 78.3 % | 69.9 % | 29.1 % |
  | Voice mode, 16 kbit/s, 8 kHz | 23.5 % | 23.7 % | 14.4 % |
  | Voice mode, 90 kbit/s (the library's default rate) | 12.8 % | 15.1 % | 7.9 % |
  | Audio mode, 32 kbit/s | 11.1 % | 11.8 % | 8.2 % |
  | **Low-delay mode, 32 kbit/s** | **13.5 %** | **11.4 %** | **8.8 %** |
  | Low-delay mode, 24 kbit/s | 12.7 % | 13.0 % | 7.9 % |

  The cost is the mode's: Opus's analysis for a voice (its linear-prediction coder, which the
  voice mode chooses under some 80 kbit/s) takes three times what its transform coder takes (the
  audio and low-delay modes, and the voice mode above that rate). Where the stack lies changes
  nothing (within 1.5 points, either way), and the encoder uses 24 664 bytes of the 40 960 the
  SDK gives it. Each instance holds 24 580 bytes of PSRAM and under 100 of internal memory.
- What was done with it: the session's encoder is opened in the low-delay mode at 32 kbit/s
  (`VOICE_ENCODER_LOW_DELAY`, `voice_media.c`), build `b19dfc53`.
- Not measured: what the provider makes of a voice encoded that way (to be heard in a session);
  the same in a session's own log (the encoder's thread share, `cpu: core 1: … aenc_0 …`).

### K. What the microphone's front end costs with its echo canceller — free, silent

- How: a build with `APP_E4_AFE_COST_PROBE` set and the voice off
  (`devices/companion/config/constants.h`, `livekit_trial/src/afe_cost_probe.c`); no codec is
  opened, nothing leaves the device, some four minutes. The front end a session makes (ESP-SR's,
  its work done inside `feed()`) is made as a session makes it and fed as a session feeds it,
  one chunk a period, with synthetic frames laid out as the board gives them: the agent's voice
  as the speaker's own signal, and at the microphone that voice later and fainter, a person's
  under it and a little noise. Nine settings, ten seconds each, twice: on core 0, free (the time
  elapsed around a feed is the processor's own), then on the face's core under the face held at
  its slow rate.
- Read: the `e4_afe:` lines, one for each setting and core, and the census after each.
- Measured (2026-12-22, 1.75C, ESP-SR 2.1.5, the canceller in its « voice communication, low
  cost » mode, filter of 4), share of a core, on core 0:

  | Setting | Chunk | A feed, middle value | Share of a core |
  |---|---|---|---|
  | In use: noise suppression and gain, no canceller | 10 ms | 2.02 ms | 20.1 % |
  | Canceller, noise suppression, gain (the trial's first setting) | 16 ms | 9.39 ms | 58.6 % |
  | **Canceller alone** (the trial's second) | 16 ms | 5.77 ms | **36.0 %** |
  | Canceller and gain (the trial's third) | 16 ms | 6.16 ms | 38.5 % |
  | Canceller and noise suppression | 16 ms | 9.17 ms | 57.3 % |
  | Canceller alone, filter of 2 | 16 ms | 5.82 ms | 36.3 % |
  | Canceller alone, « more internal memory » | 16 ms | 5.68 ms | 35.4 % |
  | First setting, « more internal memory » | 16 ms | 9.29 ms | 58.0 % |
  | Linear canceller, noise suppression, gain | 32 ms | 10.62 ms | 33.1 % |

  The canceller is 36 points of a core, the noise suppression 20 to 21 more, the automatic gain
  1.3 to 2.5; a shorter filter and the place of the front end's memory change nothing. Made
  with the canceller the front end takes some 21.6 KB of internal memory (25.7 KB asked « more
  internal ») where the one in use takes 9.8 KB: read right after the making, so each figure
  may count the 8 KB stack of the short task that made it (the canceller by itself was measured
  at 20.7 KB the night before: `livekit_trial/src/aec_cost_probe.c`,
  [the study](../superpowers/plans/2026-12-22-companion-full-duplex-175c-etude.md) § 7).
- On the face's core, under the face at rest held at its slow rate (the census: the face 12 to
  17 % of that core): the first setting took 53 % of the core and 30 of its 595 chunks came late
  (18 ms at most for a period of 16); the canceller alone took 33 %, none late, 52 % of the core
  left; the canceller and the gain 35 %, one late, 49 % left.
- What a session showed before the bench (2026-12-22, 19 h 18, the first setting, six seconds):
  351 chunks fed in 16.06 ms each on average for a period of 16, 27 ticks yielded behind it, the
  face's own protection tripped. The session's face costs more than the face at rest.
- Not measured here: the share of the face in a session at its slow rate (a session's census
  says it); what the provider makes of a voice that went through the canceller alone (to be
  heard).
- The same bench against ESP-SR 2.6.2 (2026-12-22, a working copy outside the repository: the
  capture kit's pin on 2.1.5 relaxed in a local copy of it; build `adda3b58`), on core 0: the
  front end in use 17.9 %, the old canceller alone 35.9 %, **its full-duplex canceller alone
  23.6 %** whatever its suppression level (chunks of 32 ms), with the gain 24.9 %, with the
  noise suppression and the gain 38.6 %; 13.6 KB of internal memory at its making where the old
  canceller's front end takes 20.7 KB. **But that library's front end costs 31 KB of internal
  memory at rest**, whatever is asked of it (106.9 KB free where the same bench leaves
  137.9 KB): it refers to a neural noise suppression (`libnsnet3.a`, 19 KB of tables) and to
  `esp-dl` (10 KB) that the firmware never runs. A firmware that calls the canceller directly
  links none of them (the separate bench of the night before: 3.1 KB of internal memory for
  the speech libraries, where today's firmware carries 10.7 KB through the old front end).
- The stages called one by one, with no all-in-one front end (same working copy, 2026-12-22,
  builds `33871340` and `9bda98f7`): the noise suppression and the gain set as the front end
  sets them (read in its code, the same in 2.1.5 and 2.6.2: the hardest suppression, a FIXED
  digital gain of 9 dB with its limiter, then the fixed output gain), or the full-duplex
  canceller and the output gain. Internal memory free at rest 145.2 KB (137.9 KB for the bench
  of this section's table); the half duplex's chain 16.6 % of a core and no internal memory;
  the full-duplex canceller 23.1 % and 12.7 KB, 22.9 % of the face's core under the face held
  slow, 62.9 % of it left. Fed the same frames for six seconds, the all-in-one front end and
  the stages called one by one give the same samples: 0 of 95 744 differ.
- The capture rewired on those stages, in a session's media run without a room (the load bench,
  `APP_T12_LOAD_PROBE`, same working copy; against two runs of that bench with today's
  firmware): in half duplex as many frames taken and encoded, none lost, the feeding 19.2 % of
  its core while the person speaks (23.2 to 24.1 %), 7.6 KB more internal memory free (113.2
  to 114.2 KB against 105.6 to 106.6 KB); with the microphone open through the full-duplex
  canceller the feeding takes 23.5 to 25.9 % of the face's core (42.5 to 48.3 % in § L's
  sessions with the old one), 37 to 50 % of that core left, 89.2 to 92.3 KB of internal memory
  free. That firmware is 278 KB smaller than today's.
- **In sessions the full-duplex canceller of 2.6.2 fails at what it is for** (2026-12-22, three
  sessions, builds `c0974a9f` and `95d60812`): its figures hold (38.5 KB of internal memory
  free, largest piece 23.6 KB; 36 to 51 % of the face's core left), but a voice that speaks
  over the agent no longer cuts it. At its default suppression the person's words came 5.2 s
  into an answer and the agent went on for 5.5 s more; at its gentlest they came five times
  and the agent spoke on for twelve seconds. The provider transcribes the person and does not
  take it for an interruption. The old canceller cut the agent within 0.2 to 1.7 s (§ L). Its
  « high performance » mode was not played. The stages called one by one stay worth having
  with the old canceller, and need no newer library: 2.1.5 offers the same calls.

### L. A session with the microphone open — billed

- How: a build with `VOICE_FULL_DUPLEX_TRIAL` set (`devices/companion/config/constants.h`), on
  the 1.75C, a session opened by the person on the LiveKit wire. In such a build the census of
  each core comes every 5 s in a session, the feeding says where it stands every 5 s, and the
  display's and the memory's figures come every 10 s.
- Read: `cpu: core …` (the feeding is `voice_feed`, the face `render`, the encoder `aenc_0`),
  `voice_capture: microphone, the last … ms`, `main: display:`, `main: alive:`.
- Measured (2026-12-22, the canceller alone, build `7698a2dd`, two sessions of 47 s and 123 s;
  between brackets the half duplex of the same evening, build `b19dfc53`):

  | What | Microphone open | Half duplex |
  |---|---|---|
  | The face's core, left free | 22 to 33 % | 34 to 48 % |
  | — the feeding, with the canceller | 42.5 to 48.3 % | on the other core |
  | — the face | 22 to 29 %, at 30 images a second | 37 to 46 %, at 60 |
  | The network's core, left free | 12 to 38 %, 12 to 23 % while the agent speaks | 32 to 42 % |
  | — the encoder | 18 to 21 %, it never rests | 12 to 18 %, on the face's core |
  | Internal memory free | 22.5 to 23.0 KB, largest piece 8.2 KB | 49.1 KB, largest piece 31.7 KB |
  | A chunk's feed | 9.0 to 10.5 ms of 16 on average, 28 ms at most | 2.2 ms of 10 |
  | Images late | 0 | 0 to 3 a minute |

  No restart, one tick yielded behind the feeding in 10 766 chunks, eight turns relayed and
  three lookups answered in the first session: the provider understands a voice that went
  through the canceller alone. In a session the canceller costs a third more than fed alone
  (§ K: 33 to 36 %): the two cores slow each other.
- Read with the owner's rule that room must be left for the application to grow: it holds,
  with none left, on the network's core and in internal memory.
- Who cut whom: the provider decides, and publishes nothing of it on this wire. A trial's build
  logs who begins to speak (`words begin: the agent's / the person's`) and when the agent's
  voice is heard (`the agent's voice: heard / over`, the gate's tail of 400 ms included, read
  every 100 ms). A third session (2026-12-22, 41 s, build `774ccfb0`, the owner: « tout s'est
  bien passé »): three times the person's words came while the agent's voice was heard, and
  that voice stopped within 0.2 s of them twice, after 1.7 s once; an answer of 4.3 s went to
  its end with no word of the person's appearing under it; same figures of resources as above.

### M. The microphone started and stopped, again and again — free, silent

- Why: a session whose microphone stayed open through ESP-SR's all-in-one front end left no
  8 KB piece of internal memory for the task that undid it (the largest free piece was 8 192
  bytes, § L). The undoing never ran, nobody read its failure, and 31 KB of internal memory
  and 373 KB of PSRAM stayed taken after every such session (86.4 KB free before one, 54.9 to
  56.3 KB after it, five readings on builds `b35bc44f` and `e70b0c0c`, 2026-12-22). The session
  after it could not make its own front end: a green dot, and a device that heard nothing
  (two sessions of the owner's that evening sent LIA no word; the device's lowest free internal
  memory since its start read 12 bytes, the 32 KB ESP-IDF sets aside at boot counted for
  nothing: `sys/memory_census.h`). No bench had ever started a capture twice.
- What changed: the front end's stages are called one by one
  (`devices/companion/components/voice_link/port/front_end.c`), in the feeding task. What a
  start makes, a stop undoes in the task that asks, without taking memory. A capture that
  cannot start ends its session with « Voice unavailable » instead of leaving it open.
- How: `APP_E7_CAPTURE_CYCLE_PROBE` (`devices/companion/config/constants.h`), with
  `VOICE_FULL_DUPLEX_TRIAL` for the microphone left open. Five cycles: the capture source
  started as a session starts it, read for six seconds (two of them under a voice the gate is
  told of, so that the canceller works), stopped, the memory counted around each. Its last line
  is the verdict (`devices/companion/components/livekit_trial/src/capture_cycle_probe.c`).
- Measured (2026-12-23, the 1.75C, builds `b44c0a39` and `f6e1a4d2`, then `ba40aefe` and
  `bff23085` of the last sources: the same, within 36 bytes; the network joined before the
  first cycle):

  | What | Microphone left open | Half duplex |
  |---|---|---|
  | Internal memory free before each of cycles 2 to 5 | 106 399 bytes | 118 703 |
  | — at its lowest during a cycle | 85 343 | 118 311 |
  | — after its stop | 106 399, each time | 118 703, each time |
  | Kept by the first cycle, once | 11 528 bytes | 0 |
  | PSRAM kept | 0 | 0 |

  The microphone left open takes 21 KB of internal memory while it runs, where the all-in-one
  front end took 31 KB and kept them; the half duplex takes 392 bytes. What the first start of
  a microphone left open keeps is taken once (1 320 bytes in one pass, 11.5 to 12.4 KB in four
  others: the device's life, not a session's). The counts are the whole device's: a second pass of the
  same build read 36 bytes more after one cycle and 36 less after another, and a pass during
  which the network failed to join read 140 bytes less at the instant of the failure. A capture
  that kept memory would keep it at every cycle.
- The same samples: `APP_E6_FRONT_END_COMPARE_PROBE` feeds both front ends the same synthetic
  frames and compares what comes out
  (`devices/companion/components/livekit_trial/src/front_end_compare_probe.c`, build `ccb49ad9`,
  ESP-SR 2.1.5). Of 95 744 samples none differs, three times: the half duplex on the 1.8's
  frames, the half duplex on the 1.75C's, and the microphone left open with its canceller at
  work against the trial a session had judged (§ L). Run again on a 1.8 itself (2026-12-23,
  build `2bb858fc`): none differs, three times.
- The load, silent (`APP_T12_LOAD_PROBE` with `VOICE_FULL_DUPLEX_TRIAL`, builds `9a6de28d`,
  `a16a1c9a`, `4152b5da` and `f1281a2d`, four passes; no session, the network only looking for
  its access point; the bench's own encoder is the library's default one, three times the cost
  of a session's, § J):

  | Phase | The feeding | The face | The face's core, left free |
  |---|---|---|---|
  | The person speaks | 0.05 to 0.09 ms a chunk: the canceller rests | 25.1 to 26.4 %, at 60 images a second | 72.0 to 72.8 % |
  | Both at once | 7.3 to 9.1 ms of 16, 43.3 to 43.9 % | 10.1 to 21.8 %, held at 30 | 34.5 to 44.2 % |
  | The agent speaks | 8.1 to 8.6 ms of 16, 42.0 to 42.2 % | 21.6 to 21.8 %, held at 30 | 35.9 to 36.3 % |

  No tick yielded behind the feeding, no chunk lost. The face is held at its slow rate 0.14 s
  after the agent's voice begins: the same fact as the canceller's own, asked at every tick. A
  hold that followed the eyes' state came up to 1.2 s late in a session (the core at 0 % idle,
  a chunk fed in 48 ms). The first chunk under a voice may still take two periods (30 ms once,
  before the hold shows on the screen); the record device keeps what waits meanwhile.
- The other core, in those passes: 13 to 14 % left free while both speak, as in a session. A
  pass in which the network tried to join during a phase encoded one frame in 72 ms and played
  one of the agent's packets late: the radio's own work, on that core, comes before the
  voice's. Not measured in a session: what a connection lost and joined again costs the voice
  there, whatever the microphone does.
- The reading thread: the microphone's level is summed in whole numbers (this processor has
  no double: the same result, exact). The thread that reads the capture took 2.2 to 2.7 % of
  its core before, 1.4 to 2.0 % after.
- One firmware, two boards. Where the microphone's two works run is chosen when a session's
  tasks are made, by what that session does (`voice_capture_keeps_open`): with the microphone
  left open, the feeding beside the face and the encoder on the other core (the table above);
  in half duplex, on a board with no speaker's signal or in the default build, the feeding on
  core 0 and the encoder beside the face, as always. That second placement, on the last
  sources (build `8cfc747a`): the feeding takes 22.8 % of core 0 on the room's sound and 4.5
  to 5.0 % on the gate's silence, 1 ms a chunk of 10 on average; that core is left free at 62
  to 68 %;
  no packet late, no chunk lost. A build with the trial on, run on a 1.8 itself (2026-12-23,
  builds `0490f280` and `f83c8ae1`): the board says « half duplex » at every start, its
  feeding is on core 0 (22.6 % on the room's sound, 4.7 to 5.2 % on the gate's silence), that
  core left free at 61 to 68 %, no packet late, no chunk lost.
- Not measured here: a session. The canceller's cost in one is a third higher (§ L), and the
  provider judges who speaks.

### N. An opening the device gave up on, opened all the same — read in both logs

- What was seen (2026-12-22, 23 h 19, the device at −82 dBm): « LIA unreachable » after ten
  seconds, then « Already talking » at every press for 72 s, until the session was ended from
  LIA's page.
- Read on both sides. The device: an opening that met no answer in 10 008 ms, then one refused
  7.8 s later. LIA: a session opened in 1 290 ms (1.2 to 1.9 s for every opening of that
  evening), 5.95 s before that refusal. LIA therefore began to open about when the device gave
  up (within half a second: how long the refusal took to come back is not known closer) and
  answered 1.2 to 1.8 s after it, to a caller already gone.
- Why. The network stack sends a request again when nothing acknowledges it: that evening after
  a first wait of 1.5 s, then twice, then four times it, that is 1.5, 4.5 and 10.5 s after the
  first sending. The call gave up at `NET_HTTP_TIMEOUT_MS`, 10 s, and closing
  a connection the ordinary way leaves the stack sending what it still holds
  (`CONFIG_LWIP_SO_LINGER` is not set: a close cannot drop it). The fourth sending arrived.
- What changed: an opening waits `LIA_OPEN_WAIT_MS` for its answer, where every other call keeps
  `NET_HTTP_TIMEOUT_MS`: at first the fourth sending and LIA's own time. On that evening's link
  the session would have opened, late, instead of being opened for nobody.
- Held to more since (2026-12-26). The stack now sends again sooner, after a first wait that
  follows the link (§ Q): with the wait of the 22nd, a request sent again at 15 s would have been
  answered to nobody, the same fault. The wait covers four sendings at least, and none of them
  leaves so late that LIA's answer could not be back (`tests/host/test_resending.c`, over every
  first wait from 0.6 to 2 s; it fails on the former wait).
- Not covered: a sending after the wait (18 s at the soonest) that arrives, and an
  answer lost for good on its way back. LIA closes such a session at the device's next start
  once it runs the rule of 2026-12-22 ([EXTERNAL_ACCESS.md](./EXTERNAL_ACCESS.md)), and the
  device asks again by itself meanwhile. A close that drops what the stack still holds would
  end the first case for every call (a turn given up and tried again can reach LIA twice the
  same way; not observed): it takes a change of the stack's configuration and a bench whose
  link can be cut. Not done.

### O. The third session after a start heard nobody — free, silent

- What was seen (said three times by the owner, 2026-12-22 and 23: « a session started that
  does not listen »): a session with its green dot, that heard nothing. Read from LIA's side for the
  night of the 23rd: after a start, a first session that got no voice, two sessions that heard
  (6 and 10 lookups), then two that heard nothing (none). The memory a session kept (§ M) was
  real and was blamed for it alone; it was not the cause of this.
- Why. The speaker and the microphone share one sound port, whose clock the speaker's side
  drives; the codec's library keeps count of who uses it (the `esp_codec_dev` component, its
  `audio_codec_data_i2s.c`). A speaker closed while the microphone runs is only marked « to be disabled »; opened again
  it keeps the mark; when the microphone stops, the mark makes the library switch the clock
  off under a speaker it still counts as open. The next microphone opens on a port the library
  believes driven: no clock, and its first read gives up after a second. The renderer closes
  and opens its speaker at every stream's first packet, the microphone already running, and
  the voice SDK never lets the renderer go when a session ends: the mark is made in the second
  session after a start, the clock is lost at its end, and every session from the third on
  starts without it. A session whose first packet comes within that second is saved by it
  (the speaker's opening brings the clock back): hence the ones that heard all the same.
  Nobody was told: the capture library does not read its source's failures, and the feeding
  ended in silence.
- How: `APP_E7_CAPTURE_CYCLE_PROBE` now does to the port what a session does. Each cycle
  starts the microphone, hands the firmware's own renderer a stream and a first packet of
  silence a second and a half later (the speaker muted), stops the microphone, and ends as a
  session ends (`devices/companion/components/livekit_trial/src/capture_cycle_probe.c`).
- Measured (2026-12-23, the 1.75C):

  | Build | Cycle 1 | Cycle 2 | Cycle 3 | Cycles 4 and 5 |
  |---|---|---|---|---|
  | Before (`a8346512`) | 302 frames read | 302; the library logs « Pending out channel » | 0: the read failed | not run |
  | After, microphone left open (`9bcf77d5`) | 302 | 302 | 302 | 302 each |
  | After, half duplex (`4d5c13c1`) | 301 | 301 | 301 | 301 each |
  | After, on a 1.8 (`0490f280`, the trial's build: half duplex there) | 301 | 301 | 301 | 301 each |

  After: no mark is made (the library's line is gone), and the memory comes back (PSRAM equal
  before and after every cycle). Run again on the sources of the cold reading (2026-12-23,
  the 1.75C, build `cde5152d`, microphone left open): 302 frames at each of the five cycles,
  the failure said, 302 at the cycle after it, 100 355 bytes of internal memory free after
  every one. And on a 1.8 (the same build: half duplex there): 301 frames at each of the six
  cycles, the failure said, 106 407 bytes free after every one.
- What changed. The speaker's device is opened for a session's voice and closed by the
  session's end, never between: the renderer's close is no longer the device's
  (`devices/companion/components/voice_link/port/voice_speaker.c`). Every session's end lets
  the renderer go and closes the device, whatever the wire (`voice_media_rest`, called where a
  session is declared over): the port is then as after a start. A converter the renderer
  opened at each stream and never closed (1.4 KB a session) goes with it. And a feeding the
  record device gives nothing to now says so: the session ends with « Voice unavailable »
  (`voice_capture_failed`).
- In sessions (2026-12-23, 2 h 57 to 3 h 01, build `465ffd28`, the owner's test with the
  cable in): three sessions in one start, 19, 60 and 80 s, the third heard as the first two.
  The library's line never came, no read failed. Internal memory free after each: 84 983,
  84 823, 84 823 bytes (92 111 before the first); in a session about 29 KB stay free, 17 to
  23 KB at the lowest read, where the half duplex keeps 49 KB (build `27802ea7`, 2026-12-22):
  the canceller's 20 KB. The least ever free since a start read 7 796 bytes, the 32 KB ESP-IDF
  sets aside at boot counted for nothing (seen 2026-12-26, `sys/memory_census.h`: more than that
  was left); it is no doing of the open microphone: the half duplex read 9 872 at that same kind
  of instant (same build), a short dip of every session. Nothing failed. What is
  allocated is already sent to the external memory wherever a library lets it
  (`CONFIG_SPIRAM_MALLOC_ALWAYSINTERNAL` at 256 bytes, the TLS buffers external:
  `devices/companion/sdkconfig.defaults`). On a link at −80 dBm the network stalled for ten
  seconds in the third session (a turn sent to LIA took 10 044 ms): 94 chunks of the
  microphone, a second and a half, found no room in the two seconds that wait for the reader,
  neither core being full (24 to 56 % left on one, 26 to 59 % on the other).
- In sessions again, on the sources of the cold reading (2026-12-23, 13 h, build `7fb73cee`,
  the owner's test with the cable in, a link at −83 dBm at that start): three sessions in one
  start, 57, 29 and 4 s listened, each heard (every turn and lookup answered, each end answered
  200 in 0.6 s). Internal memory free after each: 85 035, 85 035, 85 031 bytes (92 343 before
  the first); about 29 KB free in a session, 21.5 to 23.4 KB at each one's lowest read. No
  chunk of the microphone lost of 5 807 fed (five ticks yielded behind the feeding in all), six
  frames late (four as the first session opened), no restart. The third start, pressed 3 s
  after the second end, met `409 session_closing` three times and was granted at its fourth
  asking, 26 s after the press, nobody pressing again
  ([COMPANION_FIRMWARE.md](./COMPANION_FIRMWARE.md) § 5); the second start, pressed 3 s after
  the first end, had been granted at once: what LIA had to close each time was not read.
- A microphone that fails under its session (build `9762dfc6`, the bench's last step): the
  record device closed under a feeding that runs, the read fails, the failure is there to
  read (`voice_capture_failed`), and the cycle after it hears (302 frames). Not provoked in a
  session: what the link then does (it ends the session, the screen says « Voice
  unavailable ») is held by the listening's host tests, not seen on the device.

### P. An end that met its deadline, read as answered — read in the device's log and in ESP-IDF

- What was read (2026-12-23, the serial logs of 2026-12-22 kept outside the repository; four
  calls of that evening met no answer):

  | Call | Took | The call before it on the connection | Read as |
  |---|---|---|---|
  | an end | 10 006 ms (its deadline) | a turn, answered 204, no body | `refused, status -1 … (ESP_OK)`: answered |
  | an end | 10 007 ms | a lookup, answered with a body | `unreachable … (ESP_FAIL)`: tried again, and answered at its second try (`404 session_not_found`) |
  | an opening | 10 008 ms (§ N) | — | `unreachable … (ESP_FAIL)` |
  | a turn | 12 ms (nothing was sent: R23) | — | `unreachable … (ESP_ERR_HTTP_WRITE_DATA)`, tried again |

  The same deadline, read two ways by what the call before had been.
- Why (ESP-IDF 5.5.6, `components/esp_http_client/esp_http_client.c`). `esp_http_client_fetch_headers`
  answers a negative number when no header came (the connection closed, or the deadline), and
  the client's mark « sent in chunks » is cleared only when an answer BEGINS; an answer with no
  body sets it (`content_length <= 0`). The device took a negative fetch for a failure only when
  that mark was down. After a turn's 204 it was up: the call went on with the status the client
  starts from (-1), read no body, and was handed back as an exchange that had gone through. The
  door's task then read a status that is no success as LIA's refusal.
- What changed. `devices/companion/components/net/port/http.c`: a negative fetch is a call
  that met no answer, and nothing else is asked of the client then. And the rule that says what
  a call came to is now portable and held by the host tests
  (`devices/companion/components/lia_client/src/door.c`, `door_call_status`): an exchange that
  read no HTTP status (below 100, above 599) reached nobody, whatever the connection says of it,
  an answer too long included when no status came with it (a request that could not be
  written). An end that reached nobody is tried again, then owed before the next opening
  (R34); a turn is tried again.
- Proven: the red test first (`test_door.c`, `an_exchange_that_read_no_status_reached_nobody`:
  seven checks failed on the reading above, none after), the whole host suite after it, the
  firmware built.
- Played on the device (2026-12-23, the 1.75C). A stand-in of LIA on the device itself (a
  socket on its loopback, in plain HTTP) answers a first call 204 with no body and keeps
  silent on the next; each call is made as the door makes them (`net_http_request` on the kept
  connection), with a deadline of 3 s:

  | The reading of a fetch that failed | The call kept silent on comes back | The connection | The call after it |
  |---|---|---|---|
  | Before (build `b41c57a8`) | `ESP_OK, status -1, 0 bytes` after 3 003 ms, twice of two | kept | on that connection |
  | After (build `6826761b`) | `ESP_FAIL` after 3 005 and 3 006 ms, twice of two | closed | on a fresh one, answered |

  It is the line of 2026-12-22, down to its status. Under the reading before, the door's rule
  alone already read the call as unreachable (`door_call_status`): either change is enough. The bench
  is not part of the firmware (it needs plain HTTP let through to the loopback, which the
  address policy refuses in use): its patch, its two builds and their logs are kept with the
  serial logs, outside the repository.
- In use (2026-12-23, the owner's three sessions on build `7fb73cee`, § O): each end came on
  the kept connection straight after a turn answered 204, the very place of the fault, and
  was answered; three openings refused (`409 session_closing`) were read as refusals.
- The road after such a call, played on the device the same day (the 1.75C, build `cf79b38c`:
  the door's probe, `APP_LIA_DOOR_PROBE`, turned to a stand-in of LIA's door on the device's
  loopback that keeps silent on an end three times). That road had run on no device (no line
  of it in any log kept; the one end tried again, on 2026-12-22, was answered at its second
  try). Read in order: the opening granted; the end `unreachable, status 0, 0 bytes … (ESP_FAIL)`
  after 10 006, 10 010 and 10 009 ms, the connection closed and opened again each time, 2 then
  4 s between the tries; `end: LIA did not answer, owed before the next opening`; at the
  opening asked next, `open: a session left open is ended first (device_end_unanswered)`, the
  end sent for the session kept, with that code, and answered; then the opening itself,
  granted. The firmware flashed back started with nothing owed. The bench's patch, build and
  log are kept with those of the one above.
- Not played: both stand-ins are reached in plain TCP on the device, not through TLS over the
  Wi-Fi (on that link a deadline was already read as a failure when the mark was down: the
  second line of the first table); a turn that met no answer (tried again by the same rule);
  and all of it in a session, which takes a LIA that keeps silent after a turn, or a link cut
  once the turn has gone. The lines to read then:
  `lia_client: end: unreachable, status 0 … (ESP_FAIL)` at each of its tries
  (`LIA_RETRY_ATTEMPTS`), then `end: LIA did not answer, owed before the next opening`, and at
  the next press `open: a session left open is ended first (device_end_unanswered)`.

### Q. A WebSocket voice on a network that fails — free, off the device, then on it

- What was seen: the evening of 2026-12-25 (R45).
- How: the firmware's own voice link, its TLS and its protocols, run in Espressif's emulator of
  the chip (QEMU, `open_eth`), its network card wired to a provider written for the purpose (the
  three protocols, a certificate of its own) through a cable that delays, loses or holds each
  frame as it is asked, and lwIP configured as on the device. The microphone and the speaker are
  devices that keep time and nothing more. It proves what the code does with a network that
  fails; it says nothing of a load, a sound, the Wi-Fi or the chip's own cipher. The bench is
  kept outside the repository.
- Measured (2026-12-25 and 26; before: the sources of `7a38ff1d`, the build in use, on Fish
  Audio's Realtime and some rows on ElevenLabs too, whose figure then comes second; after: the
  corrected ones, 146 conversations over the three wires, Gemini Live among them):

  | What the network, the provider or the person does | Before | After |
  |---|---|---|
  | Nothing goes wrong, LIA speaks | the person is heard under its voice too (full duplex) | the same |
  | The network carries nothing for 3 s | lost, 12 and 2 s after it stopped | the conversation goes on, the person heard again 1.1 to 1.3 s after it came back |
  | ... for 7 s | lost | goes on, heard again after 2 s; « Hold on… » from 3.6 to 4.3 s on, no longer than the wait |
  | ... for 9 s | not played | goes on, heard again after 9.7 s at worst: the stack doubles its wait at each sending, and the one it made at 9 s was lost |
  | ... for good | lost after 12 s | lost after 20.4 to 20.6 s; the next press opens another |
  | It loses nothing, its round trip 40, 80, 160 and 300 ms | 26.9, 14.2, 7.3 and 3.9 s of the microphone of 30 arrive | 29.9, 30.0, 30.0 and 29.3 s at the least |
  | ... while LIA speaks for 15 s (80, 160, 300 ms) | heard over 25 to 30 s, with silences | heard over 14 to 15 s, none |
  | It loses one frame in a thousand, three, ten (30 s, 20 ms each way) | 25 s arrive; 22 s, or lost after 26; lost after 18 and 20 s | 29.9 to 30.0 s, and at twenty in a thousand too |
  | It holds everything back 1.5 s every 3 s | 25.5 and 30.0 s of 30 arrive | 30.0 s |
  | One frame in a hundred lost, 20 ms each way, a minute and a half | lost after 17 s (ElevenLabs) | twelve answers of twelve, 90.1 s of the microphone of 90.2 |
  | Four to six in a hundred lost, 20 ms each way, 30 s, six times | lost after 2, 11 and 12 s; 3.3, 4.5 and 6.8 s arrive, in pieces | none lost; 14.7 to 29.4 s arrive |
  | One in twenty-five lost, 40 ms each way, 40 s | lost after 7 and 5 s | holds; by the run, 20 to 28 s of the microphone of 40 arrive (Fish Audio), 29 to 37 (ElevenLabs), 30 to 37 (Gemini) |
  | It stops in the middle of a message, and the person presses | never ends; the voice's task held beyond `VOICE_LINK_BUSY_MAX_MS`: the device restarts | ended after 2.1 s |
  | ... and nobody presses | never ends | lost after 19.7 to 19.8 s |
  | The person presses while LIA speaks, on a network that has just stopped | the voice goes on for 11.6 s | silent within 0.1 s, ended after 2.1 s |
  | The connection is refused twice as it opens | lost | made at the third |
  | A lookup's answer is given while the network is stopped | lost with the session | reaches the provider |
  | An answer of 75 s is sent at once | 63 and 8 pieces lost: heard for 33 and 38 s | none lost, heard whole |
  | Eight conversations, one after the other | none deaf | none deaf, the memory as at the first |
  | The person speaks just before LIA's first word | the device restarts (R46) | the conversation goes on |
  | The connection kept since the last call to LIA was closed at the other end | the call fails in 4 ms (R47) | goes through on a new one |
  | An answer of 20 s is sent at once, and cut by the provider 3 s later | still heard for 0.4 to 5.6 s | for 0.4 to 1.0 s |
  | An answer of 75 s is sent at once, the core kept 50 to 80 % busy beside it | its other tasks wait 1.0 s at most | 1.0 to 1.7 s (taken as it came: up to 13.7 s, the hardware watchdog's being 8) |
  | Conversations in no order, 130 to 210 acts each | five of six broken by a restart | twelve of twelve hold, those six among them |

- What a slow or lossy network owes to the stack's own settings is written beside them
  (`devices/companion/sdkconfig.defaults`, the `CONFIG_LWIP_TCP` lines). Tried and not kept: half
  as much window again (nothing more), the network's buffers in PSRAM (worse).
- A limit found, that no setting of the device lifts: a provider that stops reading for good
  while it writes a long answer. Its window closed, lwIP probes it with a byte it numbers ahead
  of what the provider accepts; the acknowledgements that follow carry that number, a Linux
  provider refuses them, and what it writes stops too (each frame of it read on the cable).
  Reading again, the provider frees both; ten seconds of it cost the conversation nothing. Past
  `VOICE_WS_STALL_MS` with nothing moving either way the session ends as lost.
- Then on the device (the 1.75C, 2026-12-26, -78 to -85 dBm): the same provider beside it on its
  own network, LIA's door played by a bench build, its microphone and its screen its own, the
  loudspeaker off, nothing billed. Its Wi-Fi lost none of 6 237 pings; the losses were made in its
  network driver, both ways:

  | On the 1.75C | Before | After |
  |---|---|---|
  | The eleven sessions of 2026-12-25, one after the other, nothing lost | eleven whole | eleven whole |
  | Four in a hundred lost, 30 s (Fish Audio twice, ElevenLabs, Gemini; after, twice over) | two lost, 25 and 28 s in; 19 to 38 % of the microphone arrives, in pieces | none lost; 83 to 100 % arrives |
  | Six in a hundred lost, 30 s (Fish Audio; after, twice) | 29 % arrives | 86 and 100 % |
  | The press that ends a session on such a network | 2.6 to 7.4 s | 0.3 to 2.3 s |
  | The hard one: four in a hundred lost, answers of 75 s sent at once, the person heard just before LIA's first word, a call to LIA every 3 s beside the voice | restarts before its first answer, at both its starts | no restart, the three voices twice over; 94 to 98 % arrives, the calls all answered, core 0 never 1.5 s without a rest |
  | The Wi-Fi's own power lowered from 20 to 11, then 8 dBm: next to nothing gets through | not played | never opened, or ended as lost after 28 to 35 s, the next press free |

  No memory was refused on either; the corrected build left 31 to 40 KB of the internal one free
  at its lowest with losses, 19 KB once the network carried nothing. What only a real session
  says is still to be read: each of these voices at its provider's, near the access point and far
  from it, then `detail` in LIA's log for each.
- Heard by that provider: the microphone's own start, a bang of -4 to -28 dBFS at 30 openings of
  32, over within 250 ms, where the room lay at -55: the first sound each voice was sent, and the
  loudest the session's end told LIA of. Silence goes in its place (`VOICE_MIC_SETTLE_MS`).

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
- What a session makes, its end undoes in the task that asks, without taking memory, and a step
  that fails says so to whoever holds the session (§ M: an undoing that needed a stack of its
  own found none, in silence). A bench runs a path twice before a build reaches a person: a
  second start is where what the first one kept shows.
- A bench of sessions does everything a session does to what sessions share, three times at
  least: the microphone alone, started and stopped five times, proved nothing about a port the
  speaker shares with it (§ O: the third session). The speaker's device is closed by a
  session's end and by nothing else.
- An answer that did not come is not a request that did not arrive: the network stack goes on
  sending what a closed connection still holds, and LIA acts on it (§ N). A call that makes
  something waits for its answer beyond the stack's own next sending.
- No header, no answer: a fetch of headers that fails is a call that reached nobody, and what
  the HTTP client still holds then (its « sent in chunks » mark, its status) is the answer
  before's, never read (§ P). What a call came to is one rule, `door_call_status`, and a status
  HTTP does not have is nobody's refusal.
- An address is judged in the one spelling the device reads as the network stack does: four
  decimal numbers, none with a zero before another digit. The stack reads `010.1.1.1` as
  8.1.1.1 and `0x08080808` as 8.8.8.8; judged as ten-dot-something or as a name without a dot,
  either was « local », and the key would have left in the clear for a public address
  (`components/net/src/url_policy.c`, `test_url_policy.c`).
- A WebSocket wire speaks through the firmware's own socket (`port/voice_socket.c`), never through
  ESP-IDF's client (1.8.0; LiveKit's room still is): that one gives a connection up as soon as the
  network takes nothing for its send's wait, and half a message holds its task, and whoever closes
  it, for good. Nothing of the voice waits for the network without a bound (§ 3.Q).
- A voice is taken in by steps, one more each time its core has run out of other work
  (`src/read_ahead.c`). As it comes, an answer sent at once leaves the core's other tasks no turn
  and the hardware watchdog restarts the device; a piece at each rest, a cut of the provider's
  own is heard seconds late. A constant pace and other priorities were tried and not kept: the
  tasks below still waited, or the microphone lost sound.
- The renderer is asked to flush only what it holds (`flush_renderer`): before a session's first
  frame it has no task, and its flush restarts the device (R46).
- A connection kept for the next call is looked at before it is used (`drop_if_over`): at rest it
  has nothing to say, so one with something to read is over (R47), and so is one made on a network
  the device has left (R48).
- What a network carries is asked, never read from its signal, and asked when it matters: at one
  same signal it went from 400 KB/s to nothing and back within minutes (R49, R50).
- The radio does without the 802.11b rates (`wifi_policy_old_rates`): with them, a network that
  failed for a moment stays too slow for a voice until it is joined again (R50).
- The microphone left open under LIA's voice (`VOICE_FULL_DUPLEX_TRIAL`) is the owner's direction,
  on every wire: it is never narrowed to answer a fault without being proposed first, with the
  facts that accuse it. On 2026-12-25 it was closed on the WebSocket wires on a supposition, and
  put back the same evening, before any board was flashed.
- The microphone's and the speaker's devices are opened and closed through the board
  (`board_audio_open`, `board_audio_close`), never by the codec's library directly: it keeps one
  format for the port they share, without a lock, and crashes on purpose when it cannot set it.
- A task made with its stack in PSRAM (`…WithCaps`) never deletes itself: ESP-IDF then makes one
  more task to do it, and restarts the device when there is no memory left for it.
- Nor does it reach the flash, even to read: ESP-IDF restarts the device, and only once what is
  read was kept. What such a task needs of the store is read for it at the start (R51).
- ESP-IDF's WebSocket transport says nothing in the log (`voice_link_init`): the one line it
  writes when an opening request cannot be sent carries that request whole, the session's
  credential in it (read in ESP-IDF 5.5.6; to be read again at each ESP-IDF upgrade).
- The board is recognised before any pin is driven, from what answers on the I2C bus the boards
  share (`components/board/src/board_models.c`): a pin that is an output on one board is another
  chip's output on the other (GPIO 11: the 1.8's display clock, the 1.75C's touch interrupt). A
  firmware built before 2026-12-21 knows the 1.8 alone and is never flashed on a 1.75C. The
  1.75C's factory image is kept outside the repository with its SHA-256, as the 1.8's
  ([GUIDE_COMPANION_DEVICE.md](../guides/GUIDE_COMPANION_DEVICE.md) § 6).
