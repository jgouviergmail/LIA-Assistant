/* sources: components/voice_link/src components/json_lite/src */
/*
 * Fish Audio's Realtime API (realtime-1-mini), the OpenAI Realtime GA protocol, as LIA's browser
 * speaks it (apps/web/src/lib/live/transports/fishaudio-realtime-ws.ts): the socket, the setup
 * sent once the session exists, the voice's audio, the words both ways, the function calls and
 * their answers, a cut.
 */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "json_lite/json_read.h"
#include "test.h"
#include "voice_link/realtime_protocol.h"

static const char SETUP[] = "{\"model\":\"realtime-1-mini\",\"session\":{\"type\":\"realtime\","
                            "\"instructions\":\"Tu es \\\"LIA\\\".\",\"tools\":[]}}";

static ws_state_t state;
static char out_buffer[8192];
static char reply_buffer[8192];
static ws_frame_t out;

/* What the frames said, in order. */
static struct {
    int ready, turn_done, interrupted, errors, tool_calls;
    char replies[4][2048];
    int reply_count;
    char audio[256];
    char person[256], voice[256];
    char call_id[64], name[128], args[256];
    char error[64];
} said;

static void on_ready(void *ctx) { (void)ctx; said.ready++; }
static void on_reply(void *ctx, const ws_frame_t *frame)
{
    (void)ctx;
    snprintf(said.replies[said.reply_count++ % 4], sizeof(said.replies[0]), "%.*s",
             (int)frame->len, frame->at);
}
static void on_audio(void *ctx, const char *b64, size_t len)
{
    (void)ctx;
    snprintf(said.audio, sizeof(said.audio), "%.*s", (int)len, b64);
}
static void on_heard(void *ctx, bool voice, const char *text, bool fragment)
{
    (void)ctx;
    CHECK(!fragment); /* this protocol tells its words whole */
    snprintf(voice ? said.voice : said.person, sizeof(said.voice), "%s", text);
}
static void on_turn_done(void *ctx) { (void)ctx; said.turn_done++; }
static void on_interrupted(void *ctx) { (void)ctx; said.interrupted++; }
static void on_tool_call(void *ctx, const char *call_id, const char *name, const char *args,
                         size_t args_len)
{
    (void)ctx;
    said.tool_calls++;
    snprintf(said.call_id, sizeof(said.call_id), "%s", call_id);
    snprintf(said.name, sizeof(said.name), "%s", name);
    snprintf(said.args, sizeof(said.args), "%.*s", (int)args_len, args);
}
static void on_error(void *ctx, const char *code)
{
    (void)ctx;
    said.errors++;
    snprintf(said.error, sizeof(said.error), "%s", code);
}

static const ws_sink_t SINK = {
    .ready = on_ready,
    .reply = on_reply,
    .audio = on_audio,
    .heard = on_heard,
    .turn_done = on_turn_done,
    .interrupted = on_interrupted,
    .tool_call = on_tool_call,
    .error = on_error,
};

static void start(void)
{
    memset(&state, 0, sizeof(state));
    memset(&said, 0, sizeof(said));
    state.setup = SETUP;
    state.setup_len = sizeof(SETUP) - 1;
    state.reply = reply_buffer;
    state.reply_max = sizeof(reply_buffer);
    out = (ws_frame_t){.at = out_buffer, .max = sizeof(out_buffer)};
}

static void read_frame(const char *frame)
{
    WS_PROTOCOL_REALTIME.read(&state, frame, strlen(frame), &SINK);
}

static void the_socket_carries_the_model_and_the_token_as_the_browser_does(void)
{
    start();
    ws_target_t target;
    CHECK(WS_PROTOCOL_REALTIME.target("ek-fish-synthetic", &state, &target));
    CHECK(strcmp(target.url, "wss://api.fish.audio/v1/realtime?model=realtime-1-mini") == 0);
    CHECK(strcmp(target.subprotocol, "bearer, ek-fish-synthetic") == 0);
    CHECK(WS_PROTOCOL_REALTIME.input_rate == 24000 && WS_PROTOCOL_REALTIME.output_rate == 24000);
    /* A token that would be two subprotocols, or break the header, is not one. */
    const char *broken[] = {"ek,fish", "ek fish", "ek\r\nHost: x", ""};
    for (size_t i = 0; i < sizeof(broken) / sizeof(broken[0]); i++) {
        CHECK(!WS_PROTOCOL_REALTIME.target(broken[i], &state, &target));
    }
    /* A setup naming no model is not one this device can open. */
    static const char NO_MODEL[] = "{\"session\":{}}";
    state.setup = NO_MODEL;
    state.setup_len = sizeof(NO_MODEL) - 1;
    CHECK(!WS_PROTOCOL_REALTIME.target("ek-fish-synthetic", &state, &target));
    /* Nothing goes first: the session is updated once it exists. */
    start();
    CHECK(!WS_PROTOCOL_REALTIME.opening(&state, "", &out));
}

static void the_setup_goes_once_the_session_exists_and_its_echo_makes_it_ready(void)
{
    start();
    read_frame("{\"type\":\"session.created\",\"session\":{\"id\":\"sess_1\"}}");
    CHECK(said.reply_count == 1 && said.ready == 0);
    /* LIA's session, sent as LIA rendered it. */
    CHECK(strcmp(said.replies[0], "{\"type\":\"session.update\",\"session\":{\"type\":\"realtime\","
                                  "\"instructions\":\"Tu es \\\"LIA\\\".\",\"tools\":[]}}") == 0);
    read_frame("{\"type\":\"session.updated\",\"session\":{\"id\":\"sess_1\"}}");
    CHECK(said.ready == 1 && state.ready);
    /* A second session.created never sends the setup again. */
    read_frame("{\"type\":\"session.created\",\"session\":{}}");
    CHECK(said.reply_count == 1);
}

static void a_refused_setup_names_its_code(void)
{
    start();
    read_frame("{\"type\":\"error\",\"error\":{\"code\":\"invalid_session\",\"message\":\"no\"}}");
    CHECK(said.errors == 1 && strcmp(said.error, "invalid_session") == 0 && said.ready == 0);
    read_frame("{\"type\":\"error\",\"error\":{}}");
    CHECK(said.errors == 2 && strcmp(said.error, "error") == 0);
}

static void the_voice_and_the_words_come_as_the_browser_reads_them(void)
{
    start();
    state.ready = true;
    read_frame("{\"type\":\"response.created\",\"response\":{}}");
    read_frame("{\"type\":\"response.output_audio.delta\",\"delta\":\"AAEC\\/w==\"}");
    CHECK(strcmp(said.audio, "AAEC\\/w==") == 0); /* the span, as the frame carries it */
    read_frame("{\"type\":\"conversation.item.input_audio_transcription.completed\","
               "\"transcript\":\"Bonjour \\\"toi\\\" \\u00e9\"}");
    CHECK(strcmp(said.person, "Bonjour \"toi\" \xc3\xa9") == 0);
    read_frame("{\"type\":\"response.output_audio_transcript.done\",\"transcript\":\"Salut.\"}");
    CHECK(strcmp(said.voice, "Salut.") == 0);
    read_frame("{\"type\":\"response.done\",\"response\":{}}");
    CHECK(said.turn_done == 1 && !state.responding);
}

static void the_persons_voice_cuts_an_answer_only_while_one_is_given(void)
{
    start();
    state.ready = true;
    read_frame("{\"type\":\"input_audio_buffer.speech_started\"}");
    CHECK(said.interrupted == 0);
    read_frame("{\"type\":\"response.created\"}");
    read_frame("{\"type\":\"input_audio_buffer.speech_started\"}");
    CHECK(said.interrupted == 1);
    /* A touch: the answer under way is cancelled; with none, nothing is said. */
    CHECK(WS_PROTOCOL_REALTIME.interrupt(&state, &out));
    CHECK(strcmp(out.at, "{\"type\":\"response.cancel\"}") == 0);
    read_frame("{\"type\":\"response.done\"}");
    CHECK(!WS_PROTOCOL_REALTIME.interrupt(&state, &out));
}

static void a_function_call_reaches_lia_with_its_arguments_unwrapped(void)
{
    start();
    state.ready = true;
    read_frame("{\"type\":\"response.function_call_arguments.done\",\"call_id\":\"call_1\","
               "\"name\":\"get_events_tool\",\"arguments\":\"{\\\"day\\\":\\\"tomorrow\\\"}\"}");
    CHECK(said.tool_calls == 1 && strcmp(said.call_id, "call_1") == 0);
    CHECK(strcmp(said.name, "get_events_tool") == 0);
    CHECK(strcmp(said.args, "{\"day\":\"tomorrow\"}") == 0);
    /* Arguments that are not one JSON object reach LIA empty: the door answers what is missing. */
    read_frame("{\"type\":\"response.function_call_arguments.done\",\"call_id\":\"call_2\","
               "\"name\":\"get_events_tool\",\"arguments\":\"[1]\"}");
    CHECK(said.tool_calls == 2 && strcmp(said.args, "{}") == 0);
    /* A call naming no id cannot be answered: it is not asked. */
    read_frame("{\"type\":\"response.function_call_arguments.done\",\"name\":\"x\"}");
    CHECK(said.tool_calls == 2);
}

static void an_answer_rides_the_function_output_as_the_browser_writes_it(void)
{
    start();
    const char *text = "Deux \"\xc3\xa9v\xc3\xa9nements\"\\ demain\n";
    CHECK(WS_PROTOCOL_REALTIME.tool_result(&state, "call_1", text, &out));
    /* The frame is JSON; its item's output is a string holding {"result": the text}. */
    json_value_t doc;
    CHECK(json_read_document(out.at, out.len, &doc));
    json_value_t item = json_read_member(&doc, "item");
    json_value_t output = json_read_member(&item, "output");
    char inner[512];
    size_t inner_len = 0;
    CHECK(json_read_string(&output, inner, sizeof(inner), &inner_len));
    json_value_t result_doc;
    CHECK(json_read_document(inner, inner_len, &result_doc));
    json_value_t result = json_read_member(&result_doc, "result");
    char back[256];
    CHECK(json_read_string(&result, back, sizeof(back), NULL) && strcmp(back, text) == 0);
    char word[64];
    json_value_t type = json_read_member(&doc, "type");
    CHECK(json_read_string(&type, word, sizeof(word), NULL));
    CHECK(strcmp(word, "conversation.item.create") == 0);
    json_value_t id = json_read_member(&item, "call_id");
    CHECK(json_read_string(&id, word, sizeof(word), NULL) && strcmp(word, "call_1") == 0);
}

static void the_microphone_goes_as_base64_pcm(void)
{
    start();
    const unsigned char pcm[] = {0x00, 0x01, 0x02, 0xFF};
    CHECK(WS_PROTOCOL_REALTIME.audio(pcm, sizeof(pcm), &out));
    CHECK(strcmp(out.at, "{\"type\":\"input_audio_buffer.append\",\"audio\":\"AAEC/w==\"}") == 0);
    ws_frame_t small = {.at = out_buffer, .max = 20};
    CHECK(!WS_PROTOCOL_REALTIME.audio(pcm, sizeof(pcm), &small));
}

static void what_is_not_the_protocols_is_left_alone(void)
{
    start();
    read_frame("not json");
    read_frame("[]");
    read_frame("{\"type\":\"rate_limits.updated\"}");
    read_frame("{\"no_type\":1}");
    CHECK(said.ready == 0 && said.errors == 0 && said.reply_count == 0 && said.turn_done == 0);
}

int main(void)
{
    RUN(the_socket_carries_the_model_and_the_token_as_the_browser_does);
    RUN(the_setup_goes_once_the_session_exists_and_its_echo_makes_it_ready);
    RUN(a_refused_setup_names_its_code);
    RUN(the_voice_and_the_words_come_as_the_browser_reads_them);
    RUN(the_persons_voice_cuts_an_answer_only_while_one_is_given);
    RUN(a_function_call_reaches_lia_with_its_arguments_unwrapped);
    RUN(an_answer_rides_the_function_output_as_the_browser_writes_it);
    RUN(the_microphone_goes_as_base64_pcm);
    RUN(what_is_not_the_protocols_is_left_alone);
    return test_summary("realtime_protocol");
}
