/* sources: components/net/src */
/*
 * When the network in use is asked what it carries, which of its answers are believed, and what
 * they mean for a voice (link_watch.h), on an injected clock.
 */
#include <stdbool.h>
#include <stdint.h>

#include "constants.h"
#include "net/link_watch.h"
#include "test.h"

#define PLENTY NET_LINK_PLENTY_BYTES_PER_S
#define FAR (-78)
#define NEAR NET_LINK_STRONG_DBM

static link_watch_t w;

/* A burst said `carried` at `now_ms`: what the watch settles on, or `UNSETTLED`. */
#define UNSETTLED (-2)
static int32_t heard(int32_t carried, int8_t rssi, int64_t now_ms)
{
    int32_t carries = 12345;
    const bool settled = link_watch_heard(&w, carried, rssi, now_ms, &carries);
    CHECK(settled || carries == 12345); /* not settled, nothing is said */
    return settled ? carries : UNSETTLED;
}

/* A network joined at 0, asked for the first time, which said `first` then `second`. */
static int32_t joined_and_said(int network, int32_t first, int32_t second, int8_t rssi)
{
    link_watch_joined(&w, network, 0);
    const int32_t said = heard(first, rssi, NET_LINK_FIRST_MS);
    return said == UNSETTLED ? heard(second, rssi, NET_LINK_FIRST_MS + NET_LINK_AGAIN_MS) : said;
}

static void a_network_just_joined_is_asked_soon_then_now_and_then(void)
{
    link_watch_init(&w);
    link_watch_joined(&w, 0, 5000);
    CHECK(!link_watch_due(&w, FAR, 5000 + NET_LINK_FIRST_MS - 1));
    CHECK(link_watch_due(&w, FAR, 5000 + NET_LINK_FIRST_MS));
    const int64_t said_at = 5000 + NET_LINK_FIRST_MS + 80;
    CHECK(heard(PLENTY, FAR, said_at) == PLENTY); /* plenty: once is enough */
    CHECK(!link_watch_due(&w, FAR, said_at + NET_LINK_EVERY_MS - 1));
    CHECK(link_watch_due(&w, FAR, said_at + NET_LINK_EVERY_MS));
}

/* A moment's trouble is not the network's. */
static void under_plenty_it_is_asked_twice_and_the_better_kept(void)
{
    link_watch_init(&w);
    link_watch_joined(&w, 0, 0);
    CHECK(heard(9000, FAR, 1000) == UNSETTLED);
    CHECK(!link_watch_due(&w, FAR, 1000 + NET_LINK_AGAIN_MS - 1));
    CHECK(link_watch_due(&w, FAR, 1000 + NET_LINK_AGAIN_MS));
    CHECK(heard(30000, FAR, 1600) == 30000);
    CHECK(!link_watch_due(&w, FAR, 1600 + NET_LINK_EVERY_MS - 1));
    CHECK(link_watch_due(&w, FAR, 1600 + NET_LINK_EVERY_MS));
    /* The other way round, and a second one that is plenty. */
    CHECK(heard(30000, FAR, 70000) == UNSETTLED);
    CHECK(heard(9000, FAR, 70600) == 30000);
    CHECK(heard(0, FAR, 140000) == UNSETTLED);
    CHECK(heard(PLENTY + 1, FAR, 140600) == PLENTY + 1);
    /* Each time starts from nothing: what the last one said is not kept for the next. */
    CHECK(heard(100, FAR, 210000) == UNSETTLED);
    CHECK(heard(200, FAR, 210600) == 200);
}

/* The signal moved the way that may change the answer: it is asked at once. */
static void a_signal_that_moved_is_asked_at_once(void)
{
    link_watch_init(&w);
    CHECK(joined_and_said(0, PLENTY, 0, -60) == PLENTY);
    CHECK(!link_watch_due(&w, -60 - NET_LINK_SIGNAL_STEP_DB + 1, 10000));
    CHECK(link_watch_due(&w, -60 - NET_LINK_SIGNAL_STEP_DB, 10000));
    CHECK(!link_watch_due(&w, -60 + NET_LINK_SIGNAL_STEP_DB, 10000)); /* plenty, and closer */

    link_watch_init(&w);
    CHECK(joined_and_said(0, 20000, 20000, -80) == 20000);
    CHECK(!link_watch_due(&w, -80 + NET_LINK_SIGNAL_STEP_DB - 1, 10000));
    CHECK(link_watch_due(&w, -80 + NET_LINK_SIGNAL_STEP_DB, 10000));
    CHECK(!link_watch_due(&w, -80 - NET_LINK_SIGNAL_STEP_DB, 10000)); /* weak, and further */
    CHECK(!link_watch_due(&w, 0, 10000)); /* a signal that could not be read has not moved */

    /* Not known close by: further away, it may be weak. */
    link_watch_init(&w);
    CHECK(joined_and_said(0, 14000, 12000, NEAR) == LINK_UNKNOWN);
    CHECK(link_watch_due(&w, NEAR - NET_LINK_SIGNAL_STEP_DB, 10000));
    CHECK(!link_watch_due(&w, NEAR + NET_LINK_SIGNAL_STEP_DB, 10000));

    /* Nothing said yet: only the clock counts. */
    link_watch_joined(&w, 0, 20000);
    CHECK(!link_watch_due(&w, -40, 20000 + NET_LINK_FIRST_MS - 1));
}

static void a_press_held_back_has_it_asked_now(void)
{
    link_watch_init(&w);
    CHECK(joined_and_said(0, 20000, 20000, FAR) == 20000);
    CHECK(!link_watch_due(&w, FAR, 10000));
    link_watch_ask(&w, 10000);
    CHECK(link_watch_due(&w, FAR, 10000));
    CHECK(heard(PLENTY, FAR, 10080) == PLENTY);
    CHECK(!link_watch_due(&w, FAR, 10081));
}

/* A burst takes air a conversation needs; and right after one, its last words go to LIA. */
static void nothing_is_asked_during_a_conversation(void)
{
    link_watch_init(&w);
    CHECK(joined_and_said(0, PLENTY, 0, -60) == PLENTY);
    for (int64_t now = 10000; now <= 200000; now += 1000) {
        link_watch_busy(&w, now);
        CHECK(!link_watch_due(&w, -90, now));
    }
    CHECK(!link_watch_due(&w, -60, 200000 + NET_LINK_FIRST_MS - 1));
    CHECK(link_watch_due(&w, -60, 200000 + NET_LINK_FIRST_MS));
    /* A conversation that begins between the two halves of an asking: it starts over. */
    CHECK(heard(100, FAR, 210000) == UNSETTLED);
    link_watch_busy(&w, 210100);
    CHECK(heard(200, FAR, 220000) == UNSETTLED);
    CHECK(heard(50, FAR, 220600) == 200);
}

static void an_access_point_that_never_answers_says_nothing(void)
{
    link_watch_init(&w);
    CHECK(joined_and_said(1, 0, 0, FAR) == LINK_UNKNOWN);
    CHECK(heard(0, FAR, 70000) == UNSETTLED);
    CHECK(heard(0, FAR, 70600) == LINK_UNKNOWN);
    /* It has answered once: its silence means something from then on, and after a join too. */
    CHECK(heard(1000, FAR, 140000) == UNSETTLED);
    CHECK(heard(0, FAR, 140600) == 1000);
    CHECK(heard(0, FAR, 210000) == UNSETTLED);
    CHECK(heard(0, FAR, 210600) == 0);
    CHECK(joined_and_said(1, 0, 0, FAR) == 0);
    /* Its neighbour has not. */
    CHECK(joined_and_said(2, 0, 0, FAR) == LINK_UNKNOWN);
}

/* Some answer echoes slowly on purpose. Close to one, that is its own doing, not the network's:
 * a device refusing to listen there could never listen at all. */
static void close_to_it_a_slow_answer_is_the_access_points_own(void)
{
    link_watch_init(&w);
    CHECK(joined_and_said(0, 14000, 12000, NEAR) == LINK_UNKNOWN);
    CHECK(joined_and_said(0, 14000, 12000, NEAR + 20) == LINK_UNKNOWN);
    CHECK(joined_and_said(0, 3000, 0, NEAR) == LINK_UNKNOWN); /* a pace of its own varies */
    /* Further away as slow as close to it: still its own doing. */
    CHECK(joined_and_said(0, 13000, 9000, NEAR - 1) == LINK_UNKNOWN);
    CHECK(joined_and_said(0, 7000, 0, FAR) == LINK_UNKNOWN);
    /* Much slower than that: the network's. */
    CHECK(joined_and_said(0, 6999, 0, FAR) == 6999);
    CHECK(joined_and_said(0, 0, 0, FAR) == 0);
    /* Another network's is not judged by it. */
    CHECK(joined_and_said(1, 13000, 9000, FAR) == 13000);
}

static void one_that_answers_fast_is_believed_when_it_slows_down(void)
{
    link_watch_init(&w);
    CHECK(joined_and_said(0, 900000, 0, NEAR) == 900000);
    CHECK(joined_and_said(0, 60000, 40000, FAR) == 60000);
    CHECK(joined_and_said(0, PLENTY - 1, 0, FAR) == PLENTY - 1);
    /* Never heard from close by: believed as well (a device started in a weak place), and one
     * whose signal could not be read is not close by. */
    CHECK(joined_and_said(1, 60000, 40000, FAR) == 60000);
    CHECK(joined_and_said(2, 60000, 40000, 0) == 60000);
}

static void a_network_too_weak_is_one_that_carries_less_than_the_voice_asks(void)
{
    CHECK(link_too_weak(true, 65999, 0, 66000));
    CHECK(!link_too_weak(true, 66000, 0, 66000));
    CHECK(link_too_weak(true, 0, 0, 7000));
    /* What is not known is no reason to refuse. */
    CHECK(!link_too_weak(true, LINK_UNKNOWN, 0, 66000));
}

static void no_network_for_a_while_is_too_weak_whatever_the_voice(void)
{
    CHECK(!link_too_weak(false, LINK_UNKNOWN, NET_LINK_GRACE_MS - 1, 7000));
    CHECK(link_too_weak(false, LINK_UNKNOWN, NET_LINK_GRACE_MS, 7000));
    /* What the last network carried says nothing of having none. */
    CHECK(link_too_weak(false, 900000, NET_LINK_GRACE_MS, 7000));
    CHECK(!link_too_weak(false, 0, 0, 66000));
}

int main(void)
{
    RUN(a_network_just_joined_is_asked_soon_then_now_and_then);
    RUN(under_plenty_it_is_asked_twice_and_the_better_kept);
    RUN(a_signal_that_moved_is_asked_at_once);
    RUN(a_press_held_back_has_it_asked_now);
    RUN(nothing_is_asked_during_a_conversation);
    RUN(an_access_point_that_never_answers_says_nothing);
    RUN(close_to_it_a_slow_answer_is_the_access_points_own);
    RUN(one_that_answers_fast_is_believed_when_it_slows_down);
    RUN(a_network_too_weak_is_one_that_carries_less_than_the_voice_asks);
    RUN(no_network_for_a_while_is_too_weak_whatever_the_voice);
    return test_summary("test_link_watch");
}
