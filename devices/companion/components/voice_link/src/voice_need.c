/* voice_link - what a voice asks of the network (see voice_need.h). */
#include "voice_link/voice_need.h"

#include <stddef.h>
#include <string.h>

#include "constants.h"
#include "voice_link/elevenlabs_protocol.h"
#include "voice_link/gemini_protocol.h"
#include "voice_link/realtime_protocol.h"
#include "voice_link/wire_names.h"

/* The voices that go over a socket; the others are an agent's room. */
static const struct {
    const char *wire;
    const ws_protocol_t *protocol;
} SOCKETS[] = {
    {VOICE_WIRE_NAME_FISH_REALTIME, &WS_PROTOCOL_REALTIME},
    {VOICE_WIRE_NAME_GEMINI, &WS_PROTOCOL_GEMINI},
    {VOICE_WIRE_NAME_ELEVENLABS, &WS_PROTOCOL_ELEVENLABS},
};

/* A microphone sent chunk after chunk, its 16-bit samples in base64: four letters for three
 * bytes, and what goes around each chunk. */
static uint32_t sent_as_text(uint32_t input_rate)
{
    const uint32_t bytes = input_rate * VOICE_PUMP_CHUNK_MS / 1000u * 2u;
    const uint32_t letters = (bytes + 2u) / 3u * 4u;
    return (letters + VOICE_NEED_WRAP_BYTES) * 1000u / VOICE_PUMP_CHUNK_MS;
}

uint32_t voice_need(const char *wire)
{
    for (size_t i = 0; wire != NULL && i < sizeof(SOCKETS) / sizeof(SOCKETS[0]); i++) {
        if (strcmp(wire, SOCKETS[i].wire) == 0) {
            return sent_as_text(SOCKETS[i].protocol->input_rate);
        }
    }
    return VOICE_NEED_ROOM_BYTES_PER_S;
}
