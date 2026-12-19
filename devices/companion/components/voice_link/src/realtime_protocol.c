/* voice_link - Fish Audio's Realtime API over a WebSocket (see realtime_protocol.h). */
#include "voice_link/realtime_protocol.h"

#include <stdio.h>
#include <string.h>

#include "voice_link/ws_frames.h"

#define REALTIME_URL "wss://api.fish.audio/v1/realtime?model="
/** The subprotocol the vendor reads a token from, the token after it (measured 2026-12-17). */
#define BEARER_SUBPROTOCOL "bearer"
#define REALTIME_RATE 24000
#define WORD_MAX 64
#define MODEL_MAX 128

static bool target(const char *credential, const ws_state_t *state, ws_target_t *out)
{
    json_value_t setup;
    char model[MODEL_MAX];
    if (!ws_header_token(credential) || !ws_frame_object(state->setup, state->setup_len, &setup) ||
        !ws_text(&setup, "model", model, sizeof(model)) || model[0] == '\0') {
        return false;
    }
    const size_t prefix = strlen(REALTIME_URL);
    memcpy(out->url, REALTIME_URL, prefix);
    const int written =
        snprintf(out->subprotocol, sizeof(out->subprotocol), BEARER_SUBPROTOCOL ", %s", credential);
    return ws_url_encode(model, out->url + prefix, sizeof(out->url) - prefix) && written > 0 &&
           (size_t)written < sizeof(out->subprotocol);
}

static bool opening(const ws_state_t *state, const char *resumption, ws_frame_t *out)
{
    (void)state;
    (void)resumption;
    (void)out;
    return false; /* the session is updated once it exists */
}

/* The session LIA rendered, sent as it is once the vendor's session exists. */
static void send_setup(ws_state_t *state, const ws_sink_t *sink, ws_frame_t *out)
{
    json_value_t setup;
    if (!ws_frame_object(state->setup, state->setup_len, &setup)) {
        return;
    }
    const json_value_t session = json_read_member(&setup, "session");
    if (session.kind != JSON_OBJECT) {
        return;
    }
    json_writer_t w;
    ws_begin(&w, out);
    json_write_raw(&w, "{\"type\":\"session.update\",\"session\":");
    json_write_rawn(&w, session.at, session.len);
    json_write_raw(&w, "}");
    if (ws_end(&w, out)) {
        state->setup_sent = true;
        sink->reply(sink->ctx, out);
    }
}

/* A function call: its arguments, a JSON string holding an object, unwrapped (anything else: no
 * argument, and the door answers what is missing). */
static void tool_call(ws_state_t *state, const json_value_t *doc, const ws_sink_t *sink)
{
    char call_id[LIA_CALL_ID_MAX + 1];
    char name[LIA_TOOL_NAME_MAX + 1];
    if (!ws_text(doc, "call_id", call_id, sizeof(call_id)) || call_id[0] == '\0' ||
        !ws_text(doc, "name", name, sizeof(name)) || name[0] == '\0') {
        return;
    }
    json_value_t args;
    if (!ws_text(doc, "arguments", state->args, sizeof(state->args)) ||
        !json_read_document(state->args, strlen(state->args), &args) ||
        args.kind != JSON_OBJECT) {
        strcpy(state->args, "{}");
    }
    sink->tool_call(sink->ctx, call_id, name, state->args, strlen(state->args));
}

static void heard(ws_state_t *state, const json_value_t *doc, bool voice, const ws_sink_t *sink)
{
    if (ws_text(doc, "transcript", state->text, sizeof(state->text)) && state->text[0] != '\0') {
        sink->heard(sink->ctx, voice, state->text, false);
    }
}

static void read(ws_state_t *state, const char *frame, size_t len, const ws_sink_t *sink)
{
    json_value_t doc;
    char type[WORD_MAX];
    if (!ws_frame_object(frame, len, &doc) || !ws_text(&doc, "type", type, sizeof(type))) {
        return;
    }
    if (strcmp(type, "session.created") == 0) {
        if (!state->setup_sent) {
            ws_frame_t out = {.at = state->reply, .max = state->reply_max};
            send_setup(state, sink, &out);
        }
    } else if (strcmp(type, "session.updated") == 0) {
        if (!state->ready) {
            state->ready = true;
            sink->ready(sink->ctx);
        }
    } else if (strcmp(type, "error") == 0) {
        const json_value_t error = json_read_member(&doc, "error");
        char code[WORD_MAX];
        if (!ws_text(&error, "code", code, sizeof(code)) || code[0] == '\0') {
            strcpy(code, "error");
        }
        sink->error(sink->ctx, code);
    } else if (strcmp(type, "response.output_audio.delta") == 0) {
        const json_value_t delta = json_read_member(&doc, "delta");
        const char *b64 = NULL;
        size_t b64_len = 0;
        if (ws_raw_text(&delta, &b64, &b64_len) && b64_len > 0) {
            sink->audio(sink->ctx, b64, b64_len);
        }
    } else if (strcmp(type, "conversation.item.input_audio_transcription.completed") == 0) {
        heard(state, &doc, false, sink);
    } else if (strcmp(type, "response.output_audio_transcript.done") == 0) {
        heard(state, &doc, true, sink);
    } else if (strcmp(type, "response.created") == 0) {
        state->responding = true;
    } else if (strcmp(type, "input_audio_buffer.speech_started") == 0) {
        /* The vendor cuts its own reply at the person's voice: what was queued goes. */
        if (state->responding) {
            sink->interrupted(sink->ctx);
        }
    } else if (strcmp(type, "response.function_call_arguments.done") == 0) {
        tool_call(state, &doc, sink);
    } else if (strcmp(type, "response.done") == 0) {
        state->responding = false;
        sink->turn_done(sink->ctx);
    }
}

static bool audio(const uint8_t *pcm, size_t bytes, ws_frame_t *out)
{
    json_writer_t w;
    ws_begin(&w, out);
    json_write_raw(&w, "{\"type\":\"input_audio_buffer.append\",\"audio\":\"");
    ws_write_base64(&w, pcm, bytes);
    json_write_raw(&w, "\"}");
    return ws_end(&w, out);
}

/* The answer rides the function's output: a JSON string holding {"result": LIA's text}. No
 * scheduling on this wire: the model goes on by itself once every call has its result. */
static bool tool_result(ws_state_t *state, const char *call_id, const char *text, ws_frame_t *out)
{
    (void)state;
    json_writer_t w;
    ws_begin(&w, out);
    json_write_raw(&w, "{\"type\":\"conversation.item.create\",\"item\":{"
                       "\"type\":\"function_call_output\",\"call_id\":");
    json_write_string(&w, call_id, 0);
    json_write_raw(&w, ",\"output\":\"{\\\"result\\\":");
    ws_write_string_in_string(&w, text != NULL ? text : "");
    json_write_raw(&w, "}\"}}");
    return ws_end(&w, out);
}

/* A touch: the answer under way is cancelled (the gate already silences what is left of it). */
static bool interrupt(ws_state_t *state, ws_frame_t *out)
{
    if (!state->responding) {
        return false;
    }
    json_writer_t w;
    ws_begin(&w, out);
    json_write_raw(&w, "{\"type\":\"response.cancel\"}");
    return ws_end(&w, out);
}

const ws_protocol_t WS_PROTOCOL_REALTIME = {
    .input_rate = REALTIME_RATE,
    .output_rate = REALTIME_RATE,
    .target = target,
    .opening = opening,
    .read = read,
    .audio = audio,
    .tool_result = tool_result,
    .interrupt = interrupt,
};
