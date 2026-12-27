/* sources: components/voice_link/src components/json_lite/src */
/*
 * The voice agent's words (@fishaudio/agent-protocol 1.1.0; the recorded messages follow its
 * types): the session token read whole or refused, the agent's messages read or ignored as the
 * protocol says, and what the device says built only when it fits.
 */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "json_lite/json_read.h"
#include "test.h"
#include "voice_link/fish_protocol.h"

/* Large structures kept out of the stack. */
static fish_token_t token;
static fish_event_t event;
static char text[16384];
static char out[FISH_RESULT_MAX_BYTES + 4096];
static char long_text[FISH_RESULT_MAX_BYTES + 16];

/* The room token of the recorded session token, the arguments of the recorded tool call. Both
 * synthetic; the token opaque on purpose (the device never reads its shape, and a JWT-shaped
 * value, fake or not, is what the repository's secret scan refuses to see pushed). */
#define RECORDED_TOKEN "lk-synthetic-room-token"
#define RECORDED_ARGUMENTS \
    "{\"request\":\"Quel temps fera-t-il demain \xc3\xa0 Lyon ?\",\"limit\":3}"

/* A recorded message, terminated; its length. */
static size_t fixture(const char *name)
{
    char path[256];
    snprintf(path, sizeof(path), "%s/%s.json", HOST_FIXTURES_DIR, name);
    FILE *file = fopen(path, "rb");
    CHECK(file != NULL);
    if (file == NULL) {
        text[0] = '\0';
        return 0;
    }
    const size_t length = fread(text, 1, sizeof(text) - 1, file);
    fclose(file);
    text[length] = '\0';
    return length;
}

/* The recorded message with `from` (which it holds once) replaced by `to`; its length. */
static size_t variant(const char *name, const char *from, const char *to)
{
    fixture(name);
    char *at = strstr(text, from);
    CHECK(at != NULL && strstr(at + 1, from) == NULL);
    if (at == NULL) {
        return strlen(text);
    }
    char rest[16384];
    snprintf(rest, sizeof(rest), "%s", at + strlen(from));
    snprintf(at, sizeof(text) - (size_t)(at - text), "%s%s", to, rest);
    return strlen(text);
}

/* A member of a written message, read back as a string ("" when absent). */
static const char *member(const char *json, const char *name)
{
    static char value[FISH_RESULT_MAX_BYTES];
    json_value_t document;
    value[0] = '\0';
    if (json_read_document(json, strlen(json), &document)) {
        const json_value_t found = json_read_member(&document, name);
        if (!json_read_string(&found, value, sizeof(value), NULL)) {
            value[0] = '\0';
        }
    }
    return value;
}

static bool member_true(const char *json, const char *name)
{
    json_value_t document;
    bool flag = false;
    if (json_read_document(json, strlen(json), &document)) {
        const json_value_t found = json_read_member(&document, name);
        return json_read_bool(&found, &flag) && flag;
    }
    return false;
}

/* --- The session token ------------------------------------------------------------------------ */

static void a_session_token_is_read_whole(void)
{
    const size_t length = fixture("fish_token");
    CHECK(fish_read_token(text, length, &token) == FISH_READ_OK);
    CHECK(strcmp(token.session_id, "ses_synthetic_0001") == 0);
    CHECK(strcmp(token.url, "wss://agent.example.livekit.cloud") == 0);
    CHECK(strcmp(token.token, RECORDED_TOKEN) == 0);
}

static void a_token_of_another_transport_is_refused(void)
{
    const size_t length = variant("fish_token", "\"livekit\"", "\"webrtc\"");
    CHECK(fish_read_token(text, length, &token) == FISH_READ_UNSUPPORTED);
}

static void a_room_not_reached_over_tls_is_refused(void)
{
    size_t length = variant("fish_token", "wss://", "ws://");
    CHECK(fish_read_token(text, length, &token) == FISH_READ_UNSUPPORTED);
    length = variant("fish_token", "wss://", "https://");
    CHECK(fish_read_token(text, length, &token) == FISH_READ_UNSUPPORTED);
}

static void a_token_missing_a_field_is_malformed(void)
{
    const char *fields[] = {"\"transport\":", "\"session_id\":", "\"livekit_url\":", "\"token\":"};
    for (size_t i = 0; i < sizeof(fields) / sizeof(fields[0]); i++) {
        const size_t length = variant("fish_token", fields[i], "\"other\":");
        CHECK(fish_read_token(text, length, &token) == FISH_READ_MALFORMED);
    }
    const size_t length = variant("fish_token", "\"token\":\"lk-", "\"token\":7,\"x\":\"lk-");
    CHECK(fish_read_token(text, length, &token) == FISH_READ_MALFORMED);
    CHECK(fish_read_token("not json", 8, &token) == FISH_READ_MALFORMED);
}

static void a_token_longer_than_kept_is_too_long(void)
{
    static char big[sizeof(text)];
    memset(big, 'x', LIA_CREDENTIAL_MAX);
    big[LIA_CREDENTIAL_MAX] = '\0';
    const size_t length = variant("fish_token", RECORDED_TOKEN, big);
    CHECK(fish_read_token(text, length, &token) == FISH_READ_TOO_LONG);
    /* One byte under the buffer: kept whole. */
    big[LIA_CREDENTIAL_MAX - 1] = '\0';
    const size_t fits = variant("fish_token", RECORDED_TOKEN, big);
    CHECK(fish_read_token(text, fits, &token) == FISH_READ_OK);
    CHECK(strlen(token.token) == LIA_CREDENTIAL_MAX - 1);
}

/* --- The agent's messages ------------------------------------------------------------------ */

static void a_tool_call_is_read_with_its_arguments(void)
{
    const size_t length = fixture("agent_event_tool_call");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_TOOL_CALL);
    CHECK(strcmp(event.call_id, "call_7f3a") == 0);
    CHECK(strcmp(event.tool_name, "lookup") == 0);
    /* The arguments as received: LIA reads them, the device does not. */
    CHECK(strcmp(event.params,
                 RECORDED_ARGUMENTS) == 0);
    CHECK(event.expects_response);
    CHECK(event.timeout_ms == 25000);
}

static void a_tool_call_from_an_older_runtime_has_no_deadline(void)
{
    const size_t length = variant("agent_event_tool_call", ",\"timeoutMs\":25000", "");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_TOOL_CALL && event.timeout_ms == 0);
    const size_t silent = variant("agent_event_tool_call", "\"expectsResponse\":true",
                                  "\"expectsResponse\":false");
    CHECK(fish_read_event(text, silent, &event) == FISH_READ_OK && !event.expects_response);
}

static void a_tool_call_missing_a_field_is_malformed(void)
{
    const char *fields[] = {"\"callId\":", "\"toolName\":", "\"params\":", "\"expectsResponse\":"};
    for (size_t i = 0; i < sizeof(fields) / sizeof(fields[0]); i++) {
        const size_t length = variant("agent_event_tool_call", fields[i], "\"other\":");
        CHECK(fish_read_event(text, length, &event) == FISH_READ_MALFORMED);
    }
    /* Arguments that are not an object, a deadline that is not a duration. */
    size_t length = variant("agent_event_tool_call",
                            RECORDED_ARGUMENTS,
                            "\"Quel temps ?\"");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_MALFORMED);
    length = variant("agent_event_tool_call", "\"timeoutMs\":25000", "\"timeoutMs\":-1");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_MALFORMED);
    length = variant("agent_event_tool_call", "\"timeoutMs\":25000", "\"timeoutMs\":2.5");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_MALFORMED);
}

static void a_tool_call_too_long_to_forward_keeps_its_id(void)
{
    static char big[LIA_TOOL_ARGS_MAX + 8];
    memset(big, 'a', sizeof(big) - 1);
    big[sizeof(big) - 1] = '\0';
    char arguments[sizeof(big) + 32];
    snprintf(arguments, sizeof(arguments), "{\"request\":\"%s\"", big);
    const size_t length =
        variant("agent_event_tool_call",
                "{\"request\":\"Quel temps fera-t-il demain \xc3\xa0 Lyon ?\"", arguments);
    CHECK(fish_read_event(text, length, &event) == FISH_READ_TOO_LONG);
    CHECK(event.kind == FISH_EVENT_TOOL_CALL);
    CHECK(strcmp(event.call_id, "call_7f3a") == 0);
}

/* The door takes a tool's name of LIA_TOOL_NAME_MAX characters, and the other wires hand it one
 * that long: this wire read one character less, and answered such a call with an error where
 * the others run it. */
static void a_name_as_long_as_the_door_takes_is_read_whole(void)
{
    static char name[LIA_TOOL_NAME_MAX + 2];
    static char member_text[LIA_TOOL_NAME_MAX + 32];
    for (size_t total = LIA_TOOL_NAME_MAX; total <= LIA_TOOL_NAME_MAX + 1; total++) {
        memset(name, 'n', total);
        name[total] = '\0';
        snprintf(member_text, sizeof(member_text), "\"toolName\":\"%s\"", name);
        const size_t length =
            variant("agent_event_tool_call", "\"toolName\":\"lookup\"", member_text);
        const fish_read_t read = fish_read_event(text, length, &event);
        if (total <= LIA_TOOL_NAME_MAX) {
            CHECK(read == FISH_READ_OK && strcmp(event.tool_name, name) == 0);
        } else {
            /* One more is too long to forward: refused whole, its id kept to answer it. */
            CHECK(read == FISH_READ_TOO_LONG && strcmp(event.call_id, "call_7f3a") == 0);
        }
    }
}

static void arguments_that_just_fit_are_kept_whole(void)
{
    /* The arguments object, made exactly one byte shorter than the buffer, then exactly its
     * size. */
    const char *head = "{\"request\":\"";
    const char *tail = "\"}";
    static char arguments[LIA_TOOL_ARGS_MAX + 8];
    for (size_t total = LIA_TOOL_ARGS_MAX - 1; total <= LIA_TOOL_ARGS_MAX; total++) {
        const size_t filler = total - strlen(head) - strlen(tail);
        snprintf(arguments, sizeof(arguments), "%s", head);
        memset(arguments + strlen(head), 'a', filler);
        snprintf(arguments + strlen(head) + filler, sizeof(arguments) - strlen(head) - filler,
                 "%s", tail);
        CHECK(strlen(arguments) == total);
        const size_t length = variant(
            "agent_event_tool_call",
            RECORDED_ARGUMENTS, arguments);
        const fish_read_t read = fish_read_event(text, length, &event);
        if (total < LIA_TOOL_ARGS_MAX) {
            CHECK(read == FISH_READ_OK && strcmp(event.params, arguments) == 0);
        } else {
            CHECK(read == FISH_READ_TOO_LONG);
        }
    }
}

static void an_empty_token_field_is_malformed(void)
{
    size_t length = variant("fish_token", "\"session_id\":\"ses_synthetic_0001\"",
                            "\"session_id\":\"\"");
    CHECK(fish_read_token(text, length, &token) == FISH_READ_MALFORMED);
    length = variant("fish_token", RECORDED_TOKEN, "");
    CHECK(fish_read_token(text, length, &token) == FISH_READ_MALFORMED);
    length = variant("fish_token", "wss://agent.example.livekit.cloud", "wss://");
    CHECK(fish_read_token(text, length, &token) == FISH_READ_MALFORMED);
    /* Nothing of a refused credential stays behind. */
    CHECK(token.token[0] == '\0' && token.session_id[0] == '\0' && token.url[0] == '\0');
}

static void a_type_longer_than_any_known_is_ignored(void)
{
    const char *message = "{\"type\":\"client_tool.call.with.a.much.longer.name\"}";
    CHECK(fish_read_event(message, strlen(message), &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_IGNORED);
}

static void a_session_end_names_its_reason(void)
{
    const struct {
        const char *word;
        fish_end_reason_t reason;
    } reasons[] = {
        {"user_hangup", FISH_END_USER_HANGUP},
        {"agent_hangup", FISH_END_AGENT_HANGUP},
        {"conversation_timeout", FISH_END_CONVERSATION_TIMEOUT},
        {"escalated", FISH_END_ESCALATED},
        {"llm_endpoint_failure", FISH_END_LLM_ENDPOINT_FAILURE},
        {"internal_error", FISH_END_INTERNAL_ERROR},
    };
    for (size_t i = 0; i < sizeof(reasons) / sizeof(reasons[0]); i++) {
        char quoted[64];
        snprintf(quoted, sizeof(quoted), "\"%s\"", reasons[i].word);
        const size_t length = variant("agent_event_session_ended", "\"agent_hangup\"", quoted);
        CHECK(fish_read_event(text, length, &event) == FISH_READ_OK);
        CHECK(event.kind == FISH_EVENT_SESSION_ENDED && event.end_reason == reasons[i].reason);
    }
}

static void a_session_end_with_an_unknown_reason_is_ignored_whole(void)
{
    const size_t length =
        variant("agent_event_session_ended", "\"agent_hangup\"", "\"moved_elsewhere\"");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_IGNORED);
    const size_t missing = variant("agent_event_session_ended", "\"reason\":", "\"other\":");
    CHECK(fish_read_event(text, missing, &event) == FISH_READ_MALFORMED);
}

static void an_error_says_whose_and_whether_the_turn_is_lost(void)
{
    size_t length = fixture("agent_event_error");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_ERROR && event.provider_error && event.recovered);
    /* An older runtime says neither stage nor recovery: the turn counts as lost. */
    length = variant("agent_event_error", ",\"stage\":\"tts\",\"recovered\":true", "");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_ERROR && event.provider_error && !event.recovered);
    /* Any other code is the runtime's, as the vendor's client reads it. */
    length = variant("agent_event_error", "\"provider_error\"", "\"internal_error\"");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK && !event.provider_error);
    length = variant("agent_event_error", "\"provider_error\"", "\"quota\"");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK && !event.provider_error);
}

static void a_tool_lifecycle_is_read(void)
{
    size_t length = fixture("agent_event_tool_started");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_TOOL_STARTED && strcmp(event.tool_name, "lookup") == 0);
    CHECK(strcmp(event.call_id, "call_7f3a") == 0);
    length = fixture("agent_event_tool_failed");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_TOOL_ENDED && !event.tool_ok);
    length = variant("agent_event_tool_failed", "\"tool.failed\"", "\"tool.completed\"");
    CHECK(fish_read_event(text, length, &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_TOOL_ENDED && event.tool_ok);
}

static void an_unknown_type_is_ignored(void)
{
    const char *message = "{\"type\":\"agent.thinking\",\"detail\":{\"depth\":2}}";
    CHECK(fish_read_event(message, strlen(message), &event) == FISH_READ_OK);
    CHECK(event.kind == FISH_EVENT_IGNORED);
}

static void what_is_not_an_agent_message_is_malformed(void)
{
    const char *messages[] = {"not json", "{}", "{\"type\":5}", "[\"client_tool.call\"]", ""};
    for (size_t i = 0; i < sizeof(messages) / sizeof(messages[0]); i++) {
        CHECK(fish_read_event(messages[i], strlen(messages[i]), &event) == FISH_READ_MALFORMED);
    }
}

/* --- What the device says ------------------------------------------------------------------ */

static void a_tool_result_is_written(void)
{
    CHECK(fish_write_tool_result(out, sizeof(out), "call_7f3a",
                                 "Demain \xc3\xa0 Lyon : 12 \xc2\xb0" "C, \"averses\"\n\\fin"));
    CHECK(strcmp(member(out, "type"), "client_tool.result") == 0);
    CHECK(strcmp(member(out, "callId"), "call_7f3a") == 0);
    CHECK(strcmp(member(out, "result"),
                 "Demain \xc3\xa0 Lyon : 12 \xc2\xb0" "C, \"averses\"\n\\fin") == 0);
    CHECK(!member_true(out, "isError"));
}

static void a_result_too_long_for_the_agent_becomes_a_short_error(void)
{
    /* The message just under the vendor's bound goes whole. */
    const size_t envelope = strlen("{\"type\":\"client_tool.result\",\"callId\":\"call_7f3a\","
                                   "\"result\":\"\"}");
    memset(long_text, 'r', FISH_RESULT_MAX_BYTES - envelope);
    long_text[FISH_RESULT_MAX_BYTES - envelope] = '\0';
    CHECK(fish_write_tool_result(out, sizeof(out), "call_7f3a", long_text));
    CHECK(strlen(out) == FISH_RESULT_MAX_BYTES && !member_true(out, "isError"));
    /* One byte more, and the model reads the vendor's request for a summary instead. */
    memset(long_text, 'r', FISH_RESULT_MAX_BYTES - envelope + 1);
    long_text[FISH_RESULT_MAX_BYTES - envelope + 1] = '\0';
    CHECK(fish_write_tool_result(out, sizeof(out), "call_7f3a", long_text));
    CHECK(member_true(out, "isError"));
    CHECK(strcmp(member(out, "callId"), "call_7f3a") == 0);
    CHECK(strstr(member(out, "result"), "too large") != NULL);
    CHECK(strlen(out) < 256);
}

static void a_tool_error_is_written(void)
{
    CHECK(fish_write_tool_error(out, sizeof(out), "call_7f3a", "Arguments too long."));
    CHECK(strcmp(member(out, "type"), "client_tool.result") == 0);
    CHECK(member_true(out, "isError"));
    CHECK(strcmp(member(out, "result"), "Arguments too long.") == 0);
}

static void what_does_not_fit_is_refused(void)
{
    char small[40];
    CHECK(!fish_write_tool_result(small, sizeof(small), "call_7f3a", "Il fera beau."));
    CHECK(small[0] == '\0');
    CHECK(!fish_write_tool_error(small, sizeof(small), "call_7f3a", "Arguments too long."));
    CHECK(!fish_write_audio_ready(small, 20, 1765922400123LL));
}

static void the_device_messages_are_the_protocols(void)
{
    CHECK(strcmp(member(FISH_USER_ACTIVITY, "type"), "user.activity") == 0);
    CHECK(strcmp(member(FISH_USER_INTERRUPT, "type"), "user.interrupt") == 0);
    CHECK(strcmp(member(FISH_USER_HANGUP, "type"), "user.hangup") == 0);
    CHECK(fish_write_audio_ready(out, sizeof(out), 1765922400123LL));
    CHECK(strcmp(out, "{\"type\":\"client.audio_ready\",\"at\":1765922400123}") == 0);
}

int main(void)
{
    RUN(a_session_token_is_read_whole);
    RUN(a_token_of_another_transport_is_refused);
    RUN(a_room_not_reached_over_tls_is_refused);
    RUN(a_token_missing_a_field_is_malformed);
    RUN(a_token_longer_than_kept_is_too_long);
    RUN(a_tool_call_is_read_with_its_arguments);
    RUN(a_tool_call_from_an_older_runtime_has_no_deadline);
    RUN(a_tool_call_missing_a_field_is_malformed);
    RUN(a_tool_call_too_long_to_forward_keeps_its_id);
    RUN(a_name_as_long_as_the_door_takes_is_read_whole);
    RUN(arguments_that_just_fit_are_kept_whole);
    RUN(an_empty_token_field_is_malformed);
    RUN(a_type_longer_than_any_known_is_ignored);
    RUN(a_session_end_names_its_reason);
    RUN(a_session_end_with_an_unknown_reason_is_ignored_whole);
    RUN(an_error_says_whose_and_whether_the_turn_is_lost);
    RUN(a_tool_lifecycle_is_read);
    RUN(an_unknown_type_is_ignored);
    RUN(what_is_not_an_agent_message_is_malformed);
    RUN(a_tool_result_is_written);
    RUN(a_result_too_long_for_the_agent_becomes_a_short_error);
    RUN(a_tool_error_is_written);
    RUN(what_does_not_fit_is_refused);
    RUN(the_device_messages_are_the_protocols);
    return test_summary("test_fish_protocol");
}
