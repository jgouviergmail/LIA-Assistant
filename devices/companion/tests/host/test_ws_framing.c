/* sources: components/voice_link/src components/json_lite/src */
/* A WebSocket's own bytes (RFC 6455), the vectors its text gives included. */
#include <string.h>

#include "test.h"
#include "voice_link/ws_framing.h"

/* --- The address ------------------------------------------------------------------------------ */

static void a_secure_url_gives_its_host_port_and_path(void)
{
    static const char url[] = "wss://api.elevenlabs.io/v1/convai?agent_id=a&token=b:c@d";
    ws_address_t to;
    CHECK(ws_address(url, &to));
    CHECK(strcmp(to.host, "api.elevenlabs.io") == 0);
    CHECK(to.port == 443);
    CHECK(strcmp(to.path, "/v1/convai?agent_id=a&token=b:c@d") == 0);
}

static void a_port_is_read_and_a_wrong_one_refused(void)
{
    ws_address_t to;
    CHECK(ws_address("wss://host.test:8443/x", &to) && to.port == 8443);
    CHECK(strcmp(to.host, "host.test") == 0 && strcmp(to.path, "/x") == 0);
    CHECK(ws_address("wss://host.test:65535/", &to) && to.port == 65535);
    CHECK(!ws_address("wss://host.test:65536/", &to));
    CHECK(!ws_address("wss://host.test:65979/", &to)); /* cut to 16 bits, it would read 443 */
    CHECK(!ws_address("wss://host.test:0/", &to));
    CHECK(!ws_address("wss://host.test:/", &to));
    CHECK(!ws_address("wss://host.test:44x/", &to));
}

static void anything_but_a_secure_address_with_a_path_is_refused(void)
{
    ws_address_t to;
    CHECK(!ws_address("ws://host.test/x", &to));
    CHECK(!ws_address("https://host.test/x", &to));
    CHECK(!ws_address("wss://", &to));
    CHECK(!ws_address("wss:///x", &to));
    CHECK(!ws_address("wss://host.test", &to));
    CHECK(!ws_address("wss://host.test?x=/1", &to));
    CHECK(!ws_address("wss://user@host.test/x", &to));
    CHECK(!ws_address("wss://[::1]/x", &to));
    CHECK(!ws_address("wss://ho st/x", &to));
}

static void a_host_name_is_held_to_its_length(void)
{
    char url[WS_HOST_MAX + 16];
    ws_address_t to;
    strcpy(url, "wss://");
    memset(url + 6, 'a', WS_HOST_MAX - 1);
    strcpy(url + 6 + WS_HOST_MAX - 1, "/x");
    CHECK(ws_address(url, &to) && strlen(to.host) == WS_HOST_MAX - 1);
    memset(url + 6, 'a', WS_HOST_MAX);
    strcpy(url + 6 + WS_HOST_MAX, "/x");
    CHECK(!ws_address(url, &to));
}

/* --- The opening ------------------------------------------------------------------------------ */

/* § 1.3: the key the text gives as its example, and what a server answers it with. */
#define KEY "dGhlIHNhbXBsZSBub25jZQ=="
#define ACCEPT "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="

static size_t request_for(const char *url, const char *subprotocol, char *out, size_t max)
{
    ws_address_t to;
    return ws_address(url, &to) ? ws_upgrade_write(&to, KEY, subprotocol, out, max) : 0;
}

static void the_request_asks_what_the_rfc_wants(void)
{
    static const char wanted[] = "GET /v1/x?token=a%20b HTTP/1.1\r\n"
                                 "Host: host.test\r\n"
                                 "User-Agent: ESP32 Websocket Client\r\n"
                                 "Connection: Upgrade\r\n"
                                 "Upgrade: websocket\r\n"
                                 "Sec-WebSocket-Version: 13\r\n"
                                 "Sec-WebSocket-Key: " KEY "\r\n"
                                 "Sec-WebSocket-Protocol: bearer, tok\r\n"
                                 "\r\n";
    char out[512];
    CHECK(request_for("wss://host.test/v1/x?token=a%20b", "bearer, tok", out, sizeof(out)) ==
          strlen(wanted));
    CHECK(strcmp(out, wanted) == 0);
}

static void a_request_names_the_port_that_is_not_the_usual_one_and_no_protocol_when_none(void)
{
    char out[512];
    CHECK(request_for("wss://host.test:8443/", "", out, sizeof(out)) > 0);
    CHECK(strstr(out, "\r\nHost: host.test:8443\r\n") != NULL);
    CHECK(strstr(out, "Sec-WebSocket-Protocol") == NULL);
}

static void a_request_that_does_not_fit_is_not_written(void)
{
    char out[512];
    const size_t len = request_for("wss://host.test/x", "", out, sizeof(out));
    CHECK(request_for("wss://host.test/x", "", out, len) == 0); /* no room for its terminator */
    CHECK(request_for("wss://host.test/x", "", out, len + 1) == len);
}

/* The answer `text`, read as it arrives byte after byte: false until its last one. */
static bool answered(const char *text, size_t head_len, ws_upgrade_t *out)
{
    for (size_t n = 0; n < head_len; n++) {
        if (ws_upgrade_read(text, n, ACCEPT, out)) {
            return false; /* too soon */
        }
    }
    return ws_upgrade_read(text, strlen(text), ACCEPT, out) && out->len == head_len;
}

static void an_accepted_upgrade_opens_the_socket_and_leaves_the_stream(void)
{
    /* The first frame came with the answer: it is the stream's. */
    static const char text[] = "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                               "sec-websocket-ACCEPT:  " ACCEPT " \r\n\r\n\x81\x02hi";
    ws_upgrade_t got;
    CHECK(answered(text, strlen(text) - 4, &got));
    CHECK(got.status == 101 && got.accepted);
}

static void a_refused_upgrade_gives_its_status(void)
{
    static const char text[] = "HTTP/1.1 401 Unauthorized\r\nContent-Length: 0\r\n\r\n";
    ws_upgrade_t got;
    CHECK(answered(text, strlen(text), &got));
    CHECK(got.status == 401 && !got.accepted);
}

static void an_answer_to_another_key_opens_nothing(void)
{
    static const char *const answers[] = {
        "HTTP/1.1 101 Switching Protocols\r\n\r\n",
        "HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: other\r\n\r\n",
        "HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: " ACCEPT "x\r\n\r\n",
        "HTTP/1.1 101 Switching Protocols\r\nX-Sec-WebSocket-Accept: " ACCEPT "\r\n\r\n",
        "HTTP/1.1 200 OK\r\nSec-WebSocket-Accept: " ACCEPT "\r\n\r\n",
    };
    for (size_t i = 0; i < sizeof(answers) / sizeof(answers[0]); i++) {
        ws_upgrade_t got;
        CHECK(answered(answers[i], strlen(answers[i]), &got) && !got.accepted);
    }
}

static void what_is_not_http_has_no_status(void)
{
    static const char *const answers[] = {"SSH-2.0-x\r\n\r\n", "HTTP/1.1 abc\r\n\r\n",
                                          "HTTP/1.1\r\n\r\n", "\r\n\r\n"};
    for (size_t i = 0; i < sizeof(answers) / sizeof(answers[0]); i++) {
        ws_upgrade_t got;
        CHECK(answered(answers[i], strlen(answers[i]), &got) && got.status == 0 && !got.accepted);
    }
}

/* --- What is sent ------------------------------------------------------------------------------ */

static void a_frame_is_the_rfcs_own_example(void)
{
    /* § 5.7: a single-frame masked text message, "Hello". */
    static const uint8_t mask[WS_MASK_BYTES] = {0x37, 0xfa, 0x21, 0x3d};
    static const uint8_t wanted[] = {0x81, 0x85, 0x37, 0xfa, 0x21, 0x3d,
                                     0x7f, 0x9f, 0x4d, 0x51, 0x58};
    uint8_t frame[WS_HEAD_MAX + 5];
    const size_t head = ws_frame_head(WS_OP_TEXT, 5, mask, frame);
    CHECK(head == 6);
    ws_frame_mask(mask, "Hello", 5, frame + head);
    CHECK(memcmp(frame, wanted, sizeof(wanted)) == 0);
}

static void a_length_takes_the_form_its_size_asks(void)
{
    static const uint8_t mask[WS_MASK_BYTES] = {1, 2, 3, 4};
    uint8_t out[WS_HEAD_MAX];
    CHECK(ws_frame_head(WS_OP_TEXT, 0, mask, out) == 6 && out[1] == 0x80);
    CHECK(ws_frame_head(WS_OP_TEXT, 125, mask, out) == 6 && out[1] == (0x80 | 125));
    CHECK(ws_frame_head(WS_OP_TEXT, 126, mask, out) == 8);
    CHECK(out[1] == (0x80 | 126) && out[2] == 0 && out[3] == 126 && memcmp(out + 4, mask, 4) == 0);
    CHECK(ws_frame_head(WS_OP_TEXT, 65535, mask, out) == 8 && out[2] == 0xff && out[3] == 0xff);
    CHECK(ws_frame_head(WS_OP_TEXT, 65536, mask, out) == 14);
    static const uint8_t wanted[] = {0x80 | 127, 0, 0, 0, 0, 0, 1, 0, 0, 1, 2, 3, 4};
    CHECK(memcmp(out + 1, wanted, sizeof(wanted)) == 0);
    CHECK(ws_frame_head(WS_OP_PONG, 3, mask, out) == 6 && out[0] == 0x8a);
}

/* --- What is received -------------------------------------------------------------------------- */

#define MESSAGE_MAX 200

static char s_message[MESSAGE_MAX];
static char s_stream[1024];
static size_t s_stream_len;

static ws_reader_t reader(void)
{
    memset(s_message, '?', sizeof(s_message));
    s_stream_len = 0;
    return (ws_reader_t){.message = s_message, .max = sizeof(s_message)};
}

/* A server's frame at the stream's end: `first` is its first byte (its end mark, its opcode). */
static void frame(uint8_t first, const char *payload, size_t len)
{
    s_stream[s_stream_len++] = (char)first;
    if (len < 126) {
        s_stream[s_stream_len++] = (char)len;
    } else {
        s_stream[s_stream_len++] = 126;
        s_stream[s_stream_len++] = (char)(len >> 8);
        s_stream[s_stream_len++] = (char)(len & 0xff);
    }
    memcpy(s_stream + s_stream_len, payload, len);
    s_stream_len += len;
}

static void words(uint8_t first, const char *payload)
{
    frame(first, payload, strlen(payload));
}

/* The next thing whole in the stream, given `cut` bytes at a time from `*from` on. */
static ws_read_t next(ws_reader_t *r, size_t cut, size_t *from)
{
    while (*from < s_stream_len) {
        const size_t left = s_stream_len - *from;
        size_t taken = 0;
        const ws_read_t what = ws_read(r, s_stream + *from, cut < left ? cut : left, &taken);
        *from += taken;
        if (what != WS_READ_MORE) {
            return what;
        }
        if (taken == 0) {
            return WS_READ_MORE; /* it must take what it asks more of: the caller would spin */
        }
    }
    return WS_READ_MORE;
}

static bool holds(const ws_reader_t *r, const char *text)
{
    return r->len == strlen(text) && memcmp(r->message, text, r->len) == 0;
}

/* Every way the network may cut the same stream gives the same messages. */
static void a_stream_is_read_the_same_wherever_it_is_cut(void)
{
    char long_one[MESSAGE_MAX];
    memset(long_one, 'v', sizeof(long_one)); /* a 16-bit length */
    for (size_t cut = 1; cut < 64; cut++) {
        ws_reader_t r = reader();
        size_t from = 0;
        words(0x81, "hello");
        words(0x02, "ab"); /* a binary message in three frames, a ping between two of them */
        words(0x00, "cd");
        words(0x89, "are you there");
        words(0x80, "ef");
        frame(0x81, long_one, sizeof(long_one));
        words(0x81, "");
        CHECK(next(&r, cut, &from) == WS_READ_MESSAGE && holds(&r, "hello"));
        CHECK(next(&r, cut, &from) == WS_READ_PING);
        CHECK(r.control_len == 13 && memcmp(r.control, "are you there", 13) == 0);
        CHECK(next(&r, cut, &from) == WS_READ_MESSAGE && holds(&r, "abcdef"));
        CHECK(next(&r, cut, &from) == WS_READ_MESSAGE);
        CHECK(r.len == sizeof(long_one) && memcmp(r.message, long_one, r.len) == 0);
        CHECK(next(&r, cut, &from) == WS_READ_MESSAGE && r.len == 0);
        CHECK(next(&r, cut, &from) == WS_READ_MORE && from == s_stream_len);
    }
}

static void a_pong_says_nothing(void)
{
    ws_reader_t r = reader();
    size_t from = 0;
    words(0x8a, "unasked");
    words(0x81, "after");
    CHECK(next(&r, 1024, &from) == WS_READ_MESSAGE && holds(&r, "after"));
}

static void a_message_too_long_is_dropped_whole_and_the_next_one_read(void)
{
    char longer[MESSAGE_MAX + 1];
    memset(longer, 'x', sizeof(longer));
    for (size_t cut = 1; cut < 400; cut += 37) {
        ws_reader_t r = reader();
        size_t from = 0;
        frame(0x81, longer, sizeof(longer)); /* one byte too many, in one frame */
        frame(0x01, longer, MESSAGE_MAX);    /* and in two, each short enough */
        words(0x80, "x");
        frame(0x01, longer, 150); /* what fits again after a frame that did not is no message */
        frame(0x00, longer, 100);
        words(0x80, "x");
        words(0x81, "ok");
        CHECK(next(&r, cut, &from) == WS_READ_TOO_LONG);
        CHECK(next(&r, cut, &from) == WS_READ_TOO_LONG);
        CHECK(next(&r, cut, &from) == WS_READ_TOO_LONG);
        CHECK(next(&r, cut, &from) == WS_READ_MESSAGE && holds(&r, "ok"));
    }
}

static void a_message_never_ended_leaves_nothing_in_the_next(void)
{
    ws_reader_t r = reader();
    size_t from = 0;
    words(0x01, "old");
    words(0x81, "new");
    CHECK(next(&r, 1024, &from) == WS_READ_MESSAGE && holds(&r, "new"));
}

static void a_length_of_sixty_four_bits_is_read(void)
{
    static const char head[] = "\x81\x7f\0\0\0\0\0\0\0\x03" "abc";
    ws_reader_t r = reader();
    memcpy(s_stream, head, sizeof(head) - 1);
    s_stream_len = sizeof(head) - 1;
    size_t from = 0;
    CHECK(next(&r, 1, &from) == WS_READ_MESSAGE && holds(&r, "abc"));
}

static void a_frame_begun_is_known_until_its_last_byte(void)
{
    ws_reader_t r = reader();
    words(0x01, "abc"); /* a message's first frame: between two frames, nothing is begun */
    CHECK(!ws_read_midway(&r));
    for (size_t at = 0; at < s_stream_len; at++) {
        size_t taken = 0;
        CHECK(ws_read(&r, s_stream + at, 1, &taken) == WS_READ_MORE && taken == 1);
        CHECK(ws_read_midway(&r) == (at + 1 < s_stream_len));
    }
}

static void what_no_server_sends_breaks_the_stream(void)
{
    static const char *const heads[] = {
        "\x81\x85", /* masked, as a client's alone */
        "\xc1\x01", /* a reserved bit: no extension was asked */
        "\x83\x01", /* an opcode of no kind */
        "\x8b\x01", /* nor of control */
        "\x09\x01", /* a control frame cut in frames */
        "\x89\x7e", /* a control frame too long for one */
    };
    for (size_t i = 0; i < sizeof(heads) / sizeof(heads[0]); i++) {
        ws_reader_t r = reader();
        size_t taken = 0;
        CHECK(ws_read(&r, heads[i], 2, &taken) == WS_READ_BROKEN);
    }
}

/* --- What a close says ------------------------------------------------------------------------- */

static void a_close_is_read_with_its_code_and_its_words(void)
{
    ws_reader_t r = reader();
    size_t from = 0;
    words(0x88, "\x03\xf0quota exceeded");
    CHECK(next(&r, 3, &from) == WS_READ_CLOSE);
    char reason[WS_CONTROL_MAX];
    CHECK(ws_close_read(r.control, r.control_len, reason, sizeof(reason)) == 1008);
    CHECK(strcmp(reason, "quota exceeded") == 0);
    CHECK(ws_close_read("\x03\xe8", 2, reason, sizeof(reason)) == WS_CLOSE_NORMAL);
    CHECK(reason[0] == '\0');
}

static void a_close_without_a_code_says_none(void)
{
    char reason[8] = "before";
    CHECK(ws_close_read("", 0, reason, sizeof(reason)) == 0 && reason[0] == '\0');
    CHECK(ws_close_read("\x03", 1, reason, sizeof(reason)) == 0 && reason[0] == '\0');
}

static void a_reason_is_kept_printable_and_within_its_room(void)
{
    char reason[8];
    CHECK(ws_close_read("\x03\xf0" "a\nb\xc3\xa9" "c\x7f" "defgh", 14, reason, sizeof(reason)) ==
          1008);
    CHECK(strcmp(reason, "a?b??c?") == 0);
}

int main(void)
{
    RUN(a_secure_url_gives_its_host_port_and_path);
    RUN(a_port_is_read_and_a_wrong_one_refused);
    RUN(anything_but_a_secure_address_with_a_path_is_refused);
    RUN(a_host_name_is_held_to_its_length);
    RUN(the_request_asks_what_the_rfc_wants);
    RUN(a_request_names_the_port_that_is_not_the_usual_one_and_no_protocol_when_none);
    RUN(a_request_that_does_not_fit_is_not_written);
    RUN(an_accepted_upgrade_opens_the_socket_and_leaves_the_stream);
    RUN(a_refused_upgrade_gives_its_status);
    RUN(an_answer_to_another_key_opens_nothing);
    RUN(what_is_not_http_has_no_status);
    RUN(a_frame_is_the_rfcs_own_example);
    RUN(a_length_takes_the_form_its_size_asks);
    RUN(a_stream_is_read_the_same_wherever_it_is_cut);
    RUN(a_pong_says_nothing);
    RUN(a_message_too_long_is_dropped_whole_and_the_next_one_read);
    RUN(a_message_never_ended_leaves_nothing_in_the_next);
    RUN(a_length_of_sixty_four_bits_is_read);
    RUN(a_frame_begun_is_known_until_its_last_byte);
    RUN(what_no_server_sends_breaks_the_stream);
    RUN(a_close_is_read_with_its_code_and_its_words);
    RUN(a_close_without_a_code_says_none);
    RUN(a_reason_is_kept_printable_and_within_its_room);
    return test_summary("ws_framing");
}
