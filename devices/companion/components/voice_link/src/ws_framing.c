/* voice_link - a WebSocket's own bytes (see ws_framing.h). */
#include "voice_link/ws_framing.h"

#include <stdio.h>
#include <string.h>

#define SECURE_SCHEME "wss://"
#define SECURE_PORT 443
#define PORT_MAX 65535
/** The user agent ESP-IDF's own WebSocket transport says, the one the providers have always seen. */
#define USER_AGENT "ESP32 Websocket Client"
#define HTTP_VERSION "HTTP/1."
#define HTTP_SWITCHING 101
#define END_OF_LINE "\r\n"
#define END_OF_HEAD "\r\n\r\n"
/* A frame's first byte: its end mark, the bits no extension was asked for, its opcode. */
#define FIN 0x80
#define RESERVED 0x70
#define OPCODE 0x0F
#define OPCODE_CONTROL 0x08
/* Its second: the mask's mark, then the length, or which longer form it takes. */
#define MASKED 0x80
#define LENGTH 0x7F
#define LENGTH_16 126
#define LENGTH_64 127
#define HEAD_MIN 2
#define CLOSE_CODE_BYTES 2

static bool is_host_char(char c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') ||
           c == '-' || c == '.';
}

/* The port written from `at` on, up to the path; 0: not one. */
static uint16_t port_of(const char *at)
{
    uint32_t port = 0;
    for (; *at >= '0' && *at <= '9'; at++) {
        port = port * 10u + (uint32_t)(*at - '0');
        if (port > PORT_MAX) {
            return 0;
        }
    }
    return *at == '/' ? (uint16_t)port : 0;
}

bool ws_address(const char *url, ws_address_t *out)
{
    if (strncmp(url, SECURE_SCHEME, strlen(SECURE_SCHEME)) != 0) {
        return false;
    }
    const char *host = url + strlen(SECURE_SCHEME);
    size_t len = 0;
    while (is_host_char(host[len])) {
        len++;
    }
    const char *after = host + len;
    const bool with_port = *after == ':';
    const uint16_t port = with_port ? port_of(after + 1) : SECURE_PORT;
    if (len == 0 || len >= sizeof(out->host) || port == 0 || (!with_port && *after != '/')) {
        return false;
    }
    memcpy(out->host, host, len);
    out->host[len] = '\0';
    out->port = port;
    out->path = strchr(after, '/'); /* there: port_of read up to it, or it was seen above */
    return true;
}

size_t ws_frame_head(uint8_t opcode, size_t len, const uint8_t mask[WS_MASK_BYTES],
                     uint8_t out[WS_HEAD_MAX])
{
    size_t at = 0;
    out[at++] = (uint8_t)(FIN | opcode);
    if (len < LENGTH_16) {
        out[at++] = (uint8_t)(MASKED | len);
    } else {
        const bool in_16_bits = len <= UINT16_MAX;
        out[at++] = in_16_bits ? MASKED | LENGTH_16 : MASKED | LENGTH_64;
        for (size_t left = in_16_bits ? 2 : 8; left > 0; left--) {
            out[at++] = (uint8_t)((uint64_t)len >> (8u * (left - 1u)));
        }
    }
    memcpy(out + at, mask, WS_MASK_BYTES);
    return at + WS_MASK_BYTES;
}

void ws_frame_mask(const uint8_t mask[WS_MASK_BYTES], const char *in, size_t n, uint8_t *out)
{
    for (size_t i = 0; i < n; i++) {
        out[i] = (uint8_t)in[i] ^ mask[i % WS_MASK_BYTES];
    }
}

size_t ws_upgrade_write(const ws_address_t *to, const char *key, const char *subprotocol,
                        char *out, size_t max)
{
    char port[sizeof(":65535")] = ""; /* the usual one is not said, as a browser does not */
    if (to->port != SECURE_PORT) {
        snprintf(port, sizeof(port), ":%u", (unsigned)to->port);
    }
    const bool asks = subprotocol[0] != '\0';
    const int len = snprintf(out, max,
                             "GET %s HTTP/1.1" END_OF_LINE
                             "Host: %s%s" END_OF_LINE
                             "User-Agent: " USER_AGENT END_OF_LINE
                             "Connection: Upgrade" END_OF_LINE
                             "Upgrade: websocket" END_OF_LINE
                             "Sec-WebSocket-Version: 13" END_OF_LINE
                             "Sec-WebSocket-Key: %s" END_OF_LINE
                             "%s%s%s" END_OF_LINE,
                             to->path, to->host, port, key,
                             asks ? "Sec-WebSocket-Protocol: " : "", subprotocol,
                             asks ? END_OF_LINE : "");
    return len > 0 && (size_t)len < max ? (size_t)len : 0;
}

/* Where `mark` begins in the `n` bytes; `n` when it is not there. */
static size_t find(const char *bytes, size_t n, const char *mark)
{
    const size_t len = strlen(mark);
    for (size_t at = 0; at + len <= n; at++) {
        if (memcmp(bytes + at, mark, len) == 0) {
            return at;
        }
    }
    return n;
}

/* The status of an answer's first line, "HTTP/1.1 101 Switching Protocols"; 0: not one. */
static int status_of(const char *line, size_t len)
{
    const size_t space = find(line, len, " ");
    if (space + 4 > len || memcmp(line, HTTP_VERSION, strlen(HTTP_VERSION)) != 0) {
        return 0;
    }
    int status = 0;
    for (size_t i = space + 1; i < space + 4; i++) {
        if (line[i] < '0' || line[i] > '9') {
            return 0;
        }
        status = status * 10 + (line[i] - '0');
    }
    return status;
}

/* Whether the line is the header `name` (in lower case, its colon included) of value `value`. */
static bool is_header(const char *line, size_t len, const char *name, const char *value)
{
    const size_t name_len = strlen(name);
    if (len < name_len) {
        return false;
    }
    for (size_t i = 0; i < name_len; i++) {
        const char c = line[i];
        if ((c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c) != name[i]) {
            return false;
        }
    }
    size_t from = name_len;
    while (from < len && line[from] == ' ') {
        from++;
    }
    while (len > from && line[len - 1] == ' ') {
        len--;
    }
    return len - from == strlen(value) && memcmp(line + from, value, len - from) == 0;
}

bool ws_upgrade_read(const char *bytes, size_t n, const char *accept, ws_upgrade_t *out)
{
    *out = (ws_upgrade_t){0};
    const size_t head = find(bytes, n, END_OF_HEAD);
    if (head == n) {
        return false;
    }
    out->len = head + strlen(END_OF_HEAD);
    size_t line = find(bytes, out->len, END_OF_LINE);
    out->status = status_of(bytes, line);
    bool answered = false;
    while (line < head) {
        const size_t from = line + strlen(END_OF_LINE);
        const size_t len = find(bytes + from, out->len - from, END_OF_LINE);
        answered = answered || is_header(bytes + from, len, "sec-websocket-accept:", accept);
        line = from + len;
    }
    out->accepted = out->status == HTTP_SWITCHING && answered;
    return true;
}

/* Whether a frame that begins so may come from a server (§ 5.1, 5.2, 5.5): no mask, no reserved
 * bit, an opcode of a known kind, a control frame whole and short. */
static bool from_a_server(const uint8_t head[HEAD_MIN])
{
    const uint8_t opcode = head[0] & OPCODE;
    if ((head[0] & RESERVED) != 0 || (head[1] & MASKED) != 0) {
        return false;
    }
    if ((opcode & OPCODE_CONTROL) != 0) {
        return opcode <= WS_OP_PONG && (head[0] & FIN) != 0 && (head[1] & LENGTH) <= WS_CONTROL_MAX;
    }
    return opcode <= WS_OP_BINARY;
}

/* How many bytes of length follow a head's second byte. */
static size_t length_bytes(uint8_t second)
{
    const uint8_t length = second & LENGTH;
    return length == LENGTH_16 ? 2 : length == LENGTH_64 ? 8 : 0;
}

/* The head is whole: what comes next is its payload. */
static void begin_payload(ws_reader_t *r)
{
    const size_t bytes = length_bytes(r->head[1]);
    r->payload_left = bytes == 0 ? r->head[1] & LENGTH : 0;
    for (size_t i = 0; i < bytes; i++) {
        r->payload_left = r->payload_left << 8 | r->head[HEAD_MIN + i];
    }
    r->in_payload = true;
    const uint8_t opcode = r->head[0] & OPCODE;
    if ((opcode & OPCODE_CONTROL) != 0) {
        r->control_len = 0;
    } else if (opcode != WS_OP_CONTINUATION) {
        r->len = 0; /* a message begins, whatever became of the one before */
        r->too_long = false;
    }
}

static void keep(ws_reader_t *r, const char *bytes, size_t n)
{
    r->payload_left -= n;
    if ((r->head[0] & OPCODE_CONTROL) != 0) {
        memcpy(r->control + r->control_len, bytes, n); /* held to its length by its head */
        r->control_len += n;
        return;
    }
    r->too_long = r->too_long || n > r->max - r->len;
    if (!r->too_long) {
        memcpy(r->message + r->len, bytes, n);
        r->len += n;
    }
}

/* The frame's last byte was taken: what it makes whole. */
static ws_read_t end_frame(ws_reader_t *r)
{
    r->in_payload = false;
    r->head_len = 0;
    switch (r->head[0] & OPCODE) {
    case WS_OP_PING:
        return WS_READ_PING;
    case WS_OP_CLOSE:
        return WS_READ_CLOSE;
    case WS_OP_PONG:
        return WS_READ_MORE; /* none was asked: it says nothing */
    default:
        break;
    }
    if ((r->head[0] & FIN) == 0) {
        return WS_READ_MORE;
    }
    return r->too_long ? WS_READ_TOO_LONG : WS_READ_MESSAGE;
}

ws_read_t ws_read(ws_reader_t *reader, const char *bytes, size_t n, size_t *taken)
{
    size_t at = 0;
    ws_read_t what = WS_READ_MORE;
    while (what == WS_READ_MORE && at < n) {
        if (reader->in_payload) {
            const size_t left = n - at;
            const size_t piece = reader->payload_left < left ? (size_t)reader->payload_left : left;
            keep(reader, bytes + at, piece);
            at += piece;
        } else {
            reader->head[reader->head_len++] = (uint8_t)bytes[at++];
            if (reader->head_len == HEAD_MIN && !from_a_server(reader->head)) {
                what = WS_READ_BROKEN;
            } else if (reader->head_len >= HEAD_MIN &&
                       reader->head_len == HEAD_MIN + length_bytes(reader->head[1])) {
                begin_payload(reader);
            }
        }
        if (reader->in_payload && reader->payload_left == 0) {
            what = end_frame(reader);
        }
    }
    *taken = at;
    return what;
}

bool ws_read_midway(const ws_reader_t *reader)
{
    return reader->head_len > 0; /* kept until its frame's last byte (end_frame) */
}

uint16_t ws_close_read(const char *payload, size_t len, char *reason, size_t max)
{
    reason[0] = '\0';
    if (len < CLOSE_CODE_BYTES) {
        return 0;
    }
    const size_t words = len - CLOSE_CODE_BYTES;
    const size_t kept = words < max ? words : max - 1;
    for (size_t i = 0; i < kept; i++) {
        const char c = payload[CLOSE_CODE_BYTES + i];
        reason[i] = c >= 0x20 && c < 0x7F ? c : '?';
    }
    reason[kept] = '\0';
    return (uint16_t)(((uint8_t)payload[0] << 8) | (uint8_t)payload[1]);
}
