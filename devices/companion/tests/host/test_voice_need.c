/* sources: components/voice_link/src components/json_lite/src */
/*
 * What a voice asks of the network (voice_need.h), held to what the device really sends: each
 * WebSocket protocol's own microphone frame, as its socket wraps it.
 */
#include <stdbool.h>
#include <stdint.h>

#include "constants.h"
#include "test.h"
#include "voice_link/elevenlabs_protocol.h"
#include "voice_link/gemini_protocol.h"
#include "voice_link/realtime_protocol.h"
#include "voice_link/voice_need.h"
#include "voice_link/wire_names.h"

/* What goes around a frame of the microphone: the WebSocket's header with its mask, the TLS
 * record's (TLS 1.2, AES-GCM), then the headers of TCP and IP in each of the network's packets. */
#define WS_HEADER_BYTES 8
#define TLS_RECORD_BYTES 29
#define PACKET_HEADERS_BYTES 40
#define PACKET_PAYLOAD_BYTES 1440

static const struct {
    const char *wire;
    const ws_protocol_t *protocol;
} SOCKETS[] = {
    {VOICE_WIRE_NAME_FISH_REALTIME, &WS_PROTOCOL_REALTIME},
    {VOICE_WIRE_NAME_GEMINI, &WS_PROTOCOL_GEMINI},
    {VOICE_WIRE_NAME_ELEVENLABS, &WS_PROTOCOL_ELEVENLABS},
};
#define SOCKET_COUNT (sizeof(SOCKETS) / sizeof(SOCKETS[0]))

static uint8_t pcm[VOICE_WS_MIC_FRAME_MAX];
static char frame[VOICE_WS_MIC_FRAME_MAX];

/* The bytes per second a protocol's microphone puts on the network. */
static uint32_t sent_by(const ws_protocol_t *protocol)
{
    const size_t chunk = protocol->input_rate * 2u * VOICE_PUMP_CHUNK_MS / 1000u;
    ws_frame_t out = {.at = frame, .max = sizeof(frame)};
    CHECK(chunk <= sizeof(pcm));
    CHECK(protocol->audio(pcm, chunk, &out));
    const size_t record = out.len + WS_HEADER_BYTES + TLS_RECORD_BYTES;
    const size_t packets = (record + PACKET_PAYLOAD_BYTES - 1) / PACKET_PAYLOAD_BYTES;
    return (uint32_t)((record + packets * PACKET_HEADERS_BYTES) * 1000u / VOICE_PUMP_CHUNK_MS);
}

static void a_socket_asks_what_its_microphone_sends(void)
{
    for (size_t i = 0; i < SOCKET_COUNT; i++) {
        const uint32_t sends = sent_by(SOCKETS[i].protocol);
        const uint32_t asks = voice_need(SOCKETS[i].wire);
        printf("     %s: %u bytes/s sent, %u asked\n", SOCKETS[i].wire, (unsigned)sends,
               (unsigned)asks);
        CHECK(asks >= sends);
        CHECK(asks <= sends + sends / 10u);
    }
}

/* A network that carries plenty is asked once: enough for any voice, and little more, or a press
 * would wait for a second answer that changes nothing. */
static void plenty_is_enough_for_any_voice_and_little_more(void)
{
    uint32_t most = voice_need(VOICE_WIRE_NAME_FISH_AGENT);
    for (size_t i = 0; i < SOCKET_COUNT; i++) {
        const uint32_t asks = voice_need(SOCKETS[i].wire);
        most = asks > most ? asks : most;
    }
    CHECK(most < NET_LINK_PLENTY_BYTES_PER_S);
    CHECK(NET_LINK_PLENTY_BYTES_PER_S <= most * 3u / 2u);
}

static void an_agents_room_asks_far_less(void)
{
    /* Compressed sound, and the headers of its many small packets. */
    const uint32_t asks = voice_need(VOICE_WIRE_NAME_FISH_AGENT);
    CHECK(asks > VOICE_ENCODER_BITRATE / 8);
    for (size_t i = 0; i < SOCKET_COUNT; i++) {
        CHECK(asks < voice_need(SOCKETS[i].wire) * 2u / 3u);
    }
}

/* Before the first opening the device does not know the account's voice: only a network no voice
 * at all would do with holds the press back. */
static void a_voice_not_known_asks_the_least_of_all(void)
{
    const uint32_t least = voice_need(VOICE_WIRE_NAME_FISH_AGENT);
    CHECK(voice_need(NULL) == least);
    CHECK(voice_need("") == least);
    CHECK(voice_need("a-wire-nobody-declares") == least);
    CHECK(voice_need("gemini") == least); /* a name is matched whole */
}

int main(void)
{
    RUN(a_socket_asks_what_its_microphone_sends);
    RUN(plenty_is_enough_for_any_voice_and_little_more);
    RUN(an_agents_room_asks_far_less);
    RUN(a_voice_not_known_asks_the_least_of_all);
    return test_summary("test_voice_need");
}
