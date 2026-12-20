# Guide: the companion device — set up, build, flash, use, repair

> **Audience:** whoever builds, configures and lives with LIA's companion device, and whoever
> maintains its firmware.
> **Scope:** the hardware, what LIA must have switched on, the device's settings, building and
> flashing from Windows, how the device is used day to day, and what to do when it goes wrong.
> Values the firmware owns are named by their constant (`devices/companion/config/constants.h`),
> never copied here.
>
> **Status (2026-12-19).** Build `8db2ad00` runs on the owner's device: the living eyes, the
> knock that opens a conversation, the touch that cuts the voice, the volume slide, and the power
> and memory work for the day it runs on a battery. Every Live model tried answered on the builds
> before it (Fish Audio agents and Realtime, ElevenLabs agents, Gemini Live), and the status
> card's last session and a session taken elsewhere were proven on `6ca4aa0a`; a conversation on
> `8db2ad00` itself, the restarts the device makes on its own and the end of a rolling cap not
> extended in time are still to be seen in use (section 7). What is proven and what is not yet:
> [COMPANION_QUALITY.md](../technical/COMPANION_QUALITY.md). How the
> firmware is built inside: [COMPANION_FIRMWARE.md](../technical/COMPANION_FIRMWARE.md). The door
> it speaks to: [EXTERNAL_ACCESS.md](../technical/EXTERNAL_ACCESS.md) § Audio Direct and
> [ADR-424](../architecture/ADR-424-Audio-Direct-A-Device-Key-Opens-The-Persons-Live-Direct-Session.md).

---

## 1. What it is — and what it is not

A small AMOLED board that is LIA's face and voice, in a connected medallion: two white eyes on black, alive at
all times, and a button that opens a voice conversation with LIA.

- **A Live direct session of the person's account**, opened with a key of its own (an Audio Direct
  key), on the account's Live choice: the provider and model chosen in LIA's settings, as the web
  app's Live mode uses them. During the session the voice reads (agenda, mail, weather…) and never
  acts; at the end the words become the person's own turn in LIA, where anything that acts asks
  for confirmation as usual.
- **The audio goes directly between the device and the provider.** LIA is not on the audio path:
  it opens the session, answers the voice's lookups and receives the exchanges.
- **Not a second LIA.** The device keeps no data of its own beyond its settings and the id of a
  session in progress; it shows no text but short notices.
- **Whoever speaks to the device while it listens speaks as the account holder** — as with a phone
  running the person's shortcut. The key can be revoked at any time in LIA.

## 2. The board

| Part | What it is |
|---|---|
| Board | Waveshare ESP32-S3-Touch-AMOLED-1.8, revision V2 in production (V1 also handled) |
| Processor | ESP32-S3, two cores at 240 MHz, 16 MB flash, 8 MB PSRAM (octal) |
| Screen | 1.8" AMOLED, 368 × 448, over QSPI: CO5300 on V2 (SH8601 on V1) |
| Touch | CST820 on V2 (FT3168 on V1); the revision is detected at boot from the touch chip's address |
| Motion | QMI8658 accelerometer and gyroscope |
| Sound | ES8311 codec: microphone and loudspeaker on one full-duplex I2S bus |
| Power | AXP2101 power manager; a battery connector (the device runs on USB mains today) |
| Clock | PCF85063 real-time clock (the time survives a restart before the network answers) |
| Buttons | BOOT (a plain input) and PWR (read through the TCA9554 I/O expander) |

Pins and bus addresses: `devices/companion/components/board/boards/waveshare_s3_amoled_1_8/board_pins.h`,
with the motion sensor's axes as they were measured on the device. Flash layout:
`devices/companion/partitions.csv` (two application slots, kept for later updates over Wi-Fi,
and a core-dump partition that keeps the last crash).

## 3. Prerequisites (Windows)

| Tool | Why |
|---|---|
| ESP-IDF 5.5 (Espressif's Windows installer or its `install.ps1`: the framework under `C:\Espressif\frameworks\`, its tools under `%USERPROFILE%\.espressif`) | Builds and flashes the firmware. `tools/idf.ps1` expects it at the path its `LIA_COMPANION_IDF_PATH` default names, or at the path that variable gives |
| PowerShell 7 (`pwsh`) | Every tool of `devices/companion/tools/` is a PowerShell script |
| Docker Desktop | The host tests, the glyph baking and the simulator run in a container (`tests/host/Dockerfile`); nothing else to install |
| A USB-C data cable | The board's USB port is its serial console and its flashing port |

The build tree lives outside the repository (`LIA_COMPANION_BUILD_DIR`, default under
`C:\Espressif\builds\`), so nothing generated lands in the working tree.

## 4. Setting up LIA

1. **The operator switches** (`.env`, then a restart of the API): `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED`,
   `LIVE_ENABLED` and `EXTERNAL_ACCESS_ENABLED` all on, and the `external_access` and `live`
   capabilities open in the administration. LIA's `/config` then says
   `external_access_audio_direct_enabled: true`.
2. **The Live choice** (Settings › Live voice mode, « Your live connector »): an active Live
   connector and its model, as for the web app. The device follows that choice. It speaks Fish
   Audio's voice agents and its Realtime models, ElevenLabs' agents and Gemini Live; not OpenAI's
   GPT-Live, whose connection LIA negotiates itself on the person's key. A model on none of the
   device's wires is refused before any vendor is asked, and the screen says « Model not
   supported ».
3. **The key** (Settings › External access (Audio Direct)): make one key for this device alone. It
   is shown once: copy it into the device's settings (section 5). It can be given a new secret or
   revoked there at any time.
4. **The spend ceiling** (optional): the Live connector's session budget, set with the connector
   as for the web app, is shown on the device under the listening clock, and the session ends
   when it is reached (« Budget reached »).
5. **The discussion** (optional): the device's conversations go to the main discussion unless its
   settings name another.

## 5. The device's settings

`devices/companion/config/user_config.example.h` is the template, commented line by line: copy it
to `devices/companion/config/user_config.h` (ignored by git) and fill it in. What it holds:

- **Wi-Fi**: up to three networks, the first preferred. 2.4 GHz only; a hidden network is never
  joined (the scan does not see it).
- **LIA**: `LIA_API_BASE_URL` (the API's address, ending in `/api/v1`) and `LIA_DEVICE_KEY` (the
  Audio Direct key); `LIA_DISCUSSION`; `LIA_PRIVATE_CA_PEM` for a LIA behind your own certificate
  authority; `LIA_ALLOW_PLAIN_HTTP_ON_LAN` for plain HTTP on a local address only.
- **You**: `COMPANION_LANGUAGE` (the language of the notices: fr, en, de, es, it or zh) and
  `COMPANION_TIME_ZONE` (a POSIX TZ string).
- **Sound and screen**: `COMPANION_VOLUME_PERCENT` (the starting volume; the status card changes
  it afterwards), `COMPANION_MIC_GAIN_PERCENT`, `COMPANION_BRIGHTNESS_CEILING_PERCENT` (a lower
  ceiling spares the panel), `COMPANION_NIGHT_START` and `COMPANION_NIGHT_END`.

Anything left out takes the template's value. The values that can be checked when the firmware is
built are checked then (`config/user_settings.h`). The key is readable by anyone holding the
device: a key made for this device alone is the protection, revoking it the remedy.

## 6. Building, flashing, watching

From the repository root, with Docker running for the tests:

```powershell
pwsh devices/companion/tools/host-test.ps1            # every host test (Docker)
pwsh devices/companion/tools/idf.ps1 build            # the firmware
pwsh devices/companion/tools/idf.ps1 -p COM8 flash    # bootloader, partition table, application
```

`COM8` here and below is the owner's board: use your own port (« Find the port » below).

- **Before the very first write**, keep the board's factory image: `esptool.py --port COM8 --baud
  921600 read_flash 0 0x1000000 factory.bin` (16 MB, about three and a half minutes), stored
  outside the repository with its SHA-256. It is what section 9 restores.
- **Find the port**: the board shows as « USB Serial Device » with USB id `303A` in the device
  manager.
- **Watch the serial log** without a terminal: `py devices/companion/tools/serial_capture.py --port
  COM8 --seconds 60 --out log.txt` (add `--reset` to replay the boot). Run it with the ESP-IDF
  Python. What each periodic line means: [COMPANION_QUALITY.md](../technical/COMPANION_QUALITY.md).
- **Keep each build's ELF** (`lia_companion.elf` in the build tree) under its SHA-256 prefix: a
  crash's addresses are decoded against the exact ELF that ran.
- **The configuration guard**: `idf.ps1` builds and flashes nothing while a setting of
  `devices/companion/sdkconfig.defaults` is missing from the build's generated `sdkconfig`
  (`tools/sdkconfig_guard.py`). ESP-IDF applies a default only to an option that file lacks: a
  value changed in the defaults never reaches a build tree configured before, a misspelt name
  never reaches any. After a change of the defaults, the next command configures first (about
  50 s), then checks. A setting still missing stops it with its name and the fix, usually
  deleting the generated `sdkconfig` the message names. `monitor`, `menuconfig`, `fullclean`
  and the crash reads are never stopped. Its tests:
  `python -m unittest discover -s devices/companion/tools -p "test_*.py"`, with the ESP-IDF
  Python.
- **After a change of the texts** (`resources/texts.json`): `pwsh devices/companion/tools/glyphs/bake.ps1`
  regenerates the texts and glyph sources. **After a change of the door's answers in LIA**:
  `apps/api/.venv/Scripts/python devices/companion/tools/door_fixtures.py` writes them again for
  the host tests.
- **The eyes in a browser**: `pwsh devices/companion/tools/sim/build-web.ps1` builds
  `tools/sim/out/companion-sim.html`, the same eye engine compiled to WebAssembly.
- **The landing's film**: `pwsh devices/companion/tools/sim/render-video.ps1` films that engine frame
  by frame (every conversation state, gesture, mood and scene, its notices in each language of the
  site) into `apps/web/public/landing/companion/`, with Node and ffmpeg on the `PATH`. Run it after
  a change of the eyes, then commit the films and their `companion-eyes.json`; the landing's guard
  refuses a film whose recorded revision is not its file's.

## 7. Using the companion

### Talking

- **BOOT** (pressed or held): listening on or off. On: the eyes become attentive while the session
  opens, the dot in the top right corner turns green once the voice is there, and « Listening on »
  shows. Speak; the voice answers. Off: the dot turns red, the session ends and its exchanges
  reach LIA.
- **A double tap on the screen** opens the conversation too, when the screen had been left alone
  for two seconds (`INPUTS_KNOCK_CALM_MS`). It only ever opens: BOOT closes. A double tap in the
  middle of play stays play; two quick taps that begin a game are a call like any other, and
  open a conversation: BOOT closes it, and one nobody speaks in ends by itself after five
  minutes.
- **Interrupting**: a finger on the eyes while the voice speaks cuts it short, as it lands and
  whatever the gesture. The microphone is shut while the voice speaks (half duplex: the device
  does not hear itself), so a word said over the voice is not heard. The status card is not the
  eyes: its volume is set while the voice speaks.
- **While listening**: how long the session has listened stands beside the dot, and under it what
  the session has cost so far and the ceiling (« €0.0450 / €2.00 », written in the device's
  language), when the model's tariff is known; a provider that bills itself shows its own bill
  once at the end (« Cost: … »).
- **The session ends by itself** after a long silence (`LISTEN_IDLE_TIMEOUT_MS`), at its cap
  (« Time is up »: a bounded session's, or a rolling one LIA could not extend in time, as the web
  app ends it), at the spend ceiling (« Budget reached »), when the provider
  ends it, or when LIA no longer knows it because another Live session of the account replaced it
  or the session was ended from the web app (« Taken over elsewhere »). LIA cannot tell the device
  at once: it learns it at its next exchange with LIA (each exchange said, a lookup, an extension),
  or the session ends after `LISTEN_IDLE_TIMEOUT_MS` of silence.

### The eyes

They live on their own: blinks, glances, breathing, idle scenes, sleep at night hours.

**They have a mood**, and it explains what they do when nothing is asked of them. Kindness
warms it, roughness sours it, a conversation takes them up, the small hours make them drowsy
(once the device knows the time); left alone, it fades back to its rest in a few minutes. It
shows on their face at rest (content, sulky, weary, or plain), in how lively they are (blinks,
glances, how soon they doze off), in the little scenes they play (they hum when glad, sigh and
sulk when sour, nod off and look far away when tired, glance up at their own light when
curious, and sneeze now and then) and in their light: a glad face glows a little brighter, a
sour or tired one a little dimmer, a startled one lights up for a moment. They wake as they
are: a stretch and two blinks; one eye first, taking its time over you, when sour or tired
(the night mostly); wide open at once when the device is shaken or picked up. In a
conversation the mood shows nothing: each state keeps its own face and its light.

**They have their colours.** The face is drawn in a bluish white, and each eye catches the
light: a small white highlight high on its right, which a lowered lid takes down with it,
smaller, and which is gone when the eye closes. The hearts are red, each with its own
highlight. The status card and the notices are in the face's bluish white too.

**They move like something soft, not like a picture slid about.** A fast look draws them out
along its way; an eye that lands against an edge, or that a finger pokes, flattens and wobbles
back; a blink ends on a small pop; the eye on the side of a look arrives first, and the lids
after the eye; big eyes part, tiny ones come together. A look they decide on their own winds
up first and travels on a curve. Now and then they use the edges of the screen: **hide and
seek** (under the screen, then a look over its edge) and **a walk round the back** (out by one
side, back by the other). In a conversation the pop, the wind-up and the curve are left out:
its frames are kept for it.

They never cover what else is on the screen: the listening dot, the clock of a session and a
notice each keep a band the eyes stay out of, even turned upside down. A notice that comes
while they hide under the screen brings them back up, gliding; while one is there, they do not
hide under it.

They react, and the same gesture is not always answered the same way:

| Gesture | Reaction |
|---|---|
| A finger on the screen | The gaze follows it; a sulking face looks the other way |
| A tap on an eye | That eye spreads under the finger and winks; repeated taps annoy, then anger, and leave the eyes sour for a few minutes: a poke then gets a look askance, until three slow strokes make up for it |
| A tap between the eyes / elsewhere | Surprise / a glance (sour: a look askance) |
| A double tap on a screen left alone for two seconds | The conversation opens, as with BOOT (« Talking », above) |
| A double tap in the middle of play, or during a conversation | A laugh or a happy hop (sour: the eyes roll); in a conversation, « go on » like any touch |
| A finger held still | Love (sour: they let themselves be soothed first, the hearts come once they have come round) |
| ... and kept there some four seconds | A glad face shuts its eyes on a smile and purrs; a sour one, soothed, gives its hearts now |
| A slow stroke | Pleasure; several, love |
| A flick (a straight swipe, brief or fast) | The eyes are knocked the way the finger went, and shake it off; a sour face is not amused; flick after flick annoys, then angers |
| A scrub back and forth that turns back often (four times, more than one and a half a second, however fast) | A tickle: a laugh or a happy hop (sour: the eyes roll). A slow rub, a turn back a second, stays a caress; a finger trembling where it landed is a finger held still |
| A finger that lifts | The gaze stays where it was for a moment before going back to its own looks |
| Any touch during a conversation | LIA's voice is cut short as the finger lands, your way to take the turn; a blink and a nod, « go on »: no gag then |
| Drawing a circle, shaking, spinning the device | Dizzy |
| Shaken again within a few seconds (`EYES_TAP_MEMORY_MS`), and as long as it goes on | It plays dead: crosses for eyes and not a move for two seconds, then one eye opens to see whether you are looking. Never in a conversation |
| Picking the device up | Startled |
| A fall | Panic; once it lies still again, a look at itself and a long breath of relief, or it plays dead (never the same twice running; in a conversation, the breath) |
| Kept upside down a few seconds | A glad face laughs, any other rolls its eyes; once a stay |
| Laid face down | Sleep, until turned back |
| Turned on a side or upside down | The eyes fall to the low edge, flatten against it as they land, and stay there while it stays turned (upside down: under the dot's band, never over it) |
| Tilted or pushed; laid flat | The eyes roll like two marbles: along their shelf when it stands, every way on the tray it makes when it lies flat |
| Asleep (night hours) | A touch, a move or a button wakes them for a moment; then a yawn, and they go back to sleep |

**They get to know you.** The device counts the days on which you came to it (a touch, a button,
picking it up), and nothing else: no hour, no word, nothing of what was done. From that count:

| What happens | What the eyes do |
|---|---|
| Your first visit of a day | A hello: « oh! », a glad hop, a wink. Sleeping eyes wake first, and greet you once awake. A sour face gives a look askance instead: it has not forgotten |
| Back after a few days (`BOND_REUNION_DAYS`) | A reunion: wide eyes, a bounce of joy, hearts |
| ... after a week or so (`BOND_MISSED_FULL_DAYS`), when it knows you well | A huff first: it looks away, checks that you are still there, looks away again, and gives in, glad after all |
| Day after day | The face at rest grows warmer: content at the least kindness, and it stays so. It knows you fully in a few weeks (`BOND_DAYS_TO_KNOW`) |
| You stay away | A day is nothing. Beyond, it cools, the more the better it knows you: it sighs and sulks now and then |
| From a few days on | Scenes kept for someone it knows: it **shows off** (a wink, the other, a bow) and, later, gives a **fond look** (a long look and the slow blink a cat keeps for who it trusts) |
| Once a day at most, by chance, while you are about (`BOND_SURPRISE_*`) | A surprise: hearts out of nowhere from a glad face, a trick from any other |
| The night begins | A yawn, a last drowsy look, and the eyes close on it |

A day begins in the small hours (`BOND_DAY_STARTS_HOUR`), not at midnight: up late, you are
still of the evening before. None of this is claimed while the device does not know the time.
A conversation greets on its own, and so does the status card: a visit by a button is counted,
not greeted. The count survives a restart and a power cut (a few bytes in the device's flash,
written when they change); the face's mood survives a restart, not a power cut. The simulator's
« bond » slider shows the whole range at once.

**In a conversation they say what LIA is doing**, each state with a face of its own:

| What goes on | What the eyes show |
|---|---|
| The session opens | A see-saw of waiting, a look up to each side |
| Nobody speaks | Wide open, all ears |
| You speak | Bigger still, the cheeks up, moved by your voice; now and then a nod, a blink or the head tilted: they follow |
| LIA is about to answer | One eye screwed up, a look up to one side, then the other |
| LIA looks something up | By the kind of work, as LIA names it: **reading** (the eyes run along lines), **searching** (far looks to each side, then lower), **computing** (eyes up, stepping along a line of figures), **putting in order** (three places looked at in a row, each with a nod), **writing to someone** (turned aside, nodding along, a look back at you), **making something** (eyes up and wide, rising with the idea, then a hop of delight), anything else (narrowed eyes that throb like an engine). The first lookup of a tool is shown as « anything else »: its kind is learnt from LIA's answer |
| A lookup comes back | Done: a little hop. Something prepared that awaits your word: a nod. Failed: a short shake of the head. Cancelled, still waiting or unknown: nothing. While another lookup still runs: a blink only. Then the eyes think until LIA speaks |
| LIA speaks | Moved by its voice, a beat on the loud words |
| LIA has finished | After a second and a half of silence, « over to you »: a blink and the eyes lean in, as they do when you speak. Not if you already took the turn, nor at a pause between two sentences |

### The status card

- **PWR, pressed**: the card replaces the face for a few seconds: Wi-Fi (the network joined,
  « searching… » or « not set up »), LIA (« reachable », « unreachable », « address refused »,
  « not set up »), last session, power (« mains » or « battery » with its level), version, and
  the **volume bar**. The bar is not aimed at: slide a finger sideways anywhere on the card, to
  the right for louder, to the left for quieter, the width of the bar being the whole range; the
  volume is kept across restarts. A finger on the card keeps it there; it leaves a few seconds
  after the finger does. What is not known yet reads « — ».
- **Last session** says how the last press of BOOT that opened ended since the device started,
  and how long the voice was there: « 2:07 — Connection lost », or « Key refused » for a session
  refused before any voice; « — » before any.
- **PWR, held** (`INPUTS_BUTTON_PWR_LONG_MS`): a clean restart (« Restarting… »).

### What the notices mean

| Notice | Meaning |
|---|---|
| Listening on / off | The session opened / ended |
| Starting up… | The device is starting: shown until the network and LIA answer (`APP_START_NOTICE_MAX_MS` at most), and again if BOOT is pressed meanwhile |
| Restarting… | PWR held: the device restarts |
| Hold on… | The session is opening: said again every few seconds until the dot turns green or a refusal speaks |
| Connection lost | The network or the provider's connection failed |
| LIA unreachable | LIA did not answer (network, address, LIA down) |
| Key refused | The key is wrong or revoked, or LIA's external access or its capability is switched off |
| Already talking | Another Live session or a phone call of the account is under way (end it in the web app), or LIA is at its capacity |
| Too many tries | A rate limit of LIA (on the key, or on new voice credentials): wait a little |
| Voice agent not ready | The provider's agent is not published or has pending changes, the voice named is not one the provider offers, the provider refused the model, or the model has no tariff in LIA |
| Voice not connected | No active Live connector in LIA |
| Model not supported | The account's Live model runs on no wire this device speaks |
| Voice unavailable | The device's own sound did not start (the serial log says why at boot) |
| Refused by LIA | Another refusal of the door (the serial log names its code) |
| Time is up / Budget reached / Taken over elsewhere | See « The session ends by itself »; « Budget reached » also answers LIA's own spend ceilings |
| Safe mode | Crashes in a row right after starting (`SYS_EARLY_CRASHES_FOR_SAFE_MODE`): the eyes live, network and voice stay off until the person restarts the device (PWR held, or unplugged), which tries the normal mode again (section 9) |

### Restarts it makes on its own

At rest, and quietly — the panel fades to dark and the eyes come back as the hour wants them, with
no notice — the device restarts by itself:

- **once a night**, at `UPKEEP_NIGHT_MINUTE` local time or, busy then, as soon as it rests within
  `UPKEEP_NIGHT_WINDOW_MINUTES` (never in the first `UPKEEP_NIGHT_AFTER_MS` after a start);
- **when its internal memory stays too low**, `UPKEEP_LOW_READINGS` readings in a row under
  `UPKEEP_INTERNAL_FREE_FLOOR_BYTES` free or `UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES` in one piece —
  the safety net against memory that sessions would not give back (never sooner than
  `UPKEEP_MEMORY_AFTER_MS` after a start).

Never during a session or the start, nor within `UPKEEP_QUIET_MS` of a touch, a move or a press,
nor in safe mode, which waits for the person's restart. The serial log says
`upkeep: restart for …` before, and `start: … quiet (upkeep)` after. The face finds its mood
and its days with you as it left them; at night the eyes stay shut after it (a start you make
yourself opens them for a minute, as a touch does).

### Caring for the panel

An AMOLED panel keeps the mark of an image that stays. The face never stands still: it drifts by
a few pixels, the dot and the clock move every minute, the brightness drops at rest and at night
(at rest it moves a few points with the mood, `DISPLAY_BRIGHTNESS_MOOD_SWING_PERCENT`), and
`COMPANION_BRIGHTNESS_CEILING_PERCENT` caps it.

## 8. Traps measured on this device

- **The audio library's rate converter must be fed one block size** (measured 2026-12-17: fed
  pieces of any size it writes past its buffer). Details and the rules that follow:
  [COMPANION_QUALITY.md](../technical/COMPANION_QUALITY.md) § 5.
- **The USB serial link can drop during a long transfer** (a flash or a core-dump read failed
  midway twice on 2026-12-17). Nothing is written before the failure point: retry once, at once.
  Until then the board waits in download mode with its last frame frozen on the panel: reset it
  (`serial_capture.py --reset`) rather than leave it.
- **Reading the serial port restarted the device** (measured 2026-12-18: the second of two
  readings began with a fresh boot). The USB serial resets the chip when RTS is raised while DTR
  is not, and a port opened as pyserial opens one by default raises both. `serial_capture.py`
  now opens it with both lines down unless `--reset` is asked: a plain reading leaves a
  conversation alone (proven: two readings in a row, the uptime goes on). With `--reset` it
  opens the port as esptool does, the only way the whole boot was read. Any other serial tool:
  open the port with DTR and RTS down.
- **ESP-IDF refuses to run from Git Bash** (it reads `MSYSTEM`): run its tools from native
  PowerShell; `tools/idf.ps1` removes the variable for its own run.
- **`config/user_config.h` added or removed** since the last build: the build stops and asks for a
  second run (CMake must see the file to recompile what reads it).
- **A phone's hotspot** must offer 2.4 GHz; an iPhone shows its hotspot only while that screen is
  open or another device is connected to it.

## 9. Troubleshooting

| Symptom | What to check |
|---|---|
| The screen stays black | The USB cable carries data and power; the serial log's `board:` line says which part answered |
| « LIA unreachable » | `LIA_API_BASE_URL`, the network on the status card; LIA's `/config` from a browser |
| « Key refused » | The key in `user_config.h` is the Audio Direct one, not revoked |
| « Key refused » right after a LIA change | The three operator switches and the two capabilities (section 4) |
| « Voice unavailable » | The serial log at boot: the board's sound or the voice link did not start |
| The device reboots in a loop | After `SYS_EARLY_CRASHES_FOR_SAFE_MODE` early crashes it settles in safe mode; read `main: last crash:` in the serial log and decode it (COMPANION_QUALITY.md § 4) |
| The device restarted at night, or the card's last session reads « — » in the morning | The night's maintenance restart (section 7); a restart for memory more than once a day is worth a look (COMPANION_QUALITY.md, R4 and R10) |
| A session stays open in LIA after a crash | The device ends it itself at its next start, once its network and LIA answer; the web app's Live screen ends it at once |

**Restoring the factory firmware**: `esptool.py --port COM8 write_flash 0 factory.bin` with the
image kept in section 6 (check its SHA-256 first). **Going back to the companion**: build and flash
again (section 6); the settings in flash (`nvs`) survive an application flash.

## 10. Related

- [COMPANION_FIRMWARE.md](../technical/COMPANION_FIRMWARE.md): the firmware's architecture.
- [COMPANION_QUALITY.md](../technical/COMPANION_QUALITY.md): what is proven, what is not yet, the
  measurement plan, the investigation of a crash.
- [EXTERNAL_ACCESS.md](../technical/EXTERNAL_ACCESS.md) § Audio Direct: the door, its routes and
  its refusals.
- [LIVE_MODE.md](../technical/LIVE_MODE.md): the Live mode the device's sessions belong to.
- `devices/companion/README.md`: the folder, at a glance.
