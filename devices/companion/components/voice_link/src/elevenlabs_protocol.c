/* voice_link - an ElevenLabs agent over a WebSocket (see elevenlabs_protocol.h). */
#include "voice_link/elevenlabs_protocol.h"

#include <stdio.h>
#include <string.h>

#include "voice_link/ws_frames.h"

/** The subprotocol the provider negotiates (the official client's `MAIN_PROTOCOL`). */
#define SUBPROTOCOL "convai"
#define SECURE_SCHEME "wss://"
#define INPUT_RATE 16000
#define RATE_MAX 48000
#define WORD_MAX 64
#define EVENT_ID_MAX 2000000000

static bool target(const char *credential, const ws_state_t *state, ws_target_t *out)
{
    (void)state;
    const size_t len = credential != NULL ? strlen(credential) : 0;
    if (len <= strlen(SECURE_SCHEME) || len >= sizeof(out->url) ||
        strncmp(credential, SECURE_SCHEME, strlen(SECURE_SCHEME)) != 0) {
        return false;
    }
    for (const unsigned char *p = (const unsigned char *)credential; *p != '\0'; p++) {
        if (*p < 0x21 || *p > 0x7E) {
            return false; /* a space, a control: not one URL */
        }
    }
    memcpy(out->url, credential, len + 1);
    strcpy(out->subprotocol, SUBPROTOCOL);
    return true;
}

/* The initiation LIA rendered (its prompt over the agent's), sent as it is. */
static bool opening(const ws_state_t *state, const char *resumption, ws_frame_t *out)
{
    (void)resumption;
    json_value_t setup;
    if (!ws_frame_object(state->setup, state->setup_len, &setup)) {
        return false;
    }
    json_writer_t w;
    ws_begin(&w, out);
    json_write_rawn(&w, setup.at, setup.len);
    return ws_end(&w, out);
}

/* The rate a `pcm_<rate>` format names; 0 for any other format. */
static uint32_t rate_of(const char *format)
{
    if (strncmp(format, "pcm_", 4) != 0) {
        return 0;
    }
    uint32_t rate = 0;
    for (const char *p = format + 4; *p != '\0'; p++) {
        if (*p < '0' || *p > '9' || rate > RATE_MAX) {
            return 0;
        }
        rate = rate * 10u + (uint32_t)(*p - '0');
    }
    return rate <= RATE_MAX ? rate : 0;
}

static void metadata(ws_state_t *state, const json_value_t *doc, const ws_sink_t *sink)
{
    if (state->ready) {
        return;
    }
    const json_value_t event = json_read_member(doc, "conversation_initiation_metadata_event");
    char word[LIA_CONVERSATION_ID_MAX + 1];
    if (ws_text(&event, "agent_output_audio_format", word, sizeof(word))) {
        const uint32_t rate = rate_of(word);
        if (rate > 0) {
            sink->output_rate(sink->ctx, rate);
        }
    }
    if (ws_text(&event, "conversation_id", word, sizeof(word)) && word[0] != '\0') {
        sink->conversation(sink->ctx, word);
    }
    state->ready = true;
    sink->ready(sink->ctx);
}

static bool event_id(const json_value_t *event, int64_t *id)
{
    const json_value_t value = json_read_member(event, "event_id");
    return json_read_int(&value, 0, EVENT_ID_MAX, id);
}

/* A piece of the voice, played unless an interruption already covered its id. */
static void audio_event(const ws_state_t *state, const json_value_t *doc, const ws_sink_t *sink)
{
    const json_value_t event = json_read_member(doc, "audio_event");
    const json_value_t data = json_read_member(&event, "audio_base_64");
    const char *b64 = NULL;
    size_t len = 0;
    int64_t id = 0;
    if (!ws_raw_text(&data, &b64, &len) || len == 0 ||
        (event_id(&event, &id) && id < state->interrupted_up_to)) {
        return;
    }
    sink->audio(sink->ctx, b64, len);
}

/* Every audio event up to the interruption's id is dropped (`interrupted_up_to` holds the id
 * after it: a state zeroed for a new session drops nothing). */
static void interruption(ws_state_t *state, const json_value_t *doc, const ws_sink_t *sink)
{
    const json_value_t event = json_read_member(doc, "interruption_event");
    int64_t id = 0;
    if (event_id(&event, &id) && id + 1 > state->interrupted_up_to) {
        state->interrupted_up_to = id + 1;
    }
    sink->interrupted(sink->ctx);
}

static void client_tool_call(ws_state_t *state, const json_value_t *doc, const ws_sink_t *sink)
{
    (void)state;
    const json_value_t call = json_read_member(doc, "client_tool_call");
    char id[LIA_CALL_ID_MAX + 1];
    char name[LIA_TOOL_NAME_MAX + 1];
    if (!ws_text(&call, "tool_call_id", id, sizeof(id)) || id[0] == '\0' ||
        !ws_text(&call, "tool_name", name, sizeof(name)) || name[0] == '\0') {
        return;
    }
    const json_value_t parameters = json_read_member(&call, "parameters");
    if (parameters.kind == JSON_OBJECT) {
        sink->tool_call(sink->ctx, id, name, parameters.at, parameters.len);
    } else {
        sink->tool_call(sink->ctx, id, name, "{}", 2);
    }
}

static void pong(ws_state_t *state, const json_value_t *doc, const ws_sink_t *sink)
{
    const json_value_t event = json_read_member(doc, "ping_event");
    int64_t id = 0;
    char number[24];
    ws_frame_t out = {.at = state->reply, .max = state->reply_max};
    json_writer_t w;
    ws_begin(&w, &out);
    json_write_raw(&w, "{\"type\":\"pong\"");
    if (event_id(&event, &id)) {
        snprintf(number, sizeof(number), ",\"event_id\":%lld", (long long)id);
        json_write_raw(&w, number);
    }
    json_write_raw(&w, "}");
    if (ws_end(&w, &out)) {
        sink->reply(sink->ctx, &out);
    }
}

/* A whole line said, by the person or the agent (the agent's closes the turn). */
static void heard(ws_state_t *state, const json_value_t *doc, const char *event_name,
                  const char *field, bool voice, const ws_sink_t *sink)
{
    const json_value_t event = json_read_member(doc, event_name);
    if (ws_text(&event, field, state->text, sizeof(state->text)) && state->text[0] != '\0') {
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
    if (strcmp(type, "conversation_initiation_metadata") == 0) {
        metadata(state, &doc, sink);
    } else if (strcmp(type, "audio") == 0) {
        audio_event(state, &doc, sink);
    } else if (strcmp(type, "user_transcript") == 0) {
        heard(state, &doc, "user_transcription_event", "user_transcript", false, sink);
    } else if (strcmp(type, "agent_response") == 0) {
        /* The agent's WHOLE reply: the text of the turn, and its end. */
        heard(state, &doc, "agent_response_event", "agent_response", true, sink);
        sink->turn_done(sink->ctx);
    } else if (strcmp(type, "interruption") == 0) {
        interruption(state, &doc, sink);
    } else if (strcmp(type, "client_tool_call") == 0) {
        client_tool_call(state, &doc, sink);
    } else if (strcmp(type, "ping") == 0) {
        pong(state, &doc, sink);
    } else if (strcmp(type, "error") == 0) {
        sink->error(sink->ctx, "error");
    }
}

static bool audio(const uint8_t *pcm, size_t bytes, ws_frame_t *out)
{
    json_writer_t w;
    ws_begin(&w, out);
    json_write_raw(&w, "{\"user_audio_chunk\":\"");
    ws_write_base64(&w, pcm, bytes);
    json_write_raw(&w, "\"}");
    return ws_end(&w, out);
}

/* The result is a string on this wire. */
static bool tool_result(ws_state_t *state, const char *call_id, const char *text, ws_frame_t *out)
{
    (void)state;
    json_writer_t w;
    ws_begin(&w, out);
    json_write_raw(&w, "{\"type\":\"client_tool_result\",\"tool_call_id\":");
    json_write_string(&w, call_id, 0);
    json_write_raw(&w, ",\"result\":");
    json_write_string(&w, text != NULL ? text : "", 0);
    json_write_raw(&w, ",\"is_error\":false}");
    return ws_end(&w, out);
}

/* The provider detects the person's activity itself (the gate silences the rest). */
static bool interrupt(ws_state_t *state, ws_frame_t *out)
{
    (void)state;
    (void)out;
    return false;
}

const ws_protocol_t WS_PROTOCOL_ELEVENLABS = {
    .input_rate = INPUT_RATE,
    .output_rate = INPUT_RATE,
    .target = target,
    .opening = opening,
    .read = read,
    .audio = audio,
    .tool_result = tool_result,
    .interrupt = interrupt,
};
