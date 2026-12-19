/*
 * voice_link - what a WebSocket wire's closed connection means for its session (ws_close.h).
 */
#include "voice_link/ws_close.h"

#include "constants.h"

/** RFC 6455's normal closure: the provider ended the session. */
#define CLOSE_NORMAL 1000

bool ws_may_reconnect(const ws_close_facts_t *facts)
{
    return facts->ready && facts->resumable && facts->attempts < VOICE_WS_RECONNECT_ATTEMPTS;
}

ws_close_t ws_close_decide(uint32_t code, const ws_close_facts_t *facts)
{
    if (facts->announced) {
        return WS_CLOSE_WAIT;
    }
    if (code != CLOSE_NORMAL && ws_may_reconnect(facts)) {
        return WS_CLOSE_RECONNECT;
    }
    if (!facts->ready) {
        return code != 0 || facts->upgrade_refused ? WS_CLOSE_END_REFUSED : WS_CLOSE_END_LOST;
    }
    if (facts->reconnecting) {
        return WS_CLOSE_END_RESUMPTION_FAILED;
    }
    return code == CLOSE_NORMAL ? WS_CLOSE_END_AGENT : WS_CLOSE_END_LOST;
}
