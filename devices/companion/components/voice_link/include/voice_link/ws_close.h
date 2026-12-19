/*
 * voice_link - what a WebSocket wire's closed connection means for its session (design 2026-12-17):
 * the browser's own rule (apps/web/src/lib/live/session-machine.ts, closeDecision), for a device.
 *
 * A session holding a resumption handle (Gemini's) goes on over a new connection after any close
 * but a normal one — a network gone, a provider's error, a credential expired at the cap it was
 * minted for — VOICE_WS_RECONNECT_ATTEMPTS times in a row at most, counted again from each
 * connection ready; what could not be resumed ends as `resumption_failed`. The end the provider
 * announced (goAway) waits for the fresh credential already asked. A session never ready was
 * refused, or lost.
 *
 * Pure code: the wire gives the facts, the rule says the step.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** What the wire knows of its session when a connection closes. */
typedef struct {
    bool ready;           /**< The session was ready once: its voice and microphone started. */
    bool announced;       /**< The provider announced this connection's end (credential asked). */
    bool reconnecting;    /**< A reconnection is under way: asked, or its connection opening. */
    bool resumable;       /**< The session holds a resumption handle. */
    uint32_t attempts;    /**< Reconnections since the session's last ready connection. */
    bool upgrade_refused; /**< The provider refused the socket's upgrade (a spent credential). */
} ws_close_facts_t;

typedef enum {
    WS_CLOSE_WAIT = 0,              /**< The announced end: the session waits for its credential. */
    WS_CLOSE_RECONNECT,             /**< A fresh credential is asked: the session resumes. */
    WS_CLOSE_END_AGENT,             /**< The provider ended the session. */
    WS_CLOSE_END_REFUSED,           /**< It never opened: the provider refused it. */
    WS_CLOSE_END_LOST,              /**< The connection was lost, and cannot be resumed. */
    WS_CLOSE_END_RESUMPTION_FAILED, /**< It was lost, and every resumption failed. */
} ws_close_t;

/** @brief Whether the session may go on over a new connection now (another one asked). */
bool ws_may_reconnect(const ws_close_facts_t *facts);

/** @brief What a close with `code` (RFC 6455; 0: none, the connection lost) means. */
ws_close_t ws_close_decide(uint32_t code, const ws_close_facts_t *facts);

#ifdef __cplusplus
}
#endif
