/*
 * voice_link - a WebSocket provider's protocol: the frames, never the socket (design 2026-12-17).
 * Portable C, nothing allocated: each protocol runs unchanged in the host tests against frames
 * shaped as LIA's browser transports read and write them (apps/web/src/lib/live/transports).
 *
 * A protocol says where the socket goes (ws_target_t), what goes first, what each frame it
 * receives means (events, in their order, to a sink) and how the device's words are written
 * (audio, a lookup's answer, a cut). The wire (port/wire_ws.c) owns the socket and the media.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "constants.h"
#include "json_lite/json_read.h"
#include "voice_link/voice_usage.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Where the socket goes: its URL and the subprotocol header value ("" for none). */
typedef struct {
    char url[VOICE_WS_URL_MAX];
    char subprotocol[VOICE_WS_SUBPROTOCOL_MAX];
} ws_target_t;

/** A frame to send, written into a buffer the wire owns. */
typedef struct {
    char *at;
    size_t max;
    size_t len;
} ws_frame_t;

/** The token counts of one usage report (Gemini Live), by modality. */
typedef voice_usage_t ws_usage_t;

/** What a frame says, told to the wire as it is read (on its task). Strings are terminated and
 *  valid during the call; `b64` and `args` are spans inside the frame. */
typedef struct {
    void *ctx;
    void (*ready)(void *ctx);                             /**< The setup is taken. */
    void (*reply)(void *ctx, const ws_frame_t *frame);    /**< To send at once. */
    void (*audio)(void *ctx, const char *b64, size_t len); /**< A piece of the voice. */
    void (*heard)(void *ctx, bool voice, const char *text, bool fragment); /**< Words. */
    void (*turn_done)(void *ctx);                         /**< The voice's turn is over. */
    void (*interrupted)(void *ctx);                       /**< The provider cut its answer. */
    void (*tool_call)(void *ctx, const char *call_id, const char *name, const char *args,
                      size_t args_len);                   /**< `args`: a JSON object. */
    void (*conversation)(void *ctx, const char *id);      /**< The provider's own id. */
    void (*output_rate)(void *ctx, uint32_t rate);        /**< The voice's sample rate. */
    void (*go_away)(void *ctx, uint32_t time_left_ms);    /**< To reconnect within. */
    void (*resumption)(void *ctx, const char *handle);    /**< What resumes the session. */
    void (*usage)(void *ctx, const ws_usage_t *usage);    /**< A usage report. */
    void (*error)(void *ctx, const char *code);           /**< The provider's error. */
} ws_sink_t;

/** What a protocol keeps between frames of one connection (each reads its own part). */
typedef struct {
    const char *setup; /**< The provider's setup, raw JSON (the wire's copy). */
    size_t setup_len;
    char *reply; /**< Where a frame read writes the one it answers with (the wire's, PSRAM). */
    size_t reply_max;
    bool setup_sent; /**< The setup went (Realtime sends it on the session's creation). */
    bool ready;
    bool responding; /**< Realtime: a response is under way. */
    int64_t interrupted_up_to; /**< ElevenLabs: audio events up to this id are dropped. */
    /** Gemini: each pending call's name (its answer carries it back), by call id. */
    struct {
        char id[LIA_CALL_ID_MAX + 1];
        char name[LIA_TOOL_NAME_MAX + 1];
    } calls[LIA_TOOLS_PENDING_MAX];
    /** A frame's strings, unescaped (a transcript, a tool's arguments): the sink reads them. */
    char text[LIA_TURN_TEXT_MAX_BYTES];
    char args[LIA_TOOL_ARGS_MAX];
} ws_state_t;

typedef struct {
    uint32_t input_rate;  /**< What the microphone sends (Hz). */
    uint32_t output_rate; /**< What the voice comes at, until the provider says otherwise. */
    /** The socket, from LIA's credential and the setup; false: not one this device can open. */
    bool (*target)(const char *credential, const ws_state_t *state, ws_target_t *out);
    /** The frame to send once the socket is open; false when nothing goes first.
     *  `resumption`: a handle to resume with ("" for a new session). */
    bool (*opening)(const ws_state_t *state, const char *resumption, ws_frame_t *out);
    /** One frame received: its events, in order. */
    void (*read)(ws_state_t *state, const char *frame, size_t len, const ws_sink_t *sink);
    /** A microphone chunk (16-bit PCM at input_rate). */
    bool (*audio)(const uint8_t *pcm, size_t bytes, ws_frame_t *out);
    /** A lookup's answer. */
    bool (*tool_result)(ws_state_t *state, const char *call_id, const char *text,
                        ws_frame_t *out);
    /** The person cut the voice short: what tells the provider; false: nothing to tell. */
    bool (*interrupt)(ws_state_t *state, ws_frame_t *out);
} ws_protocol_t;

#ifdef __cplusplus
}
#endif
