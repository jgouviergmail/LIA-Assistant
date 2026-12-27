/* voice_link - the microphone's feeding keeps the device alive (see feed_pace.h). */
#include "voice_link/feed_pace.h"

#include <string.h>

#include "constants.h"

void feed_pace_init(feed_pace_t *pace)
{
    memset(pace, 0, sizeof(*pace));
}

bool feed_pace_after_read(feed_pace_t *pace, int64_t waited_us)
{
    pace->behind = waited_us < VOICE_FEED_WAITED_US ? pace->behind + 1 : 0;
    if (pace->behind < VOICE_FEED_BEHIND_CHUNKS) {
        return false;
    }
    pace->behind = 0;
    pace->yields++;
    return true;
}

bool feed_pace_settling(uint32_t chunks, int frames)
{
    return (int64_t)chunks * frames < (int64_t)AUDIO_SAMPLE_RATE_HZ / 1000 * VOICE_MIC_SETTLE_MS;
}
