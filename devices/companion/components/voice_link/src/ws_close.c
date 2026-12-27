/*
 * voice_link - what a WebSocket wire's closed connection means for its session (ws_close.h).
 */
#include "voice_link/ws_close.h"

#include <stdio.h>

#include "constants.h"

bool ws_may_reconnect(const ws_close_facts_t *facts)
{
    return facts->ready && facts->resumable && facts->attempts < VOICE_WS_RECONNECT_ATTEMPTS;
}

ws_close_t ws_close_decide(uint32_t code, const ws_close_facts_t *facts)
{
    if (facts->announced) {
        return WS_CLOSE_WAIT;
    }
    if (code != WS_CLOSE_NORMAL && ws_may_reconnect(facts)) {
        return WS_CLOSE_RECONNECT;
    }
    if (!facts->ready) {
        return code != 0 || facts->upgrade_refused ? WS_CLOSE_END_REFUSED : WS_CLOSE_END_LOST;
    }
    if (facts->reconnecting) {
        return WS_CLOSE_END_RESUMPTION_FAILED;
    }
    return code == WS_CLOSE_NORMAL ? WS_CLOSE_END_AGENT : WS_CLOSE_END_LOST;
}

/* What was being done when a connection never opened (ws_stage_t). */
static const char *const DOING[] = {"name", "tcp", "tls", "upgrade"};

void ws_end_write(const ws_end_t *end, char *out, size_t max)
{
    char error[sizeof("error -0x80000000")];
    if (end->error < 0) { /* TLS's: written as mbedTLS lists them */
        snprintf(error, sizeof(error), "error -0x%04X", 0u - (unsigned)end->error);
    } else {
        snprintf(error, sizeof(error), "error %d", end->error);
    }
    if (end->close_code != 0) {
        snprintf(out, max, "close %u%s%s", (unsigned)end->close_code,
                 end->reason[0] != '\0' ? ": " : "", end->reason);
    } else if (end->http_status != 0) {
        snprintf(out, max, "upgrade refused: %d", end->http_status);
    } else if (end->stage != WS_STAGE_OPEN) {
        snprintf(out, max, "no connection: %s, %s", DOING[end->stage],
                 end->timed_out ? "no answer" : error);
    } else if (end->timed_out) {
        snprintf(out, max, "network stalled");
    } else if (end->error != 0) {
        snprintf(out, max, "connection lost: %s", error);
    } else {
        snprintf(out, max, "connection closed without a word");
    }
}
