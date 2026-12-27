/*
 * voice_link - the microphone's feeding keeps the device alive. The echo cancelling runs inside
 * the feeding: slower than the voice, it would find its data always waiting and never let a task
 * below it run (measured in the first billed session, 2026-12-16: the watchdog restarted the
 * device). A feeding that found its data waiting VOICE_FEED_BEHIND_CHUNKS times in a row yields a
 * tick (its audio may glitch, the device never stops); a read that waited is on time. And its first
 * chunks are the codec's own start (VOICE_MIC_SETTLE_MS): silence goes in their place.
 *
 * Pure code: the caller measures how long each read waited.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int behind;       /**< Reads in a row that found their data waiting. */
    uint32_t yields;  /**< Ticks yielded so far: the log tells how far behind it ran. */
} feed_pace_t;

void feed_pace_init(feed_pace_t *pace);

/** @brief After a read that waited `waited_us`: true when the feeding must yield a tick now. */
bool feed_pace_after_read(feed_pace_t *pace, int64_t waited_us);

/** @brief Whether the chunk of `frames` that comes after `chunks` of them is still the codec's
 *         start, not the room's sound. */
bool feed_pace_settling(uint32_t chunks, int frames);

#ifdef __cplusplus
}
#endif
