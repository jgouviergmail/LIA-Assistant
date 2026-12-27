/*
 * voice_link - Fish Audio's agents, in their LiveKit room: a wire of the link (voice_wire.h).
 *
 * The microphone is published through the media's capture, the agent's voice played through its
 * renderer; the agent's messages are read (fish_protocol.h), the device's sent on the client
 * topic, and the conversation's turns rebuilt from the room's transcription streams
 * (transcript.h). Everything here runs on the link's task; the SDK's callbacks only copy and
 * post.
 */
#include <stdio.h>
#include <string.h>
#include <sys/time.h>

#include "constants.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "livekit.h"
#include "sdkconfig.h"
#include "voice_link/fish_protocol.h"
#include "voice_link/wire_names.h"
#include "voice_wire.h"

static const char *TAG = "wire_fish_agent";

_Static_assert(VOICE_TRANSCRIPT_STREAMS <= CONFIG_LK_MAX_DATA_STREAM_READERS,
               "one SDK reader per transcription stream followed");
_Static_assert(UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES >= 2 * CONFIG_LK_ENGINE_TASK_STACK_SIZE,
               "a device left running at rest always has room for a session's largest stack");

#define RESULT_BUFFER_BYTES (FISH_RESULT_MAX_BYTES + 512)
#define AUDIO_READY_BYTES 96

/* The room's own messages, posted by the SDK's callbacks. */
enum {
    MSG_ROOM_STATE = VOICE_MSG_WIRE, /* value: livekit_connection_state_t */
    MSG_AGENT,                       /* value: livekit_participant_state_t; text: its identity */
    MSG_AGENT_DATA,                  /* text: the message */
    MSG_STREAM_OPEN,                 /* text: the sender's identity */
    MSG_STREAM_CHUNK,                /* text: the piece */
    MSG_STREAM_CLOSE,
};

static struct {
    const voice_media_t *media;
    livekit_room_handle_t room;
    fish_token_t *token;
    fish_event_t *event;
    transcript_t *transcript;
    transcript_turn_t *turn;
    char *result; /* a lookup's answer, written for the agent */
    char agent[128];
    int64_t since_us; /* joining began, or the room was joined */
    int64_t next_activity_us;
    bool audio_ready_sent;
    int audio_ready_tries;
    bool leaving;
} s_fish;

static int64_t now_us(void)
{
    return esp_timer_get_time();
}

#if VOICE_FULL_DUPLEX_TRIAL
/* --- What a trial's log says of the conversation ---------------------------------------------- */

/* In a session whose microphone stays open the provider decides who speaks, and the device is told
 * nothing of it that it acts on. A trial's log keeps the TYPE of each agent message the device
 * does not act on (a word of the protocol, never its content): said the first time it comes, and
 * counted at the session's end. With who opens each turn (stream_open), it says whether the
 * agent's voice was cut, and how often. */
#define UNREAD_TYPES 12
#define UNREAD_TYPE_CHARS 40

static struct {
    char type[UNREAD_TYPE_CHARS];
    uint32_t seen;
} s_unread[UNREAD_TYPES];
static uint32_t s_unread_others;

static void forget_unread(void)
{
    memset(s_unread, 0, sizeof(s_unread));
    s_unread_others = 0;
}

static bool is_type_char(char c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') ||
           c == '.' || c == '_' || c == '-';
}

static void note_unread(const char *payload, size_t len)
{
    static const char key[] = "\"type\"";
    const size_t key_len = sizeof(key) - 1;
    char type[UNREAD_TYPE_CHARS] = "";
    for (size_t i = 0; i + key_len < len; i++) {
        if (memcmp(payload + i, key, key_len) != 0) {
            continue;
        }
        size_t at = i + key_len;
        while (at < len && (payload[at] == ' ' || payload[at] == ':' || payload[at] == '"')) {
            at++;
        }
        size_t n = 0;
        while (at < len && n + 1 < sizeof(type) && is_type_char(payload[at])) {
            type[n++] = payload[at++];
        }
        type[n] = '\0';
        break;
    }
    if (type[0] == '\0') {
        strcpy(type, "untyped");
    }
    for (size_t t = 0; t < UNREAD_TYPES; t++) {
        if (s_unread[t].seen > 0 && strcmp(s_unread[t].type, type) == 0) {
            s_unread[t].seen++;
            return;
        }
        if (s_unread[t].seen == 0) {
            strcpy(s_unread[t].type, type);
            s_unread[t].seen = 1;
            ESP_LOGI(TAG, "an agent message the device does not act on, first of its type: %s",
                     type);
            return;
        }
    }
    s_unread_others++;
}

static void tell_unread(void)
{
    for (size_t t = 0; t < UNREAD_TYPES && s_unread[t].seen > 0; t++) {
        ESP_LOGI(TAG, "agent messages not acted on: %s, %u", s_unread[t].type,
                 (unsigned)s_unread[t].seen);
    }
    if (s_unread_others > 0) {
        ESP_LOGI(TAG, "agent messages not acted on: of other types, %u",
                 (unsigned)s_unread_others);
    }
}
#endif

/* --- The SDK's callbacks: copy, post, return -------------------------------------------------- */

static void post(voice_msg_t *msg)
{
    msg->wire = &VOICE_WIRE_FISH_AGENT;
    voice_core_post(msg);
}

static void on_room_state(livekit_connection_state_t state, void *ctx)
{
    (void)ctx;
    voice_msg_t msg = {.kind = MSG_ROOM_STATE, .value = (int)state};
    post(&msg);
}

static void on_participant(const livekit_participant_info_t *info, void *ctx)
{
    (void)ctx;
    if (info->kind != LIVEKIT_PARTICIPANT_KIND_AGENT || info->identity == NULL) {
        return;
    }
    voice_msg_t msg = {.kind = MSG_AGENT,
                       .value = (int)info->state,
                       .text = voice_core_copy(info->identity, strlen(info->identity)),
                       .len = strlen(info->identity)};
    post(&msg);
}

static void on_data(const livekit_data_received_t *data, void *ctx)
{
    (void)ctx;
    if (data->topic == NULL || strcmp(data->topic, FISH_TOPIC_AGENT) != 0) {
        return;
    }
    voice_msg_t msg = {.kind = MSG_AGENT_DATA,
                       .text = voice_core_copy(data->payload.bytes, data->payload.size),
                       .len = data->payload.size};
    post(&msg);
}

static void copy_id(voice_msg_t *msg, const char *id)
{
    const size_t len = strnlen(id, sizeof(msg->id) - 1);
    memcpy(msg->id, id, len);
    msg->id[len] = '\0';
}

static void on_stream_open(const livekit_data_stream_header_t *header, void *ctx)
{
    (void)ctx;
    const char *sender = header->sender_identity != NULL ? header->sender_identity : "";
    voice_msg_t msg = {.kind = MSG_STREAM_OPEN, .text = voice_core_copy(sender, strlen(sender))};
    copy_id(&msg, header->stream_id);
    post(&msg);
}

static void on_stream_chunk(const livekit_data_stream_chunk_t *chunk, void *ctx)
{
    (void)ctx;
    voice_msg_t msg = {.kind = MSG_STREAM_CHUNK,
                       .text = voice_core_copy(chunk->content, chunk->content_size),
                       .len = chunk->content_size};
    copy_id(&msg, chunk->stream_id);
    post(&msg);
}

static void on_stream_close(const livekit_data_stream_trailer_t *trailer, void *ctx)
{
    (void)ctx;
    voice_msg_t msg = {.kind = MSG_STREAM_CLOSE};
    copy_id(&msg, trailer->stream_id);
    post(&msg);
}

/* --- The room, on the link's task ---------------------------------------------------------- */

static bool publish(const char *json)
{
    if (s_fish.room == NULL) {
        return false;
    }
    livekit_data_payload_t payload = {.bytes = (uint8_t *)json, .size = strlen(json)};
    livekit_data_publish_options_t options = {
        .payload = &payload,
        .topic = FISH_TOPIC_CLIENT,
        .lossy = false,
    };
    return livekit_room_publish_data(s_fish.room, &options) == LIVEKIT_ERR_NONE;
}

/*
 * Closing a room is asynchronous (livekit.h): the engine, in its own task, sends the leave, stops
 * the peers' tasks and closes their connections, and only then says the room is disconnected (or
 * failed). Destroyed before, the engine is stopped first and the peers are freed while their
 * tasks still run: the device crashed at the end of a session (17/12, lk_peer_pub calling
 * through a freed object; peer_guard.c now stops a peer before it is freed in any case).
 * Reconnecting, the engine ignores a close and has no peer left to stop: nothing to wait for.
 */
static bool wait_until_closed(livekit_room_handle_t room)
{
    const int64_t until_us = now_us() + (int64_t)VOICE_ROOM_CLOSE_WAIT_MS * 1000;
    for (;;) {
        const livekit_connection_state_t state = livekit_room_get_state(room);
        if (state == LIVEKIT_CONNECTION_STATE_DISCONNECTED ||
            state == LIVEKIT_CONNECTION_STATE_FAILED) {
            return true;
        }
        if (state == LIVEKIT_CONNECTION_STATE_RECONNECTING || now_us() >= until_us) {
            return false;
        }
        vTaskDelay(pdMS_TO_TICKS(VOICE_ROOM_CLOSE_POLL_MS));
    }
}

/* `how`: in words, for the log and LIA's books ("" when `why` says it all). */
static void close_room(voice_link_end_t why, const char *how)
{
    s_fish.leaving = true;
    if (s_fish.room != NULL) {
        const int64_t closing_us = now_us();
        livekit_room_close(s_fish.room);
        const bool closed = wait_until_closed(s_fish.room);
        const int closed_ms = (int)((now_us() - closing_us) / 1000);
        livekit_room_destroy(s_fish.room);
        s_fish.room = NULL;
        /* Measured: the bound VOICE_LINK_BUSY_MAX_MS must stay well beyond it. */
        ESP_LOGI(TAG, "room closed in %d ms, destroyed in %d ms%s", closed_ms,
                 (int)((now_us() - closing_us) / 1000) - closed_ms,
                 closed ? "" : " (the engine never said it was closed)");
    }
    if (transcript_flush(s_fish.transcript, s_fish.turn)) {
        voice_core_turn(s_fish.turn);
    }
    memset(s_fish.token, 0, sizeof(*s_fish.token)); /* the credential is spent */
    s_fish.agent[0] = '\0';
#if VOICE_FULL_DUPLEX_TRIAL
    tell_unread();
#endif
    voice_core_ended(why, how);
}

static void hang_up(voice_link_end_t why, const char *how)
{
    const voice_link_state_t state = voice_core_state_now();
    if (state == VOICE_LINK_CONNECTED || state == VOICE_LINK_READY) {
        publish(FISH_USER_HANGUP);
        vTaskDelay(pdMS_TO_TICKS(VOICE_HANGUP_GRACE_MS));
    }
    close_room(why, how);
}

static void leave(voice_link_end_t why)
{
    hang_up(why, "");
}

static bool open_room(void)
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
                .capturer = s_fish.media->capture,
            },
        .subscribe = {.kind = LIVEKIT_MEDIA_TYPE_AUDIO, .renderer = s_fish.media->render},
        .on_state_changed = on_room_state,
        .on_data_received = on_data,
        .on_participant_info = on_participant,
    };
    if (livekit_room_create(&s_fish.room, &options) != LIVEKIT_ERR_NONE) {
        s_fish.room = NULL;
        return false;
    }
    /* One reader per concurrent stream: the person's words and the agent's may overlap (an SDK
     * reader follows one stream at a time; a second one would be dropped without a word). */
    const livekit_data_stream_handler_t handler = {
        .on_open = on_stream_open,
        .on_recv = on_stream_chunk,
        .on_close = on_stream_close,
    };
    for (int i = 0; i < VOICE_TRANSCRIPT_STREAMS; i++) {
        livekit_room_data_stream_topic_register(s_fish.room, FISH_TOPIC_TRANSCRIPTION, &handler);
    }
    return livekit_room_connect(s_fish.room, s_fish.token->url, s_fish.token->token) ==
           LIVEKIT_ERR_NONE;
}

static bool join(const char *credential, size_t credential_len, const char *setup,
                 size_t setup_len)
{
    (void)setup; /* the agent's own setup lives on the vendor's side: LIA prepared it */
    (void)setup_len;
    const fish_read_t read = fish_read_token(credential, credential_len, s_fish.token);
    if (read != FISH_READ_OK) {
        memset(s_fish.token, 0, sizeof(*s_fish.token)); /* what was read of it, gone */
        ESP_LOGW(TAG, "credential not joinable (%d)", (int)read);
        return false;
    }
    voice_core_conversation(s_fish.token->session_id);
    transcript_reset(s_fish.transcript);
#if VOICE_FULL_DUPLEX_TRIAL
    forget_unread();
#endif
    s_fish.leaving = false;
    s_fish.audio_ready_sent = false;
    s_fish.audio_ready_tries = 0;
    s_fish.since_us = now_us();
    voice_core_state(VOICE_LINK_JOINING);
    if (!open_room()) {
        close_room(VOICE_LINK_END_CONNECTION_LOST, "room not opened");
    }
    return true;
}

static void room_state(livekit_connection_state_t state)
{
    if (s_fish.room == NULL) {
        return;
    }
    if (state == LIVEKIT_CONNECTION_STATE_CONNECTED &&
        voice_core_state_now() == VOICE_LINK_JOINING) {
        s_fish.since_us = now_us();
        s_fish.next_activity_us = s_fish.since_us;
        voice_core_state(VOICE_LINK_CONNECTED);
    } else if (state == LIVEKIT_CONNECTION_STATE_FAILED ||
               (state == LIVEKIT_CONNECTION_STATE_DISCONNECTED && !s_fish.leaving)) {
        char how[LIA_END_DETAIL_MAX + 1];
        snprintf(how, sizeof(how), "room %s: %s", livekit_connection_state_str(state),
                 livekit_failure_reason_str(livekit_room_get_failure_reason(s_fish.room)));
        close_room(VOICE_LINK_END_CONNECTION_LOST, how);
    }
}

static void agent(livekit_participant_state_t state, const char *identity)
{
    if (s_fish.room == NULL) {
        return;
    }
    if (state == LIVEKIT_PARTICIPANT_STATE_ACTIVE) {
        strlcpy(s_fish.agent, identity, sizeof(s_fish.agent));
        if (voice_core_state_now() == VOICE_LINK_CONNECTED) {
            voice_core_state(VOICE_LINK_READY);
        }
    } else if (state == LIVEKIT_PARTICIPANT_STATE_DISCONNECTED &&
               voice_core_state_now() != VOICE_LINK_IDLE) {
        close_room(VOICE_LINK_END_AGENT_GONE, "the agent left the room");
    }
}

static void agent_data(const char *payload, size_t len)
{
    if (s_fish.room == NULL) {
        return;
    }
    fish_event_t *event = s_fish.event;
    const fish_read_t read = fish_read_event(payload, len, event);
    if (read == FISH_READ_TOO_LONG && event->kind == FISH_EVENT_TOOL_CALL &&
        event->call_id[0] != '\0') {
        static char refusal[512];
        if (fish_write_tool_error(refusal, sizeof(refusal), event->call_id,
                                  "Tool call too long for the device.")) {
            publish(refusal);
        }
        return;
    }
    if (read != FISH_READ_OK) {
        ESP_LOGW(TAG, "an agent message not read (%d)", (int)read);
        return;
    }
    switch (event->kind) {
    case FISH_EVENT_TOOL_CALL: {
        const voice_tool_call_t call = {
            .call_id = event->call_id, .name = event->tool_name, .args_json = event->params};
        voice_core_tool_call(&call);
        break;
    }
    case FISH_EVENT_TOOL_STARTED:
    case FISH_EVENT_TOOL_ENDED:
        voice_core_tool_activity(event->kind == FISH_EVENT_TOOL_STARTED);
        break;
    case FISH_EVENT_ERROR:
        voice_core_agent_error(event->provider_error, event->recovered);
        break;
    case FISH_EVENT_SESSION_ENDED: {
        char how[LIA_END_DETAIL_MAX + 1];
        snprintf(how, sizeof(how), "the agent's reason: %d", (int)event->end_reason);
        close_room(VOICE_LINK_END_AGENT, how);
        break;
    }
    case FISH_EVENT_IGNORED:
#if VOICE_FULL_DUPLEX_TRIAL
        note_unread(payload, len);
#endif
        break;
    }
}

static void stream_open(const char *id, const char *sender)
{
    const bool from_agent = s_fish.agent[0] != '\0' && strcmp(sender, s_fish.agent) == 0;
#if VOICE_FULL_DUPLEX_TRIAL
    ESP_LOGI(TAG, "words begin: %s", from_agent ? "the agent's" : "the person's");
#endif
    if (transcript_open(s_fish.transcript, id, from_agent, s_fish.turn)) {
        voice_core_turn(s_fish.turn);
    }
}

static void handle(voice_msg_t *msg)
{
    const bool in_room = s_fish.room != NULL;
    switch (msg->kind) {
    case MSG_ROOM_STATE:
        room_state((livekit_connection_state_t)msg->value);
        break;
    case MSG_AGENT:
        agent((livekit_participant_state_t)msg->value, msg->text != NULL ? msg->text : "");
        break;
    case MSG_AGENT_DATA:
        if (msg->text != NULL) {
            agent_data(msg->text, msg->len);
        }
        break;
    case MSG_STREAM_OPEN:
        if (in_room) {
            stream_open(msg->id, msg->text != NULL ? msg->text : "");
        }
        break;
    case MSG_STREAM_CHUNK:
        if (in_room && msg->text != NULL) {
            transcript_chunk(s_fish.transcript, msg->id, msg->text, msg->len);
            voice_core_words(msg->len);
        }
        break;
    case MSG_STREAM_CLOSE:
        if (in_room) {
            transcript_close(s_fish.transcript, msg->id);
        }
        break;
    default:
        break;
    }
}

static void tool_result(const char *call_id, const char *text)
{
    if (!fish_write_tool_result(s_fish.result, RESULT_BUFFER_BYTES, call_id, text) ||
        !publish(s_fish.result)) {
        ESP_LOGW(TAG, "a lookup's answer could not reach the agent");
    }
}

/* The person cut the agent short: told, so that it stops generating. */
static bool interrupt(void)
{
    return publish(FISH_USER_INTERRUPT);
}

/* What the protocol asks with time: activity, the readiness, the agent's arrival, the join. */
static void tick(void)
{
    const int64_t now = now_us();
    const voice_link_state_t state = voice_core_state_now();
    const bool joined = state == VOICE_LINK_CONNECTED || state == VOICE_LINK_READY;
    if (joined && now >= s_fish.next_activity_us) {
        publish(FISH_USER_ACTIVITY);
        s_fish.next_activity_us = now + (int64_t)VOICE_ACTIVITY_MS * 1000;
    }
    if (state == VOICE_LINK_READY && !s_fish.audio_ready_sent &&
        s_fish.audio_ready_tries < VOICE_AUDIO_READY_TRIES) {
        struct timeval clock;
        gettimeofday(&clock, NULL);
        char ready[AUDIO_READY_BYTES];
        s_fish.audio_ready_tries++;
        s_fish.audio_ready_sent =
            fish_write_audio_ready(ready, sizeof(ready),
                                   (int64_t)clock.tv_sec * 1000 + clock.tv_usec / 1000) &&
            publish(ready);
        if (!s_fish.audio_ready_sent && s_fish.audio_ready_tries == VOICE_AUDIO_READY_TRIES) {
            ESP_LOGW(TAG, "\"audio ready\" never left: the agent waits its own while instead");
        }
    }
    const int64_t waited_ms = (now - s_fish.since_us) / 1000;
    if (state == VOICE_LINK_CONNECTED && waited_ms > VOICE_AGENT_WAIT_MS) {
        hang_up(VOICE_LINK_END_CONNECTION_LOST, "no agent in time");
    } else if (state == VOICE_LINK_JOINING && waited_ms > VOICE_CONNECT_WAIT_MS) {
        close_room(VOICE_LINK_END_CONNECTION_LOST, "room not joined in time");
    }
}

static bool connected(void)
{
    return s_fish.room != NULL;
}

static esp_err_t init(const voice_media_t *media)
{
    /* At INFO, the SDK's connectivity agent prints the session's relay credentials and its peers
     * print their session descriptions (the home's public address in them): kept to warnings. */
    esp_log_level_set("AGENT", ESP_LOG_WARN);
    esp_log_level_set("livekit_peer.pub", ESP_LOG_WARN);
    esp_log_level_set("livekit_peer.sub", ESP_LOG_WARN);
    s_fish.media = media;
    s_fish.token = heap_caps_calloc(1, sizeof(*s_fish.token), MALLOC_CAP_SPIRAM);
    s_fish.event = heap_caps_calloc(1, sizeof(*s_fish.event), MALLOC_CAP_SPIRAM);
    s_fish.transcript = heap_caps_calloc(1, sizeof(*s_fish.transcript), MALLOC_CAP_SPIRAM);
    s_fish.turn = heap_caps_calloc(1, sizeof(*s_fish.turn), MALLOC_CAP_SPIRAM);
    s_fish.result = heap_caps_calloc(1, RESULT_BUFFER_BYTES, MALLOC_CAP_SPIRAM);
    return s_fish.token != NULL && s_fish.event != NULL && s_fish.transcript != NULL &&
                   s_fish.turn != NULL && s_fish.result != NULL
               ? ESP_OK
               : ESP_ERR_NO_MEM;
}

const voice_wire_t VOICE_WIRE_FISH_AGENT = {
    .name = VOICE_WIRE_NAME_FISH_AGENT,
    .init = init,
    .join = join,
    .rejoin = NULL, /* one conversation per room: nothing resumes */
    .connected = connected,
    .leave = leave,
    .handle = handle,
    .tool_result = tool_result,
    .interrupt = interrupt,
    .tick = tick,
};
