/* voice_link - the voice agent's words (see fish_protocol.h). */
#include "voice_link/fish_protocol.h"

#include <inttypes.h>
#include <stdio.h>
#include <string.h>

#include "json_lite/json_read.h"
#include "json_lite/json_write.h"

/* The words a type or a reason is read into: longer ones are none the device knows. */
#define WORD_MAX 32

/* The vendor client's own answer to a result too large (@fishaudio/agent-client 1.0.0): the
 * model reads it, so it stays the vendor's words, in English. */
static const char RESULT_TOO_LARGE[] =
    "Client tool result is too large to send. Return a summary or a reference instead.";

static const struct {
    const char *word;
    fish_end_reason_t reason;
} END_REASONS[] = {
    {"user_hangup", FISH_END_USER_HANGUP},
    {"agent_hangup", FISH_END_AGENT_HANGUP},
    {"conversation_timeout", FISH_END_CONVERSATION_TIMEOUT},
    {"escalated", FISH_END_ESCALATED},
    {"llm_endpoint_failure", FISH_END_LLM_ENDPOINT_FAILURE},
    {"internal_error", FISH_END_INTERNAL_ERROR},
};

/* A string member, into `out`: OK; MALFORMED when absent or of another kind; TOO_LONG when it
 * does not fit. */
static fish_read_t read_string(const json_value_t *object, const char *name, char *out,
                               size_t max)
{
    const json_value_t value = json_read_member(object, name);
    size_t length = 0;
    if (!json_read_string_length(&value, &length)) {
        return FISH_READ_MALFORMED;
    }
    if (length >= max) {
        return FISH_READ_TOO_LONG;
    }
    return json_read_string(&value, out, max, NULL) ? FISH_READ_OK : FISH_READ_MALFORMED;
}

static fish_read_t token_fields(const json_value_t *document, fish_token_t *out)
{
    char transport[WORD_MAX];
    fish_read_t read = read_string(document, "transport", transport, sizeof(transport));
    if (read != FISH_READ_OK) {
        return read == FISH_READ_TOO_LONG ? FISH_READ_UNSUPPORTED : read;
    }
    if (strcmp(transport, "livekit") != 0) {
        return FISH_READ_UNSUPPORTED;
    }
    read = read_string(document, "session_id", out->session_id, sizeof(out->session_id));
    if (read == FISH_READ_OK) {
        read = read_string(document, "livekit_url", out->url, sizeof(out->url));
    }
    if (read == FISH_READ_OK) {
        read = read_string(document, "token", out->token, sizeof(out->token));
    }
    if (read != FISH_READ_OK) {
        return read;
    }
    /* The token travels in the room's opening request: never over a connection in the clear. */
    if (strncmp(out->url, "wss://", 6) != 0) {
        return FISH_READ_UNSUPPORTED;
    }
    const bool complete =
        out->session_id[0] != '\0' && out->url[6] != '\0' && out->token[0] != '\0';
    return complete ? FISH_READ_OK : FISH_READ_MALFORMED;
}

fish_read_t fish_read_token(const char *credential, size_t len, fish_token_t *out)
{
    memset(out, 0, sizeof(*out));
    json_value_t document;
    fish_read_t read = FISH_READ_MALFORMED;
    if (json_read_document(credential, len, &document) && document.kind == JSON_OBJECT) {
        read = token_fields(&document, out);
    }
    if (read != FISH_READ_OK) {
        memset(out, 0, sizeof(*out)); /* nothing of a refused credential stays */
    }
    return read;
}

static fish_read_t read_tool_call(const json_value_t *document, fish_event_t *out)
{
    out->kind = FISH_EVENT_TOOL_CALL;
    fish_read_t read = read_string(document, "callId", out->call_id, sizeof(out->call_id));
    if (read == FISH_READ_OK) {
        read = read_string(document, "toolName", out->tool_name, sizeof(out->tool_name));
    }
    if (read != FISH_READ_OK) {
        return read;
    }
    const json_value_t params = json_read_member(document, "params");
    if (params.kind != JSON_OBJECT) {
        return FISH_READ_MALFORMED;
    }
    const json_value_t expects = json_read_member(document, "expectsResponse");
    if (!json_read_bool(&expects, &out->expects_response)) {
        return FISH_READ_MALFORMED;
    }
    const json_value_t timeout = json_read_member(document, "timeoutMs");
    int64_t timeout_ms = 0;
    if (timeout.kind != JSON_ABSENT && !json_read_int(&timeout, 0, UINT32_MAX, &timeout_ms)) {
        return FISH_READ_MALFORMED;
    }
    out->timeout_ms = (uint32_t)timeout_ms;
    if (params.len >= sizeof(out->params)) {
        return FISH_READ_TOO_LONG;
    }
    memcpy(out->params, params.at, params.len);
    out->params[params.len] = '\0';
    return FISH_READ_OK;
}

static fish_read_t read_session_ended(const json_value_t *document, fish_event_t *out)
{
    char reason[WORD_MAX];
    const fish_read_t read = read_string(document, "reason", reason, sizeof(reason));
    if (read == FISH_READ_MALFORMED) {
        return read;
    }
    /* A reason the device does not know: the protocol says to ignore the whole message. */
    out->kind = FISH_EVENT_IGNORED;
    for (size_t i = 0; read == FISH_READ_OK && i < sizeof(END_REASONS) / sizeof(END_REASONS[0]);
         i++) {
        if (strcmp(reason, END_REASONS[i].word) == 0) {
            out->kind = FISH_EVENT_SESSION_ENDED;
            out->end_reason = END_REASONS[i].reason;
        }
    }
    return FISH_READ_OK;
}

/* As the vendor's client reads it: a code other than the provider's is the runtime's, and a
 * runtime that does not say it recovered did not. */
static fish_read_t read_error(const json_value_t *document, fish_event_t *out)
{
    out->kind = FISH_EVENT_ERROR;
    char code[WORD_MAX];
    out->provider_error = read_string(document, "code", code, sizeof(code)) == FISH_READ_OK &&
                          strcmp(code, "provider_error") == 0;
    const json_value_t recovered = json_read_member(document, "recovered");
    if (!json_read_bool(&recovered, &out->recovered)) {
        out->recovered = false;
    }
    return FISH_READ_OK;
}

static fish_read_t read_tool_event(const json_value_t *document, fish_event_kind_t kind, bool ok,
                                   fish_event_t *out)
{
    out->kind = kind;
    out->tool_ok = ok;
    const fish_read_t read = read_string(document, "callId", out->call_id, sizeof(out->call_id));
    return read != FISH_READ_OK
               ? read
               : read_string(document, "toolName", out->tool_name, sizeof(out->tool_name));
}

fish_read_t fish_read_event(const char *payload, size_t len, fish_event_t *out)
{
    memset(out, 0, sizeof(*out));
    json_value_t document;
    if (!json_read_document(payload, len, &document) || document.kind != JSON_OBJECT) {
        return FISH_READ_MALFORMED;
    }
    char type[WORD_MAX];
    const fish_read_t read = read_string(&document, "type", type, sizeof(type));
    if (read != FISH_READ_OK) {
        /* A type too long to be one the device knows is one it ignores. */
        return read == FISH_READ_TOO_LONG ? FISH_READ_OK : read;
    }
    if (strcmp(type, "client_tool.call") == 0) {
        return read_tool_call(&document, out);
    }
    if (strcmp(type, "session.ended") == 0) {
        return read_session_ended(&document, out);
    }
    if (strcmp(type, "error") == 0) {
        return read_error(&document, out);
    }
    if (strcmp(type, "tool.started") == 0) {
        return read_tool_event(&document, FISH_EVENT_TOOL_STARTED, true, out);
    }
    if (strcmp(type, "tool.completed") == 0 || strcmp(type, "tool.failed") == 0) {
        return read_tool_event(&document, FISH_EVENT_TOOL_ENDED, type[5] == 'c', out);
    }
    out->kind = FISH_EVENT_IGNORED;
    return FISH_READ_OK;
}

bool fish_write_audio_ready(char *out, size_t max, int64_t at_ms)
{
    const int length =
        snprintf(out, max, "{\"type\":\"client.audio_ready\",\"at\":%" PRId64 "}", at_ms);
    if (length < 0 || (size_t)length >= max) {
        if (max > 0) {
            out[0] = '\0';
        }
        return false;
    }
    return true;
}

static bool write_result(char *out, size_t max, const char *call_id, const char *text,
                         bool error)
{
    json_writer_t w;
    json_write_begin(&w, out, max);
    json_write_raw(&w, "{\"type\":\"client_tool.result\",\"callId\":");
    json_write_string(&w, call_id, 0);
    if (error) {
        json_write_raw(&w, ",\"isError\":true");
    }
    json_write_raw(&w, ",\"result\":");
    json_write_string(&w, text, 0);
    json_write_raw(&w, "}");
    return json_write_end(&w);
}

bool fish_write_tool_result(char *out, size_t max, const char *call_id, const char *text)
{
    if (write_result(out, max, call_id, text, false) && strlen(out) <= FISH_RESULT_MAX_BYTES) {
        return true;
    }
    return write_result(out, max, call_id, RESULT_TOO_LARGE, true);
}

bool fish_write_tool_error(char *out, size_t max, const char *call_id, const char *reason)
{
    return write_result(out, max, call_id, reason, true);
}
