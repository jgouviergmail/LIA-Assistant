# Live Voice Mode — Technical Reference

A **speech-to-speech** session with LIA on the person's own provider key —
Gemini Live, OpenAI GPT-Live or ElevenLabs Agents. Their connectors can coexist
(the `live` category is additive); each session opens on the provider the person
chose. The voice model owns the conversation — listening,
speaking, interrupting, filling a wait — and delegates every request for data
or action to the chat engine: through ONE declared function on Gemini
(`send_to_lia`) and ElevenLabs, or by its own act on GPT-Live
(`session.delegation.created`).
The delegated turn is an ordinary chat turn, drawn in the thread, bounded by
the quotas, filed in the registers.

- Architecture decisions: [ADR-299](../architecture/ADR-299-Live-Voice-Mode-Two-Intelligences-One-Seam.md) (the seam), [ADR-300](../architecture/ADR-300-A-Second-Live-Provider-One-Seam-Two-Wires.md) (the second provider, the additive category, the offer connection), [ADR-329](../architecture/ADR-329-Live-Standby-And-Multilingual-Wake-Word.md) (the standby and the wake word)
- Specs (arbitrated with the owner, measured): `docs/superpowers/specs/2026-09-18-live-llm-connector-design.md` (§ 9), `docs/superpowers/specs/2026-09-19-live-wave2-design.md` (§ 6)
- Feature flag: `LIVE_ENABLED` (default off); capability `live` (route-enforced, family *media*).
- Per-user connectors `GEMINI_LIVE`, `GPT_LIVE` and `ELEVENLABS_LIVE`, category `live` (additive), in *Préférences → Mes connecteurs*; the sessions' provider in *Préférences → Mode vocal live* (choosing a model IS choosing its provider).
- Provider probe (Gemini): `task live:probe` (`apps/api/scripts/live/probe.py`, reads `LIVE_PROBE_API_KEY`).

## Architecture

The optional [speaking avatar](SPEAKING_AVATAR.md) is an output destination for
the existing provider audio, independent of the Live conversation and its tools.
The shared voice-output port accepts PCM from the WebSocket transports and
captures borrowed output tracks on WebRTC transports without opening another
microphone or provider session. An active Live mode has priority over voice
comments. Standby closes the avatar connection; wake asks for a fresh one.

Before connecting or waking the Live provider, the controller waits for the
avatar to be ready, give up or reach its finite readiness bound. Readiness needs
a real video frame, a remote audio track and a running audio context. Each spoken
production keeps one local/avatar route, with no replay after a potentially heard
prefix. Cleanup disposes owned capture resources without stopping borrowed tracks.
These automated contracts do not establish real lip motion or Android/iOS audio
behavior; [ADR-334](../architecture/ADR-334-Personal-Speaking-Avatar-And-One-Audible-Output.md)
remains Proposed pending those trials.

```mermaid
flowchart TD
    P[Person] -- microphone --> B[Browser: LiveSessionController + transport]
    B -- POST /live/sessions --> API[API: LiveService]
    API -- token connection: provider credential + rendered setup / offer connection: LIA nonce --> B
    B -- Gemini: wss ...Constrained?access_token --> G[Gemini Live]
    B -- GPT-Live: SDP offer + nonce --> API
    API -- POST /v1/live/sessions on the person's key --> O[GPT-Live]
    API -- SDP answer --> B
    B -- WebRTC media + oai-events channel --> O
    G -- toolCall send_to_lia(request) --> B
    O -- session.delegation.created (id, offset, no text) --> B
    B -- POST /chat/stream + live_session_id + spoken_text --> Chat[Chat engine: graph, HITL, registers, quotas]
    Chat -- SSE answer (thread bubble) --> B
    B -- toolResponse / commentary.append: flattened answer or pending question --> G
    B -- POST /live/sessions/{id}/turns, /extend, /end --> API
    API -- summary card, decision row, learning pass --> Chat
```

**The Live provider audio connection is browser-to-provider.** With the optional
[avatar](SPEAKING_AVATAR.md) enabled, LIA's spoken output also passes through the
API-controlled Simli relay. On a `token` connection the API mints
the provider's single-use credential and renders the setup the browser replays
verbatim; on an `offer` connection it mints its own single-use nonce and
exchanges the browser's SDP on the person's key. The CSP allowlists a
WebSocket provider's host exactly (`LIVE_PROVIDER_CONNECT_SRC`,
`apps/web/src/lib/csp.ts`); no directive governs a WebRTC peer connection.

## Two wires, one seam — and a third provider on the first wire

| | Gemini Live (`token`, `tool`) | GPT-Live (`offer`, `native`) | ElevenLabs Agents (`token`, `tool`, wave 4) |
|---|---|---|---|
| Browser transport | `transports/gemini-ws.ts`: JSON over a WebSocket, binary frames, the setup as first frame | `transports/openai-webrtc.ts`: WebRTC tracks + the `oai-events` data channel | `transports/elevenlabs-ws.ts`: JSON over a WebSocket on the `convai` subprotocol, the initiation frame first |
| Credential | the provider's ephemeral token, `uses: 1`, constrained to the model | LIA's nonce, kept on the session record, consumed by `POST /live/sessions/{id}/offer` | a SIGNED URL minted on the person's key (`GET /v1/convai/conversation/get-signed-url`), one conversation, opened within 15 minutes |
| Delegation | `toolCall send_to_lia(request)` — the model writes the request | `session.delegation.created` — id and `offset_ms`, no text: `lib/live/request-composer.ts` composes it from `session.input_transcript.delta` | `client_tool_call send_to_lia(request)` — a CLIENT tool attached to the person's agent (`AgentSyncing`), blocking: the agent waits |
| Result | `toolResponse` (+ `scheduling`, omitted where refused) | `session.commentary.append` (spoken) / `session.thinking.append` (silent), split under 500 tokens per append | `client_tool_result` — a string; the delivery note rides beside the result in one JSON string (`{result, tone}`) |
| Speech signals | `turnComplete`, `interrupted`, `interactionStatus` (Extended Thinking) | derived: the assistant's transcript IS its speech (quiet = end of utterance + turn complete), the person's words meanwhile = interruption | `agent_response` (the agent's WHOLE reply: the turn's text and its end), `interruption` (every audio event up to its id dropped) |
| Camera (ADR-299 amendments 2026-12-04, 2026-12-18) | still JPEG images, `realtimeInput.video`, one a second at most; priced per 1M image tokens | a TRACK of the connection: a send-only video transceiver negotiated in the offer, the camera put on and off its sender by `replaceTrack` (no new offer), each change told by a silent `session.thinking.append`; priced per minute shared (`gpt-live-1.2`) | none |
| Microphone | `audioStreamEnd`; `activityStart/End` under manual VAD | `session.input_audio.mute` / `unmute` (acknowledged); the track is disabled too | `user_audio_chunk` at 16 kHz (the probe requires `pcm_16000` input); nothing to tell on mute |
| VAD, interruptions | `realtimeInputConfig` from the person's reflexes | none — the provider decides (`configurable_vad: false`: the reflexes are not offered) | the agent's own, on the portal (`configurable_vad: false`, `portal_voice: true`) |
| Resumption | handle + `goAway`, a fresh token per reconnection | none (a fork is a new session): a drop ends the session `provider_closed` | none: a drop ends the session `provider_closed` |
| Extension of the cap | re-mints a token to the new cap, the client reconnects at once (the provider closes at expiry) | moves the cap only — the WebRTC session outlives it | re-mints a signed URL (a `token` wire), the client reconnects: a NEW conversation |
| Voice sample | the Gemini TTS model (`LIVE_VOICE_SAMPLE_MODEL`, a 3.8 model by default) on the person's key, spoken by the one Gemini TTS client (`domains/voice/gemini_tts_client.py`, the Interactions API) and decoded to the protocol's 16-bit mono PCM at `GEMINI_TTS_SAMPLE_RATE` | a short live WebSocket session on the person's key (`providers/openai_live_socket.py`): the speech endpoint serves none of the twelve live voices | none: the voice is the agent's, on the portal — the form offers no voice and no sample, stores the sentinel `agent` |
| Voice of a practised language (`voice_language`) | `free`: no voice has a language of its own, the mandate asks for the variant's native pronunciation | `bound`: each voice has a language and a regional influence (the vendored table); a language session speaks with the vendor's voice of the variant, the person's own when it is one | `bound`: « the accent comes from the voice »; a language session speaks with a voice of the person's library the vendor declares for the language (native first, then the vendor's own verified ones) |
| Gender of a played character (ADR-300, amendment 2026-11-25 (b)) | Google's own voice table for these names (`voice/voices_catalog`): the person's voice, or the first of the list of the character's gender | « feminine » or « masculine », a column of the vendored table: the vendor's voice of the variant AND of the gender | `labels.gender` of each voice of the library (`male`, `female`, `neutral`): a voice of the character's gender first, then native, the vendor's own, verified |
| Activation probe | a session opened and closed on the SDK | the same WebSocket session: the provider refuses a wrong voice itself | a conversation opened on the REAL initiation frame and closed; LIA refuses in words an agent whose input format is not `pcm_16000` or whose output is not PCM |
| Provider usage | `usageMetadata` per model turn (the WHOLE context re-billed, by modality, plus `thoughtsTokenCount`) → the banner's indicative meter | `session.usage.updated` (`usage.seconds`, `context_window.usage_ratio`) → the same meter, priced per minute; the clock ticks between two events | none, and the platform prices NOTHING of it (`billing = "vendor"`, owner rule 2026-09-20: the agents API runs on the person's own key under the vendor's own grid): `rates` is null at the start, the meter shows the clock alone, no spend ceiling, and the vendor's own bill (`GET conversations/{id}`: `cost_fiat`, the LLM and call charges, the models charged for, the duration) is shown ONCE at the end, recorded nowhere. **The vendor settles the bill AFTER the close handshake** (measured 2026-09-20: `in-progress` and no cost while the close frame lands, the bill 0.3 s after the handshake, `done` at 1.4 s): the transport's `close()` waits for the socket's close event (`ELEVENLABS_CLOSE_WAIT_MS`) before `/end` is posted, and `fetch_vendor_bill` asks again `LIVE_VENDOR_BILL_SETTLE_ATTEMPTS` times, `LIVE_VENDOR_BILL_SETTLE_INTERVAL_SECONDS` apart — two sessions in a row had shown nothing |

The controller branches on `LiveSessionStart.capabilities` and
`LiveCredential.connection`, the mandate on `delegation_wire` and
`async_delegation`, the settings on `configurable_vad` and `portal_voice` —
never on a provider id. The third provider proved it: ElevenLabs is one
`LiveProvider` (`providers/elevenlabs_live.py`), one transport, one row in
`lib/live/providers.ts`, one CSP host (`wss://api.elevenlabs.io`) and NO
tariff row — no line of the bridge, the banner, the registers or the card
moved. On the agent, at most ONE client-tool set per kind survives a
fingerprint change (`elevenlabs_live_tool_kinds` on the connector's metadata):
the old set is taken off the agent, then deleted, the phone's own rule on
drift. Three seams grew for it, all provider-neutral: **`LiveProvider.billing`**
(`tariff`: the platform's table prices the model and the start publishes
`LiveRates`; `vendor`: the session runs on the person's own key under the
vendor's own grid, the platform prices NOTHING of it — `rates` null, the
clock alone on the meter, no ceiling, `LiveModelCapabilities.vendor_billed`,
the model offered whatever the table holds and never refused as « unpriced ».
ElevenLabs has two grids and the table knows one: the SIMPLE API — STT, TTS,
what the deployment's own slots run, where `eleven_v3_conversational` is a
`tts` row at 0.05 USD per 1 000 characters — and the AGENTS API — telephony
and the live mode, per conversation minute plus the LLM, on the person's key
only; owner rule 2026-09-20, after a flat row `elevenlabs-agents` and then a
« voice model's minute as a floor » were both written and retired: prices
from the wrong grid. The agent's `voice_model` and `llm` are still read
from its configuration at the listing, for information), **`VendorBilling`**
(the provider states what it billed once the conversation ended:
`conversation_bill` reads `cost_fiat`, the LLM and call charges in credits,
the models charged for, the LLM's tokens and the duration under the conversation id the wire
named; the end response carries it as `vendor_bill`, the banner tells it
ONCE and it is recorded nowhere) and **`AgentSyncing`** (a provider whose sessions run
on an AGENT of the person's prepares it before the mint — at the start, at
every wake and at every reconnection (`_remint`, the session's own setup):
the prompt-override permission merged into the agent's own overrides block,
LIA's client tools recorded once per fingerprint of the BODIES the workspace
is sent (`set_bodies`: the timeout included), held against what the workspace
serves before they are attached, and attached as EXACTLY the session's set —
the person's own tools and the other set of LIA's detached, never deleted
(ADR-373) — what LIA holds is kept on the connector's metadata, a NEW dict).
**At most one set per KIND lives in the
workspace** (review 2026-09-20): a new fingerprint of the delegation set or
of the direct set — a renamed description, a tool a release added, a raised
timeout — retires
the set that kind held before, taken off the agent then released without
force (ADR-373's sweep, below), the phone's own rule on drift; the sets used to accumulate for ever,
fifty-odd tools per change, which is the orphan problem in another form. And a
set is named by the metadata only once the sync RETURNS: a vendor refusal on
the agent patch deletes the set this very call created and re-raises, else
every retry would leave one more orphan set behind.

**The ElevenLabs wire was read from the official `@elevenlabs/client` 1.25.0
source, then MEASURED on the owner's own agent (2026-09-19 evening, the first
sessions), and three findings became rules**: the provider validates
`source_info.source` against its OWN SDK names and closes **1008 after the
metadata** on any other word — the frame carries no `source_info` now, and
the activation probe keeps listening for `ELEVENLABS_LIVE_PROBE_SETTLE_SECONDS`
after the metadata because the metadata is NOT the verdict (a probe returning
on it said « ok » about a session that died at once); a client tool's array
items need a `description` (422, the phone had measured the same on webhook
tools) — `function_declaration` writes it in the one neutral projection; and a
refused creation must CANCEL its siblings before the rollback (`TaskGroup`,
never `gather` — fifty creations went on after the third refusal, the rollback
iterated a dict they kept filling, 99 orphan tools in the workspace, removed by
hand). The signed URL, the `convai` subprotocol, the initiation with the
prompt override and the agent's permission PATCH are measured to hold — and
the whole delegated session too, in a real Chromium on the real bundle
(2026-09-19 19:51, a throwaway account on the owner's agent, since deleted):
the socket opened on `convai`, the initiation went out, the metadata came
back, the microphone's chunks flowed, `user_transcript` → `audio` →
`agent_response`, two turns archived, the session ended clean. A socket that
fails BEFORE the setup now rejects with its close code and the provider's
reason (`closeWords`, both WebSocket transports), so the API's log names
what the browser saw rather than a bare `live_socket_error`.

### ElevenLabs over WebRTC on iPhone and iPad

On iOS the raw WebSocket audio of an ElevenLabs agent played unevenly, so the
browser asks for another audio transport there: `POST /live/sessions` carries
`audio_transport` (`websocket` by default, `webrtc` on iPhone, iPad and iPod),
the provider mints a LiveKit conversation token instead of a signed URL
(`LiveSetupInputs.audio_transport`, round-tripped with the record like every
other input), and `createLiveTransport(provider, audioTransport)` returns
`transports/elevenlabs-webrtc.ts` — the vendor's own SDK (`@elevenlabs/client`,
pinned) with its native audio tracks. The transport declares its audio
`managed`: the SDK owns the microphone and the speaker, so the controller
disposes of its PCM player and opens no PCM microphone of its own. LIA's tools
are the SDK's client tools, each routed through the same door as on the
WebSocket wire; a name the person's own agent declares is answered by that door
too, which refuses what it does not know. A WebRTC connection holds no expiring
credential, so an extension moves the cap without re-minting (the GPT-Live
rule); the CSP gains the one host the SDK opens, `wss://livekit.rtc.elevenlabs.io`
(`LIVE_PROVIDER_CONNECT_SRC`).

Three smaller measures ride with it. The PCM player keeps a rebuffer headroom
after an underrun (120 ms on iOS, none elsewhere) and a short attack after a
gap, and it counts what it played — chunks, drains, the audio duration, the
source and context rates, short and long gaps with a histogram — which the
controller posts as `audio_diagnostics` on `POST …/end`
(`LiveAudioDiagnostics`: counts only, never audio or text), so a stutter can be
told apart from a network starvation. iOS may mark the page hidden while its
microphone permission sheet is open: the hidden-page grace starts only once the
sheet has returned a stream. And a Gemini key restricted to the API server's IP
address mints its ephemeral token, then Google refuses the BROWSER's socket
(1008, « API key has an IP address restriction »): `liveErrorKey` names that
configuration (`live.error.key_ip_restricted`) instead of the generic start
failure — the Live connector needs a key without an IP restriction.

### Fish Audio Agents: a fourth provider, on a PUBLISHED agent (ADR-393)

The second provider whose « model » is an agent of the person's
(`providers/fishaudio_live.py`: `token`, `tool`, `billing = "vendor"`, WebRTC
only). Like ElevenLabs, everything but the prompt, LIA's tools and the opening
stays on the vendor's portal. What differs is the vendor's, each line measured
on the real API (2026-11-18):

| | Fish Audio Agents |
|---|---|
| Browser transport | `transports/fishaudio-webrtc.ts`: the vendor's own SDK (`@fishaudio/agent-client`, pinned) on LiveKit tracks; its audio is `managed`: where LIA's player takes the voice, the SDK's element is muted and the agent's voice track is handed over — ONE audible sink; a player that takes no stream (a Theatre rehearsal's) leaves the SDK's element audible, as the other managed transports do (muted with no taker, the voice had no sink at all: measured in production 2026-11-18) |
| Credential | the vendor's session token WHOLE (a LiveKit room, its join token, the session id): the API creates the session on the person's key with the prompt override, the browser replays no setup frame, one connection within the vendor's join deadline |
| Delegation | `client_tool.call send_to_lia(request)` — a CLIENT tool attached to the agent, blocking; the wire names no wait and the SDK then allows 15 s, so the setup carries the wait the workspace tool was created with (`client_tool_timeout_seconds`) |
| Result | `client_tool.result`; a late answer is a typed turn asked to be SPOKEN (`audio: true`) — a typed turn is otherwise answered in text. The vendor echoes a typed turn back as a FINAL user transcript: the transport drops that echo once, so a text LIA sent (a late answer, a rehearsal's opening signal) is never read as the person's words |
| Speech signals | segments of transcript; no interruption event: an interrupted segment closes on the words spoken |
| Silence | the agent re-engages then hangs up on its own clock, which keeps counting while LIA works: the transport signals `user.activity` every `FISHAUDIO_ACTIVITY_INTERVAL_MS` while the session is awake — the silence is LIA's clock's to judge (ADR-329) |
| Resumption, VAD, scheduling | none |
| Voice sample | none (`portal_voice`): the voice is the agent's |
| Voice of a practised language (`voice_language`) | `bound`: « voices bias pronunciation toward their own language », and the language tag never reaches the speech model; a language session speaks with the vendor's OWN voice of the variant (its official author, tagged by region), the person's when the vendor declares it for the language |
| Gender of a played character (ADR-300, amendment 2026-11-25 (b)) | a `male` or `female` tag on each of the vendor's own voices: the listing is asked for the variant AND the gender, the person's voice kept unless tagged with the other one |
| Activation probe | a session created and ended — a session nobody joined is not billed |
| Provider usage | none priced; at the end the vendor's record states a duration and, message by message, the model that answered, its tokens and what was billed for them (`providers/vendor_llm_usage.py`), and NO total — the voice's share is not in it: the bill shown names the duration, the LLM's tokens and its share as a share, never a total the vendor did not give |

**An agent runs its last PUBLISHED version**, and that one fact shapes the sync
(`voice_sessions/fishaudio_workspace.py`, the one door for the live session's
client tools and the phone's webhook tools):

- the version sessions run is read first; when it already holds LIA's tools and
  the silent opening (ADR-373), nothing is written;
- otherwise the draft is patched AND published in ONE vendor call, pinned to
  the draft that was read (`expected_config_hash`);
- a publication ships the WHOLE draft, so LIA never publishes over the person's
  own pending edits, nor an agent they never published: the start is refused by
  name — `agent_draft_pending`, `agent_unpublished` (`LiveAgentNotReady`, six
  languages, what to do on the portal) — and nothing was created;
- the workspace is read by id (a listing row carries no parameters, two tools
  may share a name).

The agent waits `FISHAUDIO_AGENT_TOOL_WAIT_MARGIN_SECONDS` past LIA's own
deadline for a tool, within the vendor's bound: LIA's answer, given at its
deadline in its words, is never crossed by a vendor timeout.

**The media host is pinned exactly.** The room lives on the vendor's LiveKit
Cloud project; `LIVE_PROVIDER_CONNECT_SRC` names that ONE host (`wss:` and
`https:`), `FISHAUDIO_AGENTS_LIVEKIT_HOST` is its twin on the API and a guard
holds the two equal. A token naming another host, or another transport, is
refused at the mint in words (`media_host_unknown`) and the session just
created is ended — rather than a socket the page's policy blocks in silence.

The bookkeeping both agent-bound providers share — which set a connector holds
per kind, its fingerprint, what a drift retires — lives in
`providers/agent_tool_sets.py`; the vendor-neutral « create whole, verify,
repair in place » algorithm in `voice_sessions/tool_sets.py`, with one binding
per vendor. The [Theatre](THEATRE.md) rehearses on this provider like on every
other: a rehearsal never runs on the person's agent, so the provider builds and
publishes an empty one of LIA's (`IsolatedAgents`,
`providers/fishaudio_isolated.py`) carrying the person's voice, hearing,
turn-taking, platform model and mode alone, proven empty before each session.

**An agent in realtime mode** (`config.mode = "realtime"`, a preview, read on
docs.fish.audio on 2026-12-17): ONE speech-to-speech model, `realtime-1-mini`,
hears, thinks and speaks; the agent's LLM, recognition and speech engine are
« kept, not used » (a call realtime cannot take falls back to them from its
start, said in the record's `engine_fallbacks`). The mode is the person's choice
on the portal and LIA keeps it: a publication merges only the tools and the
opening, the settings name the model that runs (`voice_model_of`, `llm_of`), and
the empty rehearsal agent runs on the same mode, always STATED
(`fishaudio_isolated._mode_of`: a mode left unsaid would survive the person's
return to the pipeline in the merged draft). Such a session is billed at the
agents' conversation rate, not at the model's own 1.20 USD per session hour of
the Realtime API (`realtime-1-mini` in the tariff table, read by nothing on this
path). Each message of its record carries a usage entry stating ZERO calls
(`billing_mode: included`, `call_count: 0`, no token row): that is no usage
(`vendor_llm_usage._states_no_call`), so the bill names the duration alone, never
« 0 tokens of an unknown model ». The mode caps the system prompt at 32 000
tokens, far above LIA's mandate (its context block is
`TELEPHONY_SELF_CONTEXT_MAX_TOKENS`); the vendor evaluated the model on English
calls only.

Played on 2026-12-17 in a real Chromium on the dev stack (a throwaway realtime
agent copied from the person's, a proof account, a French question as the
microphone): the realtime engine took every call (`engine_fallbacks` empty), the
client tools ARE delivered in this mode — `send_to_lia` in a delegated session,
`get_current_weather_tool` through `POST /live/sessions/{id}/tools` in a direct
one (735 ms) — and both answers were spoken. One defect it taught: the realtime
model FILLS THE WAIT itself, four lines in ten seconds while LIA's turn ran, and
those lines joined the thread after the delegated turn's bubble — the bridge
read « the last assistant row » and handed the voice its own last filler as
LIA's answer. The answer it reads is now the last row LIA wrote, never a row of
the voice's exchange (`useLiveChatBindings.readLastAnswer`, `isVoiceTurn`).
Those filler lines are still archived as voice turns (the person sees them in
the thread). Not played: a Theatre rehearsal on a realtime agent.

**The same model with no agent** (owner decision 2026-12-17, ADR-300 amendment
of that day): the Fish Audio connector also offers `realtime-1-mini` itself, on
the vendor's Realtime API — the OpenAI Realtime GA protocol over a WebSocket,
opened by the browser like Gemini Live. A connector may declare a model on
another provider's wire (`providers/__init__.MODEL_PROVIDERS`), read through ONE
door, `live_provider_of(connector_type, model)` (`test_live_provider_door_guard.py`):
`providers/fishaudio_realtime.py` is a `token` connection, a `tool` delegation and
a `tariff` billing (1.20 USD per session hour, the meter counts the seconds), its
transport `lib/live/transports/fishaudio-realtime-ws.ts`, chosen because the API
served `websocket` (an agent is served `webrtc`; both keep the id `fishaudio`).

- **The key**: a Scoped key carrying `tokens:mint` and `realtime:write` (a Classic
  key cannot mint, `classic_key_cannot_mint`, measured), and for the agents
  `agents:read`, `agents:write`, `agents:session`, `models:read`; the vendor states a
  key's scopes at `GET /apikey/self`. A key that cannot open the model does not
  list it; the probe names the scopes it lacks before any session.
- **The token**: single-use `ek-fish-`, minted on `POST /v1/auth/tokens` for the
  connection window, bound to LIA's origins (`cors_origins`) when a page holds it —
  a device's names none, its socket carrying no origin (ADR-424 amendment
  2026-12-17, `LiveSessionRecord.credential_holder`) — and giving the
  session the vendor's longest: « one conversation per connection », so LIA's
  clock ends it and an extension never reconnects a model that cannot resume.
  The browser hands it as the socket's `bearer` subprotocol (CSP:
  `wss://api.fish.audio`).
- **The session**: `session.update` once `session.created` came (the mandate, the
  voice — a library id, the person's own voices then the vendor's own in LIA's
  languages, `LiveVoice.label` its title —, 24 kHz PCM both ways, the semantic
  turn detection, the function tools, the session's language in `fish.language`
  and the transcription: left to the vendor's `auto`, the lines said while a call
  was pending came in English under a French mandate).
- **The calls**: one response says a line and calls the function; the model goes
  on by itself once the `function_call_output` is sent; it fills a long wait with
  short lines of its own, archived as voice turns like the agent's.

Played on 2026-12-17 through LIA's own screens on the dev stack (a proof account,
the owner's Scoped key): a delegated session (`send_to_lia`, the chat's turn, the
answer spoken) and a direct one (`get_current_weather_tool` through the tool door,
the answer spoken), the meter at about 0.012 € a minute.

Not covered by a hermetic browser journey, like the other SDK-on-LiveKit
transport: `lib/live/__tests__/fishaudio-webrtc.test.ts` plays the vendor SDK.
Measured instead in a real Chromium on the dev stack (2026-11-18, a recorded
question as the microphone, a throwaway account): a delegated session
(`send_to_lia` → the chat's stream → the result spoken, `delegations: 1`) and a
direct one (a read tool through `POST /live/sessions/{id}/tools`, `relay:
scheduled`), the socket on the pinned host, no policy violation, one audible
track on LIA's player, the vendor's record read at the end. Two things the
recording taught about such a proof: a greeting before the question is taken
for a whole turn (the agent answers it while the question plays), and the
microphone file must start with the silence the connection takes.

## A DIRECT session: the phone's line, in the browser (wave 4)

The header's voice menu offers a THIRD entry — « Direct live session
(<brand>) » — where the chosen model's wire carries a tool schema
(`LiveModelCapabilities.direct_tools`: Gemini's function declarations,
ElevenLabs' and Fish Audio's client tools; not GPT-Live's native wire; measured
2026-12-16 with the full set of 74: accepted on all three, Fish Audio once no
description passed its 500 characters — held by a test — and Gemini's first
turn billing 19 581 prompt tokens, 15 123 before Media and News). In a direct session
the voice model **holds LIA's read-only tools itself and never delegates**:
the phone's derived set (ADR-290 lot 8 — search or explicit `read` policy, a
voice domain, parameters a voice can fill, plus the native lookups, minus the
person's own switches `users.phone_disabled_domains`; the voice domains are
derived from the table every agent domain has a row in, and the set's guard
runs at every boot whether telephony is switched on or not — ADR-423, so a
Live-only instance is checked too), voice-projected
results, the phone's context block under a token budget, and the rule « never
act: say it in the chat or in a live session ».

- `POST /live/sessions {mode: "direct"}` — `LiveSessionMode`, a column of the
  session RECORD (`LiveSessionRecord.mode`, read back by `from_json`: the
  round-trip is pinned over every field because the first proof found the
  mode LOST on read, every lookup refused as « not a direct session »).
  Refused `mode_unsupported` (409) where `direct_tools` is false.
- `direct_mandate.py` renders `live_direct_system_prompt.txt` with the
  domains in words (`live_direct_lines.txt`), the context block from
  `self_call_context.build_owner_context(surface="live_session")` and
  declares `function_declaration(spec)` for every tool — the provider-neutral
  `{name, description, parameters}` the vendor bodies share; no `send_to_lia`.
- **One tool door**, `POST /live/sessions/{id}/tools` (`tool_door.py`): the
  record must be the person's and direct, the tool one the session declared,
  the session's lookup budget not spent (`LIVE_DIRECT_TOOL_CALLS_MAX`, 60, a
  Redis counter under the `live_tools` family that lives as long as the
  record); every refusal is a sentence the voice says (`refused_mode`,
  `refused_tool`, `budget_exhausted`, technical English). The door hands the
  offered set, the budget and the host to the ONE admission every voice
  lookup goes through (`agents/telephony/voice_lookup.serve_voice_lookup`,
  ADR-301 — the phone's call-back runs the same sequence: offered, then the
  budget, then the run), and the lookup runs
  through the phone's own runner (`run_live_tool`) under a
  **`VoiceToolHost`** — the seam that generalised the phone: surface
  `live_session`, the session's run id for the spend and the consultations,
  node `live_session_tool`. `live_tool_calls_total{provider,outcome}` on
  dashboard 30. A lookup that spends on Google alone (Places, Routes — no
  model call) is filed under the session's run since the ADR-272 amendment
  of 2026-09-20 (`TrackingContext.pending_families()` counts every billable
  family; before, a Google-only tracker wrote nothing), and the closing card
  sums the rows' **billed** total, Maps euros included. The browser answers the provider's call on the same id
  (`toolResponse` / `client_tool_result`) and, when the door cannot be
  reached, with the one browser-held line `direct_lines.lookup_failed`
  published by `GET /live/config`.
- **A direct session archives NOTHING turn by turn, and is RELAYED at its
  end** (owner decisions 2026-09-19 and 2026-09-20, ADR-301): no `live_turn`
  row is written, so nothing is injected into the next written turn — the
  detour that would have handed the exchange to the graph's own extractors —
  and the session's end runs no learning pass of its own. Instead
  `POST …/turns` KEEPS the exchange in the session record (a Redis list
  beside it, `LiveSessionStore.append_turns`, bounded by
  `LIVE_DIRECT_TRANSCRIPT_MAX_ROWS`, answering no row id), and the end turns
  the whole transcript into the message the person would have typed — the
  phone's own relay synthesis (`voice_relay.synthesize_relay`, first person,
  absolute dates, accounted under the session's run id on the `live_session`
  surface; the prompt is told the line is AUTHENTICATED through the context's
  `SESSION:` line, `voice_relay_lines.txt`, so it never looks for a phone
  call's identity check) — and runs it as the person's own turn: HITL, registers, quotas
  and the six extractions come with that turn. **Both run in a task the
  closing owns** (`voice_session_closing._settle_direct_relay`), off the
  request path, and holding NO database session across the turn (the
  workboard runner's rule; measured 2026-09-20: 8.9 s of `idle in
  transaction` before, none after): `POST …/end` calls no model — the person pressed stop, the
  account's claim is released at once, and a slow provider can neither hang
  the banner nor lock the account out of a new session. The closing card
  says `scheduled` (or `empty` when nothing was said — `live_summary.relay`)
  and is REWRITTEN once the words settled, with the fate known then
  (`answered`, `waiting`, `busy`, `pending_question`, `quota_blocked`,
  `failed`… — the phone's `RelayOutcome` vocabulary, EVERY value of which has
  a sentence in six languages, guarded), its cost re-read then (the relayed
  turn spent under the same run after the card was written). **The card
  does not stay at « scheduled » for anything that raises**: whatever broke
  in the settle, the fate known at that instant is written on a fresh
  session, and a turn that DID run is never reported as failed by a rewrite
  that failed after it. The envelope is the phone's own: the settle is a
  background task drained at graceful shutdown, and a hard crash mid-flight
  loses the words (nothing persists the transcript) and leaves the card at
  « scheduled » — stated here rather than promised away. **Words
  that could not become a turn are not lost**: when the relay did not run
  (busy, a pending question, a ceiling, a failure) the card carries the
  synthesis's neutral recap (`live_summary.relay_summary`, quoted under the
  fate; `summary_recap` in the Markdown fallback) — the phone's fallback push
  carries the same. An
  authenticated session is the account holder's by construction: the
  synthesis's own `owner_confirmed` — a model output — is overwritten, so a
  model that does not copy the collected flag cannot answer `not_owner` for
  the person's own session. A notice on the person's SSE stream
  (`proactive_live_session`, `metadata.event = live_relay`) reloads the
  thread. The banner's note says exactly that (« LIA reads your
  data for you and acts on nothing while you talk; at the end, what you asked
  is relayed to your conversation as a message from you »), the direct
  mandate NOTES a request instead of refusing it, and Stop is not offered
  (no chat turn to stop). What remains is what the registers owe (ADR-263):
  the decision row (a session happened), the consultation rows (which
  capability the voice read — never what was said) and the closing card,
  whose body counts no exchange.

**Measured on dev, 2026-09-19, on a real Gemini session** (a throwaway
account, the proof script removed): 55 tools declared, `setupComplete`, the
model calling `get_events_tool` itself with `time_min` / `time_max` on the
first spoken question, the door answering in 0.23 s, the treatment row filed
on `live_session` under the session's run id, the refusals in words. **And
the owner's premise measured**: the declarations weigh 35 864 of the 40 312
characters of the setup (a delegated setup is 4 611), and the FIRST turn
bills **10 983 prompt tokens against 1 227** on a delegated session — Gemini
re-bills the whole context every turn, so a direct session costs about nine
times the text prompt per turn for the latency it saves. Read-only, by
construction: HITL, mutations and the registers come free with delegation
(spec B1).

### A direct session a device opens with its own key (ADR-424)

The person's device — the LIA companion — holds the same direct session
through the Live door of external access (`/assistant/live`, routes and codes
in [EXTERNAL_ACCESS.md](EXTERNAL_ACCESS.md) § Audio Direct), authenticated by
an Audio Direct key instead of the cookie. The door calls this service as the
router does, with these additions and nothing else:

- `LiveService.start(device_wires=…)` (ADR-424 amendment 2026-12-17): the
  wires the device declares, in its order of preference. The session opens on
  the account's choice, on the first of them the chosen model's provider
  declares (`LiveProvider.wires`, read by `session_start._device_audio_transport`),
  and answers `device_wire_unsupported` before any vendor is asked when it
  declares none of them.
- `LiveService.start(provider_id=…)`: the session opens on THAT provider's
  connector (`LiveConnectorService.active_connector_of`), whatever the
  account's browser sessions prefer, and answers `connector_missing` without
  it; absent, the account's choice, as before. Named without `device_wires`
  (a firmware of before), the provider is joined on its own wire alone.
- `LiveSessionRecord.external_grant_id`: the key that opened the session, in
  the record's round trip (absent on a browser's session and on a record
  written before). `LiveService.require_key_session` holds a key to the session
  it opened: another key, a browser's session or another session reads
  `session_not_found`. The same fact names who holds the session's credentials
  (`credential_holder`), read at every mint.

The mode is always direct, and the tools, the mandate, the lookup budget, the
closing card and the relay are this section's. One voice session at a time (ADR-301
amendment 2026-12-16): a browser opening is refused while the device's session is awake,
and the person ends it on their word (`POST /live/sessions/current/end`). A device's start
is not refused by a session of the account: it closes that session, awake or asleep, and
opens its own (ADR-424 amendment 2026-12-22, `session_start._retire_and_open`); a phone
call in flight still refuses it. A reconnection asks its own credential
(`/credential`, the browser's renewal, `LiveService.renew_credential`); standby, wake
and the offer exchange are not offered on that door: a device ends a session it cannot
continue, and opens a new one. The start answers the model's `rates` and the connector's
`session_budget_eur`, the end the vendor's own bill: the device keeps the person's meter
as the page does, and nothing records it.

On either door, a reservation revoked while the provider is prepared (the
discussion reset, another opening retiring it) answers `session_not_found`,
as every revoked request of a session does (`session_start.start_session`);
the opening's work is already closed, and a Redis claim taken before it is
retired by the next opening (`prepare_live_retirement`).

## The personality governs the voice (ADR-373)

Every voice of the person speaks in the personality configured in LIA, the
substance first: the four owner mandates (this page's two, the phone's two)
render ONE block, `voice_sessions/mandate.personality_block`
(`prompts/v1/voice_personality_block.txt`), which states the order it applies
in — facts and acts exactly as they are; the personality over every other word
(the address, the comments, the jokes, how a lookup is announced and reported,
how each fact is read back, the goodbye) and over the delivery; an inner state
as a shade; the frame's length rules as bounds, never a style. No frame carries
a tone of its own (the « warm » small talk is gone), and the examples say they
show what to do, never how to sound.

**The expression wire.** A session's engine says its delivery in words alone
(`prose`) or performs cues written inside its words (`cues`). The provider
answers at the start through `expression_dialect(api_key, model)`: Gemini Live
and GPT-Live answer `NO_CUES` without the network; an ElevenLabs agent is read
(`voice_sessions/expression.agent_dialect`: a realtime model, or a v3/v4 voice
whose expressive mode is on, performs tags). The answer is frozen on the record
(`LiveSetupInputs.cue_dialect`, by name) and a wake re-renders with it; a door
that fails degrades to words alone and never refuses the start. The start
response says `expression`.

**The cues a live voice is offered.** On `cues`, the mandate lists the
vocabulary's cues in the ENGINE's spelling (`cue_prompt.live_cues_block`), each
with what it sounds like (`sound.<cue>` in `voice_expressive_cues_lines.txt`),
never when: the personality chooses. The ten persona cues (sarcastic,
dismissive, cheeky, mischievous, annoyed, weary, soft, slow, rushed, booming)
exist for this voice only — the comment and radio writers never see them. No
count is published: nothing between the voice and its engine could enforce one.

**What LIA writes on an ElevenLabs agent** (`sync_agent`, start and wake, one
read of the agent, a write only where it drifted): the override permission for
the frame's prompt and greeting, merged with the person's own (refused: the
start is refused); `ignore_default_personality` and, on `cues`, the palette
`tts.suggested_audio_tags` = `cue_prompt.palette(dialect, PERSON_CUES)`, inside
the agent's whole `tts` block sent back as stored
(`voice_sessions.expression.palette_block`: the vendor's merge of that block
was never measured, and a partial one could reset the voice) — two best-effort
writes, a refusal costing its part, never the session. The frame empties the
greeting (`first_message: ""`; the WebRTC transport forwards it as
`firstMessage`), and activation's probe grants the same permission before it
opens. The vendor reads `{{name}}` in a prompt as a dynamic variable it must be
given at the start; the frame's prompt is LIA's, rendered whole on the server,
so a doubled brace in it can only come from a value (a personality, a memory,
the context) and is neutralised by the phone's own rule
(`voice_sessions.mandate.neutralise_vendor_syntax`). The voice, the language, the model and the turn-taking stay the
portal's. Every palette write is counted
(`live_cue_palette_synced_total{surface, outcome}`, the phone's included).

**The agent's tools are LIA's** (ADR-373 § 6): `tool_ids` is EXACTLY the
session's set. What LIA left on this agent — the set a new fingerprint
retired, and every client tool bearing one of LIA's live tool names that the
agent carried outside LIA's current sets (an earlier copy, a sibling
instance's) — is released WITHOUT force once detached (`_sweep` →
`client.release_tool`): a tool another agent still holds answers 409 and is
kept; `live_agent_tools_swept_total{outcome}` counts freed, in_use and refused.
Scoped to what the agent carried, never a workspace scan by name, which would
free the set a sibling instance on the same key holds detached.

**A set the agent already carries is adopted, never copied** (2026-11-18). Two
connectors on one workspace — two accounts sharing one agent — each recorded
their own copy of the same set: every opening of one replaced the agent's tools
with its copy and released the other's, which re-created it at its next opening
(measured in production: twenty-seven versions of one Fish Audio agent, sixty-
three tools re-created at each alternation). When the tools the agent carries
are complete, in the set's order, each one holding what LIA would send
(`voice_sessions/tool_sets.carries`), the connector records THOSE ids: nothing
is created, attached, published or released, and the copy it held before is
released like a retired set's (`tool_sets.superseded`). Both agent-bound
providers share the rule (`fishaudio_workspace.adopted_set`,
`elevenlabs_live._hold_set`); Gemini and OpenAI declare their tools per session
and hold nothing on an agent. Adoption is an economy, so it is best effort: a
workspace that cannot be read adopts nothing and the opening goes on as before,
while a connector's own recorded set is still verified, and a pending draft of
the person's no longer refuses a start that publishes nothing.

**Every opening finds the tools exact** (ADR-373 amendment 2026-11-11, owner
decision: never an agent with tools out of date or incomplete). A recorded
set is held against the workspace's client tools (`client.list_tools("client")`,
paginated, bounded by `ELEVENLABS_TOOLS_LIST_MAX_PAGES`) BEFORE it is attached,
through the door the phone shares (`telephony/workspace_tools.py`): a tool
edited on the portal is rewritten in place under its id (`PATCH /tools/{id}`
replaces the config, measured), a tool the workspace lost — a portal deletion,
a sibling's sweep, a hand cleanup; a forced delete even takes it off the agent
silently — is re-created in its position, and every repair is counted
(`live_agent_tools_repaired_total{surface="live", reason}`). A workspace that
cannot be read, or a repair the vendor refuses, refuses the opening; a refused
attach removes the tools the call created. The verification's listing serves
the sweep; a set created by the call itself is exact by construction and lists
nothing, its sweep reads the workspace only when something was left, and an
unreadable one there skips the sweep, never the session.

**No cue reaches the conversation** (ADR-373 § 7). The vendor keeps in its
transcript the tags its model wrote, unspoken. On a `cues` session
`expressive_cues.strip_transcript_cues` removes every bounded bracketed span of
the voice's text (and a tag cut at its end) where `archive_turn` receives it —
both modes, so a direct session's relayed words are clean — and measures there:
`live_voice_cues_per_turn`, and `live_voice_cues_invented_total` for the tags
outside the person's palette. The browser's twin (`lib/live/cue-strip.ts`, one
corpus with the server's) re-shows a caption line from everything it heard, so a
tag split across fragments never shows, and shows at once the row the archive
holds; the archive request carries the turn as transcribed, for the server to
count. The person's words, and a `prose` session's, are kept as transcribed.

## The voice sessions' bounded context (ADR-301)

The phone's Live mode (ADR-301) gave the browser's live mode a sibling on
another line, and what the two share moved OUT of `live/` into
`domains/voice_sessions/` (values and queries: `VoiceSession`,
`VoiceTranscript`, the projection corpus shared with `lib/live/delegation.ts`,
the summary queries, the delegation block of the mandates, `bridge_lines()`
and `tone_lines()`) and `infrastructure/scheduler/` (the runners:
`voice_session_closing.close_voice_session`, ONE closing policy per mode
whichever the carrier — the browser's `end` and the phone's post-call webhook
call it —, `voice_learning` for what the voice-only words teach, each thing the
person said read as a typed turn would be (ADR-299, amendment 2026-12-21),
`voice_relay` for the direct policy, `voice_delegation` for the
phone's server-side bridge). `live/service.py` shrank (594 → 547 SLOC),
`live/summary.py` and `live/learning.py` are gone. See
`docs/technical/TELEPHONY.md` § « Live mode » for the phone's half and
`docs/architecture/ADR-301-Voice-Sessions-One-Policy-Per-Mode.md` for the
decisions.

## Standby and wake (ADR-329)

A session **sleeps** on its model's silence timeout, on a page hidden past
`LIVE_HIDDEN_GRACE_SECONDS`, or on the band's « standby » door; only the person
ENDS it. Asleep, it holds no provider connection, so nothing of the provider
runs or bills.

```mermaid
stateDiagram-v2
    live --> standby: silence / hidden page / button
    standby --> connecting: phrase or « Wake up » (POST wake)
    connecting --> live: provider ready
    connecting --> standby: provider refused twice (wake_failed)
    standby --> ended: End, or LIVE_STANDBY_MAX_SECONDS of unbroken sleep (expired)
```

- **Standby** (`POST /live/sessions/{id}/standby {reason, provider_conversation_id}`): the
  browser closes the provider connection, the microphone and the queued voice and archives the
  turn FIRST, then tells the API. The record banks its awake time, names the closed
  connection's provider conversation, leaves `live:active` for `live:standby` and lives to the
  standby bound. Idempotent. A DIRECT session's words since its last wake are drained in one
  command and relayed as the person's own turn off the request path (`relay: scheduled` /
  `empty`); each fate is kept for the closing card.
- **Wake** (`POST /live/sessions/{id}/wake {reason}`): refused in order — `session_awake`,
  `session_expired` (asleep past its cap: the extension is offered, then the wake runs again),
  `mint_rate_limited`, `instance_busy` — then the setup is re-rendered at the wake's instant,
  an agent-bound provider learns its tools, a credential is minted, and only then is the record
  written awake, its cap shifted by the length of the sleep. The browser connects on the kept
  resumption handle, then once more without it on a fresh credential; refused twice, the
  session sleeps again (`wake_failed`). Asleep, the credential renewal, the offer exchange, the
  tool door and the turns door refuse with `session_standby`; an extension moves the cap without
  minting.
- **The wake word** of a sleeping session is the classic voice mode's engine
  (`WakeListener`, [VOICE_MODE.md](VOICE_MODE.md)) on a capture of its own, in the interface's
  language, on a visible page only, released before a wake; the chime plays once a phrase-woken
  session can hear. Where no phrase can listen, the band points at « Wake up ».
- **The figures are the awake ones**: the card's duration, the decision row, the duration
  histogram and the band's meter; the card names the sleeps and quotes the recap of every
  standby relay that could not run; the vendor's bill sums every conversation the connections
  opened, all or nothing.
- Metrics: `live_session_standby_total{provider,reason}`,
  `live_session_wakes_total{provider,reason,outcome}`, `live_sessions_standby`; three panels on
  dashboard 30.

## The camera (ADR-299 amendment 2026-12-04)

A model that SEES may be shown the person's camera — the webcam on a desktop, the phone's
camera in the web app and in the shells — while it talks with them.

- **Offered by the start, never by the browser alone**: `domains/live/video.py::video_input_for`
  publishes `LiveConnectionStartResponse.video` (`LiveVideoInput`: `frame_interval_ms`,
  `max_edge_px`, `jpeg_quality`, `resolution`) only where `LIVE_VIDEO_ENABLED` is on, the model
  declares `LiveModelCapabilities.video_input`, and the session's `LiveRates` carry
  `video_input_unit_price`. A missing fact = no field = no camera control.
- **A model sees by its catalogue row** (amendment 2026-12-18): a provider declares what its
  WIRE carries (Gemini's socket still images, GPT-Live's connection a track, Fish Audio's and
  ElevenLabs' nothing), and `video_input` is the row's `supports_vision`
  (`domains/live/model_vision.model_sees`, read from `ModelCapabilitiesCache`): the capability
  the administrator sees under « Capabilities », edits, exports and imports with the workbook.
  A model the catalogue lacks, or holds inactive, sees nothing. Migration `d8f3d6a7cb97` wrote
  « yes » on the six rows that take images and said « no » (Gemini 3.8 Live and its Extended
  Thinking, the three 2.5 Flash native audio rows, `gpt-realtime-1.5`).
- **The camera rate is a tariff column** (`llm_model_pricing.video_input_unit_price`, migration
  `c63f9e1ad2b8`): the admin form and its table, the workbook (a cell emptied clears it), the
  pricing cache, `LiveRates`. It is stated in its row's unit (amendment 2026-12-18, migration
  `def90e92e5b5`): per 1M image tokens on a token-billed row, per minute (hour) the camera is
  shared on a time-billed one, labelled so in the admin form. A rate is never inherited across
  a change of unit (`VideoRateMergeError`): an update switching the unit restates or clears it.
  Every live tariff states it (owner request 2026-12-18, migration `d2e10cbe3dd4`): 0 where the
  model takes no camera, its vendor's price elsewhere; an empty rate means « not stated » and
  offers no camera, a 0 on a model that sees would offer it free
  (`test_live_video_pricing_migration_guard.py` holds the bundle to both, against the rows'
  `supports_vision`). In the admin form a live model that takes no camera states 0 when its
  cell is left empty, and the cell is required where the vision capability says it sees
  (`videoRateRequired`, `buildVideoPricePayload`).
- **One owner** (`lib/live/session-camera.ts`, `LiveCamera`, held by the controller): off at
  every start; `toggleCamera()` turns it on only while the session is `live`; `switchCamera()`
  reopens on the other side where `countCameras()` saw two AND the open track reports its
  `facingMode` (a phone; a desktop webcam reports none, so « the other side » could reopen the
  same one); `stop()` at the standby, at every close, and when the page is hidden with the camera
  on — one still opening is let land (a system permission sheet can hide the page; a page that
  stays hidden sleeps past the grace, the camera with it); `interrupt()` when the PROVIDER closes
  a connection the session resumes: the resumed connection gets no image (production 2026-12-04:
  every image the provider refused closed it again, eleven reconnections in forty seconds, until
  the per-account credential limit ended the session). A start that resolves after a change of
  mind is released at once (a generation counter). A refusal is published once, by its kind
  (`denied` for `NotAllowedError` / `SecurityError`, `unavailable` otherwise, `interrupted` for a
  lost connection), for one toast.
- **Still images, or a track** (`lib/live/camera-capture.ts`): `getUserMedia({audio: false, video:
  {facingMode: {ideal}}})`. On a wire that carries the camera as a track (`LiveTransport.
  setVideoTrack`, GPT-Live over WebRTC) the capture is the stream alone, no `onFrame`: its track
  is handed to the connection (`LiveCamera.carry`) and taken back at every release, one change at
  a time (`attachVideoTrack`). On an image wire: into an off-screen video, drawn on a canvas
  bounded to `max_edge_px`,
  encoded as JPEG at `jpeg_quality`; the first image at once, then one per `frame_interval_ms`;
  one encode at a time (a slow device skips a frame, never queues one). The side reported is the
  track's own `facingMode` when the browser gives one, else the side asked: the preview mirrors
  the camera that opened. The controller sends an image only while the session is `live`.
- **The wire** (`lib/live/transports/gemini-ws.ts::sendVideoFrame`): `{realtimeInput: {video:
  {mimeType: 'image/jpeg', data}, mediaResolution: {level}}}` — the resolution with EACH image,
  so the setup of a session that never shows anything is unchanged. `mediaResolution` is the
  MediaResolution MESSAGE: measured on a real gemini-3.8-live session (2026-12-04, the owner's
  key, approved), the bare enum the first release sent closed the socket at the first image
  (1007 « Invalid value at 'realtime_input.media_resolution' »); `{level}` is accepted and
  applied — 266 image tokens at `low` and `medium` alike, 540 at `high`, the same at 640×480 and
  768×576. A transport whose provider reads no image has no `sendVideoFrame`.
- **The track wire** (`lib/live/transports/openai-webrtc.ts`, amendment 2026-12-18): where the
  start published a policy, `connect` adds `addTransceiver('video', {direction: 'sendonly'})`
  before the events channel and the offer (the vendor's order: video negotiated « without
  opening the camera »); `videoTrackReady` reads the transceiver's `currentDirection` after the
  answer, and a connection the provider answered without video offers no camera
  (`videoPolicyFor`). `setVideoTrack(track | null, notice)` replaces the sender's track and,
  on a change of state, sends `session.thinking.append` (`delegation_id: null`) with
  `camera_shared` / `camera_stopped` from `GET /live/config` (`camera_lines`, `live_lines.txt`):
  the earlier images stay in the model's conversation. Before a track travels, the sender is
  held to the published policy (`trackSendBounds`): `maxFramerate` = 1000 / `frame_interval_ms`,
  `scaleResolutionDownBy` bringing the track's longest edge to `max_edge_px`, never enlarging;
  the capture marks the track `contentHint = "detail"`. A refused bound still carries the camera,
  at its own pace, logged as `live_video_track_bounds_refused`. The vendor states no resolution
  or frame rate (its model « samples and resizes incoming video frames »); measured in Chromium
  (2026-12-19, fake camera, loopback, H.264): 640×480 at the browser's 20 images a second sent
  184 kbit/s, at one a second 25 kbit/s.
- **A provider close is said**: the controller keeps the provider's last close word
  (`close 1007: …`) and sends it as the end's `detail` when nothing else explains the end — a
  failed resumption reads `reconnect failed after close …` in the API's log.
- **The meter**: `promptTokensDetails` entries of modality `VIDEO` or `IMAGE` count as
  `videoIn`, priced at `video_input_unit_price`; image tokens with no image rate make the cost
  read unavailable. On a time-billed tariff the provider reports nothing of the camera: the
  store counts the stretch from the change the wire carried to the change that took it back
  (`videoSharedMs`, `videoSharedSince`, banked at a standby and at the end), and
  `meterCost(meter, rates, seconds, videoSeconds)` adds it at the rate per the unit — the
  band and the spend ceiling read the same figure; shared seconds with no rate read
  unavailable.
- **What the person sees**: the band's camera button (`live.camera.toggle`, one constant name,
  `aria-pressed`, hidden asleep or where nothing is offered), the preview (mirrored for the
  front camera) with its witness `live.camera.on_notice`, the « other camera » button where
  there are two (`components/live/LiveCamera.tsx`).
- **Shells**: Android declares `CAMERA` (the WebView's video capture is granted only then) with
  `android.hardware.camera` not required; iOS's `NSCameraUsageDescription` names the photo and
  the live camera.

## Backend (`apps/api/src/domains/live/`)

| File | Role |
|---|---|
| `router.py` | `/live/*` under `capability_dependencies(LIVE)`: config (every enforced bound, published — the per-model duration bounds and the « no limit » value included — and the delivery notes, one per tone register), models discover / published voices / voice sample (before the connector exists, `provider` in the payload), connector activate, `GET /connectors` (every active one and the account's choice), `PUT /connectors/{provider}`, preferences, sessions (start, credential renewal, **offer exchange**, extend, turns, end). No execution route: a delegated request goes through `POST /chat/stream` with the person's own cookie. |
| `connector_service.py` | `LiveConnectorService`: everything that exists BEFORE a session — the activation door (key verified by the listing, voice checked against the vendored list, thinking level against the model's ladder, model probed by the provider), the account's provider choice (`chosen_connector`, `users.live_preferences.provider`), the union of the models the active keys discover, the voices of one provider, the voice sample on the person's key, the three reflexes. Composed by `LiveService`, never re-implemented. |
| `model_settings.py` | **A connector remembers EVERY model it was set up on** (owner decision 2026-09-19): `connector_metadata = {model, models: {name: {voice, thinking_level, idle_timeout_seconds, session_max_minutes}}}`, read through `read_models` (the previous top-level shape still read, never written), written through `write_models` as a NEW dict. A model switched to comes back with its own voice and durations; the two durations are per model, `0` = no limit, within bounds shared with the instance settings (`LIVE_SESSION_MAX_MINUTES_MIN/MAX`, `LIVE_IDLE_TIMEOUT_SECONDS_MIN/MAX`, ADR-184: the schema refuses the gap between « no limit » and the minimum, 422). **The spend ceiling is the CONNECTOR's** (wave 3, owner decision: provider granularity): `session_budget_eur`, optional, beside the models (`read_session_budget` / `write_session_budget`), bounded by `LIVE_SESSION_BUDGET_EUR_MAX` (published as `session_budget_eur_max`), published by the start and enforced by the browser's meter (outcome `budget_reached`). |
| `pricing.py` | **A live model of a `tariff`-billed provider is offered and started only when the tariff table declares it** (wave 3, owner rule 2026-09-19; a `vendor`-billed provider's models — ElevenLabs agents — are outside this rule, offered whatever the table holds, started with `rates` null): `rates_for(model)` reads the pricing cache (`get_cached_model_price`, exact name then normalised, the ADR-228 rule) into `LiveRates` — text rates, the audio pair, the USD→EUR rate — published by `POST /live/sessions`; `split_priced` partitions a key's discovered models into `models` (offered) and `unpriced` (named in the listing, never offered; the connector form says so instead of « invalid key »); `_check_choice` and the start refuse an undeclared model with `model_unpriced` (409). **« Declared » means the tariff can price a LIVE session**: a per-minute/hour unit, or a token-billed tariff WITH its audio pair — the text rates alone would leave every turn's cost unavailable and a spend ceiling unenforceable, so such a row does not declare a live model (the sentence names the rule). The tariff table gained `audio_input_unit_price` / `audio_output_unit_price` (migration `f1a3c5e7b9d2`, the seed's live rows, the admin form and the workbook — schema v3): a speech-to-speech model bills its audio beside its text, both or neither, `per_1m_tokens` only; a minute-billed model (`gpt-live-1`, `per_audio_minute`) declares none. The vendors' published rates, read 2026-09-19: Gemini 3.8 Live / Extended Thinking / 3.1 Flash Live text 0.75 / 4.50, audio 3.00 / 12.00 USD per 1M; Gemini 2.5 Flash native audio text 0.50 / 2.00, audio 3.00 / 12.00; GPT-Live 0.05 USD per minute, transcripts included. GPT-Live-1.1 (read 2026-12-02, carried to upgraded instances by migration `3cb8a9b75bd0`): the same 0.05 USD per ACTIVE minute, billed per second; its 0.02 standby rate (a WebRTC session whose inference is paused) is not expressed, since LIA's standby holds no provider connection (ADR-329). Gemini Live 1 (read 2026-12-17, migration `7f3e2b9c5d14`): Gemini 4 Live's list prices, audio pair and image rate, plus a cache read at a 95 % discount (0.0375 on text). The vendor states ONE discount for every modality (its 0.15 audio and 0.05 image cache prices are the same 5 %), so the text pair carries it: `cache_ratio` (`cached_input_unit_price / input_unit_price`, 1 when no cache price is declared) is published with the rates, and the meter (`lib/live/meter.ts`, `cacheRatio`) bills the share of each modality `cacheTokensDetails` reports as cached at that ratio — a share it does not attribute stays at the full rate. The Theatre's server mirror (`training/live_usage.estimate`) receives the same shares (`cached_text_in`, `cached_audio_in`) and bills them alike. A vendor whose cache discount differed by modality would need a price per modality: none LIA offers here does (Gemini 2.5 native audio, 3.8 Live and 4 Live publish no cache price). GPT-Live-1.2 (read 2026-12-18, migration `def90e92e5b5`): the same 0.05 USD per active minute, and the camera priced by the minute shared, 0.02 USD on top (« $0.07 per minute while sharing video »), in `video_input_unit_price` on its `per_audio_minute` row (ADR-299 amendment 2026-12-18). Gemini Live Duplex 1 (same migration as Gemini Live 1) is priced by its session time, 0.09 USD per minute with audio alone, the camera's minute and the thinking tokens not expressed; no session can open it (see `providers/gemini.py`). |
| `service.py` | `LiveService`: the session lifecycle — the session claim (Redis owner token, instance cap, mint rate limit; one voice session at a time — a start is refused beside an awake session or a phone call in flight, a sleeping one is superseded, `end_current` ends what the account holds on the person's word, ADR-301 amendment 2026-12-16; a start that names a device's key supersedes an awake session too, ADR-424 amendment 2026-12-22), the mint with the rendered mandate (a nonce kept on the record for an `offer` connection; LIA's inner state read through the psyche engine's own block), credential renewal for the SAME record, the offer exchange (nonce consumed BEFORE the provider is asked), the extension (re-mint on `token` only), turn archiving, the closing card with EXACT figures, the decision row, the learning pass. **The cap is the MODEL's** (`session_max_minutes`), and `0` means the cap ROLLS: the credential and the record still carry one (a slice of `LIVE_EXTENSION_MINUTES` — a provider token cannot outlive its expiry, and a key with no TTL is never written) that the client renews in silence; the record says so (`unlimited_cap`), a renewal is never counted as the person's extension (the card would say « extended 5 times » about a session nobody prolonged) and the metric names the kind (`live_session_extensions_total{kind=explicit|rolling}`). The start hands the client the model's `idle_timeout_seconds` (`0`: no silence clock at all). |
| `mandate.py` | The live system prompt (`prompts/v1/live_system_prompt.txt`) rendered with the person's name, language, local time, the voice sessions' **personality block** (ADR-373), the **cue block** of a `cues` session, **LIA's inner state** (`{psyche_block}`: the psyche engine's own `<InnerVoice>` block, the one the reminders and the proactive messages carry — placed verbatim when the engine hands one, nothing said otherwise) and ONE delegation verb per wire (`delegate_by_call` / `delegate_native`, `live_lines.txt`); the delegation block per wire and capability; the **delivery-note rule** (`tone_note_call` / `tone_note_native`, emitted only under `EXPRESSIVITY_ENABLED`); the `send_to_lia` declaration (`NON_BLOCKING`); the bridge lines; the **tone lines** (`live_tone_lines.txt`, one per register of `TONE_REGISTERS`, a guard holds the file complete and closed); the sample's greeting. |
| `providers/protocol.py` | `LiveProvider` (`connection`, `delegation_wire`, `billing` — `tariff` or `vendor` —, `default_model`, models, voices, `knows_voice`, `thinking_levels_of`, `capabilities_of`, `build_setup`, `mint`, `sample_voice`, `probe`), `OfferExchanging` (`exchange_offer`) for `offer` connections, `VendorBilling` (`conversation_bill`) for a `vendor`-billed provider, `AgentSyncing` (`sync_agent`) for a provider whose sessions run on the person's agent, and the setup-inputs pair (`setup_inputs_to_dict` / `setup_inputs_from_dict`, pinned by a round-trip equality test — a DIRECT session keeps `direct_tools` and no `tool_declaration`). `LiveModelCapabilities` gained `direct_tools` and `portal_voice` (wave 4), then `vendor_billed` (2026-09-20). |
| `providers/gemini.py` | Gemini: the ephemeral token (`uses=1`, constrained), the documented capability rows per family, the vendored voices, the TTS sample. Gemini 4 Live (read 2026-12-04, priced by migration `d4f7a2c9e1b3`) runs its fast default mode alone: a `thinkingLevel` would switch it to Extended Thinking's lifecycle (`NON_BLOCKING` only, no scheduling, `interactionStatus`), which a per-model row cannot state, so no level is offered and none is sent. Gemini Live 1 (read 2026-12-17, priced by migration `7f3e2b9c5d14`) keeps that row and that rule, with two differences of its own: a declaration naming no `behavior` is `NON_BLOCKING` there (a direct lookup is answered while the voice says it is checking), and `toolCallCancellation` comes only for a function declared `BLOCKING`, which LIA never declares (`cancels_on_interruption` false). The key's listing states NO action for it (measured 2026-12-17: `supported_actions` empty, while LIA's setup was accepted on the Constrained socket with a single-use token the same day), so the listing's missing method is supplied by a declaration, exact name by exact name (`LIVE_BIDI_MODELS_LISTED_WITHOUT_ACTION`), never inferred. Gemini Live Duplex 1 is served by the Live Interactions API alone (`/v1beta/interactions`), never by `BidiGenerateContent`: the listing does not offer it and no rule describes it — opening it is a wire of its own (interaction created server-side, an interaction-scoped token, other events), not a row. The listing lives in `infrastructure/llm/providers/gemini_live_listing.py`, shared with the API-key verifier so `connectors` never imports `live`. **No `enableAffectiveDialog`, on purpose** (measured 2026-09-19, see below; a negative test pins it). |
| `providers/openai_live.py`, `providers/openai_live_socket.py` | GPT-Live: the `session` object with `delegation: {type: client}`, the nonce as credential, the offer exchange (`POST /v1/live/sessions`), the vendored voice table (`providers/openai_voices.py`: 38 voices read 2026-12-18, a language, a region and a presentation each — Spain and Mandarin Chinese have voices of their own since), the probe and the sample over a server-side WebSocket (input silence at real-time pace, the sentence through an instruction append, the continuous output trimmed by `infrastructure/media/pcm.py`). Its WebRTC connection carries a camera track for a model whose catalogue row sees (`supports_vision`: `gpt-live-1.2`, whose page lists video in; ADR-299 amendment 2026-12-18); the setup carries nothing of the camera. The listing lives in `infrastructure/llm/providers/openai_live_listing.py` (a transcription model under the live prefix is dropped). |
| `providers/elevenlabs_live.py` | ElevenLabs Agents (wave 4): the agents as models (`label` = the agent's name; the listing in `infrastructure/llm/providers/elevenlabs_live_listing.py`, shared with the key verifier so `connectors` imports neither `live` nor `telephony`), the initiation frame with the prompt and an empty greeting, the signed URL as credential, `expression_dialect` (the agent's speaking engine), `sync_agent` (the frame's permission merged, the default persona off and the palette where they drifted, client tools by fingerprint of their bodies, a recorded set held against the workspace and repaired before the attach, `tool_ids` = EXACTLY this session's set, what LIA left released without force), the probe over aiohttp after granting the frame's permission, no sample (`portal_voice`). The agent doors it needs (`get_agent`, `signed_url`, `patch_agent`, `create_tool`, `update_tool`, `set_agent_tool_ids`, `list_tools`, `release_tool`) are the phone's `telephony/client.py`, and the verification of a set the phone's `telephony/workspace_tools.py`. |
| `direct_mandate.py`, `tool_door.py` | The DIRECT session (wave 4, above): the mandate, the declarations, the context block; the tool door. |
| `session_store.py` | `LiveSessionRecord` (claim + record, `live:session`, USER_RUNTIME; TTL = cap + `LIVE_SESSION_RECORD_GRACE_SECONDS` awake, the standby bound + the same grace asleep — `life_seconds`; `nonce` / `nonce_until` for an offer connection; `mode`; the standby fields `standby_since`, `awake_since`, `awake_seconds`, `standbys`, `provider_conversation_ids`, pinned by the round-trip test; `rewrite` under the claim), the active set (`live:active`, GLOBAL), the standby set (`live:standby`, GLOBAL, the gauge's source), the lookup budget of a direct session (`live_tools:<session>`, USER_RUNTIME), a direct session's kept turns (drained atomically at a standby) and the fates of its standby relays (a list of its own). |
| `video.py` | `video_input_for`: the camera's policy of a session, published only where the deployment allows it, the model sees and the tariff prices an image (amendment 2026-12-04, above). |
| `model_vision.py` | `model_sees`: whether a live model takes images — its catalogue row's `supports_vision`, the one source the providers' `video_input` reads (amendment 2026-12-18). |
| `standby.py`, `session_end.py`, `setup_render.py` | The standby and the wake (ADR-329, above); the end, measured on the time awake with the sleeps named; the setup rendered at an instant, ONE function for the start and every wake. Extracted from `service.py`, which only routes to them. |
| `opening_clock.py` | **What an opening costs before the person can speak** (latency lot 0, 2026-12-16): `OpeningClock` times every phase of a start, a wake, a reconnection and an offer exchange (`admit`, `retire`, `reserve`, `credential`, `render`, `agent_sync` — the engine read and the agent's preparation, on an agent-bound provider only —, `claim`, `mint`, `finish`, `offer_exchange`, and `total`) and reports them ONCE: the log line `live_opening_timed` (milliseconds per phase, never a word of the setup) always, `live_opening_phase_seconds` only for an opening that returned its credential — a refusal's truncated phases would drag every quantile down. The browser's stages from the start click (`minted`, `media`, `connected`, first time only: `lib/live/opening-timings.ts`) travel with the end request's `opening` and land in `live_client_opening_seconds`; a figure off `[0, LIVE_OPENING_STAGE_MAX_MS]` is dropped, never refused, so a diagnostic never costs the closing of the books. The direct context logs each section's milliseconds (`owner_context_read`, shared with the phone), and every request of the two agents APIs its route, status and milliseconds (`voice_vendor_request_timed`, `voice_sessions/vendor_timing.py`). Measured in dev the same day (median, click → able to speak): Fish Audio direct 4.6 s (agent 2.2 s, session 0.8 s, mandate 0.67 s), ElevenLabs direct 2.9 s (agent 1.6 s), Gemini direct 2.2 s (mandate 0.62 s, socket 0.9 s), GPT-Live 2.1 s (offer 0.66 s, WebRTC 1.1 s); the direct context is its agenda (0.54 of 0.59 s). So `agent_overlap.py` prepares a DIRECT session's agent while its mandate renders, on the opening's tools derived once (`direct_inputs`, an empty mandate): a refused preparation cancels the render, a failed render never cuts the preparation, both settle before the claim. The vendor timings then showed a Fish Audio direct start reading its 74 recorded tools one `GET` each, every one building an `httpx` client and its TLS context (7 ms median, up to 243 ms, about 1.15 s of the worker's event loop per start): the voice clients take the process's shared HTTP/1.1 context (`infrastructure/utils/tls_context.py`), and `fishaudio_workspace.read_opening` reads the version, the agent and the recorded tools side by side, awaited in their former order so the refusal said is unchanged. A second series (2026-12-17) showed about one vendor read in fifty waiting 2 to 2.6 s at both vendors, the connection never the cause (640 DNS, TCP and TLS setups from the container, none over 60 ms): `vendor_timing.send_to_vendor` sends a read still unanswered after `VOICE_VENDOR_READ_HEDGE_AFTER_SECONDS` a second time, the first answer winning (`voice_vendor_read_hedged`); a write is sent once. The same series found every ElevenLabs palette write refused, 23 tags for a limit of 20 (ADR-373 amendment 2026-12-17). A direct mandate's context block is read from the opening's first instant (`agent_overlap.context_read_ahead`), beside the key, the engine's expression and the personality it never needed. After these, measured in dev (median, server): Fish Audio direct 1.91 s (3.96 s before), ElevenLabs direct 0.99 s (2.37 s). Every `httpx` client of the API takes the shared TLS context, held by `test_tls_context.py` (a client that verifies otherwise says so with its own `verify=`; an HTTP/2 one builds its own). The page starts the player's warmup and the configuration read together, and a closed tab ends its session on a `keepalive` request at `pagehide` (`LiveSessionController.leavePage`): no unmount runs there, and an awake session would refuse the next start. A Fish Audio tool listed with the `updated_at` recorded when it was last read in full and held LIA's body is not read again (`fishaudio_workspace.read_recorded`, `kept_stamps`, connector metadata `fishaudio_live_tool_stamps`): measured on a throwaway tool, any rewrite moves the stamp, an identical one and the portal's save included; a tool the listing does not show is read by id, so a listing never declares a tool lost, and a tool LIA rewrites is read in full at the next opening; the stamps are trusted for a day after the last full read (`FISHAUDIO_LIVE_TOOL_STAMPS_TRUST_SECONDS`, `fishaudio_live_tools_full_read_at`), so a change the vendor made without moving one is still seen within a day. A Fish Audio Live agent opens as its portal says (ADR-373 amendment 2026-12-17 (b)). On a slow evening sound reads took up to 1.2 s and the 0.6 s hedge doubled a fifth of them for nothing: it waits 1 s. GPT-Live sends its offer with the first ICE candidate (1-5 ms) instead of the whole gathering (141-156 ms, measured in Chrome on the transport's own peer); the vendor's example sends none. |
| `preferences.py`, `errors.py` | As in ADR-299: the four reflexes plus the provider choice, the coded refusals (`credential_invalid` for a used or stale nonce). The exact figures of the card are `domains/voice_sessions/summary.py`'s, the learning pass `infrastructure/scheduler/voice_learning.py`'s. |
| `infrastructure/observability/metrics_live.py` + dashboard 30 | The row « Opening latency »: the server's phases of a start (p95), the server's openings by door and the browser's stages from the click (p50 / p95). Sessions by outcome, mints by outcome (`mode_unsupported` among them), active sessions, duration, extensions by kind (`explicit` / `rolling`), voice samples, **offer exchanges**, archived exchanges, **direct-session lookups** by provider and outcome. |

**Measured** (each a rule in the code, its date in the comment):

- 2026-09-18 (Gemini): the constraint does not lock the instruction; a used token cannot reconnect; an unknown voice is accepted in silence; only the `…Constrained` method accepts a token; the frames are BINARY.
- 2026-09-19 (Gemini, wave 2): an open socket dies at the token's expiry (1011) → an extension re-mints and the client reconnects on the handle; a correction while a delegation runs is a SECOND `toolCall`, never a cancellation; Extended Thinking refuses `scheduling` and requires a thinking level; `gemini-3.1-flash-tts-preview` blocks the sample sentence, `gemini-2.5-flash-preview-tts` speaks it.
- 2026-09-19 (emotion in the voice, owner question 5): Gemini's `enableAffectiveDialog` is a FALSE POSITIVE at `setupComplete` — on the browser's own path (token-constrained socket, `gemini-3.8-live`) the flag earns a `setupComplete` and then closes the socket 1007 « invalid argument » at the FIRST thing the model must answer: a `clientContent` text turn, a `realtimeInput.text`, a SPOKEN question (the sample's TTS fed as 16 kHz PCM) alike; only silence survives it; v1beta and v1alpha, with or without the flag in the token constraint. Without the flag the same spoken question is understood, delegated, and **a function response carrying `{result, tone}` is accepted and restituted** (three runs, 384–545 kB of audio, the transcript the answer in the voice's own words). So the emotion comes from the MANDATE (LIA's inner state) and from the NOTE beside each result; the effect on the audio itself has no oracle and is not claimed.
- 2026-09-19 (the « biiiip »): the owner heard quarter-second beeps on every session on Chrome 152.0.7977.83. The raw provider audio captured on the socket (7 s, 21 chunks of 120–640 ms) holds no sustained tone and no boundary discontinuity; a Chromium 148 rendering of the same chunks through the previous player is clean; the community measured the same build replacing the start of a scheduled chunk with one render block repeated (discuss.ai.google.dev 180487, 181671 — « MEEP », AI Studio affected too, Chrome 151 and Canary 153 not). The tap this repository can place (a `ScriptProcessor` before the destination) did NOT reproduce it in four headed sessions on that build, so the fix rests on the community's measurement and on removing the pattern the defect needs: one worklet, no chunk scheduling. A worklet session was then replayed on the same Chrome 152 (three spoken questions, 46 chunks, the answer restituted, no repeated block, the same gap profile as before).
- 2026-09-19 (a session the provider closed in five seconds, twice): the API's log said `provider_closed` and nothing else. `LiveEndRequest.detail` now carries the client's technical word (`close 1007: …`, bounded by `LIVE_END_DETAIL_MAX_CHARS`), logged, never shown.
- 2026-09-19 (the meter, wave 3): Gemini's `usageMetadata` arrives once per model turn as `{promptTokenCount, responseTokenCount, totalTokenCount, promptTokensDetails: [{modality: TEXT|AUDIO, tokenCount}], responseTokensDetails: [...], thoughtsTokenCount}` — measured on a real session: 1 227 prompt tokens (974 text + 198 audio + 55 unattributed), 68 response (48 audio), 115 thoughts on the first turn, 1 342 / 160 / 72 on the second; the prompt is the WHOLE context re-billed on every turn, so the meter ADDS the turns and shows the last `totalTokenCount` as the context. Unattributed prompt tokens are counted as TEXT (the cheaper rate — the meter never over-reports on a guess). Gemini bills its transcriptions at the text output rate (Google staff, forum 140340) and GPT-Live includes them in its per-minute price, so **the captions are not an option**: switching them off would save nothing on GPT-Live and would remove what the delegation, the archive and the request composition need on both wires. A real session on the owner's Chrome (153.0.8010.53 by then) drew the meter per turn: `0 IN` → `1 580 IN · 160 OUT · 0,0025 € · contexte 1 650` → `3 392 · 435 · 0,0068 €` → `5 430 · 670 · 0,0110 € · contexte 2 185`.
- 2026-09-19 (GPT-Live): `session.started` in 1.2–1.7 s over WebSocket; an unknown voice refused BEFORE the start (`forbidden`), an unknown model `invalid_model`; `session.instructions.append` needs `delegation_id: null` and `content`, and a greeting renders only while input audio flows; over WebRTC in a real Chromium: connected in 480 ms, channel open at 640–710 ms, `session.started` on the channel 110 ms later, a spoken question transcribed and delegated BY THE MODEL 6 ms after its last fragment (« Une seconde, je regarde »), our commentary spoken back and acknowledged ten seconds later, `session.closed` 700 ms after `session.close`; the speech endpoint serves none of the live voices.

## Frontend (`apps/web/src/`)

| File | Role |
|---|---|
| `lib/live/types.ts` | The wire contracts, mirrors of `domains/live/schemas.py` (`LiveCredential.connection`, `LiveConnectOptions.exchangeOffer`, `LiveModelCapabilities`). |
| `lib/live/transport.ts`, `lib/live/transports/{gemini-ws,openai-webrtc,elevenlabs-ws,elevenlabs-webrtc,index}.ts` | The `LiveTransport` seam (intentions, never frames) and the four transports; `createLiveTransport(provider, audioTransport)` — ElevenLabs over WebRTC on iOS, its audio `managed` by the vendor SDK. A `LiveDelegation` carries the CALL itself (`call: {name, args}`) on a tool wire, so a direct session reads the tool's name where a delegated one reads the request. |
| `lib/live/camera-capture.ts`, `lib/live/session-camera.ts`, `components/live/LiveCamera.tsx` | The camera (amendment 2026-12-04, above): still JPEG images at the published interval; `LiveCamera`, its one owner (on, switch, stop, the refusal's kind); the band's button, preview and witness. |
| `lib/live/request-composer.ts` | The request of a native delegation, from the input transcript. |
| `lib/live/providers.ts` | The providers the browser speaks: id, connector type, brand, billed account — read by the settings, the connector form and its group; held equal to the API's `PROVIDERS` by the cross-stack guard. `LIVE_PORTAL_VOICE` (`agent`), the sentinel stored for a portal-voiced model, held equal to `ELEVENLABS_LIVE_PORTAL_VOICE`. |
| `lib/live/pcm-player.ts`, `lib/live/mic-capture.ts` | Gapless PCM playback (Gemini) through ONE `AudioWorkletNode` reading a queue of chunks continuously (linear resampling ACROSS chunk boundaries, an exact `drained` report from the render thread, a flush inside the worklet) — never one `AudioBufferSourceNode` per chunk: that shape is the one Chrome 152 (152.0.7977.83, the owner's build) sometimes renders with a 128-sample block repeated ~100 times at a chunk start, the « biiiip » heard on every session (see Measured). The microphone as PCM chunks through the shared worklet, or the bare stream a native transport carries (`pcm: false`). |
| `lib/live/session-machine.ts`, `lib/live/activity-clock.ts` | The session states; `closeDecision`; the silence clock with its holds (speaking, delegating, provider) and countdown. |
| `lib/live/meter.ts`, `lib/live/meter-view.ts`, `components/live/LiveMeter.tsx` | **The indicative meter** (wave 3, owner request; the « never count a personal key's spend » rule amended the same day: a live DISPLAY is not an accounting). The transports normalise the provider's own reports (`geminiUsageReport`, `openaiUsageReport` → `LiveUsageReport`, `onUsage`), the store folds them (`accumulateUsage`: tokens add, a duration replaces), `meterCost` prices them by the `LiveRates` the start published — a cost that needs a rate nobody declared is null, never a partial figure (ADR-185) — and the band draws it UNDER the last caption, set off by a lateral bar (owner placement 2026-09-19), in the chat meter's vocabulary (🟠 IN · 🟢 OUT · euros · context); the captions fold is an icon button like its neighbours. A duration-billed model ticks with the wall clock, corrected upward by the provider's count. Never persisted, never on the closing card. When the connector carries a ceiling, the cost reads « 0,0450 € / 2,00 € » and the controller ends the session at it (`checkBudget`: on every report, and every second on a duration-billed model). |
| `lib/live/delegation.ts` | `DelegationBridge`: the newest request wins, a bounded wait, a pending HITL question as the answer, `flattenForVoice` + `boundToTokens`, and the **delivery note**: the register the answering model declared (ADR-253, read off the live bubble's `metadata.expressivity`, which the reducer copies from the SSE `done` and never persists) mapped through the config's `tone_lines` — on Gemini a `tone` field beside `result` in the function response, on GPT-Live a silent `session.thinking.append` before the spoken one; a late answer (a text turn) carries none. |
| `lib/live/standby.ts` | `LiveStandby` (ADR-329): the standby's policy — the two requests and their refusals, the wake word, the standby bound — over the wire the controller lends it; every step after a wait checks that the session it began for is still the store's. |
| `lib/live/session-controller.ts`, `lib/live/support.ts` | `LiveSessionController`: the browser checked before anything is minted, mint, microphone BEFORE the connection, connect (the exchange door handed to an `offer` connection), turns, delegation, reconnection, idle / hidden / cap / extension timers — the silence clock is the MODEL's (`idle_timeout_seconds` from the start; `0`: none), a rolling cap (`session_max_minutes: 0`) is renewed at the prompt instant without a dialog — the closing card. Tested without React. |
| `hooks/useLiveSession.ts`, `hooks/useLiveAvailability.ts` | The thin React shell (`start(mode)`); « is there an active live connector, on which provider, and can its model hold a direct session? » (`GET /live/connectors` → `{ available, provider, directTools }`). The store carries `pendingStart: LiveSessionMode | null` and `mode`. **The reading follows the Live settings** (owner request 2026-09-19): the voice toggle sits in the dashboard layout and never remounts between the settings and the chat, so its one read kept the old brand on « Session Live (<brand>) » after a provider or model change. `stores/revisionStore.ts` is the seam — a writer BUMPS the resource it changed (`bumpRevision('live_connectors')` on a saved connector, an activation, a live disconnect), a reader hands the revision to its query's `deps`; the vocabulary is a closed type. Journey `e2e/smoke/settings-live-header-menu.spec.ts` (red without the bump, measured). |
| `components/live/LiveBanner.tsx`, `LiveExtendDialog.tsx`, `LiveCaptions.tsx`, `LiveSessionSummaryCard.tsx`, `VoicesProvenance.tsx`, `components/voice-toggle.tsx` | The opaque band above the thread with the idle countdown, the extension dialog, the captions, the closing card, the voice list's provenance, and the toast that greets a session on its OWN `live` status (once per session id); the header's ONE voice icon (a toggle, or a menu of two entries drawn alike with an icon before each: « Spoken replies » and « Live session (<brand>) », named after the provider the sessions open on). **The two voices are exclusive** (owner decision 2026-09-19): asking for a session switches the spoken replies off without a word, the checkbox is refused while a session is open, and the icon shows the live waveform while one runs. No talk mode: a live session is always automatic. |
| `components/settings/LiveModeSettings.tsx`, `components/settings/LiveDurationFields.tsx`, `hooks/useLiveConnectorSettings.ts`, `hooks/useLiveConnectorDraft.ts`, `hooks/useLivePreferences.ts`, `hooks/useVoiceSample.ts` | The « Live mode » section: the union of models grouped by brand, the voices of the provider under edit (a stale listing for another provider is withheld), the sample on every voice change, **a model switched to coming back with what its connector remembers** (voice, level, durations — else the provider's first voice and the instance defaults), the two durations under the billing warning (`0` = no limit; the API's bounds shown, a value in the gap or past the maximum said under the field and withheld from the save; the typed text kept apart from the number so a cleared field never snaps back), the reflexes a provider can honour, the save on `PUT /live/connectors/{provider}`. |
| `components/settings/connectors/LiveConnectorForm.tsx`, `hooks/useLiveConnector.ts`, `LiveConnectorGroup.tsx` | The connector form (told which provider it sets up; key → listing → choose → sample → activate) and its group: the connected ones, and an available card per provider not yet set up. |
| `e2e/smoke/chat-live-session.spec.ts`, `e2e/smoke/chat-live-session-openai.spec.ts`, `e2e/smoke/chat-live-session-elevenlabs.spec.ts` | The hermetic journeys: Gemini played by `page.routeWebSocket` (binary frames) — a delegated session and a DIRECT one (the third menu entry, `{mode: direct}` posted, `toolCall` → the tool door → `toolResponse`, nothing in the thread, no Stop); GPT-Live by a fake `RTCPeerConnection` (the offer exchange, the text-less delegation, the appended answer, `session.close`); ElevenLabs by `page.routeWebSocket` on the signed URL (the initiation first, the pong, `client_tool_call` → the thread → `client_tool_result` with the note, `agent_response` as a caption). |

### Long answers and the optional avatar output

`lib/voice-output/live-pcm-queue.ts` accepts synchronous provider callbacks into
a bounded queue and feeds the avatar in small packets paced by observed playback.
Its limits come from `lib/voice-output/types.ts`; a stalled media clock or full
backlog fails the current production rather than accumulating unbounded audio.
Completion drains accepted packets, while cancellation disposes the queue and its
timer. The output route is chosen once per production: a potentially audible
prefix is never replayed locally after an avatar failure. A subsequent production
can choose local speech. The native provider stream keeps its original owner.

The [speaking-avatar guide](SPEAKING_AVATAR.md) explains the separately controlled
Simli connection, its visible stop acknowledgement and personal cost. Avatar
qualification on real provider media and physical devices remains pending.

## What the thread shows

- A **delegated turn** is a chat turn stamped `live_session_id` with the person's `spoken_text` beside the request (written by the model, or composed from the transcript).
- A **voice-only exchange** is archived as two visible rows (`live_turn`) at the turn's end — `turnComplete` on Gemini, the assistant's quiet on GPT-Live.
- The session closes on ONE card (`live_session_summary`): the outcome, the duration AWAKE, the requests to LIA, the voice exchanges, the EXPLICIT extensions (a rolling cap's renewals are not the person's), the sleeps, and LIA's own spend; a DIRECT session's card also quotes the recap of every standby relay that could not run.

## Bounds, all published by `GET /live/config`

`LIVE_SESSION_MAX_MINUTES` (10) and `LIVE_IDLE_TIMEOUT_SECONDS` (60) are the DEFAULTS a model
starts from — each model of a connector keeps its own two durations, `0` meaning no limit,
within `LIVE_SESSION_MAX_MINUTES_MIN/MAX` (1–240) and `LIVE_IDLE_TIMEOUT_SECONDS_MIN/MAX`
(5–3600), published as `session_max_bounds` / `idle_timeout_bounds` / `unlimited_value` because
they are enforced (ADR-184); the silence is « nobody speaks, LIA neither, no delegation in
flight, no provider processing », with a countdown for the last 5 s; at its end the session
SLEEPS. `LIVE_STANDBY_MAX_SECONDS` (default `LIVE_STANDBY_MAX_SECONDS_DEFAULT`, bounded by
`LIVE_STANDBY_MAX_SECONDS_MIN/MAX`, published as `standby_max_seconds`) ends an unbroken sleep as
`expired`. `LIVE_EXTENSION_MINUTES`
(10, unlimited explicit extensions; the slice a rolling cap renews by),
`LIVE_EXTENSION_PROMPT_SECONDS` (60, below the cap), `LIVE_CONNECT_WINDOW_SECONDS`, `LIVE_HIDDEN_GRACE_SECONDS`, `LIVE_MAX_CONCURRENT_SESSIONS`,
`LIVE_MINT_RATE_LIMIT_*` (the voice sample shares its family), `LIVE_DELEGATION_TIMEOUT_SECONDS`,
`LIVE_DELEGATION_RESULT_MAX_TOKENS`, `LIVE_CONTEXT_TRIGGER_TOKENS` / `LIVE_CONTEXT_TARGET_TOKENS`,
`LIVE_PROBE_TIMEOUT_SECONDS` (the probe, the sample's start, the SDP exchange, the Gemini sample's synthesis),
`LIVE_VIDEO_ENABLED` / `LIVE_VIDEO_FRAME_INTERVAL_MS` (1000–10000, never faster than the vendor's one image a second) /
`LIVE_VIDEO_MAX_EDGE_PX` (256–2048) / `LIVE_VIDEO_JPEG_QUALITY` (0.3–0.95) / `LIVE_VIDEO_RESOLUTION` (`low`, `medium`,
`high`) — the camera's policy, published in the start's `video` rather than here, because it is the session's,
`LIVE_VOICE_SAMPLE_MODEL` (a model the Gemini TTS client speaks — never a preview Google dates for shutdown: the deprecated-model guard reads its default), `LIVE_SESSION_BUDGET_EUR_MAX` (100, the most a connector's optional
per-session ceiling may be). Every refusal is coded (`connector_missing`, `session_in_progress`,
`session_closing` (the last session still closes its books, its words leaving as a turn of the
chat: nothing to end, come back in a few seconds),
`phone_call_in_progress`, `opening_unsettled` (a reservation retained after a credential lost in
transit, with no session to end), `instance_busy`, `mint_rate_limited`, `provider_refused`, `voice_unknown`,
`thinking_level_unknown`, `model_unpriced`, `mode_unsupported`, `session_not_found`,
`session_expired`, `session_awake`, `session_standby`, `credential_invalid`; the browser adds
`unsupported_browser` and `key_ip_restricted` on its own).
`LIVE_DIRECT_TOOL_CALLS_MAX` (60) bounds the lookups of one direct session. The outcomes a session
can end on: `ended`, `expired`, `idle_timeout`, `hidden`, `provider_closed`, `resumption_failed`,
`error`, `mic_denied`, `superseded`, `budget_reached` — one closed vocabulary shared by the API,
the web types and the six locales, held
equal by `tests/unit/domains/live/test_vocabulary_crosses_the_stack.py` and
`lib/live/__tests__/live-labels.test.ts`.

## Discussion binding and recovery

The opening reserves its discussion and revision in PostgreSQL before contacting
the voice provider. Redis retains the same binding; a record from an earlier
release binds to Main once. The provider's conversation identifiers never name
a LIA discussion. Direct-session context, voice archives and delegated turns
use that original binding throughout reconnect, standby, wake and closing.

Each request and background relay owns a separate durable contribution. Closing
refuses new requests but retains the discussion until every contribution has
actually joined. A reset or deletion cannot retire that source in the meantime.
A missing Redis record releases an idle reservation only when SQL confirms no
unfinished work. A completed SQL close can retry removal of its exact Redis
record. Neither a TTL nor the original worker's absence proves that other
workers have stopped.

A standby relay commits its result under the same reservation lock as closing. A recap waiting for the card is encrypted and removed from the work record when the card takes it. A relay that finishes later redraws that same card with the recap and its recorded cost. The work record makes a lost commit acknowledgment safe to retry. Browser synthesis and direct lookups bill the original discussion through the [discussion accounting contract](SECONDARY_CONVERSATIONS.md#target-and-storage).

An unanswered provider operation enters recovery; it is never replayed. From
`apps/api`, operators can inspect its private activity UUID and original worker
boot UUID using `python -m scripts.data.recover_live_session inspect --activity
<activity-uuid> --worker <original-boot-uuid>`. The same command with `quarantine`
withdraws new work. Inspect lists every unfinished worker boot. Only after each
listed worker has been stopped and verified may `close` be used, supplying one
`--confirm-worker-stopped <boot-uuid>` for every listed boot. Closing releases
the reservation, not a claim that the provider succeeded; unknown external
results and an interrupted transcript are not reconstructed or replayed.

A contribution whose creation the server attested (`liveness_attested`) needs no
operator once its worker boot's PostgreSQL session is gone: the next Live start
or reset of the account, its training Live start or run, its erasure, or a start
or wake that finds every awake slot taken closes that dead boot's contributions
with the same transition (`infrastructure/streaming/live_orphans.py`, ADR-378
amendment 2026-12-04). The reservation closes too when it was closing,
quarantined, or never finished opening; a running session keeps its browser.
A contribution a living worker marked unknown keeps the operator path.

Upgrade rollout must drain workers running the earlier code before activating
the new lifecycle: those workers do not register durable contributions. Apply
the migration before starting the new API workers. Rolling back the work table
is refused while a Live reservation is open (even idle) or any contribution
remains unfinished.

## What the live mode does NOT do

- Ordinary Live keeps the provider's tokens and seconds on the current screen: no platform ledger row, `user_statistics` or closing-card figure, because the person's key pays them (owner rule amended 2026-09-19). On a `vendor`-billed provider, the amount comes from the vendor's own bill. By explicit owner decision on 2026-11-17, [Theatre](THEATRE.md) retains those indicative personal figures per repetition for its history, still outside platform billing, quotas and statistics.
- It never runs a tool, holds a credential or writes a register row of its own: the delegated turn does, in the graph.
- It does not bridle the tool set of a DELEGATED session: unlike the phone (ADR-290), the person is at their own screen. A DIRECT session is read-only by construction (wave 4): a mutation asked there is refused in one sentence and pointed at the chat.
- It does not replace the voice mode's push-to-talk (`VOICE_MODE.md`): a third door beside it.
- It does not ask Gemini for `enableAffectiveDialog`: measured to kill the session at the first answer on the browser's path (above). The voice's emotion is LIA's inner state in the mandate and the delivery note beside each result.
- It does not choose the billing model for the person: a provider may bill the whole session (waiting included) or only the exchanges, so the durations are the person's, under a warning that says exactly that.
- Measured in the Android shell (2026-09-19, `task mobile:probe:android`): the engine produces a WebRTC offer with a data channel (`webrtc_offer=offer`) and loads an AudioWorklet module from a `blob:` URL under the production CSP (`audio_worklet_blob=loaded`), beside the WebSocket that leaves the page. Not measured yet: the same two on iOS (the probe needs macOS), and a full session with a credential in either shell.
