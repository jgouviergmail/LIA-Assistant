/* sources: components/voice_link/src components/json_lite/src */
/*
 * An ElevenLabs agent over its WebSocket, as LIA's browser speaks it (apps/web/src/lib/live/
 * transports/elevenlabs-ws.ts): the signed URL on the `convai` subprotocol, the initiation LIA
 * rendered sent first, the conversation's metadata (its output rate, its id), the voice, the
 * words, a cut by event id, the pings answered, the client tools and their results.
 */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "json_lite/json_read.h"
#include "test.h"
#include "voice_link/elevenlabs_protocol.h"

static const char SETUP[] = "{\"type\":\"conversation_initiation_client_data\","
                            "\"conversation_config_override\":{\"agent\":{\"prompt\":"
                            "{\"prompt\":\"Tu es LIA.\"}}},\"dynamic_variables\":{}}";
static const char SIGNED_URL[] = "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=a_1"
                                 "&conversation_signature=s_1";

static ws_state_t state;
static char out_buffer[8192];
static char reply_buffer[1024];
static ws_frame_t out;

static struct {
    int ready, turn_done, interrupted, tool_calls, errors, replies;
    char audio[4][32];
    int audio_count;
    char person[128], voice[128];
    char call_id[32], name[64], args[128];
    char conversation[64];
    uint32_t rate;
    char reply[256];
} said;

static void on_ready(void *ctx) { (void)ctx; said.ready++; }
static void on_reply(void *ctx, const ws_frame_t *frame)
{
    (void)ctx;
    said.replies++;
    snprintf(said.reply, sizeof(said.reply), "%.*s", (int)frame->len, frame->at);
}
static void on_audio(void *ctx, const char *b64, size_t len)
{
    (void)ctx;
    snprintf(said.audio[said.audio_count++ % 4], sizeof(said.audio[0]), "%.*s", (int)len, b64);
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
static void on_conversation(void *ctx, const char *id)
{
    (void)ctx;
    snprintf(said.conversation, sizeof(said.conversation), "%s", id);
}
static void on_output_rate(void *ctx, uint32_t rate) { (void)ctx; said.rate = rate; }
static void on_error(void *ctx, const char *code) { (void)ctx; (void)code; said.errors++; }

static const ws_sink_t SINK = {
    .ready = on_ready,
    .reply = on_reply,
    .audio = on_audio,
    .heard = on_heard,
    .turn_done = on_turn_done,
    .interrupted = on_interrupted,
    .tool_call = on_tool_call,
    .conversation = on_conversation,
    .output_rate = on_output_rate,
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
    WS_PROTOCOL_ELEVENLABS.read(&state, frame, strlen(frame), &SINK);
}

static void the_signed_url_is_the_socket_on_the_convai_subprotocol(void)
{
    start();
    ws_target_t target;
    CHECK(WS_PROTOCOL_ELEVENLABS.target(SIGNED_URL, &state, &target));
    CHECK(strcmp(target.url, SIGNED_URL) == 0 && strcmp(target.subprotocol, "convai") == 0);
    CHECK(WS_PROTOCOL_ELEVENLABS.input_rate == 16000);
    CHECK(WS_PROTOCOL_ELEVENLABS.output_rate == 16000);
    /* A credential that is not a secure socket's URL is not one this device opens. */
    const char *wrong[] = {"", "https://api.elevenlabs.io/x", "wss://a b", "ws://plain.example/x",
                           "wss://x\r\nHost: y"};
    for (size_t i = 0; i < sizeof(wrong) / sizeof(wrong[0]); i++) {
        CHECK(!WS_PROTOCOL_ELEVENLABS.target(wrong[i], &state, &target));
    }
}

static void the_initiation_goes_first_as_lia_rendered_it(void)
{
    start();
    CHECK(WS_PROTOCOL_ELEVENLABS.opening(&state, "", &out));
    CHECK(strcmp(out.at, SETUP) == 0);
}

static void the_metadata_names_the_rate_and_the_conversation_then_it_is_ready(void)
{
    start();
    read_frame("{\"type\":\"conversation_initiation_metadata\","
               "\"conversation_initiation_metadata_event\":{\"conversation_id\":\"conv_1\","
               "\"agent_output_audio_format\":\"pcm_22050\","
               "\"user_input_audio_format\":\"pcm_16000\"}}");
    CHECK(said.ready == 1 && said.rate == 22050 && strcmp(said.conversation, "conv_1") == 0);
    /* Once only; a format the device cannot play leaves the default rate. */
    read_frame("{\"type\":\"conversation_initiation_metadata\"}");
    CHECK(said.ready == 1);
    start();
    read_frame("{\"type\":\"conversation_initiation_metadata\","
               "\"conversation_initiation_metadata_event\":{\"agent_output_audio_format\":"
               "\"ulaw_8000\"}}");
    CHECK(said.ready == 1 && said.rate == 0 && said.conversation[0] == '\0');
}

static void the_voice_plays_unless_a_cut_covered_it(void)
{
    start();
    state.ready = true;
    read_frame("{\"type\":\"audio\",\"audio_event\":{\"audio_base_64\":\"AAAA\",\"event_id\":1}}");
    read_frame("{\"type\":\"interruption\",\"interruption_event\":{\"event_id\":3}}");
    CHECK(said.interrupted == 1);
    read_frame("{\"type\":\"audio\",\"audio_event\":{\"audio_base_64\":\"BBBB\",\"event_id\":2}}");
    read_frame("{\"type\":\"audio\",\"audio_event\":{\"audio_base_64\":\"CCCC\",\"event_id\":3}}");
    read_frame("{\"type\":\"audio\",\"audio_event\":{\"audio_base_64\":\"DDDD\",\"event_id\":4}}");
    CHECK(said.audio_count == 2 && strcmp(said.audio[0], "AAAA") == 0);
    CHECK(strcmp(said.audio[1], "DDDD") == 0);
}

static void the_words_come_whole_and_the_agents_reply_closes_the_turn(void)
{
    start();
    state.ready = true;
    read_frame("{\"type\":\"user_transcript\",\"user_transcription_event\":"
               "{\"user_transcript\":\"Bonjour \\u00e0 toi\"}}");
    CHECK(strcmp(said.person, "Bonjour \xc3\xa0 toi") == 0 && said.turn_done == 0);
    read_frame("{\"type\":\"agent_response\",\"agent_response_event\":"
               "{\"agent_response\":\"Salut.\"}}");
    CHECK(strcmp(said.voice, "Salut.") == 0 && said.turn_done == 1);
}

static void a_ping_is_answered_with_its_id(void)
{
    start();
    read_frame("{\"type\":\"ping\",\"ping_event\":{\"event_id\":7,\"ping_ms\":50}}");
    CHECK(said.replies == 1 && strcmp(said.reply, "{\"type\":\"pong\",\"event_id\":7}") == 0);
}

static void a_client_tool_call_is_answered_as_a_string(void)
{
    start();
    state.ready = true;
    read_frame("{\"type\":\"client_tool_call\",\"client_tool_call\":{\"tool_name\":"
               "\"get_events_tool\",\"tool_call_id\":\"t_1\",\"parameters\":{\"day\":\"demain\"}}}");
    CHECK(said.tool_calls == 1 && strcmp(said.call_id, "t_1") == 0);
    CHECK(strcmp(said.name, "get_events_tool") == 0);
    CHECK(strcmp(said.args, "{\"day\":\"demain\"}") == 0);
    CHECK(WS_PROTOCOL_ELEVENLABS.tool_result(&state, "t_1", "Deux \"\xc3\xa9v\"", &out));
    CHECK(strcmp(out.at, "{\"type\":\"client_tool_result\",\"tool_call_id\":\"t_1\","
                         "\"result\":\"Deux \\\"\xc3\xa9v\\\"\",\"is_error\":false}") == 0);
    read_frame("{\"type\":\"client_tool_call\",\"client_tool_call\":{\"tool_name\":\"x\"}}");
    CHECK(said.tool_calls == 1); /* no id: it cannot be answered */
}

static void the_microphone_goes_as_user_audio_chunks(void)
{
    start();
    const unsigned char pcm[] = {0x00, 0x01, 0x02, 0xFF};
    CHECK(WS_PROTOCOL_ELEVENLABS.audio(pcm, sizeof(pcm), &out));
    CHECK(strcmp(out.at, "{\"user_audio_chunk\":\"AAEC/w==\"}") == 0);
    CHECK(!WS_PROTOCOL_ELEVENLABS.interrupt(&state, &out));
}

static void an_error_and_what_is_not_the_protocols(void)
{
    start();
    read_frame("{\"type\":\"error\",\"message\":\"x\"}");
    CHECK(said.errors == 1);
    read_frame("not json");
    read_frame("{\"type\":\"toString\"}");
    read_frame("{\"type\":\"agent_response_correction\"}");
    CHECK(said.ready == 0 && said.replies == 0 && said.turn_done == 0 && said.errors == 1);
}

int main(void)
{
    RUN(the_signed_url_is_the_socket_on_the_convai_subprotocol);
    RUN(the_initiation_goes_first_as_lia_rendered_it);
    RUN(the_metadata_names_the_rate_and_the_conversation_then_it_is_ready);
    RUN(the_voice_plays_unless_a_cut_covered_it);
    RUN(the_words_come_whole_and_the_agents_reply_closes_the_turn);
    RUN(a_ping_is_answered_with_its_id);
    RUN(a_client_tool_call_is_answered_as_a_string);
    RUN(the_microphone_goes_as_user_audio_chunks);
    RUN(an_error_and_what_is_not_the_protocols);
    return test_summary("elevenlabs_protocol");
}
