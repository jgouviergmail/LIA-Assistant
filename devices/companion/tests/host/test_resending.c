/*
 * The waits held to the instants the network stack sends a thing again (constants.h): an opening
 * never gives up on a request LIA is about to answer, and a voice outlives a network gone a while.
 */
#include <stdbool.h>
#include <stdint.h>

#include "constants.h"
#include "test.h"

/** A network back after this long finds the conversation still there. */
#define OUTAGE_MS 9000
/** What a network back needs to acknowledge what is sent again. */
#define ACKNOWLEDGED_MS 1000

/** The sendings looked at: the tenth leaves after five minutes at the soonest. */
#define SENDINGS 10

/* When a thing leaves for the nth time (0: the first), each wait twice the one before. */
static int64_t sending_at(int n, int first_wait_ticks)
{
    return ((1LL << n) - 1) * first_wait_ticks * NET_TCP_TICK_MS;
}

static void an_opening_never_gives_up_on_a_request_about_to_be_answered(void)
{
    for (int first = NET_TCP_FIRST_WAIT_MIN_TICKS; first <= NET_TCP_FIRST_WAIT_MAX_TICKS; first++) {
        for (int n = 0; n < SENDINGS; n++) {
            const int64_t at = sending_at(n, first);
            CHECK(at + LIA_OPEN_ANSWER_MS <= LIA_OPEN_WAIT_MS || at > LIA_OPEN_WAIT_MS);
        }
    }
}

static void an_opening_outlives_three_requests_lost_on_the_slowest_link(void)
{
    CHECK(sending_at(3, NET_TCP_FIRST_WAIT_MAX_TICKS) + LIA_OPEN_ANSWER_MS <= LIA_OPEN_WAIT_MS);
}

static void a_voice_outlives_a_network_gone_nine_seconds(void)
{
    for (int first = NET_TCP_FIRST_WAIT_MIN_TICKS; first <= NET_TCP_FIRST_WAIT_MAX_TICKS; first++) {
        bool outlived = false;
        for (int n = 0; n < SENDINGS; n++) {
            const int64_t at = sending_at(n, first);
            outlived = outlived || (at > OUTAGE_MS && at + ACKNOWLEDGED_MS <= VOICE_WS_STALL_MS);
        }
        CHECK(outlived);
    }
}

static void a_person_is_told_to_wait_before_a_voice_is_given_up(void)
{
    CHECK(VOICE_WS_SLOW_MS > sending_at(2, NET_TCP_FIRST_WAIT_MIN_TICKS));
    CHECK(VOICE_WS_SLOW_MS < VOICE_WS_STALL_MS / 2);
}

int main(void)
{
    RUN(an_opening_never_gives_up_on_a_request_about_to_be_answered);
    RUN(an_opening_outlives_three_requests_lost_on_the_slowest_link);
    RUN(a_voice_outlives_a_network_gone_nine_seconds);
    RUN(a_person_is_told_to_wait_before_a_voice_is_given_up);
    return test_summary("test_resending");
}
