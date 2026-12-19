/*
 * voice_link - an ElevenLabs agent over a WebSocket, as LIA's browser speaks it
 * (elevenlabs-ws.ts, measured 2026-09-19 on a real agent): the credential is a signed URL opened
 * on the `convai` subprotocol; the initiation LIA rendered goes first; the conversation's metadata
 * names the agent's output rate and the conversation's id (the end hands it to LIA, for the
 * vendor's bill); 16 kHz PCM in.
 */
#pragma once

#include "voice_link/ws_protocol.h"

#ifdef __cplusplus
extern "C" {
#endif

extern const ws_protocol_t WS_PROTOCOL_ELEVENLABS;

#ifdef __cplusplus
}
#endif
