/* voice_link - the Gemini Live API over a WebSocket (see gemini_protocol.h). */
#include "voice_link/gemini_protocol.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "voice_link/ws_frames.h"

#define GEMINI_URL                                                                                 \
    "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta."              \
    "GenerativeService.BidiGenerateContentConstrained?access_token="
#define INPUT_RATE 16000
#define OUTPUT_RATE 24000
#define HANDLE_MAX 512
#define DURATION_MAX 32
#define COUNT_MAX 1000000000

static bool target(const char *credential, const ws_state_t *state, ws_target_t *out)
{
    (void)state;
    if (credential == NULL || credential[0] == '\0') {
        return false;
    }
    const size_t prefix = strlen(GEMINI_URL);
    memcpy(out->url, GEMINI_URL, prefix);
    out->subprotocol[0] = '\0';
    return ws_url_encode(credential, out->url + prefix, sizeof(out->url) - prefix);
}

static void write_handle(json_writer_t *w, const char *handle)
{
    json_write_raw(w, "{\"handle\":");
    json_write_string(w, handle, 0);
    json_write_raw(w, "}");
}

/* Whether nothing but whitespace stands between an object's braces. */
static bool empty_object(const json_value_t *object)
{
    for (size_t i = 1; i + 1 < object->len; i++) {
        const char ch = object->at[i];
        if (ch != ' ' && ch != '\t' && ch != '\n' && ch != '\r') {
            return false;
        }
    }
    return true;
}

/* The setup as LIA rendered it; on a reconnection, its `sessionResumption` carries the handle
 * (replacing the empty one LIA writes for a resumable model, added otherwise). */
static bool opening(const ws_state_t *state, const char *resumption, ws_frame_t *out)
{
    json_value_t setup;
    if (!ws_frame_object(state->setup, state->setup_len, &setup)) {
        return false;
    }
    json_writer_t w;
    ws_begin(&w, out);
    json_write_raw(&w, "{\"setup\":");
    if (resumption == NULL || resumption[0] == '\0') {
        json_write_rawn(&w, setup.at, setup.len);
    } else {
        const json_value_t member = json_read_member(&setup, "sessionResumption");
        if (member.kind != JSON_ABSENT) {
            json_write_rawn(&w, setup.at, (size_t)(member.at - setup.at));
            write_handle(&w, resumption);
            const char *after = member.at + member.len;
            json_write_rawn(&w, after, (size_t)(setup.at + setup.len - after));
        } else {
            const char *closing = setup.at + setup.len - 1;
            json_write_rawn(&w, setup.at, (size_t)(closing - setup.at));
            json_write_raw(&w, empty_object(&setup) ? "\"sessionResumption\":"
                                                    : ",\"sessionResumption\":");
            write_handle(&w, resumption);
            json_write_raw(&w, "}");
        }
    }
    json_write_raw(&w, "}");
    return ws_end(&w, out);
}

/* --- Reading ------------------------------------------------------------------------------- */

/* The voice, the words and the turn's signals of a server content frame. */
static void server_content(ws_state_t *state, const json_value_t *content, const ws_sink_t *sink)
{
    const json_value_t turn = json_read_member(content, "modelTurn");
    const json_value_t parts = json_read_member(&turn, "parts");
    for (size_t i = 0;; i++) {
        const json_value_t part = json_read_element(&parts, i);
        if (part.kind == JSON_ABSENT) {
            break;
        }
        const json_value_t inline_data = json_read_member(&part, "inlineData");
        const json_value_t data = json_read_member(&inline_data, "data");
        const char *b64 = NULL;
        size_t len = 0;
        if (ws_raw_text(&data, &b64, &len) && len > 0) {
            sink->audio(sink->ctx, b64, len);
        }
    }
    const json_value_t input = json_read_member(content, "inputTranscription");
    if (ws_text(&input, "text", state->text, sizeof(state->text)) && state->text[0] != '\0') {
        sink->heard(sink->ctx, false, state->text, true);
    }
    const json_value_t output = json_read_member(content, "outputTranscription");
    if (ws_text(&output, "text", state->text, sizeof(state->text)) && state->text[0] != '\0') {
        sink->heard(sink->ctx, true, state->text, true);
    }
    bool flag = false;
    const json_value_t interrupted = json_read_member(content, "interrupted");
    if (json_read_bool(&interrupted, &flag) && flag) {
        sink->interrupted(sink->ctx);
    }
    const json_value_t complete = json_read_member(content, "turnComplete");
    if (json_read_bool(&complete, &flag) && flag) {
        sink->turn_done(sink->ctx);
    }
}

/* Each pending call's name, by id: its answer carries it back. */
static void remember(ws_state_t *state, const char *id, const char *name)
{
    for (size_t i = 0; i < LIA_TOOLS_PENDING_MAX; i++) {
        if (state->calls[i].id[0] == '\0' || strcmp(state->calls[i].id, id) == 0) {
            strcpy(state->calls[i].id, id);
            strcpy(state->calls[i].name, name);
            return;
        }
    }
    /* Every place taken: the oldest call gives its place (its answer then names no function). */
    memmove(&state->calls[0], &state->calls[1], sizeof(state->calls[0]) * (LIA_TOOLS_PENDING_MAX - 1));
    strcpy(state->calls[LIA_TOOLS_PENDING_MAX - 1].id, id);
    strcpy(state->calls[LIA_TOOLS_PENDING_MAX - 1].name, name);
}

/* The name a call was asked with, forgotten as it is read ("" when not known). */
static void forget(ws_state_t *state, const char *id, char *name, size_t max)
{
    if (name != NULL) {
        name[0] = '\0';
    }
    for (size_t i = 0; i < LIA_TOOLS_PENDING_MAX; i++) {
        if (state->calls[i].id[0] != '\0' && strcmp(state->calls[i].id, id) == 0) {
            if (name != NULL) {
                snprintf(name, max, "%s", state->calls[i].name);
            }
            state->calls[i].id[0] = '\0';
            return;
        }
    }
}

static void tool_calls(ws_state_t *state, const json_value_t *tool_call, const ws_sink_t *sink)
{
    const json_value_t calls = json_read_member(tool_call, "functionCalls");
    for (size_t i = 0;; i++) {
        const json_value_t call = json_read_element(&calls, i);
        if (call.kind == JSON_ABSENT) {
            break;
        }
        char id[LIA_CALL_ID_MAX + 1];
        char name[LIA_TOOL_NAME_MAX + 1];
        if (!ws_text(&call, "id", id, sizeof(id)) || id[0] == '\0' ||
            !ws_text(&call, "name", name, sizeof(name))) {
            continue; /* a call naming no id cannot be answered */
        }
        remember(state, id, name);
        const json_value_t args = json_read_member(&call, "args");
        if (args.kind == JSON_OBJECT) {
            sink->tool_call(sink->ctx, id, name, args.at, args.len);
        } else {
            sink->tool_call(sink->ctx, id, name, "{}", 2);
        }
    }
}

static void cancellations(ws_state_t *state, const json_value_t *cancellation)
{
    const json_value_t ids = json_read_member(cancellation, "ids");
    for (size_t i = 0;; i++) {
        const json_value_t id_value = json_read_element(&ids, i);
        if (id_value.kind == JSON_ABSENT) {
            break;
        }
        char id[LIA_CALL_ID_MAX + 1];
        if (json_read_string(&id_value, id, sizeof(id), NULL)) {
            forget(state, id, NULL, 0);
        }
    }
}

/* "12s" or "1.5s" in milliseconds; 0 for anything unreadable. */
static uint32_t duration_ms(const json_value_t *object, const char *name)
{
    char text[DURATION_MAX];
    if (!ws_text(object, name, text, sizeof(text))) {
        return 0;
    }
    const size_t len = strlen(text);
    if (len < 2 || text[len - 1] != 's') {
        return 0;
    }
    text[len - 1] = '\0';
    char *end = NULL;
    const double seconds = strtod(text, &end);
    if (end == text || *end != '\0' || !(seconds >= 0) || seconds > 86400) {
        return 0;
    }
    return (uint32_t)(seconds * 2000 + 1) / 2; /* rounded to the nearest millisecond */
}

static uint64_t count_of(const json_value_t *object, const char *name)
{
    const json_value_t value = json_read_member(object, name);
    int64_t count = 0;
    return json_read_int(&value, 0, COUNT_MAX, &count) ? (uint64_t)count : 0;
}

/* The tokens of `modality` in a `[{modality, tokenCount}]` list. */
static uint64_t modality_count(const json_value_t *details, const char *modality)
{
    uint64_t total = 0;
    for (size_t i = 0;; i++) {
        const json_value_t row = json_read_element(details, i);
        if (row.kind == JSON_ABSENT) {
            return total;
        }
        char word[16];
        if (ws_text(&row, "modality", word, sizeof(word)) && strcmp(word, modality) == 0) {
            total += count_of(&row, "tokenCount");
        }
    }
}

static uint64_t min_of(uint64_t a, uint64_t b)
{
    return a < b ? a : b;
}

/* meter.ts's geminiUsageReport: tokens the details leave unattributed are text (the cheaper
 * rate: never an over-report on a guess); a cached share is held within its modality's count. */
static void usage(const json_value_t *metadata, const ws_sink_t *sink)
{
    const uint64_t prompt = count_of(metadata, "promptTokenCount");
    const uint64_t response = count_of(metadata, "responseTokenCount");
    const uint64_t total = count_of(metadata, "totalTokenCount");
    if (prompt == 0 && response == 0 && total == 0) {
        return;
    }
    const json_value_t prompt_details = json_read_member(metadata, "promptTokensDetails");
    const json_value_t response_details = json_read_member(metadata, "responseTokensDetails");
    const json_value_t cache_details = json_read_member(metadata, "cacheTokensDetails");
    const uint64_t prompt_audio = modality_count(&prompt_details, "AUDIO");
    const uint64_t prompt_video = modality_count(&prompt_details, "VIDEO") +
                                  modality_count(&prompt_details, "IMAGE");
    const uint64_t response_audio = modality_count(&response_details, "AUDIO");
    const uint64_t attributed = prompt_audio + prompt_video;
    ws_usage_t report = {
        .text_in = prompt > attributed ? prompt - attributed : 0,
        .audio_in = prompt_audio,
        .audio_out = response_audio,
        .text_out = response > response_audio ? response - response_audio : 0,
        .thoughts = count_of(metadata, "thoughtsTokenCount"),
    };
    report.cached_text_in = min_of(report.text_in, modality_count(&cache_details, "TEXT"));
    report.cached_audio_in = min_of(prompt_audio, modality_count(&cache_details, "AUDIO"));
    sink->usage(sink->ctx, &report);
}

static void read(ws_state_t *state, const char *frame, size_t len, const ws_sink_t *sink)
{
    json_value_t doc;
    if (!ws_frame_object(frame, len, &doc)) {
        return;
    }
    if (json_read_member(&doc, "setupComplete").kind != JSON_ABSENT && !state->ready) {
        state->ready = true;
        sink->ready(sink->ctx);
    }
    const json_value_t content = json_read_member(&doc, "serverContent");
    if (content.kind == JSON_OBJECT) {
        server_content(state, &content, sink);
    }
    const json_value_t tool_call = json_read_member(&doc, "toolCall");
    if (tool_call.kind == JSON_OBJECT) {
        tool_calls(state, &tool_call, sink);
    }
    const json_value_t cancellation = json_read_member(&doc, "toolCallCancellation");
    if (cancellation.kind == JSON_OBJECT) {
        cancellations(state, &cancellation);
    }
    const json_value_t go_away = json_read_member(&doc, "goAway");
    if (go_away.kind == JSON_OBJECT) {
        sink->go_away(sink->ctx, duration_ms(&go_away, "timeLeft"));
    }
    const json_value_t metadata = json_read_member(&doc, "usageMetadata");
    if (metadata.kind == JSON_OBJECT) {
        usage(&metadata, sink);
    }
    const json_value_t update = json_read_member(&doc, "sessionResumptionUpdate");
    bool resumable = false;
    const json_value_t resumable_value = json_read_member(&update, "resumable");
    char handle[HANDLE_MAX];
    if (update.kind == JSON_OBJECT && json_read_bool(&resumable_value, &resumable) && resumable &&
        ws_text(&update, "newHandle", handle, sizeof(handle)) && handle[0] != '\0') {
        sink->resumption(sink->ctx, handle);
    }
}

/* --- Writing ------------------------------------------------------------------------------- */

static bool audio(const uint8_t *pcm, size_t bytes, ws_frame_t *out)
{
    json_writer_t w;
    ws_begin(&w, out);
    json_write_raw(&w, "{\"realtimeInput\":{\"audio\":{\"mimeType\":\"audio/pcm;rate=16000\","
                       "\"data\":\"");
    ws_write_base64(&w, pcm, bytes);
    json_write_raw(&w, "\"}}}");
    return ws_end(&w, out);
}

static bool tool_result(ws_state_t *state, const char *call_id, const char *text, ws_frame_t *out)
{
    char name[LIA_TOOL_NAME_MAX + 1];
    forget(state, call_id, name, sizeof(name));
    json_writer_t w;
    ws_begin(&w, out);
    json_write_raw(&w, "{\"toolResponse\":{\"functionResponses\":[{\"id\":");
    json_write_string(&w, call_id, 0);
    json_write_raw(&w, ",\"name\":");
    json_write_string(&w, name, 0);
    json_write_raw(&w, ",\"response\":{\"result\":");
    json_write_string(&w, text != NULL ? text : "", 0);
    json_write_raw(&w, "}}]}}");
    return ws_end(&w, out);
}

/* The provider hears the person's voice itself (the gate silences the rest of the answer). */
static bool interrupt(ws_state_t *state, ws_frame_t *out)
{
    (void)state;
    (void)out;
    return false;
}

const ws_protocol_t WS_PROTOCOL_GEMINI = {
    .input_rate = INPUT_RATE,
    .output_rate = OUTPUT_RATE,
    .target = target,
    .opening = opening,
    .read = read,
    .audio = audio,
    .tool_result = tool_result,
    .interrupt = interrupt,
};
