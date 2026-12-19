# The companion's eyes: a character, not a catalogue — design

- Date: 2026-12-18
- Status: approved by the owner on 2026-12-18 (analysis, then its cold revision; decisions 1 to 5
  of section 4 are his).
- Extends: the companion design ([2026-12-15](2026-12-15-companion-device-live-direct-design.md),
  § 6.5 « the eyes ») and its firmware plan
  ([2026-12-15](../plans/2026-12-15-companion-firmware-plan.md)).
- Plan: [2026-12-18-companion-living-eyes-plan.md](../plans/2026-12-18-companion-living-eyes-plan.md).
- Constraints (owner): the style stays (white eyes on black, squares and rectangles more or less
  rounded); « exaggerated but right », nothing subtle reads on this screen; a face that speaks
  looks at the person; never a still image on the panel; nothing is flashed without his go; every
  cost added to the drawing is measured on the device in its worst state first.

## 1. Intent

The eyes are LIA's only body on the device. The owner wants them more alive, expressive and
organic: coherent over time, reacting at once and in proportion, living on their own at rest,
funny (irony and dark humour welcome), using the whole screen, answering every sensor, so that
the person grows attached. The one limit is the device's resources, above all while the person
speaks.

What makes a face read as a being is not more animations. It is a mood that explains what it
does, a memory of what just happened, and acting that obeys the same physical rules everywhere.

## 2. Facts the design rests on (read in the code and measured, 2026-12-18)

**The engine today** (`devices/companion/components/eyes_core`): three layers (a reaction, the
conversation state, life at rest), 19 expressions, 28 scenes and 6 state loops, exact springs.
What it lacks:

- No mood. The resting face is always `NEUTRAL`; one of 11 scenes is drawn uniformly every
  12 to 30 s and replayed identically; an event plays one fixed scene; the only memory is three
  counters over four seconds.
- The door of LIA names seven families of lookup and how each ended; the device tells three
  families apart and drops the outcome (`companion_app/src/eye_mapping.c`, `on_tool`).
- Sound levels reach the eyes ten times a second (`COMPANION_APP_TICK_MS`).
- In a session a tap or a held finger cuts the voice AND plays its gag (hearts for 3.5 s).
- Two limits are choices, held by tests, that this design overturns on purpose: the gaze's
  stretch is capped at 12 % (« too little to be seen as a deformation ») and one eye is at most
  4 px ahead of the other (`tests/host/test_director.c`). The owner judges the new ones in the
  simulator.

**What the drawing costs** (serial logs of 2026-12-17, builds `5930172d` and `3638740c`):

| State | `render`, share of core 1 |
|---|---|
| Asleep | 9 % |
| Awake at rest | 20-25 % |
| A WebSocket session (Gemini, Realtime, ElevenLabs) | 30-41 % |
| A LiveKit session (Fish Audio agent) | 30-37 %, beside the Opus encoder's 20-40 % |

- The fall to 30 frames a second happened on the LiveKit wire only (265 to 295 frames a minute).
- 86 to 98 % of the frames send both eyes whole (up to 3.2 MB/s), because breathing and the voice
  move them a quarter of a pixel a frame.
- One transfer to the panel costs about 140 µs of computing: `draw_bitmap` is five polling SPI
  transactions and one queued (`esp_lcd_panel_io_spi.c`), five to six transfers a frame.

**What a bench showed** (the real engine replayed on eight scenarios, every policy checked pixel
by pixel against a full render):

| Policy | Drawing work | Transfers |
|---|---|---|
| Present when the screen is 0.5 px from the pose, or after 100 ms | −30 to −44 % (−21 % while LIA speaks) | −16 to −34 % |
| The same at 0.75 px | −34 to −56 % | −29 to −52 % |
| Send only the ring that changed | −10 to −13 % | +18 to +45 %: refused |
| A coarser render grid (0.5 px) | −15 to −33 %, on every motion: refused | — |
| Spring coefficients worked out once a frame | update −20 to −45 %, the same film | — |

## 3. Decisions

1. **One chain, tables at each step.** What is sensed becomes a stimulus; a table says what each
   stimulus does to the mood and which reactions it may play; the mood and the context choose;
   one acting layer shapes every motion; one rule presents it. A sensor more is columns, a
   behaviour more is rows, a board without a sensor reads zeros.
2. **The mood speaks the web face's vocabulary.** `pleasure`, `arousal`, `dominance` (−1 to 1),
   `curiosity`, `engagement` (0 to 1), as `ActingContext` in
   `apps/web/src/components/eyes/rig/direction.ts`, which the owner validated (ADR-294). Each
   decays toward a baseline of its own; the hour moves the baseline of `arousal`. LIA's psyche
   can feed it later without a translation.
3. **A stimulus wears off.** Every kind of event has a memory of its own: repeated, it moves the
   mood less and climbs its ladder of reactions (a wink, then annoyance, then anger). The three
   special counters become one mechanism.
4. **The context decides what a gesture means.** In a session a touch means « I want to speak »:
   a short yielding beat, never a gag. At rest the same touch plays.
5. **Rest has phrases and silences.** A scene is cast by the mood (weights, never a uniform
   draw), never one of the last three, sometimes followed by a second beat; every performance is
   paced and sized anew.
6. **A conversation state keeps its face.** The mood colours rest and reactions; it never changes
   the pose that tells what LIA is doing. The seven families each have their attitude; a lookup
   that ends is marked on evidence only (`succeeded`, `prepared`, `failed`), nothing for
   `cancelled`, `waiting` or `unknown`; when LIA stops speaking the face hands the turn over.
7. **Acting is pose arithmetic, never more pixels.** Anticipation before a self-paced look, an
   arc on its way, a stretch one can see at constant area, a squash where an eye lands or is
   poked, the eye on the way leading the other, lids that trail, a pop after a blink, depth (eyes
   that come closer grow and part).
8. **What is on screen is never more than a bound away from the pose.** A change is presented
   when it reaches `DISPLAY_PRESENT_THRESHOLD_PX` or has waited `DISPLAY_PRESENT_HOLD_MAX_MS`;
   fast motion therefore goes out at every frame. Short of time the threshold rises before the
   frame rate falls. A frame that sends another layer over a waiting eye sends the eye too.
9. **A budget is a test.** Each state has a ceiling of presented frames, bytes and transfers a
   second, measured, that may only go down for the states of a conversation. Costly ornaments
   (shapes) never play while the person or LIA speaks.
10. **Overlays declare their place.** The display tells the face which rectangles a notice or the
    clock occupies; the pair of eyes keeps out of them (text is composited « the lighter wins »:
    an eye would erase it).
11. **A joke never looks like a state.** The faces of an error, a lost connection or a spent
    budget are no reaction's.
12. **The microphone has one owner and two modes.** Out of a session it may measure how loud the
    room is (the owner: the red dot promises that no conversation is under way, nothing more).
    Opening the record path powers the speaker's amplifier and an open device is not opened
    again (`es8311_enable`, `esp_codec_dev_open`): the ambient mode closes fully before a
    session opens. A sound another sense explains (a touch, a knock) is not a sound. Shipped
    behind `APP_AMBIENT_SOUND_ENABLED`, off until proven on the device. **Withdrawn on
    2026-12-18 evening** (decision 1 below, reversed): built, never switched on, then not
    wanted by the owner (« it brings nothing interesting »); its code is removed, a copy kept
    outside the repository. The microphone is the conversation's alone.
13. **The mood outlives a restart.** A few bytes with a mark and a version, in the memory kept
    across restarts and, at most once an hour, in flash; an unknown hour claims nothing.
14. **No model call, no token, nothing in LIA.** No register of LIA is written; the logs carry
    counts.

## 4. The owner's decisions (2026-12-18)

1. Ambient sound out of a session: yes. Reversed the same evening, once it was built: not wanted
   (decision 12).
2. A lasting memory of the bond: yes.
3. LIA's psyche and weather on the device (a route by key): later; the seam is decision 2.
4. A free, silent measurement flash: yes, when he plugs the device in.
5. Tone: irony and dark humour are welcome.

The same day, after his tests on the device (each recorded in the plan's Journal and in
[COMPANION_QUALITY.md](../../technical/COMPANION_QUALITY.md)):

6. A double tap on a screen left alone opens the conversation, as BOOT does; never closes it
   (R21).
7. Any finger landing on the eyes cuts LIA's voice in a conversation; the status card's volume
   is set by sliding anywhere on the card (R24).
8. The face drops to 30 images a second only after a second of shortage, not at the first short
   half-second (R13).
9. Five changes that cost the device nothing, chosen among those proposed: the light that follows
   the mood, three ways of waking, two scenes of rest, playing dead, the tickle counted in turns
   back (R25).
10. Colour comes into the design (section 5 is amended by it), shown first on the simulator's own
    image: the face's ink a bluish white (among white, light grey, bluish and warm white), a
    small white highlight high on the right of each eye (his own idea), and, at his further
    wish, red hearts each with its highlight (R26).

## 5. Not in this design

- A rewrite of the renderer, a second animation engine, volume or shading. (Colour, at first out
  of it too, came in by the owner's choice: section 4, decision 10.)
- Sound effects: the device speaks in a session and nowhere else.
- Being carried or rocked: without a battery the device does not travel (taken up again with it).
- An « expression » tool for the voice model: it would cost tokens at every session while free
  signals lie unused.
- Resolution independence of the eyes' geometry (`config/constants.h` is in this panel's pixels).

## 6. What only the device can prove

| Question | How it is settled |
|---|---|
| The half-pixel bound is invisible | The simulator side by side, then the device |
| The projected cost (a LiveKit session's drawing from about 34 % to about 22 % of core 1) | The silent load probe with the listening face forced, then one session a wire |
| One window a rectangle (`0x3C`), the hot code in internal RAM, block filling | Profiled first; nothing is written before |
| The thresholds of a knock and of a set-down | Traces the owner records (five minutes), then fixtures |
| The voice level's delay against the speaker | By ear, one constant |

## 7. Approaches considered

- **More scenes in the tables.** Fast; it stays a catalogue drawn at random.
- **A tape rig like the web's** (ADR-252). The most expressive to author; a second engine to keep
  in step with the first, in C, on a device.
- **A mood that drives the existing engine** (chosen). The engine is already table-driven and its
  springs exact: the mood modulates what exists, and every new behaviour is a row.
