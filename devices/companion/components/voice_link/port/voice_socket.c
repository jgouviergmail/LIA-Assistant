/* voice_link - one WebSocket to a provider, carried by a task of its own (see voice_socket.h). */
#include "voice_socket.h"

#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/tcp.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>

#include "constants.h"
#include "esp_crt_bundle.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_tls.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "mbedtls/sha1.h"
#include "voice_link/base64.h"
#include "voice_link/ws_framing.h"

static const char *TAG = "voice_socket";

/* What an upgrade is checked with (RFC 6455 § 4.1, 4.2.2): 16 random bytes, answered by the SHA-1
 * of their base64 and of this text. */
#define ACCEPT_GUID "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
#define KEY_BYTES 16
#define SHA1_BYTES 20
#define BASE64_ROOM(bytes) (((bytes) + 2) / 3 * 4 + 1)
/** The sockets that may wait for the task: it carries one at a time, and is done at once with one
 *  its owner closed meanwhile. */
#define ASKED_MAX 4
#define NEVER INT64_MAX

_Static_assert(VOICE_WS_PIECE_BYTES <= CONFIG_MBEDTLS_SSL_OUT_CONTENT_LEN,
               "a piece is one TLS record: one the network did not take is given again as it was");
_Static_assert(VOICE_WS_OPENING_MAX <= VOICE_WS_FRAME_MAX, "the upgrade is read where frames are");

/* A frame whole, its payload masked: ready to leave. */
typedef struct {
    size_t len;
    uint8_t bytes[];
} frame_t;

struct voice_socket {
    atomic_int holders;     /* its owner and the task: the last to let go frees it */
    atomic_bool closing;    /* its owner is done with it: nothing more is told */
    atomic_bool open;       /* the provider took the upgrade */
    atomic_size_t waiting;  /* the bytes of the frames that wait to leave */
    QueueHandle_t leaving;  /* frame_t *, in their order */
    SemaphoreHandle_t over; /* given once the connection is gone */
    uint32_t id;
    voice_socket_tell_t tell;
    ws_target_t target;
    ws_address_t to; /* its path is the target's */
};

/* The task's: the connection it carries. Its two buffers are made once. */
static struct {
    QueueHandle_t asked; /* voice_socket_t *: the sockets to carry, in their order */
    char *message;       /* the message being gathered (VOICE_WS_FRAME_MAX) */
    char *in;            /* the bytes received (VOICE_WS_PIECE_BYTES) */
    size_t in_len;
    size_t in_at; /* ... read up to there */
    int fd;
    esp_tls_t *tls;       /* once made, it owns `fd` */
    int64_t open_until_ms;
    bool over; /* `end` says how */
    ws_end_t end;
    ws_reader_t reader;
    bool untold;                 /* `event` was read, and its owner had no room for it yet */
    voice_socket_event_t event;
    frame_t *frame; /* the one leaving */
    size_t sent;    /* ... of it */
    int64_t left_ms;     /* when something last left, or nothing waited to */
    int64_t received_ms; /* when something last came, or could not be told */
    int64_t longest_wait_ms; /* to leave */
    uint32_t bytes_in;
    uint32_t bytes_out;
} s_line = {.fd = -1};

static atomic_bool s_stalled; /* voice_socket_stalled */

static int64_t now_ms(void)
{
    return esp_timer_get_time() / 1000;
}

/* --- The frames that wait to leave ------------------------------------------------------------ */

static frame_t *make_frame(uint8_t opcode, const char *payload, size_t len)
{
    frame_t *frame = heap_caps_malloc(sizeof(*frame) + WS_HEAD_MAX + len, MALLOC_CAP_SPIRAM);
    if (frame != NULL) {
        uint8_t mask[WS_MASK_BYTES];
        esp_fill_random(mask, sizeof(mask));
        const size_t head = ws_frame_head(opcode, len, mask, frame->bytes);
        ws_frame_mask(mask, payload, len, frame->bytes + head);
        frame->len = head + len;
    }
    return frame;
}

/* Queue a frame (NULL: none could be made), before all the others when `first`; false: dropped. */
static bool queue_frame(voice_socket_t *s, frame_t *frame, bool first)
{
    if (frame == NULL) {
        return false;
    }
    const size_t len = frame->len;
    atomic_fetch_add(&s->waiting, len); /* before: the task may send it as soon as it is queued */
    if (xQueueGenericSend(s->leaving, &frame, 0, first ? queueSEND_TO_FRONT : queueSEND_TO_BACK) !=
        pdTRUE) {
        atomic_fetch_sub(&s->waiting, len);
        heap_caps_free(frame);
        return false;
    }
    return true;
}

static void drop_frame(voice_socket_t *s, frame_t *frame)
{
    atomic_fetch_sub(&s->waiting, frame->len);
    heap_caps_free(frame);
}

static void drop_waiting(voice_socket_t *s)
{
    frame_t *frame = NULL;
    while (xQueueReceive(s->leaving, &frame, 0) == pdTRUE) {
        drop_frame(s, frame);
    }
}

/* --- Opening ----------------------------------------------------------------------------------- */

/* One slice of waiting for the connection to be readable, or writable; false: it is not yet. */
static bool wait_for(bool readable, bool writable)
{
    if (!readable && !writable) {
        vTaskDelay(pdMS_TO_TICKS(VOICE_WS_POLL_MS));
        return false;
    }
    vTaskDelay(1); /* whatever is ready at once, the tasks below have their turn */
    fd_set reads;
    fd_set writes;
    FD_ZERO(&reads);
    FD_ZERO(&writes);
    FD_SET(s_line.fd, &reads);
    FD_SET(s_line.fd, &writes);
    struct timeval slice = {.tv_usec = VOICE_WS_POLL_MS * 1000};
    return select(s_line.fd + 1, readable ? &reads : NULL, writable ? &writes : NULL, NULL,
                  &slice) > 0;
}

/* Whether the opening may go on: its owner still wants it, and it is in time. */
static bool may_go_on(const voice_socket_t *s)
{
    s_line.end.timed_out = now_ms() >= s_line.open_until_ms;
    return !s_line.end.timed_out && !atomic_load(&s->closing);
}

static bool failed(int error)
{
    s_line.end.error = error;
    return false;
}

/* The provider's host, connected. */
static bool dial(const voice_socket_t *s)
{
    char port[sizeof("65535")];
    snprintf(port, sizeof(port), "%u", (unsigned)s->to.port);
    const struct addrinfo wanted = {.ai_family = AF_UNSPEC, .ai_socktype = SOCK_STREAM};
    struct addrinfo *found = NULL;
    s_line.end.stage = WS_STAGE_NAME;
    const int unknown = getaddrinfo(s->to.host, port, &wanted, &found);
    if (unknown != 0 || found == NULL) {
        return failed(unknown);
    }
    s_line.end.stage = WS_STAGE_TCP;
    s_line.fd = socket(found->ai_family, found->ai_socktype, found->ai_protocol);
    const int yes = 1; /* a chunk of the voice leaves as it is made, a part of a segment as it is */
    const bool asked =
        s_line.fd >= 0 &&
        fcntl(s_line.fd, F_SETFL, fcntl(s_line.fd, F_GETFL, 0) | O_NONBLOCK) == 0 &&
        setsockopt(s_line.fd, IPPROTO_TCP, TCP_NODELAY, &yes, sizeof(yes)) == 0 &&
        (connect(s_line.fd, found->ai_addr, found->ai_addrlen) == 0 || errno == EINPROGRESS);
    const int refused = errno;
    freeaddrinfo(found);
    if (!asked) {
        return failed(refused);
    }
    while (!wait_for(false, true)) {
        if (!may_go_on(s)) {
            return false;
        }
    }
    int error = 0;
    socklen_t len = sizeof(error);
    getsockopt(s_line.fd, SOL_SOCKET, SO_ERROR, &error, &len);
    return error == 0 || failed(error);
}

/* TLS's own code of what it refused, negative as mbedTLS writes it; 0: it says none. */
static int tls_error(void)
{
    esp_tls_error_handle_t errors = NULL;
    int code = 0;
    if (esp_tls_get_error_handle(s_line.tls, &errors) == ESP_OK) {
        esp_tls_get_and_clear_error_type(errors, ESP_TLS_ERR_TYPE_MBEDTLS, &code);
    }
    return -code;
}

/* The connection secured, the provider's certificate checked. esp-tls takes a connection already
 * made (its own asynchronous one is lost once a wait for it times out: ESP-IDF 5.5.6), and its
 * handshake waits for nothing on a socket that does not block. */
static bool secure(const voice_socket_t *s)
{
    s_line.end.stage = WS_STAGE_TLS;
    s_line.tls = esp_tls_init();
    if (s_line.tls == NULL) {
        return failed(ENOMEM);
    }
    esp_tls_set_conn_sockfd(s_line.tls, s_line.fd);
    esp_tls_set_conn_state(s_line.tls, ESP_TLS_CONNECTING);
    const esp_tls_cfg_t cfg = {.crt_bundle_attach = esp_crt_bundle_attach};
    int done = 0;
    while ((done = esp_tls_conn_new_async(s->to.host, (int)strlen(s->to.host), s->to.port, &cfg,
                                          s_line.tls)) == 0) {
        if (!may_go_on(s)) {
            return false;
        }
        wait_for(true, false);
    }
    return done > 0 || failed(tls_error());
}

static bool not_now(ssize_t moved)
{
    return moved == ESP_TLS_ERR_SSL_WANT_READ || moved == ESP_TLS_ERR_SSL_WANT_WRITE;
}

static size_t piece_of(size_t len)
{
    return len < VOICE_WS_PIECE_BYTES ? len : VOICE_WS_PIECE_BYTES;
}

/* The upgrade's key, and what the provider must answer it with. */
static void make_key(char key[BASE64_ROOM(KEY_BYTES)], char accept[BASE64_ROOM(SHA1_BYTES)])
{
    uint8_t random[KEY_BYTES];
    esp_fill_random(random, sizeof(random));
    size_t len = 0;
    base64_encode(random, sizeof(random), key, BASE64_ROOM(KEY_BYTES), &len);
    char text[BASE64_ROOM(KEY_BYTES) + sizeof(ACCEPT_GUID)];
    snprintf(text, sizeof(text), "%s" ACCEPT_GUID, key);
    uint8_t digest[SHA1_BYTES];
    mbedtls_sha1((const unsigned char *)text, strlen(text), digest);
    base64_encode(digest, sizeof(digest), accept, BASE64_ROOM(SHA1_BYTES), &len);
}

/* The WebSocket opened: the request, then its answer, both where the messages will be. */
static bool upgrade(const voice_socket_t *s)
{
    s_line.end.stage = WS_STAGE_UPGRADE;
    char key[BASE64_ROOM(KEY_BYTES)];
    char accept[BASE64_ROOM(SHA1_BYTES)];
    make_key(key, accept);
    const size_t len = ws_upgrade_write(&s->to, key, s->target.subprotocol, s_line.message,
                                        VOICE_WS_OPENING_MAX);
    if (len == 0) {
        return failed(EMSGSIZE);
    }
    size_t moved = 0;
    while (moved < len) {
        const ssize_t sent =
            esp_tls_conn_write(s_line.tls, s_line.message + moved, piece_of(len - moved));
        if (sent > 0) {
            moved += (size_t)sent;
        } else if (!not_now(sent)) {
            return failed((int)sent);
        } else if (!may_go_on(s)) {
            return false;
        } else {
            wait_for(false, true);
        }
    }
    ws_upgrade_t answer = {0};
    moved = 0;
    while (!ws_upgrade_read(s_line.message, moved, accept, &answer)) {
        if (moved == VOICE_WS_OPENING_MAX) {
            return failed(EMSGSIZE);
        }
        const ssize_t got = esp_tls_conn_read(s_line.tls, s_line.message + moved,
                                              piece_of(VOICE_WS_OPENING_MAX - moved));
        if (got > 0) {
            moved += (size_t)got;
        } else if (!not_now(got)) {
            return failed((int)got);
        } else if (!may_go_on(s)) {
            return false;
        } else {
            wait_for(true, false);
        }
    }
    s_line.end.http_status = answer.accepted ? 0 : answer.status;
    /* What came with the answer is the stream's: less than the last piece received. */
    s_line.in_at = 0;
    s_line.in_len = moved - answer.len;
    memcpy(s_line.in, s_line.message + answer.len, s_line.in_len);
    return answer.accepted;
}

static void hang_up(void)
{
    if (s_line.tls != NULL) {
        esp_tls_conn_destroy(s_line.tls); /* and its socket with it */
    } else if (s_line.fd >= 0) {
        close(s_line.fd);
    }
    s_line.tls = NULL;
    s_line.fd = -1;
}

/* What failed at once before anything was said to the provider is tried again for a while: a
 * session lost at its opening costs the person the time LIA takes to close its books. */
static bool open_line(const voice_socket_t *s)
{
    const int64_t from_ms = now_ms();
    s_line.open_until_ms = from_ms + VOICE_WS_OPEN_WAIT_MS;
    while (!dial(s) || !secure(s)) {
        hang_up();
        if (now_ms() - from_ms > VOICE_WS_OPEN_AGAIN_MS || !may_go_on(s)) {
            return false;
        }
        char how[LIA_END_DETAIL_MAX + 1];
        ws_end_write(&s_line.end, how, sizeof(how));
        ESP_LOGW(TAG, "%s: tried again", how);
        s_line.end = (ws_end_t){0};
        vTaskDelay(pdMS_TO_TICKS(VOICE_WS_OPEN_PAUSE_MS));
    }
    return upgrade(s);
}

/* --- The connection open ------------------------------------------------------------------------ */

static void end_line(int error, bool timed_out)
{
    s_line.end.error = error;
    s_line.end.timed_out = timed_out;
    s_line.over = true;
}

/* The time since anything last moved, either way: what still comes proves the network, while a
 * provider reads nothing for as long as it writes an answer. */
static int64_t still_ms(void)
{
    const int64_t moved_ms =
        s_line.left_ms > s_line.received_ms ? s_line.left_ms : s_line.received_ms;
    return now_ms() - moved_ms;
}

/* What was read is told; false: its owner has no room for it yet. */
static bool tell(voice_socket_t *s)
{
    if (s_line.untold && !atomic_load(&s->closing) &&
        !s->tell(s->id, s_line.event, s_line.message, s_line.reader.len)) {
        return false;
    }
    s_line.untold = false;
    return true;
}

static bool receive(void)
{
    const ssize_t got = esp_tls_conn_read(s_line.tls, s_line.in, VOICE_WS_PIECE_BYTES);
    if (got > 0) {
        s_line.in_len = (size_t)got;
        s_line.in_at = 0;
        s_line.received_ms = now_ms();
        s_line.bytes_in += (uint32_t)got;
        return true;
    }
    if (!not_now(got)) {
        end_line((int)got, false);
    } else if (ws_read_midway(&s_line.reader) &&
               now_ms() - s_line.received_ms > VOICE_WS_STALL_MS) {
        end_line(0, true); /* the rest of a frame begun is owed */
    }
    return false;
}

/* A piece of the frame under way leaves, or of the next one; false: nothing moved. */
static bool leave(voice_socket_t *s)
{
    if (s_line.frame == NULL && xQueueReceive(s->leaving, &s_line.frame, 0) != pdTRUE) {
        s_line.left_ms = now_ms();
        return false;
    }
    const ssize_t sent = esp_tls_conn_write(s_line.tls, s_line.frame->bytes + s_line.sent,
                                            piece_of(s_line.frame->len - s_line.sent));
    if (sent <= 0) {
        if (!not_now(sent)) {
            end_line((int)sent, false);
        } else if (still_ms() > VOICE_WS_STALL_MS) {
            end_line(0, true);
        }
        return false;
    }
    const int64_t now = now_ms();
    if (now - s_line.left_ms > s_line.longest_wait_ms) {
        s_line.longest_wait_ms = now - s_line.left_ms;
    }
    s_line.left_ms = now;
    s_line.bytes_out += (uint32_t)sent;
    s_line.sent += (size_t)sent;
    if (s_line.sent == s_line.frame->len) {
        drop_frame(s, s_line.frame);
        s_line.frame = NULL;
        s_line.sent = 0;
    }
    return true;
}

/* A close goes next, and nothing after it. */
static void say_close(voice_socket_t *s, const char *code, size_t len)
{
    drop_waiting(s);
    queue_frame(s, make_frame(WS_OP_CLOSE, code, len), true);
}

/* The provider closes: answered as RFC 6455 § 5.5.1 asks, if the answer can leave at once. */
static void closed(voice_socket_t *s)
{
    s_line.end.close_code = ws_close_read(s_line.reader.control, s_line.reader.control_len,
                                          s_line.end.reason, sizeof(s_line.end.reason));
    if (!atomic_load(&s->closing)) {
        say_close(s, s_line.reader.control, s_line.end.close_code != 0 ? 2 : 0);
        while (leave(s)) {
        }
    }
    s_line.over = true;
}

/* The stream is read up to the next thing whole; false: nothing moved. */
static bool read_on(voice_socket_t *s)
{
    if (!tell(s)) {
        s_line.received_ms = now_ms(); /* the wait is ours, not the network's */
        return false;
    }
    if (s_line.in_at == s_line.in_len && !receive()) {
        return false;
    }
    size_t taken = 0;
    const ws_read_t what = ws_read(&s_line.reader, s_line.in + s_line.in_at,
                                   s_line.in_len - s_line.in_at, &taken);
    s_line.in_at += taken;
    switch (what) {
    case WS_READ_MESSAGE:
        s_line.event = VOICE_SOCKET_MESSAGE;
        s_line.untold = s_line.reader.len > 0;
        break;
    case WS_READ_TOO_LONG:
        ESP_LOGW(TAG, "a message longer than %d bytes was dropped", VOICE_WS_FRAME_MAX);
        break;
    case WS_READ_PING:
        queue_frame(s, make_frame(WS_OP_PONG, s_line.reader.control, s_line.reader.control_len),
                    true);
        break;
    case WS_READ_CLOSE:
        closed(s);
        break;
    case WS_READ_BROKEN:
        end_line(EBADMSG, false);
        break;
    default:
        break;
    }
    return true;
}

/* The bytes both ways until one side closes: once its owner is done with it, the goodbye is said
 * and the provider's own waited for. */
static void run_line(voice_socket_t *s)
{
    static const char normal[] = {(char)(WS_CLOSE_NORMAL >> 8), (char)(WS_CLOSE_NORMAL & 0xFF)};
    int64_t until_ms = NEVER;
    while (!s_line.over && now_ms() < until_ms) {
        if (until_ms == NEVER && atomic_load(&s->closing)) {
            until_ms = now_ms() + VOICE_WS_CLOSE_WAIT_MS;
            say_close(s, normal, sizeof(normal));
        }
        const bool came = read_on(s);
        const bool left = !s_line.over && leave(s);
        atomic_store(&s_stalled, s_line.frame != NULL && still_ms() > VOICE_WS_SLOW_MS);
        if (!came && !left && !s_line.over) {
            wait_for(!s_line.untold, s_line.frame != NULL);
        }
    }
}

/* --- The task ------------------------------------------------------------------------------------ */

static void let_go(voice_socket_t *s)
{
    if (atomic_fetch_sub(&s->holders, 1) > 1) {
        return;
    }
    if (s->leaving != NULL) {
        drop_waiting(s);
        vQueueDelete(s->leaving);
    }
    if (s->over != NULL) {
        vSemaphoreDelete(s->over);
    }
    memset(s, 0, sizeof(*s)); /* the credential leaves no copy behind */
    heap_caps_free(s);
}

/* One socket, from its name to its end. */
static void carry(voice_socket_t *s)
{
    const int64_t from_ms = now_ms();
    s_line.over = false;
    s_line.end = (ws_end_t){0};
    s_line.reader = (ws_reader_t){.message = s_line.message, .max = VOICE_WS_FRAME_MAX};
    s_line.untold = false;
    s_line.sent = 0;
    s_line.longest_wait_ms = 0;
    s_line.bytes_in = 0;
    s_line.bytes_out = 0;
    if (!atomic_load(&s->closing) && open_line(s)) {
        const int64_t open_ms = now_ms();
        ESP_LOGI(TAG, "open in %d ms", (int)(open_ms - from_ms));
        atomic_store(&s->open, true);
        s_line.end.stage = WS_STAGE_OPEN;
        s_line.left_ms = open_ms;
        s_line.received_ms = open_ms;
        s_line.event = VOICE_SOCKET_OPEN;
        s_line.untold = true;
        run_line(s);
    }
    hang_up();
    atomic_store(&s_stalled, false);
    if (s_line.frame != NULL) {
        drop_frame(s, s_line.frame);
        s_line.frame = NULL;
    }
    const bool left = atomic_load(&s->closing);
    char how[LIA_END_DETAIL_MAX + 1];
    ws_end_write(&s_line.end, how, sizeof(how));
    ESP_LOGI(TAG, "%s after %d ms: %u bytes in, %u out, the longest wait to leave %d ms",
             left ? "left" : how, (int)(now_ms() - from_ms), (unsigned)s_line.bytes_in,
             (unsigned)s_line.bytes_out, (int)s_line.longest_wait_ms);
    xSemaphoreGive(s->over);
    while (!atomic_load(&s->closing) &&
           !s->tell(s->id, VOICE_SOCKET_ENDED, (const char *)&s_line.end, sizeof(s_line.end))) {
        vTaskDelay(pdMS_TO_TICKS(VOICE_WS_POLL_MS));
    }
    /* What the session held of the person stays in neither buffer. */
    memset(s_line.message, 0, VOICE_WS_FRAME_MAX);
    memset(s_line.in, 0, VOICE_WS_PIECE_BYTES);
}

static void socket_task(void *arg)
{
    (void)arg;
    for (;;) {
        voice_socket_t *s = NULL;
        if (xQueueReceive(s_line.asked, &s, portMAX_DELAY) == pdTRUE) {
            carry(s);
            let_go(s);
        }
    }
}

/* --- Its owner's calls --------------------------------------------------------------------------- */

esp_err_t voice_socket_init(void)
{
    if (s_line.asked != NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    s_line.message = heap_caps_calloc(1, VOICE_WS_FRAME_MAX, MALLOC_CAP_SPIRAM);
    s_line.in = heap_caps_calloc(1, VOICE_WS_PIECE_BYTES, MALLOC_CAP_SPIRAM);
    s_line.asked = xQueueCreate(ASKED_MAX, sizeof(voice_socket_t *));
    if (s_line.message == NULL || s_line.in == NULL || s_line.asked == NULL ||
        xTaskCreatePinnedToCoreWithCaps(socket_task, "voice_ws", VOICE_WS_TASK_STACK_BYTES, NULL,
                                        VOICE_WS_TASK_PRIORITY, NULL, VOICE_WS_TASK_CORE,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}

voice_socket_t *voice_socket_open(const ws_target_t *target, uint32_t id, voice_socket_tell_t tell)
{
    voice_socket_t *s = heap_caps_calloc(1, sizeof(*s), MALLOC_CAP_SPIRAM);
    if (s == NULL) {
        return NULL;
    }
    s->id = id;
    s->tell = tell;
    s->target = *target;
    s->leaving = xQueueCreate(VOICE_WS_OUT_FRAMES, sizeof(frame_t *));
    s->over = xSemaphoreCreateBinary();
    atomic_init(&s->holders, 2);
    if (s->leaving == NULL || s->over == NULL || !ws_address(s->target.url, &s->to) ||
        xQueueSend(s_line.asked, &s, 0) != pdTRUE) {
        atomic_store(&s->holders, 1); /* the task never had it */
        let_go(s);
        return NULL;
    }
    return s;
}

bool voice_socket_send(voice_socket_t *socket, const char *text, size_t len, size_t backlog)
{
    return atomic_load(&socket->waiting) + len <= backlog &&
           queue_frame(socket, make_frame(WS_OP_TEXT, text, len), false);
}

bool voice_socket_stalled(void)
{
    return atomic_load(&s_stalled);
}

void voice_socket_close(voice_socket_t *socket)
{
    const uint32_t goodbye_ms = atomic_load(&socket->open) ? VOICE_WS_CLOSE_WAIT_MS : 0;
    atomic_store(&socket->closing, true);
    if (xSemaphoreTake(socket->over, pdMS_TO_TICKS(goodbye_ms + VOICE_WS_HANG_UP_WAIT_MS)) !=
        pdTRUE) {
        ESP_LOGW(TAG, "the connection is let go before its end");
    }
    let_go(socket);
}
