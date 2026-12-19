/* sources: components/voice_link/src components/json_lite/src */
/*
 * The Gemini Live API over its WebSocket, as LIA's browser speaks it (apps/web/src/lib/live/
 * transports/gemini-ws.ts and meter.ts's geminiUsageReport): the socket, the setup first (with a
 * resumption handle on a reconnection), the voice and the words, the function calls and their
 * answers, the end of a connection announced, the usage counted by modality.
 */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "json_lite/json_read.h"
#include "test.h"
#include "voice_link/gemini_protocol.h"

static const char SETUP[] = "{\"model\":\"models/synthetic-live\",\"sessionResumption\":{},"
                            "\"tools\":[]}";

static ws_state_t state;
static char out_buffer[8192];
static char reply_buffer[1024];
static ws_frame_t out;

static struct {
    int ready, turn_done, interrupted, tool_calls, usages, resumptions, go_aways;
    char audio[4][64];
    int audio_count;
    char person[256], voice[256];
    bool person_fragment, voice_fragment;
    char call_ids[4][32], names[4][64], args[4][128];
    char handle[64];
    uint32_t time_left_ms;
    ws_usage_t usage;
} said;

static void on_ready(void *ctx) { (void)ctx; said.ready++; }
static void on_audio(void *ctx, const char *b64, size_t len)
{
    (void)ctx;
    snprintf(said.audio[said.audio_count++ % 4], sizeof(said.audio[0]), "%.*s", (int)len, b64);
}
static void on_heard(void *ctx, bool voice, const char *text, bool fragment)
{
    (void)ctx;
    snprintf(voice ? said.voice : said.person, sizeof(said.voice), "%s", text);
    *(voice ? &said.voice_fragment : &said.person_fragment) = fragment;
}
static void on_turn_done(void *ctx) { (void)ctx; said.turn_done++; }
static void on_interrupted(void *ctx) { (void)ctx; said.interrupted++; }
static void on_tool_call(void *ctx, const char *call_id, const char *name, const char *args,
                         size_t args_len)
{
    (void)ctx;
    const int i = said.tool_calls++ % 4;
    snprintf(said.call_ids[i], sizeof(said.call_ids[i]), "%s", call_id);
    snprintf(said.names[i], sizeof(said.names[i]), "%s", name);
    snprintf(said.args[i], sizeof(said.args[i]), "%.*s", (int)args_len, args);
}
static void on_go_away(void *ctx, uint32_t time_left_ms)
{
    (void)ctx;
    said.go_aways++;
    said.time_left_ms = time_left_ms;
}
static void on_resumption(void *ctx, const char *handle)
{
    (void)ctx;
    said.resumptions++;
    snprintf(said.handle, sizeof(said.handle), "%s", handle);
}
static void on_usage(void *ctx, const ws_usage_t *usage)
{
    (void)ctx;
    said.usages++;
    said.usage = *usage;
}

static const ws_sink_t SINK = {
    .ready = on_ready,
    .audio = on_audio,
    .heard = on_heard,
    .turn_done = on_turn_done,
    .interrupted = on_interrupted,
    .tool_call = on_tool_call,
    .go_away = on_go_away,
    .resumption = on_resumption,
    .usage = on_usage,
};

static void start_with(const char *setup)
{
    memset(&state, 0, sizeof(state));
    memset(&said, 0, sizeof(said));
    state.setup = setup;
    state.setup_len = strlen(setup);
    state.reply = reply_buffer;
    state.reply_max = sizeof(reply_buffer);
    out = (ws_frame_t){.at = out_buffer, .max = sizeof(out_buffer)};
}

static void start(void)
{
    start_with(SETUP);
}

static void read_frame(const char *frame)
{
    WS_PROTOCOL_GEMINI.read(&state, frame, strlen(frame), &SINK);
}

static void the_socket_carries_the_token_in_its_query(void)
{
    start();
    ws_target_t target;
    CHECK(WS_PROTOCOL_GEMINI.target("auth_tokens/a+b=", &state, &target));
    CHECK(strcmp(target.url,
                 "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage."
                 "v1beta.GenerativeService.BidiGenerateContentConstrained?access_token="
                 "auth_tokens%2Fa%2Bb%3D") == 0);
    CHECK(target.subprotocol[0] == '\0');
    CHECK(WS_PROTOCOL_GEMINI.input_rate == 16000 && WS_PROTOCOL_GEMINI.output_rate == 24000);
    CHECK(!WS_PROTOCOL_GEMINI.target("", &state, &target));
}

static void the_setup_goes_first_with_a_handle_on_a_reconnection(void)
{
    start();
    CHECK(WS_PROTOCOL_GEMINI.opening(&state, "", &out));
    CHECK(strcmp(out.at, "{\"setup\":{\"model\":\"models/synthetic-live\","
                         "\"sessionResumption\":{},\"tools\":[]}}") == 0);
    /* A reconnection: the setup's own resumption member carries the handle. */
    CHECK(WS_PROTOCOL_GEMINI.opening(&state, "handle-\"1\"", &out));
    CHECK(strcmp(out.at, "{\"setup\":{\"model\":\"models/synthetic-live\","
                         "\"sessionResumption\":{\"handle\":\"handle-\\\"1\\\"\"},"
                         "\"tools\":[]}}") == 0);
    /* A setup that names none gets one; an empty setup too. */
    start_with("{\"model\":\"m\"} ");
    CHECK(WS_PROTOCOL_GEMINI.opening(&state, "h", &out));
    CHECK(strcmp(out.at,
                 "{\"setup\":{\"model\":\"m\",\"sessionResumption\":{\"handle\":\"h\"}}}") == 0);
    start_with("{ }");
    CHECK(WS_PROTOCOL_GEMINI.opening(&state, "h", &out));
    CHECK(strcmp(out.at, "{\"setup\":{ \"sessionResumption\":{\"handle\":\"h\"}}}") == 0);
}

static void the_setups_completion_makes_it_ready_once(void)
{
    start();
    read_frame("{\"setupComplete\":{}}");
    read_frame("{\"setupComplete\":{}}");
    CHECK(said.ready == 1 && state.ready);
}

static void a_model_turn_brings_its_voice_its_words_and_its_end(void)
{
    start();
    state.ready = true;
    read_frame("{\"serverContent\":{\"modelTurn\":{\"parts\":[{\"inlineData\":{\"mimeType\":"
               "\"audio/pcm;rate=24000\",\"data\":\"AAAA\"}},{\"text\":\"x\"},{\"inlineData\":"
               "{\"data\":\"BBBB\"}}]},\"outputTranscription\":{\"text\":\"Deux \\u00e9v\"},"
               "\"turnComplete\":true}}");
    CHECK(said.audio_count == 2 && strcmp(said.audio[0], "AAAA") == 0);
    CHECK(strcmp(said.audio[1], "BBBB") == 0);
    CHECK(strcmp(said.voice, "Deux \xc3\xa9v") == 0 && said.voice_fragment);
    CHECK(said.turn_done == 1);
    read_frame("{\"serverContent\":{\"inputTranscription\":{\"text\":\" demain\"}}}");
    CHECK(strcmp(said.person, " demain") == 0 && said.person_fragment);
    read_frame("{\"serverContent\":{\"interrupted\":true}}");
    CHECK(said.interrupted == 1);
    read_frame("{\"serverContent\":{\"interrupted\":false,\"generationComplete\":true}}");
    CHECK(said.interrupted == 1 && said.turn_done == 1);
}

static void calls_are_answered_with_their_names_carried_back(void)
{
    start();
    state.ready = true;
    read_frame("{\"toolCall\":{\"functionCalls\":[{\"id\":\"c1\",\"name\":\"get_events_tool\","
               "\"args\":{\"day\":\"tomorrow\"}},{\"id\":\"c2\",\"name\":\"get_weather_tool\"}]}}");
    CHECK(said.tool_calls == 2);
    CHECK(strcmp(said.call_ids[0], "c1") == 0 && strcmp(said.names[0], "get_events_tool") == 0);
    CHECK(strcmp(said.args[0], "{\"day\":\"tomorrow\"}") == 0);
    CHECK(strcmp(said.args[1], "{}") == 0); /* no arguments: an empty object */
    CHECK(WS_PROTOCOL_GEMINI.tool_result(&state, "c1", "Deux \"\xc3\xa9v\"", &out));
    CHECK(strcmp(out.at, "{\"toolResponse\":{\"functionResponses\":[{\"id\":\"c1\","
                         "\"name\":\"get_events_tool\",\"response\":{\"result\":"
                         "\"Deux \\\"\xc3\xa9v\\\"\"}}]}}") == 0);
    /* Answered once: the name is forgotten. A cancelled call too. */
    CHECK(WS_PROTOCOL_GEMINI.tool_result(&state, "c1", "again", &out));
    CHECK(strstr(out.at, "\"name\":\"\"") != NULL);
    read_frame("{\"toolCallCancellation\":{\"ids\":[\"c2\"]}}");
    CHECK(WS_PROTOCOL_GEMINI.tool_result(&state, "c2", "late", &out));
    CHECK(strstr(out.at, "\"name\":\"\"") != NULL);
}

static void the_end_of_a_connection_and_its_resumption_are_told(void)
{
    start();
    read_frame("{\"goAway\":{\"timeLeft\":\"12s\"}}");
    CHECK(said.go_aways == 1 && said.time_left_ms == 12000);
    read_frame("{\"goAway\":{\"timeLeft\":\"1.5s\"}}");
    CHECK(said.time_left_ms == 1500);
    read_frame("{\"goAway\":{}}");
    CHECK(said.go_aways == 3 && said.time_left_ms == 0);
    read_frame("{\"sessionResumptionUpdate\":{\"newHandle\":\"h-2\",\"resumable\":true}}");
    CHECK(said.resumptions == 1 && strcmp(said.handle, "h-2") == 0);
    /* A handle the session cannot resume from is not one. */
    read_frame("{\"sessionResumptionUpdate\":{\"newHandle\":\"h-3\",\"resumable\":false}}");
    read_frame("{\"sessionResumptionUpdate\":{\"resumable\":true}}");
    CHECK(said.resumptions == 1);
}

static void usage_is_counted_by_modality_as_the_browser_counts_it(void)
{
    start();
    read_frame("{\"usageMetadata\":{\"promptTokenCount\":100,\"responseTokenCount\":40,"
               "\"totalTokenCount\":145,\"thoughtsTokenCount\":5,"
               "\"promptTokensDetails\":[{\"modality\":\"AUDIO\",\"tokenCount\":60},"
               "{\"modality\":\"TEXT\",\"tokenCount\":40}],"
               "\"responseTokensDetails\":[{\"modality\":\"AUDIO\",\"tokenCount\":30}],"
               "\"cacheTokensDetails\":[{\"modality\":\"TEXT\",\"tokenCount\":10},"
               "{\"modality\":\"AUDIO\",\"tokenCount\":90}]}}");
    CHECK(said.usages == 1);
    CHECK(said.usage.text_in == 40 && said.usage.audio_in == 60);
    CHECK(said.usage.cached_text_in == 10 && said.usage.cached_audio_in == 60); /* held within */
    CHECK(said.usage.text_out == 10 && said.usage.audio_out == 30 && said.usage.thoughts == 5);
    /* A report with nothing in it is no report. */
    read_frame("{\"usageMetadata\":{\"promptTokenCount\":0}}");
    CHECK(said.usages == 1);
}

static void the_microphone_goes_as_realtime_input(void)
{
    start();
    const unsigned char pcm[] = {0x00, 0x01, 0x02, 0xFF};
    CHECK(WS_PROTOCOL_GEMINI.audio(pcm, sizeof(pcm), &out));
    CHECK(strcmp(out.at, "{\"realtimeInput\":{\"audio\":{\"mimeType\":\"audio/pcm;rate=16000\","
                         "\"data\":\"AAEC/w==\"}}}") == 0);
    /* No cut to tell: the provider hears the person's voice itself. */
    CHECK(!WS_PROTOCOL_GEMINI.interrupt(&state, &out));
}

static void what_is_not_the_protocols_is_left_alone(void)
{
    start();
    read_frame("not json");
    read_frame("[]");
    read_frame("{\"serverContent\":{\"modelTurn\":{\"parts\":\"x\"}}}");
    read_frame("{\"toolCall\":{\"functionCalls\":[{\"name\":\"no id\"}]}}");
    CHECK(said.ready == 0 && said.audio_count == 0 && said.tool_calls == 0);
}

int main(void)
{
    RUN(the_socket_carries_the_token_in_its_query);
    RUN(the_setup_goes_first_with_a_handle_on_a_reconnection);
    RUN(the_setups_completion_makes_it_ready_once);
    RUN(a_model_turn_brings_its_voice_its_words_and_its_end);
    RUN(calls_are_answered_with_their_names_carried_back);
    RUN(the_end_of_a_connection_and_its_resumption_are_told);
    RUN(usage_is_counted_by_modality_as_the_browser_counts_it);
    RUN(the_microphone_goes_as_realtime_input);
    RUN(what_is_not_the_protocols_is_left_alone);
    return test_summary("gemini_protocol");
}
