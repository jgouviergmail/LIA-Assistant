# The companion follows the account's Live direct choice — design

- Date: 2026-12-17
- Status: approved by the owner on 2026-12-17 (« je souhaite que le device ne code pas le choix en
  dur mais s'aligne sur le paramétrage actif dans LIA »; Q1 and Q2 accepted, Q2 as amended:
  the cost and the ceiling are kept on the device's own screen, never on the closing card).
- Amends: [ADR-424](../../architecture/ADR-424-Audio-Direct-A-Device-Key-Opens-The-Persons-Live-Direct-Session.md)
  (the device names a provider) and the companion design
  ([2026-12-15](2026-12-15-companion-device-live-direct-design.md), non-goal « providers other
  than Fish Audio on the device »).
- Constraint (owner): no regression in LIA; the browser's paths stay exactly as they are.

## 1. Intent

A Live direct session opened from a device runs on the provider and model active in the
account's Live settings, as a browser session does. Nothing is fixed in the firmware. A model the
device cannot speak is refused at the opening, in words the device shows.

## 2. Facts the design rests on (read in the code, 2026-12-17)

- The sound of a direct session goes from the client to the provider, never through LIA, so a
  client speaks each provider's own audio protocol (ADR-299, ADR-300).
- Wires today (`audio_transports` of each provider): Fish Audio agents `webrtc` (a LiveKit room);
  Fish Audio Realtime `websocket`; Gemini Live `websocket`; ElevenLabs agents `websocket` or
  `webrtc`; GPT-Live `webrtc` through an offer exchanged by LIA (no direct mode on it).
- The device door already refuses a model on another wire than its provider's own
  (`device_wire_unsupported`, `live/session_start.py`).
- A direct session declares 60 tools: about 51 KB of declarations in the Gemini and Realtime
  setups, plus a mandate of at most about 15 KB (`telephony_self_context_max_tokens`). The device
  reads 16 KB of an answer today.
- Gemini reconnects through a fresh single-use credential with a resumption handle; the browser
  asks `POST /live/sessions/{id}/credential`, a route the device door does not have.
- The Realtime token is bound to LIA's web origins whenever they are configured.
- The browser's meter prices the session from the provider's usage reports and the published
  rates, ends it at the connector's per-session ceiling, and shows the vendor's bill returned at
  the end; nothing of it is recorded (ADR-300 wave 3).

## 3. Decisions

1. **A wire is declared, never inferred.** Every Live provider declares a stable name for each of
   its audio transports (`LiveProvider.wires`): `fishaudio-agent`, `fishaudio-realtime`,
   `gemini-live`, `elevenlabs-agent-ws`, `elevenlabs-agent-rtc`, `openai-live-rtc`. A unit guard
   holds them complete (one name per declared transport) and unique.
2. **The device declares the wires it speaks** (`wires`, in its order of preference). With `wires`,
   the door opens on the account's choice (or on `provider` when also named), on the first wire of
   the device's list the chosen model's provider declares; none: `device_wire_unsupported` (409),
   after the account's admission like every refusal of a start, before any reservation or vendor
   call. Without `wires` (a firmware of before), the rule of today holds unchanged. The answer
   names the `wire`. The code is the device door's alone (a browser session carries no key), so
   the web declares no sentence for it (`test_vocabulary_crosses_the_stack`, `_DEVICE_ONLY_CODES`).
3. **The door's contract is published**: `/config` carries `external_access_audio_direct_contract`
   (2). A device sends `wires` only to a server announcing it; otherwise it names its provider as
   before.
4. **A device reconnects through its own door**: `POST /assistant/live/sessions/{id}/credential`,
   the session proven the key's own, then the browser's renewal (`LiveService.renew_credential`).
5. **A device's Realtime token is bound to no page origin.** Whether a session was opened by a
   device is the record's own fact (`external_grant_id`); the mint reads it through one helper.
   The token stays single-use, short-lived and scoped to the realtime API.
6. **The device keeps the person's meter, like the page.** The door's start answer carries the
   session's `rates` and `session_budget_eur`; its end answer the vendor's bill. The device counts
   the cost from the provider's usage reports, ends the session at the ceiling
   (`budget_reached`), shows the cost beside its listening clock and the bill at the end. Nothing
   is recorded, nothing reaches the closing card.
7. **The firmware speaks each wire behind one neutral voice link**: the LiveKit wire it has
   (`fishaudio-agent`), and one WebSocket base shared by `fishaudio-realtime`, `gemini-live` and
   `elevenlabs-agent-ws`, each with its own message layer (pure C, host-tested). Raw PCM, no Opus,
   on the WebSocket wires; the device resamples (16 kHz capture and playback, 24 kHz wires).
8. GPT-Live stays out (offer exchange, no direct mode).

## 4. Rejected

- **Inferring the protocol from (provider, transport)**: true by coincidence of today's catalogue.
- **ElevenLabs over LiveKit on the device**: its initiation frame (the mandate) would travel as a
  LiveKit data packet, whose size is bounded; the WebSocket takes 16 kHz PCM natively.
- **LIA relaying the sound** (one protocol for the device): the Raspberry Pi would carry every
  conversation's audio, every answer later, and the session would no longer be direct.
- **A silent fallback** to another connector when the device cannot speak the choice (Q1).
- **The cost on the closing card** (Q2 as first proposed): ADR-300 keeps it away from the card.

## 5. Edge cases

- The active choice is GPT-Live, or a model without direct tools: refused (`device_wire_unsupported`
  or `mode_unsupported`), the device says so.
- The person changes the choice during a device session: the session keeps its model (ADR-299);
  the next opening follows.
- A browser session is awake: `session_in_progress` (one voice session at a time).
- Gemini `goAway`, or an extension handing a fresh credential: the device reconnects with the
  resumption handle; a failure ends the session.
- Realtime or ElevenLabs connection lost: no resumption, the session ends.
- An answer longer than the device's buffer: refused on the device with its size in the log.
- Malformed vendor frames: ignored and counted; a vendor error event ends the session with its code.
- A usage report naming a modality whose rate is not declared: the meter reads as unavailable,
  never as a partial figure (as the page).
- Old firmware with new LIA, new firmware with old LIA: each speaks the form the other knows.
