/* sources: components/voice_link/src components/json_lite/src */
/*
 * The microphone's feeding never starves the tasks below it: a feeding that finds its data
 * already waiting, chunk after chunk, is behind (the echo cancelling slower than the voice) and
 * yields a tick every so often; one that waited for its data is on time. The codec's own start is
 * not sent for a sound of the room.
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

/* The first chunks alone are the codec's: as many as VOICE_MIC_SETTLE_MS holds, whatever their
 * length, and never one again, however long the session lasts. */
static void the_codecs_start_is_held_back_then_everything_goes(void)
{
    static const int k_frames[] = {160, 256, 512};
    for (size_t i = 0; i < sizeof(k_frames) / sizeof(k_frames[0]); i++) {
        const int frames = k_frames[i];
        uint32_t held = 0;
        while (held < 1000 && feed_pace_settling(held, frames)) {
            held++;
        }
        const int per_ms = AUDIO_SAMPLE_RATE_HZ / 1000;
        CHECK((int)held * frames >= VOICE_MIC_SETTLE_MS * per_ms);
        CHECK(((int)held - 1) * frames < VOICE_MIC_SETTLE_MS * per_ms);
        for (uint32_t later = held; later < held + 100; later++) {
            CHECK(!feed_pace_settling(later, frames));
        }
        CHECK(!feed_pace_settling(UINT32_MAX, frames));
    }
}

int main(void)
{
    RUN(a_feeding_on_time_never_yields);
    RUN(a_feeding_behind_yields_once_in_so_many_chunks);
    RUN(one_read_that_waited_starts_the_count_again);
    RUN(the_codecs_start_is_held_back_then_everything_goes);
    return test_summary("test_feed_pace");
}
