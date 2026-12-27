/*
 * voice_link - one WebSocket to a provider, as a browser gives its page one, inside the
 * component: what is sent is queued and never waits for the network, what arrives is told as
 * whole messages, and the end is told once, with how it came (ws_end_t).
 *
 * One task carries the connection, from the provider's name to its last byte, and never blocks:
 * a network that stalls holds back neither the microphone, nor the link's task, nor a close. The
 * one wait nothing can cut short is the name's resolution: a socket closed meanwhile is let go,
 * and the task is done with it when that wait ends.
 *
 * ESP-IDF's own client is not used here (it is LiveKit's still): its sending gives the
 * connection up as soon as the network takes nothing for its send's wait, and a frame half
 * received holds its task, and whoever closes it, for good (both played against a provider that
 * stalls, 2026-12-25).
 *
 * The address and the subprotocol carry the session's credential: neither is ever logged, and
 * nothing is left of them once the socket is gone.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "voice_link/ws_close.h"
#include "voice_link/ws_protocol.h"

typedef struct voice_socket voice_socket_t;

typedef enum {
    VOICE_SOCKET_OPEN = 0, /**< The provider took the upgrade. */
    VOICE_SOCKET_MESSAGE,  /**< A whole message, never empty. */
    VOICE_SOCKET_ENDED,    /**< The connection is gone, a ws_end_t says how: the last thing told. */
} voice_socket_event_t;

/** What a socket tells its owner, from the socket's task; `bytes` are the socket's until it
 *  returns. false: there is no room for it yet; it is told again soon, and nothing more is read
 *  meanwhile (the provider waits). */
typedef bool (*voice_socket_tell_t)(uint32_t id, voice_socket_event_t event, const char *bytes,
                                    size_t len);

/** @brief Once: the task and its buffers. */
esp_err_t voice_socket_init(void);

/** @brief Open a connection to `target` (copied); `id` comes back with all it tells. NULL: an
 *  address that is not one, or no memory. */
voice_socket_t *voice_socket_open(const ws_target_t *target, uint32_t id, voice_socket_tell_t tell);

/** @brief Queue a text message, from any task: it never waits. false: more than `backlog` bytes
 *  would wait to leave (the network does not keep up), or no memory; the message is not sent. */
bool voice_socket_send(voice_socket_t *socket, const char *text, size_t len, size_t backlog);

/** @brief Whether something has waited to leave for VOICE_WS_SLOW_MS on a network that moves
 *  nothing, either way. From any task. */
bool voice_socket_stalled(void);

/** @brief Say goodbye when the provider can hear it, close, and let the socket go: it tells
 *  nothing more. Waits for the provider's own goodbye, VOICE_WS_CLOSE_WAIT_MS at most (a vendor
 *  states its bill once it is said: ElevenLabs). */
void voice_socket_close(voice_socket_t *socket);
