/*
 * voice_link - the WebSocket wires (design 2026-12-17): one provider's protocol (ws_protocol.h)
 * over a TLS WebSocket, the microphone read directly (voice_pump.h), the voice queued and played
 * (voice_player.h). One session at a time, whichever its protocol: the wires below differ only
 * by the protocol their join takes.
 *
 * The socket's task only gathers a frame's pieces and posts the whole frame (a copy) to the
 * link's task, which reads it there: the protocol's state is the link task's alone. Every message
 * carries the session's generation: a frame of a session before is never read by this one.
 */
#include <stdatomic.h>
#include <string.h>

#include "constants.h"
#include "esp_crt_bundle.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_websocket_client.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "voice_link/base64.h"
#include "voice_link/elevenlabs_protocol.h"
#include "voice_link/gemini_protocol.h"
#include "voice_link/realtime_protocol.h"
#include "voice_link/voice_turns.h"
#include "voice_link/wire_names.h"
#include "voice_link/ws_close.h"
#include "voice_link/ws_protocol.h"
#include "voice_player.h"
#include "voice_pump.h"
#include "voice_wire.h"

static const char *TAG = "wire_ws";

/* The socket's own messages, posted by its task; `value` is the session's generation. */
enum {
    MSG_WS_OPEN = VOICE_MSG_WIRE,
    MSG_WS_FRAME,  /* text: the whole frame */
    MSG_WS_CLOSED, /* len: the close code the provider sent (0: none, or the connection lost) */
};

/** The WebSocket opcodes a message is read from: a continuation, text, binary (Gemini's). */
#define OP_CONTINUATION 0x0
#define OP_TEXT 0x1
#define OP_BINARY 0x2

/* Where a connection is: its socket opening, open (the setup sent, not taken yet), ready, or
 * gone while the session waits for a fresh credential to resume (ws_close.h). */
typedef enum { PHASE_OPENING = 0, PHASE_OPEN, PHASE_READY, PHASE_WAITING } phase_t;

static struct {
    /* The link task's. */
    const voice_wire_t *wire;       /* the session's wire */
    const ws_protocol_t *protocol;  /* and its protocol */
    esp_websocket_client_handle_t client;
    ws_state_t *state;
    voice_turns_t *turns;
    transcript_turn_t *turn;
    char *setup;     /* the provider's setup, the session's copy (wiped at the end) */
    char *send;      /* what the link task sends */
    char *reply;     /* what a frame read answers with */
    char *args;      /* a call's arguments, terminated */
    uint8_t *pcm;    /* a piece of the voice, decoded */
    uint32_t output_rate;
    int64_t since_us;
    phase_t phase;
    bool ready;      /* the session was ready once: its voice and microphone started */
    bool playing;    /* the voice's stream is open (kept across a reconnection) */
    bool reconnecting;          /* a fresh credential is asked, or its connection is opening */
    int64_t reconnect_until_us; /* and no longer than this */
    uint32_t attempts;          /* reconnections since the last connection ready */
    char resumption[VOICE_WS_HANDLE_MAX]; /* the session's last resumable handle */
    /* Shared with the socket's task (set before it starts). */
    atomic_uint generation;
    atomic_int handshake_status; /* the HTTP status of a refused upgrade, 0 otherwise */
    /* The socket's task's: one message gathered from its frames and their pieces. */
    char *frame;
    size_t frame_len;
    bool frame_too_long;
    /* The pump's; its sending and the socket's destruction take this lock, so that a pump late to
     * stop never sends on a client destroyed. */
    char *mic_frame;
    SemaphoreHandle_t send_lock;
    bool made;
} s_ws;

static int64_t now_us(void)
{
    return esp_timer_get_time();
}

/* --- The socket's task: gather, copy, post ------------------------------------------------- */

static void post(int kind, uint32_t generation, char *text, size_t len)
{
    voice_msg_t msg = {.kind = kind, .value = (int)generation, .text = text, .len = len};
    msg.wire = s_ws.wire;
    voice_core_post(&msg);
}

static void gather(const esp_websocket_event_data_t *e, uint32_t generation)
{
    if (e->op_code != OP_CONTINUATION && e->op_code != OP_TEXT && e->op_code != OP_BINARY) {
        return; /* a ping, a pong, a close: the client's own */
    }
    if (e->op_code != OP_CONTINUATION && e->payload_offset == 0) {
        s_ws.frame_len = 0; /* a new message */
        s_ws.frame_too_long = false;
    }
    if (e->data_len > 0 && !s_ws.frame_too_long) {
        if (s_ws.frame_len + (size_t)e->data_len > VOICE_WS_FRAME_MAX) {
            s_ws.frame_too_long = true;
        } else {
            memcpy(s_ws.frame + s_ws.frame_len, e->data_ptr, (size_t)e->data_len);
            s_ws.frame_len += (size_t)e->data_len;
        }
    }
    const bool piece_ends_frame = e->payload_offset + e->data_len >= e->payload_len;
    if (!piece_ends_frame || !e->fin) {
        return;
    }
    if (s_ws.frame_too_long) {
        ESP_LOGW(TAG, "a message longer than %d bytes was dropped", VOICE_WS_FRAME_MAX);
    } else if (s_ws.frame_len > 0) {
        char *copy = voice_core_copy(s_ws.frame, s_ws.frame_len);
        if (copy != NULL) {
            post(MSG_WS_FRAME, generation, copy, s_ws.frame_len);
        }
    }
    s_ws.frame_len = 0;
}

static void on_ws_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)base;
    const uint32_t generation = (uint32_t)(uintptr_t)arg;
    const esp_websocket_event_data_t *e = data;
    switch (id) {
    case WEBSOCKET_EVENT_CONNECTED:
        post(MSG_WS_OPEN, generation, NULL, 0);
        break;
    case WEBSOCKET_EVENT_DATA:
        gather(e, generation);
        break;
    case WEBSOCKET_EVENT_ERROR:
        /* A refused upgrade (a spent or refused credential): its status, a fact. */
        if (e != NULL && e->error_handle.esp_ws_handshake_status_code != 0) {
            atomic_store(&s_ws.handshake_status, e->error_handle.esp_ws_handshake_status_code);
        }
        break;
    case WEBSOCKET_EVENT_DISCONNECTED:
        post(MSG_WS_CLOSED, generation, NULL, 0);
        break;
    case WEBSOCKET_EVENT_CLOSED:
        post(MSG_WS_CLOSED, generation, NULL, e != NULL ? (size_t)e->close_status_code : 0);
        break;
    default:
        break;
    }
}

/* --- Sending ------------------------------------------------------------------------------- */

static bool send_frame(const ws_frame_t *frame)
{
    if (s_ws.client == NULL || !esp_websocket_client_is_connected(s_ws.client)) {
        return false;
    }
    return esp_websocket_client_send_text(s_ws.client, frame->at, (int)frame->len,
                                          pdMS_TO_TICKS(VOICE_WS_SEND_WAIT_MS)) ==
           (int)frame->len;
}

/* The pump's task: a microphone chunk, written and sent. */
static void mic_chunk(const uint8_t *pcm, size_t bytes, void *ctx)
{
    (void)ctx;
    ws_frame_t frame = {.at = s_ws.mic_frame, .max = VOICE_WS_MIC_FRAME_MAX};
    xSemaphoreTake(s_ws.send_lock, portMAX_DELAY);
    if (s_ws.protocol->audio(pcm, bytes, &frame) && !send_frame(&frame)) {
        ESP_LOGD(TAG, "a microphone chunk did not leave");
    }
    xSemaphoreGive(s_ws.send_lock);
}

/* --- The session, on the link's task ------------------------------------------------------- */

/* The connection goes (the microphone first: nothing is sent on a closing socket); the voice
 * already queued keeps playing. */
static void drop_socket(void)
{
    voice_pump_stop();
    if (s_ws.client != NULL) {
        if (esp_websocket_client_is_connected(s_ws.client)) {
            /* The close handshake: a vendor states its bill once it is done (ElevenLabs). */
            esp_websocket_client_close(s_ws.client, pdMS_TO_TICKS(VOICE_WS_CLOSE_WAIT_MS));
        }
        xSemaphoreTake(s_ws.send_lock, portMAX_DELAY); /* no chunk leaves meanwhile */
        esp_websocket_client_destroy(s_ws.client);
        s_ws.client = NULL;
        xSemaphoreGive(s_ws.send_lock);
    }
}

/* Whether a session is open to act on: once a frame closed it, the rest of that frame's events
 * are not (a lookup would go to LIA for a session gone). */
static bool open_session(void)
{
    return s_ws.client != NULL;
}

static void close_session(voice_link_end_t why)
{
    drop_socket();
    voice_player_stop();
    if (voice_turns_done(s_ws.turns, s_ws.turn)) {
        voice_core_turn(s_ws.turn); /* handed over: the door keeps its own copy until sent */
    }
    /* What the session held of the person (the mandate, the words, the voices) stays in none of
     * the buffers this wire keeps: the socket's task is gone by now, and a pump late to stop
     * writes its frame under the send lock. */
    memset(s_ws.setup, 0, VOICE_WS_SEND_MAX);
    memset(s_ws.send, 0, VOICE_WS_SEND_MAX);
    memset(s_ws.reply, 0, VOICE_WS_SEND_MAX);
    memset(s_ws.args, 0, LIA_TOOL_ARGS_MAX);
    memset(s_ws.frame, 0, VOICE_WS_FRAME_MAX);
    memset(s_ws.pcm, 0, VOICE_WS_FRAME_MAX);
    xSemaphoreTake(s_ws.send_lock, portMAX_DELAY);
    memset(s_ws.mic_frame, 0, VOICE_WS_MIC_FRAME_MAX);
    xSemaphoreGive(s_ws.send_lock);
    memset(s_ws.state, 0, sizeof(*s_ws.state));
    memset(s_ws.turn, 0, sizeof(*s_ws.turn));
    voice_turns_reset(s_ws.turns);
    memset(s_ws.resumption, 0, sizeof(s_ws.resumption));
    s_ws.ready = false;
    s_ws.playing = false;
    s_ws.reconnecting = false;
    voice_core_ended(why);
}

/* --- What a frame says ----------------------------------------------------------------------- */

/* The setup is taken: the voice and the microphone start (a resumed session keeps its voice). */
static void on_ready(void *ctx)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    if (!s_ws.playing) {
        s_ws.playing = voice_player_start(s_ws.output_rate);
    }
    const bool listening = voice_pump_start(s_ws.protocol->input_rate, mic_chunk, NULL);
    if (!s_ws.playing || !listening) {
        ESP_LOGW(TAG, "the media did not start (voice %d, microphone %d)", s_ws.playing,
                 listening);
        close_session(VOICE_LINK_END_CONNECTION_LOST);
        return;
    }
    if (s_ws.reconnecting) {
        ESP_LOGI(TAG, "the session resumed on a new connection (attempt %u)",
                 (unsigned)s_ws.attempts);
    }
    s_ws.ready = true;
    s_ws.reconnecting = false;
    s_ws.attempts = 0; /* the bound counts again from a connection ready */
    s_ws.phase = PHASE_READY;
    voice_core_state(VOICE_LINK_READY);
}

static void on_reply(void *ctx, const ws_frame_t *frame)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    if (!send_frame(frame)) {
        ESP_LOGW(TAG, "a frame the protocol answers with did not leave");
    }
}

static void on_audio(void *ctx, const char *b64, size_t len)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    size_t bytes = 0;
    if (base64_decode(b64, len, s_ws.pcm, VOICE_WS_FRAME_MAX, &bytes)) {
        voice_player_push(s_ws.pcm, bytes & ~(size_t)1); /* whole 16-bit samples */
    } else {
        ESP_LOGW(TAG, "a piece of the voice was not base64");
    }
}

static void on_heard(void *ctx, bool voice, const char *text, bool fragment)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    voice_turns_heard(s_ws.turns, voice, text, fragment);
    voice_core_words(strlen(text));
}

static void on_turn_done(void *ctx)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    if (voice_turns_done(s_ws.turns, s_ws.turn)) {
        voice_core_turn(s_ws.turn);
    }
}

static void on_interrupted(void *ctx)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    voice_player_flush(); /* the provider cut its answer: what is queued of it goes */
}

static void on_tool_call(void *ctx, const char *call_id, const char *name, const char *args,
                         size_t args_len)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    if (args_len >= LIA_TOOL_ARGS_MAX) {
        args = "{}";
        args_len = 2; /* too long to forward: the door answers what is missing */
    }
    memcpy(s_ws.args, args, args_len);
    s_ws.args[args_len] = '\0';
    const voice_tool_call_t call = {.call_id = call_id, .name = name, .args_json = s_ws.args};
    voice_core_tool_call(&call);
}

static void on_conversation(void *ctx, const char *id)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    voice_core_conversation(id);
}

static void on_output_rate(void *ctx, uint32_t rate)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    s_ws.output_rate = rate;
    if (s_ws.playing) {
        s_ws.playing = voice_player_start(rate);
    }
}

/* What the session is when a connection closes, or a new one is asked (ws_close.h). */
static ws_close_facts_t close_facts(void)
{
    return (ws_close_facts_t){
        .ready = s_ws.ready,
        .announced = s_ws.reconnecting && s_ws.phase == PHASE_READY,
        .reconnecting = s_ws.reconnecting,
        .resumable = s_ws.resumption[0] != '\0',
        .attempts = s_ws.attempts,
        .upgrade_refused = atomic_load(&s_ws.handshake_status) != 0,
    };
}

/* A reconnection is under way, counted, and waited for `within_ms` and VOICE_WS_RECONNECT_WAIT_MS
 * more at most. */
static void count_reconnection(uint32_t within_ms)
{
    s_ws.reconnecting = true;
    s_ws.attempts++;
    s_ws.reconnect_until_us = now_us() + ((int64_t)within_ms + VOICE_WS_RECONNECT_WAIT_MS) * 1000;
}

/* The session goes on over a new connection: LIA is asked a fresh credential (the browser's
 * /credential); it comes back through rejoin. */
static void ask_reconnection(uint32_t within_ms)
{
    count_reconnection(within_ms);
    voice_core_reconnect();
}

/* The provider closes this connection soon: a session it can resume asks its fresh credential
 * now, the connection still open; one it cannot ends with it. */
static void on_go_away(void *ctx, uint32_t time_left_ms)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    const ws_close_facts_t facts = close_facts();
    const bool resumes = !s_ws.reconnecting && ws_may_reconnect(&facts);
    ESP_LOGW(TAG, "the provider closes the connection in %u ms (%s)", (unsigned)time_left_ms,
             resumes ? "a fresh credential is asked" : "not resumed");
    if (resumes) {
        ask_reconnection(time_left_ms);
    }
}

static void on_resumption(void *ctx, const char *handle)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    strlcpy(s_ws.resumption, handle, sizeof(s_ws.resumption));
}

static void on_usage(void *ctx, const ws_usage_t *usage)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    voice_core_usage(usage);
}

static void on_error(void *ctx, const char *code)
{
    (void)ctx;
    if (!open_session()) {
        return;
    }
    ESP_LOGW(TAG, "the provider's error: %s", code);
    if (!s_ws.ready) {
        close_session(VOICE_LINK_END_REFUSED); /* the setup was refused: it never opened */
    }
}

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
    .go_away = on_go_away,
    .resumption = on_resumption,
    .usage = on_usage,
    .error = on_error,
};

/* --- The wire's operations ------------------------------------------------------------------ */

static bool open_socket(const char *credential, const voice_wire_t *wire,
                        const ws_protocol_t *protocol)
{
    ws_target_t *target = heap_caps_calloc(1, sizeof(*target), MALLOC_CAP_SPIRAM);
    if (target == NULL || !protocol->target(credential, s_ws.state, target)) {
        heap_caps_free(target);
        ESP_LOGW(TAG, "the %s credential or setup is not one this device can open", wire->name);
        return false;
    }
    const uint32_t generation = atomic_fetch_add(&s_ws.generation, 1) + 1;
    atomic_store(&s_ws.handshake_status, 0);
    s_ws.wire = wire;
    s_ws.protocol = protocol;
    s_ws.frame_len = 0;
    const esp_websocket_client_config_t config = {
        .uri = target->url,
        .subprotocol = target->subprotocol[0] != '\0' ? target->subprotocol : NULL,
        .crt_bundle_attach = esp_crt_bundle_attach,
        .disable_auto_reconnect = true,
        .buffer_size = VOICE_WS_BUFFER_BYTES,
        .task_name = "voice_ws",
        .task_stack = VOICE_WS_TASK_STACK_BYTES,
        .task_prio = VOICE_WS_TASK_PRIORITY,
        .task_core_id_set = true,
        .task_core_id = VOICE_WS_TASK_CORE,
        .network_timeout_ms = VOICE_WS_NETWORK_TIMEOUT_MS,
    };
    s_ws.client = esp_websocket_client_init(&config);
    /* The client keeps its own copies: the URL and subprotocol (a token in them) leave none. */
    memset(target, 0, sizeof(*target));
    heap_caps_free(target);
    if (s_ws.client == NULL) {
        return false;
    }
    if (esp_websocket_register_events(s_ws.client, WEBSOCKET_EVENT_ANY, on_ws_event,
                                      (void *)(uintptr_t)generation) != ESP_OK ||
        esp_websocket_client_start(s_ws.client) != ESP_OK) {
        esp_websocket_client_destroy(s_ws.client);
        s_ws.client = NULL;
        return false;
    }
    return true;
}

static bool join(const voice_wire_t *wire, const ws_protocol_t *protocol, const char *credential,
                 const char *setup, size_t setup_len)
{
    if (setup == NULL || setup_len == 0 || setup_len >= VOICE_WS_SEND_MAX) {
        ESP_LOGW(TAG, "the %s setup is missing or too long (%u bytes)", wire->name,
                 (unsigned)setup_len);
        return false;
    }
    memcpy(s_ws.setup, setup, setup_len);
    s_ws.setup[setup_len] = '\0';
    memset(s_ws.state, 0, sizeof(*s_ws.state));
    s_ws.state->setup = s_ws.setup;
    s_ws.state->setup_len = setup_len;
    s_ws.state->reply = s_ws.reply;
    s_ws.state->reply_max = VOICE_WS_SEND_MAX;
    voice_turns_reset(s_ws.turns);
    s_ws.output_rate = protocol->output_rate;
    s_ws.ready = false;
    s_ws.playing = false;
    s_ws.reconnecting = false;
    s_ws.attempts = 0;
    s_ws.resumption[0] = '\0';
    if (!open_socket(credential, wire, protocol)) {
        memset(s_ws.setup, 0, setup_len + 1);
        return false;
    }
    s_ws.phase = PHASE_OPENING;
    s_ws.since_us = now_us();
    voice_core_state(VOICE_LINK_JOINING);
    return true;
}

/* A fresh credential for the session under way: asked after a connection's end (a goAway, a
 * close), or given unasked with an extension — the connection's own expires at the cap it was
 * minted for, and Gemini closes it then, so the page reconnects at once too. Either way the
 * session goes on over a new connection, resumed with its handle once open (the protocol's
 * per-connection state starts again; its setup is the same). */
static void rejoin(const char *credential, size_t credential_len)
{
    (void)credential_len;
    if (!s_ws.ready) {
        return; /* the session ended meanwhile, or never opened: nothing goes on */
    }
    if (!s_ws.reconnecting) {
        count_reconnection(0); /* an extension's: bounded like any other */
        ESP_LOGI(TAG, "a fresh credential came with an extension: the connection is renewed");
    }
    drop_socket();
    s_ws.state->setup_sent = false;
    s_ws.state->ready = false;
    s_ws.state->responding = false;
    memset(s_ws.state->calls, 0, sizeof(s_ws.state->calls));
    if (!open_socket(credential, s_ws.wire, s_ws.protocol)) {
        close_session(VOICE_LINK_END_RESUMPTION_FAILED);
        return;
    }
    s_ws.phase = PHASE_OPENING;
    s_ws.since_us = now_us();
}

/* A session under way: its socket, or the fresh credential it waits for. */
static bool connected(void)
{
    return s_ws.client != NULL || s_ws.reconnecting;
}

static void leave(voice_link_end_t why)
{
    close_session(why);
}

static void handle(voice_msg_t *msg)
{
    if (s_ws.client == NULL || (uint32_t)msg->value != atomic_load(&s_ws.generation)) {
        return; /* a frame of a session before, or after its end */
    }
    switch (msg->kind) {
    case MSG_WS_OPEN: {
        if (!s_ws.ready) {
            voice_core_state(VOICE_LINK_CONNECTED); /* a resumed session stays ready */
        }
        s_ws.phase = PHASE_OPEN;
        s_ws.since_us = now_us();
        /* The resumption handle once a session resumes; "" on its first connection. */
        ws_frame_t opening = {.at = s_ws.send, .max = VOICE_WS_SEND_MAX};
        if (s_ws.protocol->opening(s_ws.state, s_ws.resumption, &opening) &&
            !send_frame(&opening)) {
            ESP_LOGW(TAG, "the opening frame did not leave");
            close_session(VOICE_LINK_END_CONNECTION_LOST);
        }
        break;
    }
    case MSG_WS_FRAME:
        if (msg->text != NULL) {
            s_ws.protocol->read(s_ws.state, msg->text, msg->len, &SINK);
        }
        break;
    case MSG_WS_CLOSED: {
        const int status = atomic_load(&s_ws.handshake_status);
        ESP_LOGI(TAG, "the socket closed (code %u%s%d)", (unsigned)msg->len,
                 status != 0 ? ", upgrade refused " : "", status);
        const ws_close_facts_t facts = close_facts();
        switch (ws_close_decide((uint32_t)msg->len, &facts)) {
        case WS_CLOSE_WAIT:
            /* The end the provider announced: the session waits for its fresh credential, its
             * voice still playing. */
            drop_socket();
            s_ws.phase = PHASE_WAITING;
            break;
        case WS_CLOSE_RECONNECT:
            ESP_LOGW(TAG, "the connection was lost: the session resumes (attempt %u)",
                     (unsigned)(s_ws.attempts + 1));
            drop_socket();
            s_ws.phase = PHASE_WAITING;
            ask_reconnection(0);
            break;
        case WS_CLOSE_END_AGENT:
            close_session(VOICE_LINK_END_AGENT);
            break;
        case WS_CLOSE_END_REFUSED:
            close_session(VOICE_LINK_END_REFUSED);
            break;
        case WS_CLOSE_END_RESUMPTION_FAILED:
            close_session(VOICE_LINK_END_RESUMPTION_FAILED);
            break;
        default:
            close_session(VOICE_LINK_END_CONNECTION_LOST);
            break;
        }
        break;
    }
    default:
        break;
    }
}

static void tool_result(const char *call_id, const char *text)
{
    ws_frame_t frame = {.at = s_ws.send, .max = VOICE_WS_SEND_MAX};
    if (!s_ws.protocol->tool_result(s_ws.state, call_id, text, &frame) || !send_frame(&frame)) {
        ESP_LOGW(TAG, "a lookup's answer could not reach the provider");
    }
}

/* The person cut the voice short: what is queued of it goes at once (the gate silences the
 * rest), and the provider is told where its protocol says how. */
static bool interrupt(void)
{
    voice_player_flush();
    ws_frame_t frame = {.at = s_ws.send, .max = VOICE_WS_SEND_MAX};
    return s_ws.protocol->interrupt(s_ws.state, &frame) && send_frame(&frame);
}

static void tick(void)
{
    const int64_t now = now_us();
    const int64_t waited_ms = (now - s_ws.since_us) / 1000;
    /* A connection that does not come while the session reconnects: what was lost could not be
     * resumed (ws_close.h). */
    const voice_link_end_t lost =
        s_ws.reconnecting ? VOICE_LINK_END_RESUMPTION_FAILED : VOICE_LINK_END_CONNECTION_LOST;
    if (s_ws.reconnecting && now > s_ws.reconnect_until_us) {
        ESP_LOGW(TAG, "no fresh connection in time: the session ends");
        close_session(VOICE_LINK_END_RESUMPTION_FAILED);
    } else if (s_ws.phase == PHASE_OPENING && waited_ms > VOICE_CONNECT_WAIT_MS) {
        ESP_LOGW(TAG, "the socket did not open after %d ms", (int)waited_ms);
        close_session(lost);
    } else if (s_ws.phase == PHASE_OPEN && waited_ms > VOICE_AGENT_WAIT_MS) {
        ESP_LOGW(TAG, "the provider did not take the setup after %d ms", (int)waited_ms);
        close_session(lost);
    } else if (s_ws.phase == PHASE_READY && !s_ws.reconnecting && !voice_pump_running()) {
        ESP_LOGW(TAG, "the microphone stopped: the session cannot go on");
        close_session(VOICE_LINK_END_CONNECTION_LOST);
    }
}

static esp_err_t init(const voice_media_t *media)
{
    if (s_ws.made) {
        return ESP_OK; /* one socket's buffers for every WebSocket wire */
    }
    const esp_err_t player = voice_player_init(media->render);
    const esp_err_t pump = player == ESP_OK ? voice_pump_init(media->source) : player;
    if (pump != ESP_OK) {
        return pump;
    }
    s_ws.state = heap_caps_calloc(1, sizeof(*s_ws.state), MALLOC_CAP_SPIRAM);
    s_ws.turns = heap_caps_calloc(1, sizeof(*s_ws.turns), MALLOC_CAP_SPIRAM);
    s_ws.turn = heap_caps_calloc(1, sizeof(*s_ws.turn), MALLOC_CAP_SPIRAM);
    s_ws.setup = heap_caps_calloc(1, VOICE_WS_SEND_MAX, MALLOC_CAP_SPIRAM);
    s_ws.send = heap_caps_calloc(1, VOICE_WS_SEND_MAX, MALLOC_CAP_SPIRAM);
    s_ws.reply = heap_caps_calloc(1, VOICE_WS_SEND_MAX, MALLOC_CAP_SPIRAM);
    s_ws.args = heap_caps_calloc(1, LIA_TOOL_ARGS_MAX, MALLOC_CAP_SPIRAM);
    s_ws.pcm = heap_caps_calloc(1, VOICE_WS_FRAME_MAX, MALLOC_CAP_SPIRAM);
    s_ws.frame = heap_caps_calloc(1, VOICE_WS_FRAME_MAX, MALLOC_CAP_SPIRAM);
    s_ws.mic_frame = heap_caps_calloc(1, VOICE_WS_MIC_FRAME_MAX, MALLOC_CAP_SPIRAM);
    s_ws.send_lock = xSemaphoreCreateMutex();
    if (s_ws.state == NULL || s_ws.turns == NULL || s_ws.turn == NULL || s_ws.setup == NULL ||
        s_ws.send == NULL || s_ws.reply == NULL || s_ws.args == NULL || s_ws.pcm == NULL ||
        s_ws.frame == NULL || s_ws.mic_frame == NULL || s_ws.send_lock == NULL) {
        return ESP_ERR_NO_MEM;
    }
    s_ws.made = true;
    return ESP_OK;
}

/* --- The wires: one per protocol, the same socket ------------------------------------------- */

static bool join_realtime(const char *credential, size_t credential_len, const char *setup,
                          size_t setup_len)
{
    (void)credential_len;
    return join(&VOICE_WIRE_FISH_REALTIME, &WS_PROTOCOL_REALTIME, credential, setup, setup_len);
}

static bool join_gemini(const char *credential, size_t credential_len, const char *setup,
                        size_t setup_len)
{
    (void)credential_len;
    return join(&VOICE_WIRE_GEMINI, &WS_PROTOCOL_GEMINI, credential, setup, setup_len);
}

const voice_wire_t VOICE_WIRE_GEMINI = {
    .name = VOICE_WIRE_NAME_GEMINI,
    .init = init,
    .join = join_gemini,
    .rejoin = rejoin,
    .connected = connected,
    .leave = leave,
    .handle = handle,
    .tool_result = tool_result,
    .interrupt = interrupt,
    .tick = tick,
};

static bool join_elevenlabs(const char *credential, size_t credential_len, const char *setup,
                            size_t setup_len)
{
    (void)credential_len;
    return join(&VOICE_WIRE_ELEVENLABS, &WS_PROTOCOL_ELEVENLABS, credential, setup, setup_len);
}

const voice_wire_t VOICE_WIRE_ELEVENLABS = {
    .name = VOICE_WIRE_NAME_ELEVENLABS,
    .init = init,
    .join = join_elevenlabs,
    .rejoin = NULL, /* no resumption on this wire */
    .connected = connected,
    .leave = leave,
    .handle = handle,
    .tool_result = tool_result,
    .interrupt = interrupt,
    .tick = tick,
};

const voice_wire_t VOICE_WIRE_FISH_REALTIME = {
    .name = VOICE_WIRE_NAME_FISH_REALTIME,
    .init = init,
    .join = join_realtime,
    .rejoin = NULL, /* no resumption on this wire */
    .connected = connected,
    .leave = leave,
    .handle = handle,
    .tool_result = tool_result,
    .interrupt = interrupt,
    .tick = tick,
};
