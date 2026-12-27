# Guide: the companion device — set up, build, flash, use, repair

> **Audience:** whoever builds, configures and lives with LIA's companion device, and whoever
> maintains its firmware.
> **Scope:** the hardware, what LIA must have switched on, the device's settings, building and
> flashing from Windows, how the device is used day to day, and what to do when it goes wrong.
> Values the firmware owns are named by their constant (`devices/companion/config/constants.h`),
> never copied here.
>
> **Status (2026-12-27).** One firmware for both boards of section 2, version 0.2.0: build
> `965c5bd3` on each. It chooses the strongest Wi-Fi network in reach (section 5) and blinks its
> red dot where the Wi-Fi is too weak to listen (section 7). It has the living eyes, which hold
> their breath in a conversation, the double tap that opens and closes a conversation, the touch
> that cuts the voice, the hour and
> the date at the top of the screen, the status card in two pages, with its volume, its
> microphone and its bar for the screen's light (section 5), PWR that takes the card on and
> away, a picture at the start, and the battery (« Power », section 7): charge, « battery low »,
> turning off and on with PWR, a journal of what it draws, a processor that sleeps while the
> eyes do. Every Live model tried answered on the builds before them (Fish Audio agents and
> Realtime, ElevenLabs agents, Gemini Live), and the status card's last session and a session
> taken elsewhere were proven on `6ca4aa0a`; the restarts the device makes on its own and the end
> of a rolling cap not extended in time are still to be seen in use (section 7). What is proven
> and what is not yet: [COMPANION_QUALITY.md](../technical/COMPANION_QUALITY.md). How the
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
- **Not a second LIA.** The device keeps nothing of what is said: only its settings, what it
  counts for itself (the days it has known you, its battery), the name of its last voice and the
  id of a session in progress. It shows no text but short notices.
- **Whoever speaks to the device while it listens speaks as the account holder** — as with a phone
  running the person's shortcut. The key can be revoked at any time in LIA.

## 2. The boards

One firmware runs on the two Waveshare boards below. At start it tells them apart by which chips
answer on their shared I2C bus (the 1.8's I/O expander; the 1.75C's microphone converter and
touch controller), before it drives any other pin: a pin that is an output on one board is
another chip's output on the other. A board it does not recognise is left alone, its screen dark,
the serial log saying so (section 9).

| Part | ESP32-S3-Touch-AMOLED-1.8 | ESP32-S3-Touch-AMOLED-1.75C |
|---|---|---|
| Revisions | V2 in production, V1 also handled (read at start from the touch chip's address) | One |
| Processor | ESP32-S3, two cores at 240 MHz, 16 MB flash, 8 MB PSRAM (octal) | The same (its flash chip holds 32 MB; the firmware uses 16) |
| Screen | 1.8" AMOLED, 368 × 448, over QSPI: CO5300 on V2 (SH8601 on V1) | 1.75" round AMOLED, 466 × 466, over QSPI: CO5300 |
| Touch | CST820 on V2 (FT3168 on V1) | CST9217 |
| Motion | QMI8658 accelerometer and gyroscope | The same chip, turned otherwise on the board |
| Sound | ES8311 codec: microphone and loudspeaker on one full-duplex I2S bus | ES8311 for the loudspeaker, ES7210 for two microphones, on the same I2S bus |
| Power | AXP2101 power manager: runs on USB, and charges a LiPo cell on its battery connector (« Power », section 7); a 10 kΩ thermistor on its sensor input guards the charge | The same |
| Clock | PCF85063 real-time clock (the time survives a restart before the network answers) | None: the time comes from the network |
| Buttons | BOOT (a plain input) and PWR, the power manager's own key, read through the TCA9554 I/O expander | BOOT, and PWR, the power manager's own key, read on a plain input |
| Case | None | Aluminium |

What each board is made of that the firmware reads (its screen's size and shape, its touch
controller, how its motion sensor sits, measured on each): `devices/companion/components/board/src/board_models.c`.
Its pins, its panel's start and its sound path: its profile, `devices/companion/components/board/boards/`.
Flash layout: `devices/companion/partitions.csv` (two application slots, kept for later updates
over Wi-Fi, and a core-dump partition that keeps the last crash).

**On the round screen** the eyes keep their size in pixels (the 1.75C's pixels are a fifth
larger: the face looks a fifth larger), their resting line as far above the middle. The screen
has no corner: the listening dot glows at its top, in the middle, where the face looks for its
light, and the notices sit higher, where the disc holds them whole. Turned, the eyes fall onto its
arc. A gesture is read in the same motion of the finger on both screens.

**A firmware built before 2026-12-21 knows the 1.8 alone: never flash it on a 1.75C.** It drives
GPIO 11 as the 1.8's display clock, where the 1.75C's touch controller drives its interrupt.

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

- **Wi-Fi**: up to three networks. The device joins the strongest in reach; two as strong as each
  other, the first of them; one alone in reach, that one. At rest it looks around every five
  minutes and changes for a network clearly stronger. 2.4 GHz only; a hidden network is never
  joined (the scan does not see it).
- **LIA**: `LIA_API_BASE_URL` (the API's address, ending in `/api/v1`) and `LIA_DEVICE_KEY` (the
  Audio Direct key); `LIA_DISCUSSION`; `LIA_PRIVATE_CA_PEM` for a LIA behind your own certificate
  authority; `LIA_ALLOW_PLAIN_HTTP_ON_LAN` for plain HTTP on a local address only. A local
  address is written the plain way, four decimal numbers (`192.168.1.20`, never `192.168.01.20`
  nor a hexadecimal form), or as a name of the local network (`nas`, `nas.local`): any other
  spelling is refused in plain HTTP (« address refused » on the status card).
- **You**: `COMPANION_LANGUAGE` (the language of the notices: fr, en, de, es, it or zh) and
  `COMPANION_TIME_ZONE` (a POSIX TZ string).
- **Sound and screen**: `COMPANION_VOLUME_PERCENT` and `COMPANION_MIC_GAIN_PERCENT` (the
  loudspeaker's volume and the microphone's level at the first start; the status card sets both
  afterwards and the device keeps them; the microphone's 50 is the gain the board was tuned at,
  each point `MIC_LEVEL_DB_PER_POINT` more or less), `COMPANION_BRIGHTNESS_CEILING_PERCENT` (the
  brightest the screen may be: a lower ceiling spares the panel, and the status card's light
  bar goes up to it and no higher), `COMPANION_NIGHT_START` and `COMPANION_NIGHT_END`.
- **Battery**: `COMPANION_BATTERY_MAH`, the capacity printed on the cell (450 for a 702530): it is
  charged at half of it (`axp2101_charge_ma_for`), 0 when not known (a slow charge, safe for any
  cell). One build serves both boards: with two cells, the smaller one's.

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

**Both boards take the same build and the same commands**: the firmware tells them apart at
start. `-p` names the serial port the board shows on when plugged in, and only it: each board
has a port of its own (the owner's 1.8 is on `COM8`, the 1.75C on `COM9`). With both plugged in, flash
one, then the other with its own port; the build is not run again. `COM8` here and below is an
example: use your own port (« Find the port » below).

- **Before the very first write**, keep the board's factory image: `esptool.py --port COM8 --baud
  921600 read_flash 0 0x1000000 factory.bin` (16 MB, about three and a half minutes), stored
  outside the repository with its SHA-256. It is what section 9 restores. The 1.75C's factory
  firmware, its partition table included, lies in the same first 16 MB of its 32. A read that
  fails midway (« Corrupt data ») goes in four reads of 4 MB, nothing else running on the
  machine: about a minute each.
- **Find the port**: the board shows as « USB Serial Device » with USB id `303A` in the device
  manager, under « Ports (COM & LPT) »; the port that appears when it is plugged in is its own.
  esptool's first line on a flash (`MAC: …`) says which board it reached.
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
  regenerates the texts and glyph sources. **To change the picture of the start**: replace
  `devices/companion/resources/splash.png` (a square picture, 466 pixels a side or more; what
  matters away from its corners, which the round screen cuts), run
  `pwsh devices/companion/tools/splash/bake.ps1`, then build and flash. A host test goes red when
  the picture changed and the bake was not run. **After a change of the door's answers in LIA**:
  `apps/api/.venv/Scripts/python devices/companion/tools/door_fixtures.py` writes them again for
  the host tests.
- **The eyes in a browser**: `pwsh devices/companion/tools/sim/build-web.ps1` builds
  `tools/sim/out/companion-sim.html`, the same eye engine compiled to WebAssembly, on either
  board's screen (its « Simulator » options: the 1.8's rectangle or the 1.75C's disc, laid out as
  the device lays them).
- **The landing's film**: `pwsh devices/companion/tools/sim/render-video.ps1` films that engine frame
  by frame (every conversation state, gesture, mood and scene, its notices in each language of the
  site) into `apps/web/public/landing/companion/`, with Node and ffmpeg on the `PATH`. Run it after
  a change of the eyes, then commit the films and their `companion-eyes.json`; the landing's guard
  refuses a film whose recorded revision is not its file's.

## 7. Using the companion

### Talking

- **BOOT** (pressed or held): listening on or off. On: the eyes become attentive while the session
  opens, the dot (in the top right corner; at the top of the round screen) turns green once the
  voice is there, and « Listening on » shows. Speak; the voice answers. Off: the dot turns red, the session ends and its exchanges
  reach LIA. **The device has priority**: starting to listen closes whatever Live session your
  account still holds, in the web app, on another device, or one this device lost track of (the
  owner's rule of 2026-12-22; it takes a LIA that runs it). A session that has just ended keeps
  its place while LIA passes its exchanges on to the chat, up to half a minute: the device then
  waits and asks again by itself, a few times (« Finishing the last one… », or « Hold on… » on
  a LIA that does not say why it is busy); BOOT pressed meanwhile gives the attempt up. Only a
  phone call under way keeps the device out for longer: it says so at once (« LIA is on the
  phone »).
- **A double tap on the screen** does what BOOT does, when the screen had been left alone for two
  seconds (`INPUTS_KNOCK_CALM_MS`): it opens the conversation, and closes it, whatever it was
  doing (opening, listening, the voice speaking). A double tap in the middle of play stays play;
  two quick taps that begin a game are a call like any other: a conversation opened that way is
  closed by BOOT or another double tap, and one nobody speaks in ends by itself after five
  minutes.
- **Interrupting**: a finger on the eyes while the voice speaks cuts it short, as it lands and
  whatever the gesture. The microphone is shut while the voice speaks (half duplex: the device
  does not hear itself), so a word said over the voice is not heard. The status card is not the
  eyes: its volume and microphone are set while the voice speaks.
- **At rest**: the hour and the date stand in the middle of the top (« 14:24  23 déc. », the
  date written in the device's language), beside the dot; on the round screen, where the dot is
  there, the hour is on its left and the date on its right. They move with the dot every minute.
  None while the device does not know the time yet, nor during the night hours.
- **On a Wi-Fi too weak to listen**, the red dot blinks, and BOOT or a double tap opens nothing:
  « Weak Wi-Fi » shows instead. A dot that does not blink may be late: at each press the device
  asks the network again before LIA, a fraction of a second on a good one, some seconds
  (« Hold on… ») on one that has just failed. Bring the device closer to the access point: the dot
  stops blinking within a minute, or within seconds of another press. How much is enough depends on
  the account's voice: a Fish Audio agent asks far less of the network than the others (« What
  the notices mean », below). After another voice is chosen in LIA, press twice: the second press
  asks LIA which one it is.
- **While listening**: how long the session has listened takes the hour's place beside the dot,
  and under it what the session has cost so far and the ceiling (« €0.0450 / €2.00 », written in
  the device's language), when the model's tariff is known; a provider that bills itself shows
  its own bill once at the end (« Cost: … »).
- **The session ends by itself** after a long silence (`LISTEN_IDLE_TIMEOUT_MS`), at its cap
  (« Time is up »: a bounded session's, or a rolling one LIA could not extend in time, as the web
  app ends it), at the spend ceiling (« Budget reached »), when the provider
  ends it, or when LIA no longer knows it because another Live session of the account replaced it
  or the session was ended from the web app (« Taken over elsewhere »). LIA cannot tell the device
  at once: it learns it at its next exchange with LIA (each exchange said, a lookup, an extension),
  or the session ends after `LISTEN_IDLE_TIMEOUT_MS` of silence.

### The eyes

They live on their own: blinks, glances, breathing, idle scenes, sleep at night hours. In a
conversation they hold their breath (since 2026-12-22): the face stays still between two beats,
and what moves there (a glance, a blink, a nod, the voice) is what means something.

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

**Left alone, they put on little scenes**, a few a minute (`EYES_IDLE_SCENE_*`), sometimes two in
a row. Some are plain (a yawn, a stretch, a fly to follow); six are a cartoon's, with its humour
(since 2026-12-25):

| Scene | What it plays |
|---|---|
| **Tennis** | A rally followed from the net, faster and faster, until the eyes no longer know which way they point |
| **The periscope** | They go under; one alone comes up over the edge, looks to each side, sees you, and is gone |
| **All innocence** | A bad thought, narrow-eyed; caught at it, two pinpoints; then it looks elsewhere and whistles |
| **Counting sheep** | They hop across with each one; at the fourth the eyes stay shut |
| **Melting** | Bored, then more, until the eyes run down into two pools at the low edge; then back in one piece, all attention |
| **The ghost** (seldom) | It dies, its soul rises and thins away; then a peek over the edge, to see who is crying |

A face at peace has some twenty of them, and one visit seldom shows the same one twice: a scene
just played stays away from the next few (`EYES_SCENE_HELD_BACK`), then comes back little by
little (`EYES_SCENE_MEMORY`). Most are met about every second time you come by. The mood then does
its casting: a curious face goes to see what is round the back, a tired one counts sheep and
melts, a glad one bounces.

They never cover what else is on the screen: the listening dot, the hour and the date, the clock
of a session and a notice each keep a band the eyes stay out of, even turned upside down. A notice that comes
while they hide under the screen brings them back up, gliding; while one is there, they do not
hide under it.

They react, and the same gesture is not always answered the same way:

| Gesture | Reaction |
|---|---|
| A finger on the screen | The gaze follows it; a sulking face looks the other way |
| A tap on an eye | That eye spreads under the finger and winks; repeated taps annoy, then anger, and leave the eyes sour for a few minutes: a poke then gets a look askance, until three slow strokes make up for it |
| A tap between the eyes / elsewhere | Surprise / a glance (sour: a look askance) |
| A double tap on a screen left alone for two seconds | As BOOT: the conversation opens, or closes (« Talking », above) |
| A double tap on a screen touched in the last two seconds (in the middle of play) | A laugh or a happy hop (sour: the eyes roll); in a conversation, « go on » like any touch |
| A finger held still | Love (sour: they let themselves be soothed first, the hearts come once they have come round) |
| ... and kept there some four seconds | A glad face shuts its eyes on a smile and purrs; a sour one, soothed, gives its hearts now |
| A slow stroke | Pleasure; several, love |
| A flick (a straight swipe, brief or fast) | The eyes are knocked the way the finger went, and shake it off; at the second a glad face may see **stars**, three of them going round; a sour face is not amused; flick after flick annoys, then angers |
| A scrub back and forth that turns back often (four times, more than one and a half a second, however fast) | A tickle: a laugh or a happy hop (sour: the eyes roll). A slow rub, a turn back a second, stays a caress; a finger trembling where it landed is a finger held still |
| A finger that lifts | The gaze stays where it was for a moment before going back to its own looks |
| Any touch during a conversation | LIA's voice is cut short as the finger lands, your way to take the turn; a blink and a nod, « go on »: no gag then |
| Drawing a circle, shaking, spinning the device | Dizzy |
| Shaken again within a few seconds (`EYES_TAP_MEMORY_MS`), and as long as it goes on | It plays dead: crosses for eyes and not a move for two seconds, then one eye opens to see whether you are looking; or it gives up the ghost. Never in a conversation |
| Picking the device up | Startled, or **the great start**: pressed flat for a beat, then both eyes out of their skin, held, shivering (never in a conversation) |
| A fall | Panic; once it lies still again, a look at itself and a long breath of relief, or the damage: it plays dead, sees stars or gives up the ghost (never the same twice running; in a conversation, the breath) |
| Kept upside down a few seconds | A glad face laughs, any other rolls its eyes; once a stay |
| Laid face down | Sleep, until turned back |
| Turned on a side or upside down | The eyes fall to the low edge, flatten against it as they land, and stay there while it stays turned (upside down: under the dot's band, never over it; and only once the top edge is well the low one, some 20 degrees under the other: lying on a desk that leans a little that way is not upside down) |
| Tilted or pushed; laid flat | The eyes roll like two marbles, across the screen: along their shelf when it stands, to the low side of the tray it makes when it lies flat. They keep their height (since 2026-12-22): taken in hand from the desk, lifted, or tilted towards you, they stay where they are |
| Asleep (night hours) | A touch, a move or a button wakes them for a moment; then a yawn, and they go back to sleep |

**They get to know you.** The device counts the days on which you came to it (a touch, a button,
picking it up), and nothing else: no hour, no word, nothing of what was done. From that count:

| What happens | What the eyes do |
|---|---|
| Your first visit of a day | A hello: « oh! », a glad hop, a wink. Sleeping eyes wake first, and greet you once awake. A sour face gives a look askance instead: it has not forgotten |
| Back after a few days (`BOND_REUNION_DAYS`) | A reunion: wide eyes, a bounce of joy, hearts; or **the wolf**: eyes that leap at you, hearts pounding, then it catches itself and whistles, looking elsewhere |
| ... after a week or so (`BOND_MISSED_FULL_DAYS`), when it knows you well | A huff first: it looks away, checks that you are still there, looks away again, and gives in, glad after all |
| Day after day | The face at rest grows warmer: content at the least kindness, and it stays so. It knows you fully in a few weeks (`BOND_DAYS_TO_KNOW`) |
| You stay away | A day is nothing. Beyond, it cools, the more the better it knows you: it sighs and sulks now and then |
| From a few days on | Scenes kept for someone it knows: it **shows off** (a wink, the other, a bow) and, later, gives a **fond look** (a long look and the slow blink a cat keeps for who it trusts) |
| Once a day at most, by chance, while you are about (`BOND_SURPRISE_*`) | A surprise: hearts out of nowhere from a glad face, or the wolf; a trick from any other |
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

- **PWR, pressed**: the card replaces the face for a few seconds, on its first page: Wi-Fi (the
  network joined, « searching… » or « not set up »), LIA (« reachable », « unreachable »,
  « address refused », « not set up »), last session, power, version. What is not known yet
  reads « — ». A finger on the card keeps it there; it leaves a few seconds after the finger
  does. On the round screen each row keeps within the disc, and a value too long for its row (a
  long network name) is cut there, never a label.
- **PWR, pressed again** while that page is there: the second page, three bars, the **volume**,
  the **microphone** and the **light** of the screen. The screen goes dark for an instant while
  the page turns; two dots at the bottom say which page is shown. A bar is not aimed at: put a
  finger down and slide it sideways, the bar nearest where it landed moves, to the right for
  more, to the left for less, the width of the bar being its whole range. All three are kept
  across restarts.
- **PWR, pressed a third time**: the face again, at once. The round then starts over: page of
  the state, page of the bars, face. Left alone, the card leaves by itself from either page.
- **The light** goes from its lowest (`DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT`) to your ceiling
  (`COMPANION_BRIGHTNESS_CEILING_PERCENT`, section 3), and the screen follows the finger while
  it slides. What the bar sets is the light while the companion listens; at rest
  and asleep the screen is dimmer by the same share as before, so the card, shown at rest's
  light, is what the face at rest will look like.
- **Power** reads « mains » without a battery; with one, what it does and its charge:
  « charging 80 % », « charged 100 % », on USB with the charge stopped « mains 80 % », on the
  battery alone « battery 80 % ».
- **Last session** says how the last press of BOOT that opened ended since the device started,
  and how long the voice was there: « 2:07 — Connection lost », or « Key refused » for a session
  refused before any voice; « — » before any.
- **PWR, held** (`INPUTS_BUTTON_PWR_LONG_MS`): the device turns off (« Power », below).

### Power

- **On USB** it runs from the cable and charges the battery plugged in, if any: at half its
  capacity (`COMPANION_BATTERY_MAH`), to 4.2 V, guarded by the board's thermistor with the JEITA
  profile at the power manager's default thresholds: no charge under about 0 °C or over about
  55 °C, half the current under about 10 °C, 4.1 V over about 45 °C. The serial log says at start
  what it found (`pmu: sensor on TS: … mV, … C: it guards the charge (JEITA on)`) and how it set
  the charge (`pmu: rails …, charge … mA to 4.2 V, cut at … mV, key on … ms, cut … ms`), then the
  cell's state each minute (`main: battery: N %, N mV, charging, N C`: charging, charged, on
  mains or discharging).
- **Turning it off**: PWR held `INPUTS_BUTTON_PWR_LONG_MS`. « Turning off… », a goodbye; a
  conversation under way is ended at LIA first, the bond's facts are written, the panel fades to
  dark, and once the finger leaves PWR the power manager cuts everything (its datasheet gives
  about 40 µA drawn from the cell then). A finger left on PWR meets the power manager's own cut
  (`BATTERY_POWER_CUT_PRESS_MS`), the one that works even when the firmware does not answer.
- **Turning it on**: PWR held `BATTERY_POWER_ON_PRESS_MS`, or the USB cable plugged in. A press
  that started before the device did is not read as a press of its own. A picture shows for a
  couple of seconds, cut round on the round screen, square on the 1.8, as bright as the face at
  rest; then the eyes open. The device joins the network meanwhile: it is ready no later. There
  is none when the device restarts on its own for its upkeep, nor in safe mode.
- **On the battery**: « Battery low » once, at the gauge's `BATTERY_LOW_PERCENT` (again after it
  climbed back over `BATTERY_REARM_PERCENT`, or was charged); the device turns itself off
  cleanly once the cell stays at or under `BATTERY_EMPTY_MV` for `BATTERY_EMPTY_READINGS`
  readings, before the power manager's own cut at `BATTERY_CUTOFF_MV`. The USB cable charges it
  again.
- **How long a cell lasts**: nine hours and a quarter, on the 1.75C and a cell said to hold
  450 mAh, from full to its turning itself off, the eyes asleep nearly all that time and no
  conversation (the night of 2026-12-25; COMPANION_QUALITY.md, R42); awake and in a
  conversation it is still to be measured. The device sleeps with its eyes: on the battery,
  while they are closed and no conversation runs, its processor sleeps between two things to
  do; before it did, the same cell lasted six hours (R40). Nothing shows of it: a touch, a move
  or a button wakes the eyes as before; it never sleeps plugged in. The percentage does not
  fall evenly: that night « battery low » left two hours of sleep. The device keeps what is
  needed to measure: on the battery it notes its charge now and then (when it is unplugged or
  plugged in, when a conversation starts or ends, when the eyes fall asleep or wake, every
  `BATTERY_JOURNAL_PERIOD_MS`, and as it turns off), in a journal of its last
  `BATTERY_JOURNAL_LINES` lines. To read it, plug the device in and replay its boot
  (`serial_capture.py … --reset`, section 6): each kept line is said as
  `battery: journal: run;seconds;hhmm;percent;mv;doing;light;supply;slept`, the oldest first (the
  start's number, the seconds since that start, the time of day, the gauge, the cell's voltage,
  `r` at rest, `s` asleep, `t` in a conversation, `o` turning off, the screen's level, `b` on the
  battery or `u` plugged in, and the percent of the time since the line before that the processor
  slept). Nothing is noted while it is plugged in, and nothing leaves the
  device. Unplugging the USB cable of a device without a battery is still how it turns off.

### What the notices mean

| Notice | Meaning |
|---|---|
| Listening on / off | The session opened / ended |
| Starting up… | The device is starting: shown until the network and LIA answer (`APP_START_NOTICE_MAX_MS` at most), and again if BOOT is pressed meanwhile |
| Turning off… | PWR held, or the battery at its end: the device turns off (« Power », above) |
| Battery low | The battery's gauge reached `BATTERY_LOW_PERCENT`: time for the USB cable. Out of a conversation the eyes play it too: a tragedian's death, the light going like a bulb's, then one eye open to see whether the cable is coming. Asleep, they keep it for whoever wakes them. The words are the warning; the play is only that |
| Hold on… | The session is opening: said again every few seconds until the dot turns green or a refusal speaks. Also while the device asks again, by itself, a LIA that answered « busy »; and in a conversation, while the network carries nothing any more (`VOICE_WS_SLOW_MS`): what you said meanwhile is kept, up to some seconds, and leaves when it comes back; after `VOICE_WS_STALL_MS` the conversation ends on « Connection lost » |
| Finishing the last one… | LIA is still closing the session that just ended (its exchanges are being passed on to the chat): the device asks again by itself, there is nothing to do |
| Connection lost | The network or the provider's connection failed: press again to open another conversation. The voices that speak over a WebSocket (Fish Audio's Realtime, ElevenLabs, Gemini Live) ask ten to sixteen times more of the network than a Fish Audio agent: on a Wi-Fi that loses much of what it carries, part of what you say may not reach them where the agent still hears you. How each conversation ended is written in LIA's log, with the Wi-Fi's level and what the network took too late |
| Weak Wi-Fi | The network carries less than the account's voice asks, or there is none: nothing was opened (« On a Wi-Fi too weak to listen », above). The serial log says what it carries (`net: wifi: network … KB/s`), and LIA's log has it at each conversation's end |
| LIA is on the phone | A phone call of the account is under way, or LIA still counts one that has just ended: press again once it is over |
| LIA unreachable | LIA did not answer (network, address, LIA down) |
| Key refused | The key is wrong or revoked, or LIA's external access or its capability is switched off |
| Already talking | Said once the device has asked again by itself, in vain, for half a minute: LIA is at its capacity. A Live session open elsewhere no longer answers this once LIA runs the rule of 2026-12-22: starting to listen on the device closes it (the device has priority); on a LIA of before, end that session in the web app (a session LIA opened whose answer the device never received is one of them) |
| Too many tries | A rate limit of LIA (on the key, or on new voice credentials): wait a little |
| Voice agent not ready | The provider's agent is not published or has pending changes, the voice named is not one the provider offers, the provider refused the model, or the model has no tariff in LIA |
| Voice not connected | No active Live connector in LIA |
| Model not supported | The account's Live model runs on no wire this device speaks |
| Voice unavailable | The device's own sound did not start (the serial log says why at boot), or its microphone did not start for a session, which is then ended rather than left open without hearing |
| Refused by LIA | Another refusal of the door (the serial log names its code) |
| Time is up / Budget reached / Taken over elsewhere | See « The session ends by itself »; « Budget reached » also answers LIA's own spend ceilings |
| Safe mode | Crashes in a row right after starting (`SYS_EARLY_CRASHES_FOR_SAFE_MODE`): the eyes live, network and voice stay off until the person restarts the device (turned off and on again with PWR, or unplugged when it has no battery), which tries the normal mode again (section 9) |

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
a few pixels, the dot, the hour and the clock move every minute, the brightness drops at rest and
at night (at rest it moves a few points with the mood, `DISPLAY_BRIGHTNESS_MOOD_SWING_PERCENT`),
and `COMPANION_BRIGHTNESS_CEILING_PERCENT` caps it, whatever the status card's light bar is set
to. The picture of a start is the one still image it shows: a couple of seconds, no more.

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
  open or another device is connected to it. Close by, it is often the strongest network in reach:
  set beside your own, it is the one joined while it is shared, and the conversations go through
  the phone's plan.
- **The 1.75C hears the Wi-Fi much weaker** (measured 2026-12-21, same room, same network: -77 to
  -88 dBm in its aluminium case, where the 1.8 reads -61 to -70). It joins, slower: of 114 starts
  read to 2026-12-25, two in three joined at the first try, some eleven seconds after the start;
  the others took up to five minutes and a half, a good part of it the growing wait between two
  tries (`NET_WIFI_RETRY_BASE_MS`, doubling), where the 1.8 joined at once in all of its ten. A
  network at the edge of the 1.8's reach may be out of the 1.75C's.
- **A very old access point** (802.11b alone) is joined some twenty-five seconds after the
  others: the device does without that standard's rates, and tries them on one that keeps
  refusing it.

## 9. Troubleshooting

| Symptom | What to check |
|---|---|
| The screen stays black | The USB cable carries data and power; the serial log's `board:` lines say which board was recognised (`signature:` lists the chips that answered, `model=` the board) and which part answered. « board not recognised »: none of the known boards' chips answered as expected, and nothing but the I2C bus was driven |
| « LIA unreachable » | `LIA_API_BASE_URL`, the network on the status card; LIA's `/config` from a browser |
| The red dot blinks, « Weak Wi-Fi » | Closer to the access point, does it stop? The 1.75C hears a network far weaker than the 1.8 (section 8). At a place where it usually listens well, wait a few seconds: a network that failed for a moment comes back by itself; if it does not, turn the device off and on (« Power », section 7). A lighter voice, chosen in LIA, may hold where this one does not |
| « Key refused » | The key in `user_config.h` is the Audio Direct one, not revoked |
| « Key refused » right after a LIA change | The three operator switches and the two capabilities (section 4) |
| « Voice unavailable » | The serial log at boot: the board's sound or the voice link did not start |
| The device reboots in a loop | After `SYS_EARLY_CRASHES_FOR_SAFE_MODE` early crashes it settles in safe mode; read `main: last crash:` in the serial log and decode it (COMPANION_QUALITY.md § 4) |
| The device restarted at night, or the card's last session reads « — » in the morning | The night's maintenance restart (section 7); a restart for memory more than once a day is worth a look (COMPANION_QUALITY.md, R4 and R10) |
| A session stays open in LIA after a crash | The device ends it itself at its next start, once its network and LIA answer; the web app's Live screen ends it at once |
| PWR does not turn it on | Hold it `BATTERY_POWER_ON_PRESS_MS`; a cell the device turned off as empty needs the USB cable first |
| It turned off by itself | On the battery, « Turning off… » first: the cell was at its end (`battery empty` in the serial log); the USB cable charges it and turns it on. Without that notice: the power manager's own cut (PWR held `BATTERY_POWER_CUT_PRESS_MS`, or the cell under `BATTERY_CUTOFF_MV`) |
| The battery does not charge | The card's power line (« charging »), and at start `pmu: sensor on TS`: a temperature outside the charge's window pauses it until it is back inside; `COMPANION_BATTERY_MAH` sets the current |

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
