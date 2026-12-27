/* voice_link - the person's Live direct session, on the wire LIA opened it on (see voice_link.h);
 * the core: its task, its queue, its state and the half-duplex gate. The wires are voice_wire.h's.
 */
#include "voice_link/voice_link.h"

#include <stdatomic.h>
#include <string.h>

#include "constants.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "sys/busy_watch.h"
#include "voice_link/turn_gate.h"
#include "voice_link/voice_capture.h"
#include "voice_link/voice_media.h"
#include "voice_link/voice_speaker.h"
#include "voice_socket.h"
#include "voice_wire.h"

static const char *TAG = "voice_link";

/** The wires this link speaks, in its order of preference (what an opening declares). */
static const voice_wire_t *const WIRES[] = {
    &VOICE_WIRE_FISH_AGENT,
    &VOICE_WIRE_FISH_REALTIME,
    &VOICE_WIRE_GEMINI,
    &VOICE_WIRE_ELEVENLABS,
};
#define WIRE_COUNT (sizeof(WIRES) / sizeof(WIRES[0]))
_Static_assert(WIRE_COUNT <= LIA_DEVICE_WIRES_MAX, "the door takes this many wires at most");

/** The log tag of ESP-IDF's WebSocket transport (its TAG in tcp_transport/transport_ws.c). */
#define TRANSPORT_WS_LOG_TAG "transport_ws"

static struct {
    voice_link_callbacks_t cb;
    QueueHandle_t queue;
    atomic_size_t unread; /* the bytes the queue's messages carry, the one being read included */
    voice_media_t media;
    voice_link_state_t state;
    const voice_wire_t *wire; /* the session's, or the last one's: its messages alone are read */
    int64_t words_told_us;    /* when on_words was last called */
    atomic_bool busy;         /* a session under way, from voice_link_join to on_ended */
    atomic_bool leave_asked;     /* read at each tick: a leave is never lost to a full queue */
    atomic_bool interrupt_asked; /* read at each tick, likewise: the person cut the voice short */
    int watch;                   /* the task's entry in the busy watch */
    bool made;
    /* Read by the application, from its tasks. */
    portMUX_TYPE text_lock;
    char conversation[LIA_CONVERSATION_ID_MAX + 1]; /* the provider's id, "" when none */
    char how[LIA_END_DETAIL_MAX + 1];               /* how the last session ended, in words */
} s_link = {.text_lock = portMUX_INITIALIZER_UNLOCKED};

static turn_gate_t s_turn; /* half duplex: whose turn it is (turn_gate.h) */

static int64_t now_us(void)
{
    return esp_timer_get_time();
}

/* Milliseconds on a 32-bit clock that wraps round (the turn gate reads it so). */
static uint32_t now_ms32(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}

/* What an application leaves unset does nothing, rather than crash at the first session. */
static void no_state(void *ctx, voice_link_state_t state)
{
    (void)ctx;
    (void)state;
}

static void no_end(void *ctx, voice_link_end_t why)
{
    (void)ctx;
    (void)why;
}

static void no_call(void *ctx, const voice_tool_call_t *call)
{
    (void)ctx;
    (void)call;
}

static void no_activity(void *ctx, bool started)
{
    (void)ctx;
    (void)started;
}

static void no_error(void *ctx, bool provider, bool recovered)
{
    (void)ctx;
    (void)provider;
    (void)recovered;
}

static void no_turn(void *ctx, const transcript_turn_t *turn)
{
    (void)ctx;
    (void)turn;
}

static void no_words(void *ctx)
{
    (void)ctx;
}

static void no_reconnect(void *ctx)
{
    (void)ctx;
}

static void no_usage(void *ctx, const voice_usage_t *usage)
{
    (void)ctx;
    (void)usage;
}

static voice_link_callbacks_t complete(const voice_link_callbacks_t *given)
{
    voice_link_callbacks_t cb = *given;
    cb.on_state = cb.on_state != NULL ? cb.on_state : no_state;
    cb.on_ended = cb.on_ended != NULL ? cb.on_ended : no_end;
    cb.on_tool_call = cb.on_tool_call != NULL ? cb.on_tool_call : no_call;
    cb.on_tool_activity = cb.on_tool_activity != NULL ? cb.on_tool_activity : no_activity;
    cb.on_agent_error = cb.on_agent_error != NULL ? cb.on_agent_error : no_error;
    cb.on_turn = cb.on_turn != NULL ? cb.on_turn : no_turn;
    cb.on_words = cb.on_words != NULL ? cb.on_words : no_words;
    cb.on_reconnect = cb.on_reconnect != NULL ? cb.on_reconnect : no_reconnect;
    cb.on_usage = cb.on_usage != NULL ? cb.on_usage : no_usage;
    return cb;
}

/* --- What the core offers its wires (voice_wire.h) ------------------------------------------- */

char *voice_core_copy(const void *bytes, size_t len)
{
    char *text = heap_caps_malloc(len + 1, MALLOC_CAP_SPIRAM);
    if (text != NULL) {
        memcpy(text, bytes, len);
        text[len] = '\0';
    }
    return text;
}

/* The one way into the link's queue: a message's bytes are counted from here to where it was read
 * (handle). false: no room there. */
static bool enqueue(const voice_msg_t *msg)
{
    atomic_fetch_add(&s_link.unread, msg->len); /* before: the link may read it at once */
    if (xQueueSend(s_link.queue, msg, 0) == pdTRUE) {
        return true;
    }
    atomic_fetch_sub(&s_link.unread, msg->len);
    return false;
}

void voice_core_post(voice_msg_t *msg)
{
    if (!enqueue(msg)) {
        ESP_LOGW(TAG, "queue full: event %d dropped", msg->kind);
        heap_caps_free(msg->text);
    }
}

bool voice_core_offer(const voice_msg_t *msg, const void *bytes, size_t len)
{
    if (uxQueueSpacesAvailable(s_link.queue) <= VOICE_LINK_QUEUE_KEPT) {
        return false;
    }
    voice_msg_t offered = *msg;
    offered.text = voice_core_copy(bytes, len);
    offered.len = len;
    if (offered.text == NULL || !enqueue(&offered)) {
        heap_caps_free(offered.text);
        return false;
    }
    return true;
}

size_t voice_core_unread(void)
{
    return atomic_load(&s_link.unread);
}

void voice_core_state(voice_link_state_t state)
{
    if (state != s_link.state) {
        s_link.state = state;
        s_link.cb.on_state(s_link.cb.ctx, state);
    }
}

voice_link_state_t voice_core_state_now(void)
{
    return s_link.state;
}

/* A text the application may be reading: kept whole. */
static void keep_text(char *kept, size_t size, const char *text)
{
    taskENTER_CRITICAL(&s_link.text_lock);
    strlcpy(kept, text != NULL ? text : "", size);
    taskEXIT_CRITICAL(&s_link.text_lock);
}

void voice_core_ended(voice_link_end_t why, const char *how)
{
    voice_speaker_quiet();
    /* The renderer and the speaker's device are let go with the session, never before
     * (voice_media.h): the sound port is left as after a start, and the next session's
     * microphone finds its clock. */
    voice_media_rest(&s_link.media);
    voice_core_state(VOICE_LINK_IDLE);
    keep_text(s_link.how, sizeof(s_link.how), how);
    ESP_LOGI(TAG, "session over on %s: %d %s", s_link.wire != NULL ? s_link.wire->name : "-",
             (int)why, how);
    atomic_store(&s_link.leave_asked, false);
    atomic_store(&s_link.interrupt_asked, false);
    atomic_store(&s_link.busy, false);
    s_link.cb.on_ended(s_link.cb.ctx, why);
}

void voice_core_tool_call(const voice_tool_call_t *call)
{
    s_link.cb.on_tool_call(s_link.cb.ctx, call);
}

void voice_core_tool_activity(bool started)
{
    s_link.cb.on_tool_activity(s_link.cb.ctx, started);
}

void voice_core_agent_error(bool provider, bool recovered)
{
    s_link.cb.on_agent_error(s_link.cb.ctx, provider, recovered);
}

void voice_core_turn(const transcript_turn_t *turn)
{
    s_link.cb.on_turn(s_link.cb.ctx, turn);
}

/* Someone speaks: words came, whoever said them (told at most once every VOICE_WORDS_EVERY_MS). */
void voice_core_words(size_t len)
{
    const int64_t now = now_us();
    if (len > 0 && now - s_link.words_told_us >= (int64_t)VOICE_WORDS_EVERY_MS * 1000) {
        s_link.words_told_us = now;
        s_link.cb.on_words(s_link.cb.ctx);
    }
}

void voice_core_conversation(const char *id)
{
    keep_text(s_link.conversation, sizeof(s_link.conversation), id);
}

void voice_core_reconnect(void)
{
    s_link.cb.on_reconnect(s_link.cb.ctx);
}

void voice_core_usage(const voice_usage_t *usage)
{
    s_link.cb.on_usage(s_link.cb.ctx, usage);
}

turn_gate_t *voice_core_gate(void)
{
    return &s_turn;
}

/* --- The session, on the link's task -------------------------------------------------------- */

static void join(voice_msg_t *msg)
{
    voice_core_conversation("");
    turn_gate_init(&s_turn, now_ms32()); /* a new session: the microphone open */
    (void)voice_capture_failed();        /* ... and nothing kept of a microphone before it */
    if (msg->value < 0 || (size_t)msg->value >= WIRE_COUNT) {
        voice_core_ended(VOICE_LINK_END_REFUSED, "a wire this link does not speak");
        return;
    }
    s_link.wire = WIRES[msg->value];
    const size_t credential_len = strlen(msg->text);
    const char *setup = msg->text + credential_len + 1;
    const size_t setup_len = msg->len - credential_len - 1;
    if (!s_link.wire->join(msg->text, credential_len, setup, setup_len)) {
        voice_core_ended(VOICE_LINK_END_REFUSED, "nothing this device can join");
    }
}

static bool connected(void)
{
    return s_link.wire != NULL && s_link.wire->connected();
}

static void handle(voice_msg_t *msg)
{
    switch (msg->kind) {
    case VOICE_MSG_JOIN:
        join(msg);
        memset(msg->text, 0, msg->len); /* the credential leaves no copy behind */
        break;
    case VOICE_MSG_LEAVE:
        if (connected()) {
            s_link.wire->leave(VOICE_LINK_END_LEFT);
        }
        break;
    case VOICE_MSG_INTERRUPT: /* the tick that follows reads the flag */
        break;
    case VOICE_MSG_TOOL_RESULT:
        if (connected() && msg->text != NULL) {
            s_link.wire->tool_result(msg->text, msg->text + strlen(msg->text) + 1);
        }
        break;
    case VOICE_MSG_REJOIN:
        if (connected() && s_link.wire->rejoin != NULL && msg->text != NULL) {
            s_link.wire->rejoin(msg->text, msg->len);
        }
        if (msg->text != NULL) {
            memset(msg->text, 0, msg->len); /* the credential leaves no copy behind */
        }
        break;
    default:
        /* A wire's own message: read by its wire alone, while that wire is the session's. */
        if (msg->wire != NULL && msg->wire == s_link.wire) {
            s_link.wire->handle(msg);
        }
        break;
    }
    heap_caps_free(msg->text);
    atomic_fetch_sub(&s_link.unread, msg->len);
}

/* The person touched the screen: a voice heard is cut short (the gate knows: a greeting may sound
 * before the provider says it is there). What is left of its answer plays as silence (turn_gate.h)
 * even when the provider cannot be told. */
static void cut_short(void)
{
    if (!turn_gate_interrupt(&s_turn, now_ms32())) {
        return; /* no voice heard: nothing to cut */
    }
    const bool told = s_link.wire->interrupt();
    ESP_LOGI(TAG, "the voice cut short (%s)", told ? "told" : "not told: its answer muted");
}

/* What the person asked from another task (to leave, to cut the voice short), then what the
 * wire's protocol asks with time. */
static void tick(void)
{
    const bool cut = atomic_exchange(&s_link.interrupt_asked, false);
    if (!connected()) {
        return;
    }
    if (atomic_load(&s_link.leave_asked)) {
        s_link.wire->leave(VOICE_LINK_END_LEFT);
        return;
    }
    if (cut) {
        cut_short();
    }
    /* A microphone that did not start, or that the record device gives nothing to, hears nobody:
     * the session is ended and says so, where it once stayed open, a green dot before someone it
     * could not hear (2026-12-22 and 23). */
    if (voice_capture_failed()) {
        ESP_LOGE(TAG, "the microphone failed: the session is ended");
        s_link.wire->leave(VOICE_LINK_END_NO_MICROPHONE);
        return;
    }
#if VOICE_FULL_DUPLEX_TRIAL
    /* A trial's log times the agent's voice (its tail included, as the gate counts it): with who
     * opens each turn, it says how long a voice takes to cut the agent. */
    static bool s_heard;
    const bool heard = turn_gate_heard(&s_turn, now_ms32());
    if (heard != s_heard) {
        s_heard = heard;
        ESP_LOGI(TAG, "the agent's voice: %s", heard ? "heard" : "over");
    }
#endif
    s_link.wire->tick();
}

static void link_task(void *arg)
{
    (void)arg;
    for (;;) {
        voice_msg_t msg;
        const bool got =
            xQueueReceive(s_link.queue, &msg, pdMS_TO_TICKS(VOICE_LINK_TICK_MS)) == pdTRUE;
        /* One turn, watched: a connection's closing may block beyond the hardware watchdog. */
        busy_watch_begin(s_link.watch, (uint32_t)(now_us() / 1000), VOICE_LINK_BUSY_MAX_MS);
        if (got) {
            handle(&msg);
        }
        tick();
        busy_watch_end(s_link.watch);
    }
}

/* --- Making, once --------------------------------------------------------------------------- */

const char *const *voice_link_wires(size_t *count)
{
    static const char *names[WIRE_COUNT];
    for (size_t i = 0; i < WIRE_COUNT; i++) {
        names[i] = WIRES[i]->name;
    }
    *count = WIRE_COUNT;
    return names;
}

esp_err_t voice_link_init(const voice_link_callbacks_t *callbacks)
{
    if (s_link.made) {
        return ESP_ERR_INVALID_STATE;
    }
    s_link.cb = complete(callbacks);
    s_link.queue = xQueueCreate(VOICE_LINK_QUEUE_DEPTH, sizeof(voice_msg_t));
    if (s_link.queue == NULL) {
        return ESP_ERR_NO_MEM;
    }
    turn_gate_init(&s_turn, now_ms32());
    /* The LiveKit SDK opens its room through ESP-IDF's WebSocket transport, which writes an
     * opening request it could not send WHOLE at its error level (tcp_transport/transport_ws.c,
     * « Error write Upgrade header », read in ESP-IDF 5.5.6): that request carries the room's
     * token. A level cannot drop one line and keep the others, so the tag says nothing: what
     * failed is said by the wire (the room's failure reason). The WebSocket wires' own socket
     * (voice_socket.c) writes nothing of what it sends. */
    esp_log_level_set(TRANSPORT_WS_LOG_TAG, ESP_LOG_NONE);
    const esp_err_t media = voice_media_make(&s_link.media, &s_turn);
    if (media != ESP_OK) {
        return media;
    }
    for (size_t i = 0; i < WIRE_COUNT; i++) {
        const esp_err_t made = WIRES[i]->init(&s_link.media);
        if (made != ESP_OK) {
            ESP_LOGE(TAG, "the %s wire not made: %s", WIRES[i]->name, esp_err_to_name(made));
            return made;
        }
    }
    s_link.watch = busy_watch_add("voice_link");
    if (xTaskCreatePinnedToCoreWithCaps(link_task, "voice_link", VOICE_LINK_STACK_BYTES, NULL,
                                        VOICE_LINK_PRIORITY, NULL, VOICE_LINK_CORE,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    s_link.made = true;
    return ESP_OK;
}

/* --- The application's calls, from any task -------------------------------------------------- */

/* The index of the wire named `name`, or -1 when this link does not speak it. */
static int wire_index(const char *name)
{
    for (size_t i = 0; name != NULL && i < WIRE_COUNT; i++) {
        if (strcmp(WIRES[i]->name, name) == 0) {
            return (int)i;
        }
    }
    return -1;
}

bool voice_link_join(const voice_join_t *join)
{
    bool expected = false;
    if (join == NULL || join->credential == NULL || !s_link.made ||
        !atomic_compare_exchange_strong(&s_link.busy, &expected, true)) {
        return false;
    }
    atomic_store(&s_link.leave_asked, false);
    atomic_store(&s_link.interrupt_asked, false);
    voice_core_conversation(""); /* a session before's id is never this one's */
    /* One copy: the credential, '\0', the setup (none: empty). A wire this link does not speak
     * is answered by on_ended(VOICE_LINK_END_REFUSED), as an unreadable credential is. */
    const size_t credential_len = strlen(join->credential);
    const size_t setup_len = join->setup != NULL ? join->setup_len : 0;
    voice_msg_t msg = {.kind = VOICE_MSG_JOIN,
                       .value = wire_index(join->wire),
                       .len = credential_len + 1 + setup_len};
    msg.text = heap_caps_malloc(msg.len + 1, MALLOC_CAP_SPIRAM);
    if (msg.text != NULL) {
        memcpy(msg.text, join->credential, credential_len + 1);
        if (setup_len > 0) {
            memcpy(msg.text + credential_len + 1, join->setup, setup_len);
        }
        msg.text[msg.len] = '\0';
    }
    if (msg.text == NULL || !enqueue(&msg)) {
        if (msg.text != NULL) {
            memset(msg.text, 0, msg.len); /* the credential leaves no copy behind */
        }
        heap_caps_free(msg.text);
        atomic_store(&s_link.busy, false);
        return false;
    }
    return true;
}

bool voice_link_rejoin(const char *credential)
{
    if (!s_link.made || !atomic_load(&s_link.busy) || credential == NULL) {
        return false;
    }
    voice_msg_t msg = {.kind = VOICE_MSG_REJOIN,
                       .text = voice_core_copy(credential, strlen(credential)),
                       .len = strlen(credential)};
    if (msg.text == NULL || !enqueue(&msg)) {
        if (msg.text != NULL) {
            memset(msg.text, 0, msg.len);
        }
        heap_caps_free(msg.text);
        return false;
    }
    return true;
}

bool voice_link_leave(void)
{
    if (!s_link.made || !atomic_load(&s_link.busy)) {
        return false;
    }
    /* The flag is the request; the message only wakes the task sooner. */
    atomic_store(&s_link.leave_asked, true);
    voice_msg_t msg = {.kind = VOICE_MSG_LEAVE};
    (void)enqueue(&msg);
    return true;
}

bool voice_link_interrupt(void)
{
    if (!s_link.made || !atomic_load(&s_link.busy)) {
        return false;
    }
    /* As a leave: the flag is the request; the message only wakes the task sooner. */
    atomic_store(&s_link.interrupt_asked, true);
    voice_msg_t msg = {.kind = VOICE_MSG_INTERRUPT};
    (void)enqueue(&msg);
    return true;
}

bool voice_link_cancelling(void)
{
    /* The capture's own reading of the gate, chunk by chunk (voice_capture.c): one fact for the
     * canceller and for whoever makes room for it. */
    return voice_capture_full_duplex() && !turn_gate_mic_open(&s_turn, now_ms32());
}

bool voice_link_stalled(void)
{
    return voice_socket_stalled(); /* a LiveKit room says nothing of its own network */
}

bool voice_link_tool_result(const char *call_id, const char *text)
{
    if (!s_link.made || !atomic_load(&s_link.busy) || call_id == NULL) {
        return false;
    }
    /* The call's id, '\0', LIA's text: the wire writes it in its protocol's words. */
    const size_t id_len = strlen(call_id);
    const size_t text_len = text != NULL ? strlen(text) : 0;
    voice_msg_t msg = {.kind = VOICE_MSG_TOOL_RESULT, .len = id_len + 1 + text_len};
    msg.text = heap_caps_malloc(msg.len + 1, MALLOC_CAP_SPIRAM);
    if (msg.text == NULL) {
        return false;
    }
    memcpy(msg.text, call_id, id_len + 1);
    if (text_len > 0) {
        memcpy(msg.text + id_len + 1, text, text_len);
    }
    msg.text[msg.len] = '\0';
    if (!enqueue(&msg)) {
        heap_caps_free(msg.text);
        return false;
    }
    return true;
}

static void read_text(const char *kept, char *out, size_t out_size)
{
    if (out == NULL || out_size == 0) {
        return;
    }
    taskENTER_CRITICAL(&s_link.text_lock);
    strlcpy(out, kept, out_size);
    taskEXIT_CRITICAL(&s_link.text_lock);
}

void voice_link_conversation_id(char *out, size_t out_size)
{
    read_text(s_link.conversation, out, out_size);
}

void voice_link_how_it_ended(char *out, size_t out_size)
{
    read_text(s_link.how, out, out_size);
}

/* From any task. The codec library keeps the value and applies it again at each stream's opening
 * (it holds no lock: a change made in the very instant the renderer opens a stream, on its own
 * task, may be one step behind until the next change or the next stream). */
void voice_link_set_volume(int percent)
{
    esp_codec_dev_handle_t playback = s_link.media.audio.playback;
    if (playback == NULL) {
        return;
    }
    percent = percent < 0 ? 0 : percent > 100 ? 100 : percent;
    esp_codec_dev_set_out_mute(playback, percent == 0);
    const int range = VOICE_VOLUME_CODEC_MAX - VOICE_VOLUME_CODEC_MIN;
    esp_codec_dev_set_out_vol(playback, VOICE_VOLUME_CODEC_MIN + (range * percent + 50) / 100);
}

float voice_link_mic_level_dbfs(void)
{
    return voice_capture_level_dbfs();
}

float voice_link_voice_level_dbfs(void)
{
    return voice_speaker_level_dbfs();
}
