/*
 * livekit_trial - joining the agent's room through LIA's door (plan T9, measurements 1 to 3).
 *
 * BILLED: a joined Fish Audio session runs on the person's own key, by the minute. Behind
 * APP_T9_JOIN_PROBE (constants.h), off by default, switched on only for a run the owner agreed.
 *
 * A run: APP_T9_JOIN_CYCLES sessions, each opened on the door, joined, held APP_T9_JOIN_HOLD_S
 * seconds (a conversation when the person speaks), then left and ended on the door. Logged: the
 * connection's states, the agent's comings and goings, its events by type, the transcription
 * streams by shape (whose, how many chunks and bytes, how they close) - never their words - and
 * the memory at each step. The agent's lookups go to LIA as the browser sends them; everything
 * the device says to the agent leaves from this task alone.
 */
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>

#include "av_render_default.h"
#include "board/board_audio.h"
#include "constants.h"
#include "esp_audio_dec_default.h"
#include "esp_audio_enc_default.h"
#include "esp_capture_defaults.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "json_lite/json_read.h"
#include "json_lite/json_write.h"
#include "lia_client/lia_client.h"
#include "livekit.h"
#include "livekit_trial/livekit_trial.h"
#include "voice_link/voice_link.h"

static const char *TAG = "t9_join";

#define TRIAL_URL_MAX 256
#define TRIAL_IDENTITY_MAX 128
#define TRIAL_STREAM_ID_SHOWN 8
#define TRIAL_OPEN_WAIT_MS 60000
#define TRIAL_CONNECT_WAIT_MS 30000
#define TRIAL_END_WAIT_MS 30000
#define TRIAL_HANGUP_GRACE_MS 300
#define TRIAL_BETWEEN_CYCLES_MS 2000
#define TRIAL_ACTIVITY_MS 2000 /* the browser's FISHAUDIO_ACTIVITY_INTERVAL_MS */
#define TRIAL_MEMORY_LOG_MS 10000
#define TRIAL_TICK_MS 100
#define TRIAL_OUTBOX_DEPTH 8
#define TRIAL_RESULT_MAX_BYTES 60000 /* the vendor's bound on a tool result */
#define TRIAL_RESULT_BUFFER (6 * LIA_TOOL_TEXT_MAX + 256)
#define TRIAL_STREAMS CONFIG_LK_MAX_DATA_STREAM_READERS
#define TRIAL_STACK_BYTES 8192
#define TRIAL_PRIORITY 4
#define TRIAL_SPEAKER_VOLUME 30 /* of the codec's 100: T9's sweep saturates the mic from 50 */
#define TRIAL_RENDER_RAW_FIFO (8 * 4096)
#define TRIAL_RENDER_FIFO (100 * 1024)

#define TOPIC_AGENT "agent-event"
#define TOPIC_CLIENT "client-event"
#define TOPIC_TRANSCRIPTION "lk.transcription"

enum {
    BIT_OPENED = 1 << 0,
    BIT_OPEN_FAILED = 1 << 1,
    BIT_CONNECTED = 1 << 2,
    BIT_DROPPED = 1 << 3,
    BIT_AGENT_GONE = 1 << 4,
    BIT_ENDED = 1 << 5,
};

typedef struct {
    bool used;
    char id[40];
    bool from_agent;
    uint32_t chunks;
    uint32_t bytes;
    uint64_t next_index;
    uint32_t gaps;
    int64_t opened_us;
} stream_stat_t;

/* What the run keeps, in PSRAM: a credential, a tool result, a stream table. */
typedef struct {
    char credential[LIA_CREDENTIAL_MAX];
    char url[TRIAL_URL_MAX];
    char token[LIA_CREDENTIAL_MAX];
    char session_id[LIA_SESSION_ID_MAX + 1];
    char agent[TRIAL_IDENTITY_MAX];
    char call_id[LIA_CALL_ID_MAX + 1];
    char tool[LIA_TOOL_NAME_MAX];
    char args[LIA_TOOL_ARGS_MAX];
    stream_stat_t streams[TRIAL_STREAMS];
} trial_t;

static trial_t *s_trial;
static EventGroupHandle_t s_events;
static QueueHandle_t s_outbox; /* char *, PSRAM: what the device says to the agent */
static livekit_room_handle_t s_room;
static esp_capture_handle_t s_capture;
static av_render_handle_t s_render;
static volatile bool s_leaving;
static void (*s_on_joined)(bool joined);
static int64_t s_join_from_us;
static size_t s_internal_floor = SIZE_MAX;

static int elapsed_ms(int64_t from_us)
{
    return (int)((esp_timer_get_time() - from_us) / 1000);
}

static void log_memory(const char *moment, int cycle)
{
    const size_t internal = heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    s_internal_floor = internal < s_internal_floor ? internal : s_internal_floor;
    ESP_LOGI(TAG, "cycle %d, %s: internal_free=%u internal_largest=%u internal_min_ever=%u "
                  "psram_free=%u",
             cycle, moment, (unsigned)internal,
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
}

/* --- What the device says: built anywhere, sent from the run's task alone --------------- */

static char *outbox_take(size_t max)
{
    return heap_caps_malloc(max, MALLOC_CAP_SPIRAM);
}

static void outbox_post(char *message)
{
    if (xQueueSend(s_outbox, &message, 0) != pdTRUE) {
        ESP_LOGW(TAG, "outbox full: a message to the agent is dropped");
        heap_caps_free(message);
    }
}

static void publish(const char *json)
{
    livekit_data_payload_t payload = {.bytes = (uint8_t *)json, .size = strlen(json)};
    livekit_data_publish_options_t options = {
        .payload = &payload,
        .topic = TOPIC_CLIENT,
        .lossy = false,
    };
    const livekit_err_t err = livekit_room_publish_data(s_room, &options);
    if (err != LIVEKIT_ERR_NONE) {
        ESP_LOGW(TAG, "a message to the agent was refused (%d)", err);
    }
}

static void drain_outbox(bool send)
{
    char *message = NULL;
    while (xQueueReceive(s_outbox, &message, 0) == pdTRUE) {
        if (send) {
            publish(message);
        }
        heap_caps_free(message);
    }
}

static void publish_audio_ready(void)
{
    struct timeval now;
    gettimeofday(&now, NULL);
    char message[96];
    snprintf(message, sizeof message, "{\"type\":\"client.audio_ready\",\"at\":%" PRId64 "}",
             (int64_t)now.tv_sec * 1000 + now.tv_usec / 1000);
    publish(message);
}

/* --- LIA's door -------------------------------------------------------------------------- */

static void on_open(void *ctx, const lia_result_t *result, const lia_session_t *session)
{
    (void)ctx;
    ESP_LOGI(TAG, "door: opening answered %d%s%s", result->http_status,
             result->code[0] != '\0' ? ", " : "", result->code);
    if (session == NULL) {
        xEventGroupSetBits(s_events, BIT_OPEN_FAILED);
        return;
    }
    ESP_LOGI(TAG, "door: %s over %s, join within %u s, cap %u min, lookups %u s",
             session->provider, session->audio_transport, (unsigned)session->connect_within_s,
             (unsigned)session->session_max_minutes, (unsigned)session->tool_wait_s);
    strlcpy(s_trial->credential, session->credential, sizeof s_trial->credential);
    xEventGroupSetBits(s_events, BIT_OPENED);
}

static void on_tool(void *ctx, const char *call_id, const lia_tool_answer_t *answer)
{
    (void)ctx;
    ESP_LOGI(TAG, "lookup answered: ok=%d, %u bytes, family %s", answer->ok,
             (unsigned)strlen(answer->text), answer->family[0] != '\0' ? answer->family : "-");
    char *message = outbox_take(TRIAL_RESULT_BUFFER);
    if (message == NULL) {
        ESP_LOGW(TAG, "no memory for a lookup's result");
        return;
    }
    json_writer_t w;
    json_write_begin(&w, message, TRIAL_RESULT_BUFFER);
    json_write_raw(&w, "{\"type\":\"client_tool.result\",\"callId\":");
    json_write_string(&w, call_id, 0);
    json_write_raw(&w, ",\"result\":");
    json_write_string(&w, answer->text, 0);
    json_write_raw(&w, "}");
    if (!json_write_end(&w) || strlen(message) > TRIAL_RESULT_MAX_BYTES) {
        json_write_begin(&w, message, TRIAL_RESULT_BUFFER);
        json_write_raw(&w, "{\"type\":\"client_tool.result\",\"callId\":");
        json_write_string(&w, call_id, 0);
        json_write_raw(&w, ",\"isError\":true,\"result\":\"result too long\"}");
        json_write_end(&w);
    }
    outbox_post(message);
}

static void on_end(void *ctx, const lia_result_t *result, const lia_end_answer_t *answer)
{
    (void)ctx;
    ESP_LOGI(TAG, "door: end answered %d%s%s, %u s awake", result->http_status,
             result->code[0] != '\0' ? ", " : "", result->code,
             answer != NULL ? (unsigned)answer->duration_s : 0u);
    xEventGroupSetBits(s_events, BIT_ENDED);
}

/* --- The room ---------------------------------------------------------------------------- */

static void on_state_changed(livekit_connection_state_t state, void *ctx)
{
    (void)ctx;
    const livekit_failure_reason_t reason = livekit_room_get_failure_reason(s_room);
    ESP_LOGI(TAG, "room: %s after %d ms%s%s", livekit_connection_state_str(state),
             elapsed_ms(s_join_from_us), reason != LIVEKIT_FAILURE_REASON_NONE ? ", " : "",
             reason != LIVEKIT_FAILURE_REASON_NONE ? livekit_failure_reason_str(reason) : "");
    if (state == LIVEKIT_CONNECTION_STATE_CONNECTED) {
        xEventGroupSetBits(s_events, BIT_CONNECTED);
    } else if (state == LIVEKIT_CONNECTION_STATE_FAILED ||
               (state == LIVEKIT_CONNECTION_STATE_DISCONNECTED && !s_leaving)) {
        xEventGroupSetBits(s_events, BIT_DROPPED);
    }
}

static void on_participant_info(const livekit_participant_info_t *info, void *ctx)
{
    (void)ctx;
    if (info->kind != LIVEKIT_PARTICIPANT_KIND_AGENT) {
        ESP_LOGI(TAG, "participant of kind %d: state %d", info->kind, info->state);
        return;
    }
    if (info->identity != NULL) {
        strlcpy(s_trial->agent, info->identity, sizeof s_trial->agent);
    }
    ESP_LOGI(TAG, "agent: state %d after %d ms", info->state, elapsed_ms(s_join_from_us));
    if (info->state == LIVEKIT_PARTICIPANT_STATE_DISCONNECTED) {
        xEventGroupSetBits(s_events, BIT_AGENT_GONE);
    }
}

static bool read_string(const json_value_t *object, const char *name, char *out, size_t max)
{
    const json_value_t value = json_read_member(object, name);
    return json_read_string(&value, out, max, NULL);
}

/* A lookup the agent asks for goes to LIA; its answer comes back through on_tool. */
static void forward_tool_call(const json_value_t *event)
{
    const json_value_t params = json_read_member(event, "params");
    const bool named = read_string(event, "callId", s_trial->call_id, sizeof s_trial->call_id) &&
                       read_string(event, "toolName", s_trial->tool, sizeof s_trial->tool);
    if (!named || params.kind != JSON_OBJECT || params.len >= sizeof s_trial->args) {
        ESP_LOGW(TAG, "a lookup the device cannot forward (named %d, params kind %d, %u bytes)",
                 named, params.kind, (unsigned)params.len);
        return;
    }
    memcpy(s_trial->args, params.at, params.len);
    s_trial->args[params.len] = '\0';
    ESP_LOGI(TAG, "agent asks a lookup: %s (%u bytes of arguments)", s_trial->tool,
             (unsigned)params.len);
    if (!lia_client_tool(s_trial->call_id, s_trial->tool, s_trial->args)) {
        ESP_LOGW(TAG, "the door could not take the lookup");
    }
}

static void on_data_received(const livekit_data_received_t *data, void *ctx)
{
    (void)ctx;
    const char *topic = data->topic != NULL ? data->topic : "";
    json_value_t event;
    char type[48] = "";
    if (strcmp(topic, TOPIC_AGENT) != 0 ||
        !json_read_document((const char *)data->payload.bytes, data->payload.size, &event) ||
        !read_string(&event, "type", type, sizeof type)) {
        ESP_LOGI(TAG, "data on topic '%s': %u bytes", topic, (unsigned)data->payload.size);
        return;
    }
    char detail[LIA_TOOL_NAME_MAX] = "";
    if (strcmp(type, "client_tool.call") == 0) {
        forward_tool_call(&event);
        return;
    }
    if (strcmp(type, "session.ended") == 0) {
        read_string(&event, "reason", detail, sizeof detail);
        xEventGroupSetBits(s_events, BIT_AGENT_GONE);
    } else if (strncmp(type, "tool.", 5) == 0) {
        read_string(&event, "toolName", detail, sizeof detail);
    } else if (strcmp(type, "error") == 0) {
        read_string(&event, "code", detail, sizeof detail);
    }
    ESP_LOGI(TAG, "agent event %s%s%s after %d ms", type, detail[0] != '\0' ? ": " : "", detail,
             elapsed_ms(s_join_from_us));
}

/* --- Transcriptions: their shape, never their words --------------------------------------- */

static stream_stat_t *stream_of(const char *id)
{
    for (int i = 0; i < TRIAL_STREAMS; i++) {
        if (s_trial->streams[i].used && strcmp(s_trial->streams[i].id, id) == 0) {
            return &s_trial->streams[i];
        }
    }
    return NULL;
}

static void on_stream_open(const livekit_data_stream_header_t *header, void *ctx)
{
    (void)ctx;
    stream_stat_t *stat = NULL;
    for (int i = 0; i < TRIAL_STREAMS && stat == NULL; i++) {
        stat = s_trial->streams[i].used ? NULL : &s_trial->streams[i];
    }
    const bool from_agent = header->sender_identity != NULL &&
                            strcmp(header->sender_identity, s_trial->agent) == 0;
    ESP_LOGI(TAG, "transcription opens: %s, stream %.*s, text %d, length %s%" PRIu64 ", at %d ms",
             from_agent ? "agent" : "not the agent", TRIAL_STREAM_ID_SHOWN, header->stream_id,
             header->is_text, header->has_total_length ? "" : "unknown ",
             header->total_length, elapsed_ms(s_join_from_us));
    if (stat == NULL) {
        ESP_LOGW(TAG, "transcription: no slot left to follow it");
        return;
    }
    *stat = (stream_stat_t){.used = true, .from_agent = from_agent,
                            .opened_us = esp_timer_get_time()};
    strlcpy(stat->id, header->stream_id, sizeof stat->id);
}

static void on_stream_chunk(const livekit_data_stream_chunk_t *chunk, void *ctx)
{
    (void)ctx;
    stream_stat_t *stat = stream_of(chunk->stream_id);
    if (stat == NULL) {
        ESP_LOGW(TAG, "transcription chunk of an unknown stream %.*s", TRIAL_STREAM_ID_SHOWN,
                 chunk->stream_id);
        return;
    }
    stat->gaps += chunk->chunk_index != stat->next_index ? 1u : 0u;
    stat->next_index = chunk->chunk_index + 1;
    stat->chunks++;
    stat->bytes += (uint32_t)chunk->content_size;
}

static void on_stream_close(const livekit_data_stream_trailer_t *trailer, void *ctx)
{
    (void)ctx;
    stream_stat_t *stat = stream_of(trailer->stream_id);
    if (stat == NULL) {
        return;
    }
    const bool aborted = trailer->reason != NULL && trailer->reason[0] != '\0';
    ESP_LOGI(TAG, "transcription closes: %s, stream %.*s, %u chunks, %u bytes, %u gaps, %d ms, %s",
             stat->from_agent ? "agent" : "not the agent", TRIAL_STREAM_ID_SHOWN, stat->id,
             (unsigned)stat->chunks, (unsigned)stat->bytes, (unsigned)stat->gaps,
             elapsed_ms(stat->opened_us), aborted ? "aborted" : "complete");
    stat->used = false;
}

/* --- One session --------------------------------------------------------------------------- */

static bool read_credential(void)
{
    json_value_t token;
    const char *text = s_trial->credential;
    if (!json_read_document(text, strlen(text), &token)) {
        return false;
    }
    char transport[LIA_WORD_MAX];
    return read_string(&token, "transport", transport, sizeof transport) &&
           strcmp(transport, "livekit") == 0 &&
           read_string(&token, "livekit_url", s_trial->url, sizeof s_trial->url) &&
           read_string(&token, "token", s_trial->token, sizeof s_trial->token) &&
           read_string(&token, "session_id", s_trial->session_id, sizeof s_trial->session_id);
}

static bool join_room(void)
{
    livekit_room_options_t options = {
        .publish =
            {
                .kind = LIVEKIT_MEDIA_TYPE_AUDIO,
                .audio_encode =
                    {
                        .codec = LIVEKIT_AUDIO_CODEC_OPUS,
                        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
                        .channel_count = 1,
                    },
                .capturer = s_capture,
            },
        .subscribe = {.kind = LIVEKIT_MEDIA_TYPE_AUDIO, .renderer = s_render},
        .on_state_changed = on_state_changed,
        .on_data_received = on_data_received,
        .on_participant_info = on_participant_info,
    };
    if (livekit_room_create(&s_room, &options) != LIVEKIT_ERR_NONE) {
        s_room = NULL;
        return false;
    }
    /* One reader per concurrent stream: the person's words and the agent's may overlap. */
    const livekit_data_stream_handler_t handler = {
        .on_open = on_stream_open,
        .on_recv = on_stream_chunk,
        .on_close = on_stream_close,
    };
    for (int i = 0; i < TRIAL_STREAMS; i++) {
        livekit_room_data_stream_topic_register(s_room, TOPIC_TRANSCRIPTION, &handler);
    }
    s_leaving = false;
    return livekit_room_connect(s_room, s_trial->url, s_trial->token) == LIVEKIT_ERR_NONE;
}

static void leave_room(void)
{
    if (s_room == NULL) {
        return;
    }
    s_leaving = true;
    const int64_t from = esp_timer_get_time();
    const livekit_err_t closed = livekit_room_close(s_room);
    const livekit_err_t destroyed = livekit_room_destroy(s_room);
    s_room = NULL;
    drain_outbox(false);
    memset(s_trial->streams, 0, sizeof s_trial->streams);
    s_trial->agent[0] = '\0';
    ESP_LOGI(TAG, "room left in %d ms (close %d, destroy %d)", elapsed_ms(from), closed,
             destroyed);
}

static void end_session(lia_outcome_t outcome)
{
    /* Without the provider's id when the door would refuse it: the session ends either way. */
    if (!lia_client_end(outcome, "device trial", s_trial->session_id) &&
        !lia_client_end(outcome, "device trial", NULL)) {
        ESP_LOGW(TAG, "door: the end was not taken");
        return;
    }
    xEventGroupWaitBits(s_events, BIT_ENDED, pdTRUE, pdFALSE, pdMS_TO_TICKS(TRIAL_END_WAIT_MS));
}

/* Holds the joined room: says what the device has to say, keeps the agent told it is there. */
static EventBits_t hold(int cycle)
{
    const int64_t until = esp_timer_get_time() + (int64_t)APP_T9_JOIN_HOLD_S * 1000000;
    int64_t next_activity = 0;
    int64_t next_memory = esp_timer_get_time() + (int64_t)TRIAL_MEMORY_LOG_MS * 1000;
    EventBits_t bits = 0;
    while (esp_timer_get_time() < until && (bits & (BIT_DROPPED | BIT_AGENT_GONE)) == 0) {
        char *message = NULL;
        if (xQueueReceive(s_outbox, &message, pdMS_TO_TICKS(TRIAL_TICK_MS)) == pdTRUE) {
            publish(message);
            heap_caps_free(message);
        }
        const int64_t now = esp_timer_get_time();
        if (now >= next_activity) {
            publish("{\"type\":\"user.activity\"}");
            next_activity = now + (int64_t)TRIAL_ACTIVITY_MS * 1000;
        }
        if (now >= next_memory) {
            log_memory("held", cycle);
            next_memory = now + (int64_t)TRIAL_MEMORY_LOG_MS * 1000;
        }
        bits = xEventGroupGetBits(s_events);
    }
    return bits;
}

static void run_cycle(int cycle)
{
    xEventGroupClearBits(s_events, 0xFF);
    drain_outbox(false); /* a lookup answered after the last room went is nobody's now */
    log_memory("before opening", cycle);
    if (!lia_client_open()) {
        ESP_LOGW(TAG, "cycle %d: the door refused to open", cycle);
        return;
    }
    EventBits_t bits = xEventGroupWaitBits(s_events, BIT_OPENED | BIT_OPEN_FAILED, pdFALSE,
                                           pdFALSE, pdMS_TO_TICKS(TRIAL_OPEN_WAIT_MS));
    if ((bits & BIT_OPENED) == 0) {
        ESP_LOGW(TAG, "cycle %d: no session", cycle);
        return;
    }
    if (!read_credential()) {
        ESP_LOGW(TAG, "cycle %d: the credential is not a LiveKit token", cycle);
        end_session(LIA_OUTCOME_ERROR);
        return;
    }
    /* A voice cannot wait for the radio's naps: no power saving while a room is held. */
    esp_wifi_set_ps(WIFI_PS_NONE);
    s_join_from_us = esp_timer_get_time();
    const bool joining = join_room();
    bits = joining ? xEventGroupWaitBits(s_events, BIT_CONNECTED | BIT_DROPPED, pdFALSE, pdFALSE,
                                         pdMS_TO_TICKS(TRIAL_CONNECT_WAIT_MS))
                   : 0;
    if ((bits & BIT_CONNECTED) == 0) {
        ESP_LOGW(TAG, "cycle %d: %s", cycle, joining ? "not connected" : "no room");
        leave_room();
        esp_wifi_set_ps(WIFI_PS_MIN_MODEM);
        end_session(LIA_OUTCOME_ERROR);
        return;
    }
    ESP_LOGI(TAG, "cycle %d: connected in %d ms", cycle, elapsed_ms(s_join_from_us));
    log_memory("connected", cycle);
    s_on_joined(true);
    publish_audio_ready();
    bits = hold(cycle);
    if ((bits & (BIT_DROPPED | BIT_AGENT_GONE)) == 0) {
        publish("{\"type\":\"user.hangup\"}");
        vTaskDelay(pdMS_TO_TICKS(TRIAL_HANGUP_GRACE_MS));
    }
    leave_room();
    esp_wifi_set_ps(WIFI_PS_MIN_MODEM);
    s_on_joined(false);
    end_session((bits & BIT_AGENT_GONE) != 0  ? LIA_OUTCOME_PROVIDER_CLOSED
                : (bits & BIT_DROPPED) != 0 ? LIA_OUTCOME_ERROR
                                            : LIA_OUTCOME_ENDED);
    log_memory("after the cycle", cycle);
}

/* --- Media, once ---------------------------------------------------------------------------- */

static bool build_media(void)
{
    board_audio_t audio;
    const esp_err_t board = board_audio_init(&audio);
    if (board != ESP_OK) {
        ESP_LOGW(TAG, "media: no codec (%s)", esp_err_to_name(board));
        return false;
    }
    const int encoders = esp_audio_enc_register_default();
    const int decoders = esp_audio_dec_register_default();
    if (encoders != 0 || decoders != 0) {
        ESP_LOGW(TAG, "media: codecs not registered (encoders %d, decoders %d)", encoders,
                 decoders);
    }
    esp_capture_audio_aec_src_cfg_t source_config = {
        .record_handle = audio.record,
        .channel = 2,
        .mic_layout = "MR", /* measured: the reference is the record's second channel */
    };
    esp_capture_audio_src_if_t *source = esp_capture_new_audio_aec_src(&source_config);
    esp_capture_cfg_t capture_config = {
        .sync_mode = ESP_CAPTURE_SYNC_MODE_AUDIO,
        .audio_src = source,
    };
    const esp_capture_err_t capture =
        source != NULL ? esp_capture_open(&capture_config, &s_capture) : ESP_CAPTURE_ERR_NO_MEM;
    if (capture != ESP_CAPTURE_ERR_OK) {
        ESP_LOGW(TAG, "media: no capture (source %s, open %d)", source != NULL ? "made" : "none",
                 capture);
        return false;
    }
    /* The speaker's device closes with the renderer; the codec it shares with the microphone
     * stays on until the microphone's own closing. */
    esp_codec_set_disable_when_closed(audio.playback, false);
    esp_codec_dev_set_out_vol(audio.playback, TRIAL_SPEAKER_VOLUME);
    i2s_render_cfg_t speaker_config = {.play_handle = audio.playback};
    av_render_cfg_t render_config = {
        .audio_render = av_render_alloc_i2s_render(&speaker_config),
        .audio_raw_fifo_size = TRIAL_RENDER_RAW_FIFO,
        .audio_render_fifo_size = TRIAL_RENDER_FIFO,
        .allow_drop_data = false,
    };
    s_render = render_config.audio_render != NULL ? av_render_open(&render_config) : NULL;
    if (s_render == NULL) {
        ESP_LOGW(TAG, "media: no renderer (speaker %s)",
                 render_config.audio_render != NULL ? "made" : "none");
        return false;
    }
    /* The I2S port is shared with the microphone: what is heard is converted to its format. */
    av_render_audio_frame_info_t frame = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = 2,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    /* Its answer is not read: it stores the format, then answers ESP_ERR_INVALID_STATE whatever
     * happened (av_render's src/av_render.c, av_render_set_fixed_frame_info). */
    (void)av_render_set_fixed_frame_info(s_render, &frame);
    return true;
}

static void run(void *arg)
{
    (void)arg;
    log_memory("before the media", 0);
    static const lia_client_callbacks_t callbacks = {
        .on_open = on_open,
        .on_tool = on_tool,
        .on_end = on_end,
    };
    /* First: it installs the media library's memory and task adapters the renderer uses. */
    const livekit_err_t system = livekit_system_init();
    const bool media = system == LIVEKIT_ERR_NONE && build_media();
    size_t wire_count = 0;
    const char *const *wires = voice_link_wires(&wire_count);
    const esp_err_t door = media ? lia_client_init(&callbacks, wires, wire_count) : ESP_FAIL;
    if (door != ESP_OK) {
        ESP_LOGW(TAG, "the trial cannot start (livekit %d, media %d, door %s)", system, media,
                 esp_err_to_name(door));
        vTaskDelete(NULL);
        return;
    }
    log_memory("media built", 0);
    for (int cycle = 1; cycle <= APP_T9_JOIN_CYCLES; cycle++) {
        run_cycle(cycle);
        vTaskDelay(pdMS_TO_TICKS(TRIAL_BETWEEN_CYCLES_MS));
    }
    ESP_LOGI(TAG, "trial done: %d cycles, the internal memory's lowest seen %u",
             APP_T9_JOIN_CYCLES, (unsigned)s_internal_floor);
    vTaskDelete(NULL);
}

void livekit_trial_join(void (*on_joined)(bool joined))
{
    s_on_joined = on_joined;
    s_trial = heap_caps_calloc(1, sizeof *s_trial, MALLOC_CAP_SPIRAM);
    s_events = xEventGroupCreate();
    s_outbox = xQueueCreate(TRIAL_OUTBOX_DEPTH, sizeof(char *));
    if (s_trial == NULL || s_events == NULL || s_outbox == NULL ||
        xTaskCreate(run, "t9_join", TRIAL_STACK_BYTES, NULL, TRIAL_PRIORITY, NULL) != pdPASS) {
        ESP_LOGW(TAG, "trial not started");
    }
}
