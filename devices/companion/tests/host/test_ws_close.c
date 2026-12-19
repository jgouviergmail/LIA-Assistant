/* sources: components/voice_link/src components/json_lite/src */
/* What a WebSocket wire's closed connection means for its session: the browser's own rule
 * (apps/web/src/lib/live/session-machine.ts, closeDecision) for a device. A session holding a
 * resumption handle goes on over a new connection after any close but a normal one, a few times
 * in a row at most; the end the provider announced waits for the credential already asked. */
#include <stdbool.h>

#include "constants.h"
#include "test.h"
#include "voice_link/ws_close.h"

/* A session under way, its connection ready, a resumption handle held. */
static ws_close_facts_t resumable(void)
{
    return (ws_close_facts_t){.ready = true, .resumable = true};
}

static void a_connection_lost_under_a_resumable_session_is_resumed(void)
{
    const ws_close_facts_t facts = resumable();
    CHECK(ws_close_decide(0, &facts) == WS_CLOSE_RECONNECT);    /* the network went */
    CHECK(ws_close_decide(1011, &facts) == WS_CLOSE_RECONNECT); /* an expired credential */
    CHECK(ws_close_decide(1006, &facts) == WS_CLOSE_RECONNECT);
}

static void a_normal_close_is_the_providers_end_never_resumed(void)
{
    const ws_close_facts_t facts = resumable();
    CHECK(ws_close_decide(1000, &facts) == WS_CLOSE_END_AGENT);
}

static void without_a_handle_the_session_ends_with_its_connection(void)
{
    ws_close_facts_t facts = resumable();
    facts.resumable = false;
    CHECK(ws_close_decide(1011, &facts) == WS_CLOSE_END_LOST);
    CHECK(ws_close_decide(0, &facts) == WS_CLOSE_END_LOST);
    CHECK(ws_close_decide(1000, &facts) == WS_CLOSE_END_AGENT);
    CHECK(!ws_may_reconnect(&facts));
}

static void resumptions_are_bounded_in_a_row(void)
{
    ws_close_facts_t facts = resumable();
    facts.reconnecting = true; /* the new connection, opening, closed again */
    for (uint32_t attempt = 1; attempt < VOICE_WS_RECONNECT_ATTEMPTS; attempt++) {
        facts.attempts = attempt;
        CHECK(ws_close_decide(1011, &facts) == WS_CLOSE_RECONNECT);
        CHECK(ws_may_reconnect(&facts));
    }
    facts.attempts = VOICE_WS_RECONNECT_ATTEMPTS;
    CHECK(!ws_may_reconnect(&facts));
    CHECK(ws_close_decide(1011, &facts) == WS_CLOSE_END_RESUMPTION_FAILED);
    CHECK(ws_close_decide(0, &facts) == WS_CLOSE_END_RESUMPTION_FAILED);
    /* Even a normal close: what was lost could not be resumed. */
    CHECK(ws_close_decide(1000, &facts) == WS_CLOSE_END_RESUMPTION_FAILED);
}

static void the_bound_counts_again_from_a_ready_connection(void)
{
    /* Attempts the wire counted since the last ready connection: none once one is ready. */
    ws_close_facts_t facts = resumable();
    facts.attempts = 0;
    CHECK(ws_close_decide(1011, &facts) == WS_CLOSE_RECONNECT);
}

static void the_announced_end_waits_for_its_credential(void)
{
    ws_close_facts_t facts = resumable();
    facts.reconnecting = true;
    facts.announced = true; /* a goAway: the fresh credential is asked already */
    facts.attempts = 1;
    CHECK(ws_close_decide(1000, &facts) == WS_CLOSE_WAIT);
    CHECK(ws_close_decide(0, &facts) == WS_CLOSE_WAIT);
}

static void a_session_never_ready_was_refused_or_lost(void)
{
    ws_close_facts_t facts = {0};
    CHECK(ws_close_decide(0, &facts) == WS_CLOSE_END_LOST);       /* no socket at all */
    CHECK(ws_close_decide(1008, &facts) == WS_CLOSE_END_REFUSED); /* the setup refused */
    CHECK(ws_close_decide(1000, &facts) == WS_CLOSE_END_REFUSED);
    facts.upgrade_refused = true; /* a spent credential: the upgrade refused */
    CHECK(ws_close_decide(0, &facts) == WS_CLOSE_END_REFUSED);
    /* A handle before the voice was ever there is nobody's: no resumption. */
    facts.resumable = true;
    CHECK(!ws_may_reconnect(&facts));
}

int main(void)
{
    RUN(a_connection_lost_under_a_resumable_session_is_resumed);
    RUN(a_normal_close_is_the_providers_end_never_resumed);
    RUN(without_a_handle_the_session_ends_with_its_connection);
    RUN(resumptions_are_bounded_in_a_row);
    RUN(the_bound_counts_again_from_a_ready_connection);
    RUN(the_announced_end_waits_for_its_credential);
    RUN(a_session_never_ready_was_refused_or_lost);
    return test_summary("ws_close");
}
