/*
 * voice_link - the WebSocket wires (design 2026-12-17): one provider's protocol (ws_protocol.h)
 * over a TLS WebSocket, the microphone read directly (voice_pump.h), the voice queued and played
 * (voice_player.h). One session at a time, whichever its protocol: the wires below differ only
 * by the protocol their join takes.
 *
 * The socket (voice_socket.h) tells whole messages, a copy of each posted to the link's task,
 * which reads it there: the protocol's state is the link task's alone. Every message carries the
 * session's generation: one of a session before is never read by this one.
 */
#include <stdio.h>
#include <string.h>

#include "constants.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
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
#include "voice_socket.h"
#include "voice_wire.h"

static const char *TAG = "wire_ws";

/* What waits for the speaker is asked for any message there may be: one never fits is one never
 * read. */
_Static_assert(VOICE_PLAY_RING_BYTES > VOICE_WS_FRAME_MAX, "the voice's queue takes any message");

/* What the socket tells, posted by its task (voice_socket_event_t, in its order); `value` is the
 * session's generation, `text` what came with it. */
enum {
    MSG_WS_OPEN = VOICE_MSG_WIRE + VOICE_SOCKET_OPEN,
    MSG_WS_FRAME = VOICE_MSG_WIRE + VOICE_SOCKET_MESSAGE,
    MSG_WS_CLOSED = VOICE_MSG_WIRE + VOICE_SOCKET_ENDED, /* a ws_end_t */
};

/* Where a connection is: its socket opening, open (the setup sent, not taken yet), ready, or
 * gone while the session waits for a fresh credential to resume (ws_close.h). */
typedef enum { PHASE_OPENING = 0, PHASE_OPEN, PHASE_READY, PHASE_WAITING } phase_t;

static struct {
    /* The link task's. */
    const voice_wire_t *wire;       /* the session's wire */
    const ws_protocol_t *protocol;  /* and its protocol */
    voice_socket_t *socket;
    uint32_t generation;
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
    /* The pump's; its sending and the socket's closing take this lock, so that a pump late to
     * stop never sends on a socket let go. */
    char *mic_frame;
    uint32_t mic_chunks; /* the session's, written for its socket */
    uint32_t mic_lost;   /* and those that found no place to wait in */
    SemaphoreHandle_t send_lock;
    bool made;
} s_ws;

static int64_t now_us(void)
{
    return esp_timer_get_time();
}

/* The socket's task: what it tells becomes a message of the link's, when there is room for it. A
 * message waits for the speaker too: a voice sent faster than it is heard stays with its provider
 * once the queue is full, where a piece with no room was lost. */
static bool told(uint32_t generation, voice_socket_event_t event, const char *bytes, size_t len)
{
    const voice_msg_t msg = {
        .kind = VOICE_MSG_WIRE + (int)event, .value = (int)generation, .wire = s_ws.wire};
    /* No message holds more of the voice than its own bytes. */
    const bool fits =
        event != VOICE_SOCKET_MESSAGE || voice_player_has_room(voice_core_unread() + len);
    return fits && voice_core_offer(&msg, bytes, len);
}

/* --- Sending ------------------------------------------------------------------------------- */

static bool send_frame(const ws_frame_t *frame)
{
    return s_ws.socket != NULL &&
           voice_socket_send(s_ws.socket, frame->at, frame->len, VOICE_WS_BACKLOG_BYTES);
}

/* The pump's task: a microphone chunk, written and queued. */
static void mic_chunk(const uint8_t *pcm, size_t bytes, void *ctx)
{
    (void)ctx;
    ws_frame_t frame = {.at = s_ws.mic_frame, .max = VOICE_WS_MIC_FRAME_MAX};
    xSemaphoreTake(s_ws.send_lock, portMAX_DELAY);
    if (s_ws.socket != NULL && s_ws.protocol->audio(pcm, bytes, &frame)) {
        s_ws.mic_chunks++;
        if (!voice_socket_send(s_ws.socket, frame.at, frame.len, VOICE_WS_MIC_BACKLOG_BYTES)) {
            s_ws.mic_lost++;
        }
    }
    xSemaphoreGive(s_ws.send_lock);
}

/* --- The session, on the link's task ------------------------------------------------------- */

/* The connection goes (the microphone first: nothing is sent on a closing socket); the voice
 * already queued keeps playing. */
static void drop_socket(void)
{
    voice_pump_stop();
    xSemaphoreTake(s_ws.send_lock, portMAX_DELAY);
    voice_socket_t *socket = s_ws.socket;
    s_ws.socket = NULL;
    xSemaphoreGive(s_ws.send_lock);
    if (socket != NULL) {
        voice_socket_close(socket);
    }
}

/* Whether a session is open to act on: once a frame closed it, the rest of that frame's events
 * are not (a lookup would go to LIA for a session gone). */
static bool open_session(void)
{
    return s_ws.socket != NULL;
}

/* The session ends; `how`: in words, for the log and LIA's books ("" when `why` says it all). */
static void close_session(voice_link_end_t why, const char *how)
{
    voice_player_stop(); /* first: a goodbye may take a while, and whoever pressed waits for silence */
    drop_socket();
    if (voice_turns_done(s_ws.turns, s_ws.turn)) {
        voice_core_turn(s_ws.turn); /* handed over: the door keeps its own copy until sent */
    }
    /* What the session held of the person (the mandate, the words, the voices) stays in none of
     * the buffers this wire keeps (the socket wipes its own); a pump late to stop writes its
     * frame under the send lock. */
    memset(s_ws.setup, 0, VOICE_WS_SEND_MAX);
    memset(s_ws.send, 0, VOICE_WS_SEND_MAX);
    memset(s_ws.reply, 0, VOICE_WS_SEND_MAX);
    memset(s_ws.args, 0, LIA_TOOL_ARGS_MAX);
    memset(s_ws.pcm, 0, VOICE_WS_FRAME_MAX);
    xSemaphoreTake(s_ws.send_lock, portMAX_DELAY);
    memset(s_ws.mic_frame, 0, VOICE_WS_MIC_FRAME_MAX);
    const unsigned chunks = s_ws.mic_chunks;
    const unsigned lost = s_ws.mic_lost;
    s_ws.mic_chunks = 0;
    s_ws.mic_lost = 0;
    xSemaphoreGive(s_ws.send_lock);
    memset(s_ws.state, 0, sizeof(*s_ws.state));
    memset(s_ws.turn, 0, sizeof(*s_ws.turn));
    voice_turns_reset(s_ws.turns);
    memset(s_ws.resumption, 0, sizeof(s_ws.resumption));
    s_ws.ready = false;
    s_ws.playing = false;
    s_ws.reconnecting = false;
    if (lost == 0) {
        voice_core_ended(why, how);
        return;
    }
    /* A network slower than the voice: the person was heard in pieces, or not at all. */
    char detail[LIA_END_DETAIL_MAX + 1];
    snprintf(detail, sizeof(detail), "%u of %u microphone chunks lost%s%s", lost, chunks,
             how[0] != '\0' ? ", " : "", how);
    voice_core_ended(why, detail);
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
        close_session(VOICE_LINK_END_CONNECTION_LOST, "the media did not start");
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
static ws_close_facts_t close_facts(bool upgrade_refused)
{
    return (ws_close_facts_t){
        .ready = s_ws.ready,
        .announced = s_ws.reconnecting && s_ws.phase == PHASE_READY,
        .reconnecting = s_ws.reconnecting,
        .resumable = s_ws.resumption[0] != '\0',
        .attempts = s_ws.attempts,
        .upgrade_refused = upgrade_refused,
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
    const ws_close_facts_t facts = close_facts(false);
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
    if (!s_ws.ready) { /* the setup was refused: it never opened */
        close_session(VOICE_LINK_END_REFUSED, code);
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
    s_ws.wire = wire;
    s_ws.protocol = protocol;
    s_ws.generation++;
    s_ws.socket = voice_socket_open(target, s_ws.generation, told);
    /* The socket keeps its own copy: the URL and subprotocol (a token in them) leave none. */
    memset(target, 0, sizeof(*target));
    heap_caps_free(target);
    return s_ws.socket != NULL;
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
        close_session(VOICE_LINK_END_RESUMPTION_FAILED, "no new connection");
        return;
    }
    s_ws.phase = PHASE_OPENING;
    s_ws.since_us = now_us();
}

/* A session under way: its socket, or the fresh credential it waits for. */
static bool connected(void)
{
    return s_ws.socket != NULL || s_ws.reconnecting;
}

static void leave(voice_link_end_t why)
{
    close_session(why, "");
}

/* The connection is gone: what the session does then is ws_close.h's to say. */
static void on_closed(const ws_end_t *end)
{
    char how[LIA_END_DETAIL_MAX + 1];
    ws_end_write(end, how, sizeof(how));
    const ws_close_facts_t facts = close_facts(end->http_status != 0);
    switch (ws_close_decide(end->close_code, &facts)) {
    case WS_CLOSE_WAIT:
        /* The end the provider announced: the session waits for its fresh credential, its voice
         * still playing. */
        drop_socket();
        s_ws.phase = PHASE_WAITING;
        break;
    case WS_CLOSE_RECONNECT:
        ESP_LOGW(TAG, "%s: the session resumes (attempt %u)", how, (unsigned)(s_ws.attempts + 1));
        drop_socket();
        s_ws.phase = PHASE_WAITING;
        ask_reconnection(0);
        break;
    case WS_CLOSE_END_AGENT:
        close_session(VOICE_LINK_END_AGENT, how);
        break;
    case WS_CLOSE_END_REFUSED:
        close_session(VOICE_LINK_END_REFUSED, how);
        break;
    case WS_CLOSE_END_RESUMPTION_FAILED:
        close_session(VOICE_LINK_END_RESUMPTION_FAILED, how);
        break;
    default:
        close_session(VOICE_LINK_END_CONNECTION_LOST, how);
        break;
    }
}

static void handle(voice_msg_t *msg)
{
    if (s_ws.socket == NULL || (uint32_t)msg->value != s_ws.generation) {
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
            close_session(VOICE_LINK_END_CONNECTION_LOST, "the setup found no memory");
        }
        break;
    }
    case MSG_WS_FRAME:
        s_ws.protocol->read(s_ws.state, msg->text, msg->len, &SINK);
        break;
    case MSG_WS_CLOSED: {
        ws_end_t end;
        memcpy(&end, msg->text, sizeof(end));
        on_closed(&end);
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
        close_session(VOICE_LINK_END_RESUMPTION_FAILED, "no fresh connection in time");
    } else if (s_ws.phase == PHASE_OPENING && waited_ms > VOICE_WS_OPEN_GIVE_UP_MS) {
        close_session(lost, "no connection in time");
    } else if (s_ws.phase == PHASE_OPEN && waited_ms > VOICE_AGENT_WAIT_MS) {
        close_session(lost, "the setup was not taken in time");
    } else if (s_ws.phase == PHASE_READY && !s_ws.reconnecting && !voice_pump_running()) {
        close_session(VOICE_LINK_END_CONNECTION_LOST, "the microphone stopped");
    }
}

static esp_err_t init(const voice_media_t *media)
{
    if (s_ws.made) {
        return ESP_OK; /* one socket's buffers for every WebSocket wire */
    }
    const esp_err_t player = voice_player_init(media->render);
    const esp_err_t pump = player == ESP_OK ? voice_pump_init(media->source) : player;
    const esp_err_t socket = pump == ESP_OK ? voice_socket_init() : pump;
    if (socket != ESP_OK) {
        return socket;
    }
    s_ws.state = heap_caps_calloc(1, sizeof(*s_ws.state), MALLOC_CAP_SPIRAM);
    s_ws.turns = heap_caps_calloc(1, sizeof(*s_ws.turns), MALLOC_CAP_SPIRAM);
    s_ws.turn = heap_caps_calloc(1, sizeof(*s_ws.turn), MALLOC_CAP_SPIRAM);
    s_ws.setup = heap_caps_calloc(1, VOICE_WS_SEND_MAX, MALLOC_CAP_SPIRAM);
    s_ws.send = heap_caps_calloc(1, VOICE_WS_SEND_MAX, MALLOC_CAP_SPIRAM);
    s_ws.reply = heap_caps_calloc(1, VOICE_WS_SEND_MAX, MALLOC_CAP_SPIRAM);
    s_ws.args = heap_caps_calloc(1, LIA_TOOL_ARGS_MAX, MALLOC_CAP_SPIRAM);
    s_ws.pcm = heap_caps_calloc(1, VOICE_WS_FRAME_MAX, MALLOC_CAP_SPIRAM);
    s_ws.mic_frame = heap_caps_calloc(1, VOICE_WS_MIC_FRAME_MAX, MALLOC_CAP_SPIRAM);
    s_ws.send_lock = xSemaphoreCreateMutex();
    if (s_ws.state == NULL || s_ws.turns == NULL || s_ws.turn == NULL || s_ws.setup == NULL ||
        s_ws.send == NULL || s_ws.reply == NULL || s_ws.args == NULL || s_ws.pcm == NULL ||
        s_ws.mic_frame == NULL || s_ws.send_lock == NULL) {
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
