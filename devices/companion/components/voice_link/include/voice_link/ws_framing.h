/*
 * voice_link - a WebSocket's own bytes (RFC 6455) as the device speaks them: the address its URL
 * names, the request that opens it and the provider's answer, the head and the mask of a frame it
 * sends, the whole messages in a stream that comes cut anywhere, what a close says. Portable C,
 * nothing allocated: it runs unchanged in the host tests. The socket itself is
 * port/voice_socket.h's.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The opcodes a frame carries (RFC 6455 § 5.2). */
#define WS_OP_CONTINUATION 0x0
#define WS_OP_TEXT 0x1
#define WS_OP_BINARY 0x2
#define WS_OP_CLOSE 0x8
#define WS_OP_PING 0x9
#define WS_OP_PONG 0xA

/** A host name at most (RFC 1035: 253 characters), its terminator included. */
#define WS_HOST_MAX 254
/** The head of a frame at most: two bytes, eight of length, four of mask. */
#define WS_HEAD_MAX 14
#define WS_MASK_BYTES 4
/** What a control frame carries at most (RFC 6455 § 5.5). */
#define WS_CONTROL_MAX 125
/** A normal closure, what the device says when it leaves (RFC 6455 § 7.4.1). */
#define WS_CLOSE_NORMAL 1000

/* --- Opening ---------------------------------------------------------------------------------- */

/** Where a socket goes. `path` points into the URL it was read from. */
typedef struct {
    char host[WS_HOST_MAX];
    uint16_t port;
    const char *path;
} ws_address_t;

/** @brief The address of a `wss://` URL; false for any other scheme, a user in it, a host that is
 *  not a name, a port that is not one, or no path. */
bool ws_address(const char *url, ws_address_t *out);

/** @brief The request that opens the socket (§ 4.1), with its `key` and the subprotocol asked
 *  ("" for none), into `out`; its length, 0 when it does not fit. */
size_t ws_upgrade_write(const ws_address_t *to, const char *key, const char *subprotocol,
                        char *out, size_t max);

/** The provider's answer to that request. */
typedef struct {
    int status;    /**< Its HTTP status; 0 when it is not an HTTP answer. */
    bool accepted; /**< The socket is open: 101, and the key answered as § 4.2.2 asks. */
    size_t len;    /**< The answer's length: what follows is the stream's. */
} ws_upgrade_t;

/** @brief Read the answer in the `n` bytes received so far; false while its head is not whole.
 *  `accept`: what the provider must answer the key with. */
bool ws_upgrade_read(const char *bytes, size_t n, const char *accept, ws_upgrade_t *out);

/* --- Sending ---------------------------------------------------------------------------------- */

/** @brief The head of a frame of `len` bytes, whole (no continuation) and masked, as a client's
 *  always is; its length. */
size_t ws_frame_head(uint8_t opcode, size_t len, const uint8_t mask[WS_MASK_BYTES],
                     uint8_t out[WS_HEAD_MAX]);

/** @brief The `n` bytes of a payload, masked into `out`. */
void ws_frame_mask(const uint8_t mask[WS_MASK_BYTES], const char *in, size_t n, uint8_t *out);

/* --- Receiving -------------------------------------------------------------------------------- */

/** What a stream's reading keeps from one call to the next. Its caller sets `message` and `max`,
 *  and the rest to zero. */
typedef struct {
    char *message; /**< Where a message is gathered. */
    size_t max;    /**< The longest one kept. */
    size_t len;    /**< The whole message's length (WS_READ_MESSAGE). */
    char control[WS_CONTROL_MAX]; /**< A control frame's payload (WS_READ_PING, _CLOSE). */
    size_t control_len;
    /* The reading's own: the frame under way. */
    uint8_t head[WS_HEAD_MAX];
    size_t head_len;
    bool in_payload;
    uint64_t payload_left;
    bool too_long; /* the message under way */
} ws_reader_t;

typedef enum {
    WS_READ_MORE = 0, /**< Every byte was taken, and nothing is whole yet. */
    WS_READ_MESSAGE,  /**< A message is whole: `len` bytes at `message`, until the next call. */
    WS_READ_TOO_LONG, /**< A message is whole, and longer than `max`: nothing of it is kept. */
    WS_READ_PING,     /**< The provider asks for a pong of the same `control` bytes. */
    WS_READ_CLOSE,    /**< The provider closes: `control` says why (ws_close_read). */
    WS_READ_BROKEN,   /**< Not a server's frames: nothing more can be read of this stream. */
} ws_read_t;

/** @brief Read the stream up to the next thing whole, `*taken` of the `n` bytes: the rest is for
 *  the next call. A message comes in as many frames and pieces as the provider and the network
 *  made of it, control frames between them. */
ws_read_t ws_read(ws_reader_t *reader, const char *bytes, size_t n, size_t *taken);

/** @brief Whether a frame has begun and its last byte has not come: the provider owes the rest. */
bool ws_read_midway(const ws_reader_t *reader);

/** @brief The code of a close frame's payload (0: none), its reason's words in `reason`: what is
 *  not printable ASCII is replaced, for they go to a log. */
uint16_t ws_close_read(const char *payload, size_t len, char *reason, size_t max);

#ifdef __cplusplus
}
#endif
