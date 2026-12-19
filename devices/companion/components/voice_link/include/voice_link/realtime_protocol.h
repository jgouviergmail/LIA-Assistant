/*
 * voice_link - Fish Audio's Realtime API (realtime-1-mini): the OpenAI Realtime GA protocol over a
 * WebSocket, as LIA's browser speaks it (fishaudio-realtime-ws.ts, measured 2026-12-17). The
 * single-use token rides the `bearer` subprotocol; the setup LIA rendered goes as
 * `session.update` once `session.created` arrived; the voice and the microphone are 24 kHz PCM.
 */
#pragma once

#include "voice_link/ws_protocol.h"

#ifdef __cplusplus
extern "C" {
#endif

extern const ws_protocol_t WS_PROTOCOL_REALTIME;

#ifdef __cplusplus
}
#endif
