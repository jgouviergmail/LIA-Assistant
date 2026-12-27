/*
 * voice_link - what a voice asks of the network: under it, the person's words cannot all leave as
 * they are said. The voices ask very different things: a WebSocket one sends the microphone's
 * samples as text, an agent's room compressed sound. Portable C, held to the protocols' own
 * frames by tests/host/test_voice_need.c.
 */
#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief What the voice of a wire asks, in bytes per second each way.
 *
 * @param wire LIA's name of it (wire_names.h); one not known, or NULL, asks the least of all.
 */
uint32_t voice_need(const char *wire);

#ifdef __cplusplus
}
#endif
