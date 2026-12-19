/*
 * voice_link - the Gemini Live API over a WebSocket, as LIA's browser speaks it (gemini-ws.ts,
 * measured 2026-09-18): the ephemeral token in the `access_token` query of the Constrained
 * method, the setup LIA rendered sent first (with the session's resumption handle on a
 * reconnection), 16 kHz PCM in and 24 kHz out, the usage reported by modality.
 *
 * A function answer carries no scheduling: which models refuse one is the session's capability,
 * which the device is not told; without one, a blocking call's answer is read as it comes and a
 * non-blocking one's once the voice is idle.
 */
#pragma once

#include "voice_link/ws_protocol.h"

#ifdef __cplusplus
extern "C" {
#endif

extern const ws_protocol_t WS_PROTOCOL_GEMINI;

#ifdef __cplusplus
}
#endif
