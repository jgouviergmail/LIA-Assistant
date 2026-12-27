/*
 * voice_link - how much of a voice is taken in before it is heard. A provider sends an answer
 * several times faster than it is heard, and taking it in keeps busy the core its two tasks run
 * on: the others of that core, the device's main one included, would have no turn until the queue
 * is full, and the hardware watchdog restarts the device meanwhile. So it is taken by steps: one,
 * then one more each time the core has run out of other work. What is heard makes as much room
 * again: on a core that never rests, the voice still goes on, a step ahead.
 *
 * Portable, run in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    size_t least; /**< The least that waited since the core last rested. */
} read_ahead_t;

/** Before a voice's first piece. */
#define READ_AHEAD_START ((read_ahead_t){.least = SIZE_MAX})

/** @brief Whether the next piece is taken now: `waits` would wait to be heard with it, a step is
 *  `step` (both in bytes), and the core has `rested` or not since this was last asked. */
bool read_ahead_takes(read_ahead_t *ahead, size_t waits, size_t step, bool rested);

#ifdef __cplusplus
}
#endif
