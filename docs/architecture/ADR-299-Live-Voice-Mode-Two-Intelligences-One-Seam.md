# ADR-299 — The live voice mode: two intelligences, one seam

**Date**: 2026-09-18
**Status**: Accepted
**Amends**: ADR-070 (execution modes: the delegated turn is an ordinary chat turn), ADR-245 (reasoning profiles: a live provider family with its own ladder), ADR-258 (one microphone owner), ADR-263 (the registers: a session is a decision row, a delegated turn its own run), ADR-272 (every euro LIA spends reaches both ceilings: the session's is the sum of its delegated turns), ADR-280 (one switch per capability), ADR-282 / ADR-292 (what LIA learns: a voice-only exchange feeds memory and interests at the session's end), ADR-290 (the phone as a channel: the read-only rule does NOT apply here), ADR-260 (Redis key families), ADR-184 (a bound is published), ADR-185 (a count is exact)

## Context

The owner asked for a second voice: not the push-to-talk of the voice mode
(speech to text, a written turn, text to speech) but a **speech-to-speech
model** that listens and answers in the same breath — Gemini's Live API today,
another provider's tomorrow — on a connector the person configures with their
**own key**, so nothing of the provider's is billed to the instance.

Three decisions were arbitrated before any code:

- **LIA's own spend during a session is counted and shown** at the end of the
  live mode; the provider's tokens are never counted, never shown, and never
  reach the application (the person's key pays them).
- **The live mode is not bridled**: it substitutes the written mode and allows
  everything the chat allows — the phone's read-only rule (ADR-290) is a rule
  about a stranger's line, not about the person at their own screen.
- **The thread reports everything in real time**, and the voice model keeps
  its live intelligence: interruptions, filler speech while it waits, its own
  turn-taking.

The last two pull apart. A voice model that "allows everything" would have to
own tools, HITL, the registers, the spend ledger and the archive — a second
agent engine, outside the graph. The owner's question was exact: « je ne
bypasse pas l'intelligence du LLM live j'espère … MAIS j'aimerais bien que tous
ces échanges soient traités comme une discussion non live ».

Lot 0 measured the provider before the design was frozen
(`apps/api/scripts/live/probe.py`, `task live:probe`; the measurements are in
the spec's § 9). Four of them changed the design: a token's constraint does
**not** lock the system instruction; a used single-use token **cannot**
reconnect; the provider **silently accepts an unknown voice name**; and a raw
browser WebSocket is accepted **only** by the `…Constrained` method with the
token in the `access_token` query.

## Decision

**Two intelligences, one seam.** The voice model owns the conversation —
listening, speaking, interrupting, filling a wait — and delegates every request
for data or action to the chat engine through ONE function, `send_to_lia`,
declared `NON_BLOCKING`. The browser turns that call into an ordinary
`POST /chat/stream` with the person's own cookie: the delegated turn runs in
the graph (pipeline or ReAct, HITL, registers, quotas, archive), draws itself in
the thread as a user bubble and its answer, and the bridge hands the voice a
bounded, flattened answer — or LIA's pending question, which IS the answer.
The voice never holds a tool, a credential or a row of its own.

- **Topology (A1)**: client → provider. The API mints a **single-use
  ephemeral credential** locked to the model and renders the `setup` the
  browser replays verbatim (the constraint does not lock the instruction, so
  the server renders and the client replays — spec A4's fallback). The audio
  never transits the API; the CSP allowlists the provider's WebSocket host
  exactly (`LIVE_PROVIDER_CONNECT_SRC`), and the transport opens the
  `BidiGenerateContentConstrained` method, the only one that accepts a token
  from a page.
- **One session per account, bounded (A5, A6)**: a Redis claim with an owner
  token (`live:session`, USER_RUNTIME) refuses a second session; a global sorted
  set (`live:active`) caps the instance; a mint rate limit bounds the starts.
  The record outlives the session by `LIVE_SESSION_RECORD_GRACE_SECONDS` so a
  session that ran to its cap still closes its books. **Every reconnection
  mints a fresh credential** for the same record (`POST
  /live/sessions/{id}/credential`) and rides the provider's resumption handle;
  a close with no handle ends the session as `provider_closed`, too many
  attempts as `resumption_failed`. **A new start by the same account
  SUPERSEDES the session it holds** (outcome `superseded`: its books are
  closed, its slot freed) rather than answering 409 until the record's TTL —
  a tab that died without closing its books must not lock the person out for
  half an hour; a record superseded during its own mint is refused and never
  counted, and a superseded tab closes itself on its first 404.
- **What the thread shows (A7)**: a delegated turn is a chat turn stamped with
  `live_session_id` and the person's `spoken_text` beside the request the voice
  wrote; a voice-only exchange is archived at `turnComplete` as two visible
  rows (`live_turn`, both roles, bounded), so the next written turn sees what
  was said (the out-of-graph injection the proactive rows already use); the
  session closes on ONE card (`live_session_summary`) carrying the outcome, the
  figures and LIA's spend **aggregated from the delegated turns' own summaries**
  — the meter's vocabulary, never the provider's. **The card's figures are the
  server's, never the client's claim** (ADR-185): the delegations are the
  delegated runs found by the stamp, the voice exchanges a `COUNT(DISTINCT)`
  over the archived rows' `started_at`; the client only says how the session
  ended. The learning pass that follows the card spends under the session's
  run id and is filed in the ledger, not on the card — it runs after the card
  is written, like every turn's own post-response extraction.
- **Registers (A8)**: a session is ONE decision row (route `live_session`,
  `answered` iff the person ended it); each delegated turn is its own run and
  writes its own effects and consultations through the gate. What the voice
  said alone is not a consultation: nothing of the person's was opened.
- **Capability (A9)**: `PlatformCapability.LIVE`, route-enforced, family
  `media`, its own map node; `/config.features.live_enabled` gates the button,
  the settings section and the connector group.
- **The connector (A10)**: category `live`, provider-agnostic on the wire
  (`provider` names the transport); the key is verified by the very listing
  that fills the model select (`POST /live/models/discover`), the voices come
  from the provider's **published** list with its date and source (the provider
  offers no listing and refuses no name, so LIA is the only place a wrong name
  is caught), and the thinking level is offered **only** for a model whose
  ADR-245 profile declares a ladder — and refused off it on the write path.
  The provider judges the model again on every save (a setup + close probe, no
  audio, no token).
- **What the person settles (A10 bis)**: `users.live_preferences` (JSONB,
  full-replace PUT): interruptions, talk mode (automatic / hold to talk), end
  of speech (calm / normal / lively), result delivery (say it right away / at
  the next pause — the provider's `INTERRUPT` / `WHEN_IDLE` scheduling).
- **The surface (A11)**: a band above the thread on the `ActiveCallBanner`
  model — a named region, a status line, folded captions, mute or hold-to-talk,
  Stop (cancels LIA's turn AND ends the session: the one door that kills a
  turn) and End — while the composer says why it is closed. The entry button
  decides its own presence (capability + connector) and is `aria-disabled`,
  never `disabled`, so the click that opens the session never loses its focus.
  The eyes read the session's voice state through `effectiveVoiceState`
  without a new input; the wake-word loop stands aside while a session holds
  the microphone (ADR-258's one-owner rule, extended).
- **What LIA learns (R4)**: at the session's end the voice-only exchanges feed
  the memory extractor and the interest detector under the session's run id,
  fire-and-forget — a delegated turn learns in its own turn.
- **Spend (A5)**: the session creates no accounting of its own. Its card sums
  the `message_token_summary` rows of its delegated runs (found by the stamp),
  and every one of those runs was already bounded by both ceilings (ADR-272).

## Consequences

- A second provider is one transport in `lib/live/transports/`, one
  `LiveProvider` implementation, one CSP host and one reasoning family — the
  session, the bridge, the banner and the registers do not change.
- The delegated turn is the ONLY execution path: nothing of the graph is
  re-implemented outside it, so every rule the chat enforces (HITL, quotas,
  registers, archive, learning) holds by construction in the live mode.
- The provider's tokens are invisible to the application by construction: no
  route receives them, no column stores them, no card shows them.
- Measured on lot 0 and pinned by the probe: the constraint that does not
  lock, the token that does not reconnect, the voice name that is never
  refused, the transport method that accepts a token. Each is a rule in the
  code with its measurement in the comment; the probe replays them.
- **A fixture more forgiving than the real thing proves nothing** (found the
  first time the owner clicked Live on dev): the provider's frames are
  BINARY, a browser hands them as `Blob`, and the transport read text — the
  Python probe reads bytes transparently and the hermetic fake sent text, so
  both were green while every real session stayed on « Connecting… ». The
  transport now asks for `ArrayBuffer`s and decodes them itself, and the fake
  provider sends `Buffer`s: the hermetic journey exercises the real shape.
- Two things this ADR does NOT change: the phone (ADR-290) keeps its read-only
  set — a stranger's line is not the person's screen — and the voice mode's
  push-to-talk keeps its STT/TTS pair; the live mode is a third door beside
  them, not a replacement.

## References

- Spec: `docs/superpowers/specs/2026-09-18-live-llm-connector-design.md`
  (A1–A14, § 9 measured)
- Plan: `docs/superpowers/plans/2026-09-18-live-mode.md`
- Technical: `docs/technical/LIVE_MODE.md`
- Probe: `apps/api/scripts/live/probe.py` (`task live:probe`)

## Amendment 2026-11-07 — the personality governs the voice ([ADR-373](ADR-373-The-Personality-Governs-The-Voice.md))

The mandate's personality line becomes the voice sessions' ONE personality block, with its order of precedence (facts and acts first, the personality over every other word and the delivery), and the frame loses its own tone (« keep small talk brief and warm »). A session's expression wire is decided at its start by the provider and frozen on the record.

## Amendment 2026-12-04 — a model that sees: the person's camera

Owner request, 2026-12-04: let a live session take a video input — the webcam on a desktop,
the camera of a phone in the web app and in the Android and iOS shells. The voice model keeps
the conversation (decision above); it may now SEE what the person shows it, the way it hears
what they say. Nothing else changes: the camera is a second input of the same session, on the
person's own key, never a tool, a credential or a record.

- **A capability of the MODEL, declared** (`LiveModelCapabilities.video_input`): a Gemini live
  model reads images sent as `realtimeInput.video`, one a second at most (live guide « Sending
  video », read 2026-12-04). The three families LIA's capability table describes declare it
  (3.8 Live, 3.8 Live Extended Thinking, 2.5 Flash native audio); a model the table does not
  describe keeps the conservative row and sees nothing — describing one is a row of that table
  and a price. GPT-Live, ElevenLabs and Fish Audio declare none: their wires carry no image.
- **Offered where three facts hold, decided once at the start** (`domains/live/video.py`): the
  deployment allows it (`LIVE_VIDEO_ENABLED`), the model sees, and the session's tariff PRICES
  an image. The vendor bills images at a rate of their own (1.00 USD per 1M tokens on the 3.8
  live tier, 3.00 on 2.5 native audio, read 2026-12-04), so the tariff row gained
  `video_input_unit_price` through the whole pricing chain (admin form, workbook, cache,
  `LiveRates`; migration `c63f9e1ad2b8`, which writes a rate only for a model the provider says
  sees and never over a typed one, the reference seed held equal to it by
  `test_live_video_pricing_migration_guard.py`). A frame the meter could not price would leave
  the person's spend ceiling unenforceable: the rule that already keeps a model with no audio
  pair out of the live mode (ADR-185, ADR-300 wave 3). The policy travels in the start's answer
  (`LiveVideoInput`: interval, longest edge, JPEG quality, resolution), every bound a setting.
- **The person turns it on, and nothing before** (`lib/live/session-camera.ts`, its one owner):
  off at every start; on at their press, only while the session is live; released at their
  press, at the standby (no socket, nothing billed: the camera goes with it), when the page is
  hidden, and at the end. A start that lands after a change of mind is released at once; one
  still OPENING when the page hides is let land, because the system's permission sheet can hide
  the page meanwhile (measured for the microphone on iOS), and a page that stays hidden puts the
  session to sleep past its grace, the camera with it. When the PROVIDER closes a connection
  the session resumes, the camera is released too and the person told (`interrupt()`): the
  resumed connection gets no image, so an image the provider refuses can never close it again
  and again. A refusal is told once, by its kind: the person said no, no camera opened, or the
  connection was lost.
- **Still images, never a track** (`lib/live/camera-capture.ts`): a JPEG at the published
  interval, its longest edge bounded, one encode at a time (a slow device skips a frame). The
  resolution travels WITH each image (`realtimeInput.mediaResolution`, the MediaResolution
  MESSAGE `{level}` — see the production correction below), so a session whose camera never
  turns on keeps its setup unchanged: `enableAffectiveDialog` taught that a setup field the
  provider refuses closes the whole session.
- **Counted apart, priced at its rate** (`lib/live/meter.ts`): the provider's `VIDEO` and
  `IMAGE` prompt tokens are image tokens, never text; image tokens with no image rate make the
  cost read unavailable, never a figure that prices them as text.
- **Seen by the person**: while on, the banner shows the preview (mirrored when the camera
  that OPENED faces the person, the browser's word over the side asked) and a witness (« LIA
  sees your camera »). The other camera is one press away where the device has two and says
  which way the open one faces (a phone's front and back); a desktop's webcams say nothing, so
  asking for « the other side » could reopen the same one: their choice stays the browser's.
- **The shells**: Android declares `CAMERA` (Capacitor grants a WebView's video capture only
  then), the hardware not required; the iOS camera sentence names both uses.

### What it costs, on purpose

- **Android asks once more**: until this amendment the shell left `CAMERA` undeclared, so a file
  input's photo went to the camera app with no prompt. Declared, Android refuses that intent to
  an app that does not hold the permission: the first photo now asks for it too.
- The shells reach the stores only with their next release; nothing of the camera was proven on
  a device.

### Measured (2026-12-04, no provider contacted, nothing paid)

- In Chromium on its fake camera (`apps/web/e2e/smoke/chat-live-session.spec.ts`): offered where
  the start published the policy, off until pressed, JPEG images sent with the detail asked,
  preview and witness shown, no horizontal scroll at 390 px, axe clean, the camera's track ENDED
  once the session sleeps.
- On PostgreSQL: the image rate crosses the workbook, and an emptied cell clears it
  (`apps/api/tests/integration/domains/llm/test_pricing_import_service.py`).

### Production correction (2026-12-04, the evening of the first release)

- **What happened**: the owner turned the camera on in a Gemini session on a phone; the
  session broke off and reconnected without end, then ended (`resumption_failed`), and a new
  start was refused for a minute. Prometheus: eleven credentials minted for that session in
  forty seconds, the twelfth refused by the per-account limit (`LIVE_MINT_RATE_LIMIT_*`). The
  limit was the symptom; the API's log could not say the cause, because the resumption path
  dropped the provider's close word (« reconnect failed » alone).
- **The cause, measured** on the browser's own path (LIA's mint, its setup, the constrained
  v1beta socket) with the owner's key, owner-approved, a few cents: the bare enum
  `"mediaResolution": "MEDIA_RESOLUTION_MEDIUM"` closes the socket at the first image — 1007
  « Invalid value at 'realtime_input.media_resolution' (…v1beta.MediaResolution) ». The field
  exists (the reference lists it) but it is a MESSAGE whose one member is `level`: the first
  release had checked the field, not the shape of its value, and the browser tests stood in
  for the provider. The same image without the field, or with `{"level": …}`, keeps the
  session open; a 108 kB image too.
- **Fixed**: the frame carries `{"level": …}`; a provider close that the session resumes
  releases the camera and says so (no image follows a reconnection); the end carries the
  provider's last close word (`reconnect failed after close 1007: …`).
- **Measured on the way** (gemini-3.8-live, the image tokens of the usage report): 266 at
  `low` and `medium` alike, 540 at `high`, the same at 640×480 and 768×576. The guide's 70 and
  280, which this amendment first quoted, do not hold for the Live API: at one image a second
  `medium` costs ~0.96 M image tokens an hour.

### Stated limits

- Proven against the provider only by the correction above (one model, gemini-3.8-live, one
  image per session); a long camera session on a phone is not. `high` reads small text at about
  twice the image tokens of `medium`, an operator's choice (`LIVE_VIDEO_RESOLUTION`).
- The images reach the voice model only: a delegated turn receives the request the voice model
  writes, never a picture.
- Theatre sessions offer no camera: their start publishes no policy.
- A session past the vendor's audio-and-video default (2 minutes) relies on the context
  compression and the resumption every LIA session already asks for.

## Amendment 2026-12-18 — a camera carried as a track, billed by the minute

Owner request, 2026-12-18: add `gpt-live-1.2` to the reference seed and to the GPT-Live
connector — « je crois que comme Gemini il supporte cette fois la vidéo pendant le duplex ». Read
the same day on OpenAI's pages (the model page, the pricing page, the WebRTC and the
latency-and-cost guides): audio, text and video in; « Send microphone audio and video over the
same WebRTC connection. The caller can turn the camera on and off during the conversation »;
0.05 USD per active minute, 0.07 « while sharing video » — « The extra $0.02 applies only while
the caller shares video ». Two choices of the amendment above did not hold for it, and change.

- **The rate follows the tariff's unit.** The image rate was token-billed only, « a camera's
  frames are counted in tokens ». GPT-Live-1.2 bills the camera by the minute it is shared, so
  `video_input_unit_price` now means what its row's unit says: per 1M image tokens, or per minute
  (hour) of shared video. The column's comment says so (migration `def90e92e5b5`, which also
  carries the model and its 0.02 rate to upgraded instances), and the admin form offers the cell
  on every unit, labelled in that unit. What replaces the refusal: a rate is never INHERITED
  across a change of unit (`VideoRateMergeError`), the same number being another price there —
  an update that switches the unit restates the rate or clears it.
- **A WebRTC wire carries a track, never images.** Where the session may offer the camera, the
  GPT-Live transport negotiates a send-only video transceiver in the offer it already sends
  (« without opening the camera », the vendor's order: transceiver, events channel, offer) and
  puts the camera's own track on its sender, then takes it back, by `replaceTrack` — never a new
  offer, so ADR-300's single-use offer exchange stands. The transceiver's `currentDirection`
  after the answer says whether the provider took it: a connection that took none offers no
  camera. On that wire the capture encodes nothing (`camera-capture.ts` with no `onFrame`): the
  policy's pace and edge bound the track on its sender (below), its JPEG quality and detail level
  the socket wire alone.
- **The model is told, silently.** The images stay in the model's conversation once the track
  is taken back (« Earlier images remain part of the conversation »): each change is a
  `session.thinking.append` on no delegation, in the words of `live_lines.txt` (`camera_shared`,
  `camera_stopped`, technical English), published by `GET /live/config` as `camera_lines`.
- **The meter counts the shared minutes itself.** `session.usage.updated` reports the session's
  seconds and nothing of the camera: the browser counts the stretch from the change the wire
  carried to the change that took it back (`videoSharedMs`, `sharedVideoSeconds`), banks it at a
  standby and at the end, and prices it at the rate on top of the session (`meterCost`); the
  spend ceiling reads the same figure. A camera shared under a tariff that prices none reads
  unavailable, never free.
- **The track is held to the published pace and edge** (owner, the same night: « il n'est pas
  raisonnable ni nécessaire d'envoyer de la 4K »). Neither vendor reads more than about one image
  a second: Google's capabilities guide « max 1 frame per second », its camera at 640×360; OpenAI's
  model « samples and resizes incoming video frames » and « may miss brief movements or misread
  small text, even when you stream high-resolution video ». Before the track travels, the sender
  takes `maxFramerate` from `LIVE_VIDEO_FRAME_INTERVAL_MS` and `scaleResolutionDownBy` from
  `LIVE_VIDEO_MAX_EDGE_PX` over the track's own size (`trackSendBounds`), and the track says
  `contentHint = "detail"`, so a constrained encoder drops images before it blurs them. A browser
  that refuses a bound still carries the camera, at its own pace, and the refusal is logged.
  Measured 2026-12-19 in Chromium (fake camera, loopback, H.264, 15 s each): 640×480 — what a
  browser opens with no constraint — at its 20 images a second sent 184 kbit/s, at one a second
  25 kbit/s, at two 35 kbit/s; 1280×720 brought to 768×432 at one a second, 29 kbit/s. A bitrate
  ceiling bought nothing more there: none is set.
- **A model sees by its catalogue row** (owner, the same night: the camera « doit devenir une
  vérification obligatoire quand je te demande d'ajouter un nouveau modèle et que cela soit bien
  porté et géré par l'export et l'import de modèle et également dans les caractéristiques
  techniques des modèles »). Each provider listed its seeing models in code, while
  `llm_models.supports_vision` — the capability the administrator sees, edits, exports and
  imports — said « no » for six models that take images. A provider now declares only what its
  WIRE carries (Gemini's socket images, GPT-Live's connection a track, Fish Audio's and
  ElevenLabs' nothing), and `video_input` is the row's `supports_vision`
  (`domains/live/model_vision.model_sees`): a model the catalogue lacks, or holds inactive, sees
  nothing. Migration `d8f3d6a7cb97` writes « yes » on the six rows (Gemini 3.8 Live and its
  Extended Thinking, the three 2.5 Flash native audio rows, `gpt-realtime-1.5`) whatever their
  provenance: an instance may hold them `verified` with « no », a re-save of the form while the
  column decided nothing about the camera, so the revision carries every live model's current
  camera onto the column that now decides it. The vendored registries hold no vision fact for
  any of the six: the catalogue sync proposes nothing back. The admin form names the camera
  beside the capability.
- **Every live tariff states its camera rate** (owner, the same evening: « pour les live, il faut
  généraliser ce coût vidéo/image car cela va se généraliser, quitte à mettre 0 pour les modèles
  qui ne le proposent pas »). Every model of kind `realtime` the reference bundle prices states
  one: 0 where the model takes no camera (GPT-Live-1 and 1.1, Fish Audio's Realtime1-Mini), its
  vendor's price elsewhere — Gemini Live Duplex 1's « $0.015 video » a minute and the OpenAI
  Realtime API's « Image » rate included (migration `d2e10cbe3dd4`, never over a typed rate nor
  across a unit; the bundle held complete by `test_live_video_pricing_migration_guard.py`). An
  empty rate still means « not stated » and offers no camera; 0 means « takes none », so the same
  guard refuses a 0 on a model that sees, which would offer its camera for free. In the admin
  form a live model that takes no camera states 0 when its cell is left empty (owner: « si on met
  juste un 0 par défaut je pense que c'est suffisant »), and the cell is required where the
  vision capability says it sees: its vendor's price typed, never a free camera by default. A
  model joining the bundle states both facts, which the guard holds together, and a fresh
  install sees with the same rows as an upgraded one (`test_live_model_vision_migration_guard.py`).
  The workbook carries both columns, a 0 read back as a 0.

### Stated limits

- The vendor states no resolution, frame rate or codec constraint (its sample asks
  `{video: true}`): the track's bounds are the image wire's settings, their volume measured on a
  synthetic loopback, not against the model's reading — a real scene, richer than the fake
  camera's pattern, sends more. Whether one image a second follows fast motion well enough is
  for real trials to say; the settings move both wires.
- The shared seconds are the browser's count of the changes the wire carried: the vendor
  publishes none to compare with.
- The 0.02 USD standby minute and the `speech_eagerness` setting the same release documents are
  not used: LIA's standby holds no connection (ADR-329), and the turns stay the provider's.
- The Gemini wire LIA speaks (`BidiGenerateContent`) still takes still images, « max 1 frame per
  second » (the capabilities guide, read 2026-12-18), Gemini Live 1 and Gemini 4 Live included:
  the image interval stays bounded there. Gemini Live 1's WebRTC transport belongs to the Live
  Interactions API, which LIA does not speak (owner decision 2026-12-17), and reads 1 FPS too.

## Amendment 2026-12-21 — each thing said in a session is learnt from

**What LIA learns (R4)** said that the voice-only exchanges feed the memory and the interests at
the session's end. They did not: the whole session was handed once to two extractors that read the
LAST message of the person, the ones before being its context, so a session taught its last
sentence alone.

- The end of the session now goes through it as the chat would have: each thing the person said is
  read with what came before it (`infrastructure/scheduler/voice_learning.py`, extracted from
  `voice_session_closing`), under the same run, the same switches and the same accounting. An
  empty word (« ok », « thanks ») costs no call, as a typed one.
- What it costs: one memory reading and one interest reading for each thing said, where a session
  paid one of each. The card's bill, restated once the learning is persisted
  ([ADR-301](ADR-301-Voice-Sessions-One-Policy-Per-Mode.md), amendment 2026-10-24), carries it.
- A DIRECT session is not concerned: its words are relayed as the person's own turn, which learns.

Proof: `apps/api/tests/unit/infrastructure/scheduler/test_voice_session_learning.py`.
