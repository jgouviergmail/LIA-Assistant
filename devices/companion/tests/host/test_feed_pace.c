/* sources: components/voice_link/src components/json_lite/src */
/*
 * The microphone's feeding never starves the tasks below it: a feeding that finds its data
 * already waiting, chunk after chunk, is behind (the echo cancelling slower than the voice) and
 * yields a tick every so often; one that waited for its data is on time.
 */
#include <stdbool.h>
#include <stdint.h>

#include "constants.h"
#include "test.h"
#include "voice_link/feed_pace.h"

static feed_pace_t p;

static void a_feeding_on_time_never_yields(void)
{
    feed_pace_init(&p);
    for (int i = 0; i < 10 * VOICE_FEED_BEHIND_CHUNKS; i++) {
        CHECK(!feed_pace_after_read(&p, 16000));
    }
    CHECK(p.yields == 0);
}

static void a_feeding_behind_yields_once_in_so_many_chunks(void)
{
    feed_pace_init(&p);
    for (int round = 0; round < 3; round++) {
        for (int i = 1; i < VOICE_FEED_BEHIND_CHUNKS; i++) {
            CHECK(!feed_pace_after_read(&p, 0));
        }
        CHECK(feed_pace_after_read(&p, 0));
    }
    CHECK(p.yields == 3);
}

static void one_read_that_waited_starts_the_count_again(void)
{
    feed_pace_init(&p);
    for (int i = 1; i < VOICE_FEED_BEHIND_CHUNKS; i++) {
        feed_pace_after_read(&p, VOICE_FEED_WAITED_US - 1);
    }
    CHECK(!feed_pace_after_read(&p, VOICE_FEED_WAITED_US));
    for (int i = 1; i < VOICE_FEED_BEHIND_CHUNKS; i++) {
        CHECK(!feed_pace_after_read(&p, 0));
    }
    CHECK(feed_pace_after_read(&p, 0));
}

int main(void)
{
    RUN(a_feeding_on_time_never_yields);
    RUN(a_feeding_behind_yields_once_in_so_many_chunks);
    RUN(one_read_that_waited_starts_the_count_again);
    return test_summary("test_feed_pace");
}
