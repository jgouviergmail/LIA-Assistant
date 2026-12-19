/*
 * inputs - a knock on the screen: a double tap on a screen left alone, the touch that opens a
 * conversation as the BOOT button does (the listening's lifecycle answers it at rest only: a knock
 * never closes). Not the knock on the table of jolt.h, which has no recognizer.
 *
 * A double tap among other touches is play, not a call: the glass must have been left alone for a
 * while before the first of the two taps landed, counted from the moment the finger last left it
 * (a finger that stayed says its gestures long before it lifts). A screen never touched since the
 * start is one left alone. Two taps that open play by themselves are a knock: nothing tells them
 * from one.
 *
 * Portable C fed with dated readings: it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float calm_ms;      /**< How long the glass must have been left alone before a knock. */
    bool down;          /**< A finger is on the glass. */
    bool touched;       /**< One has been, since the start. */
    uint64_t lifted_us; /**< When the last one left it. */
    bool calm[2];       /**< Whether each of the last two landings found the glass left alone:
                             [0] the latest. */
} knock_t;

/**
 * @brief Start with a screen never touched.
 * @param calm_ms How long the glass must have been left alone (config/constants.h); a value that
 *                is no length of time (not a number, negative) is a calm never reached.
 */
void knock_init(knock_t *knock, float calm_ms);

/**
 * @brief The finger at `t_us`: on the glass or not. Told as often as the port likes; only a
 *        landing and a lift count.
 */
void knock_finger(knock_t *knock, uint64_t t_us, bool down);

/**
 * @brief Asked when the recognizer says a double tap (as its second tap lifts, before or after
 *        that lift was told here): was it a knock?
 * @return Whether the first of the last two landings found the glass left alone.
 */
bool knock_is(const knock_t *knock);

#ifdef __cplusplus
}
#endif
