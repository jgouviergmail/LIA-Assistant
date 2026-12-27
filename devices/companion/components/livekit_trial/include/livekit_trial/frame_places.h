/*
 * livekit_trial - which place of a frame each input of a microphones' converter is, told by the
 * converter itself: each input raised alone, the place whose level follows it is its own. Pure
 * (no ESP-IDF): the sound bench (echo_bench.c) measures the levels, this decides, and the host
 * tests hold the decision. A bench that takes one place for another measures nothing true after
 * that, so a doubt is said, never settled by a guess.
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The places of a frame as it is read (the ES7210's four samples), and the inputs raised. */
#define FRAME_PLACES 4
#define FRAME_INPUTS 3
/** An input whose place was not found. */
#define FRAME_NO_PLACE (-1)

typedef struct {
    int place[FRAME_INPUTS];     /**< Each input's place, or FRAME_NO_PLACE. */
    float rise_db[FRAME_INPUTS]; /**< How much its place rose with it; the most any did, when
                                      none is its own. */
} frame_places_t;

/**
 * @brief Each input's place, from how the places' levels moved when it alone was raised.
 *
 * A place is an input's when it rose by `least_db` at least with it and no other place rose by
 * half as much (in decibels): one input, one place. Two inputs that would share a place have
 * none, either of them.
 *
 * @param floor_db  [place]: each place's level with no input raised.
 * @param raised_db [input][place]: each place's level with that input alone raised.
 * @param least_db  The least a place rises with its input, decibels; more than 0.
 * @param out       Filled for every input, found or not.
 * @return Whether every input has a place.
 */
bool frame_places_find(const float floor_db[FRAME_PLACES],
                       const float raised_db[FRAME_INPUTS][FRAME_PLACES], float least_db,
                       frame_places_t *out);

/**
 * @brief The place that shares a place's thirty-two-bit word: the converter sends its inputs two
 *        by two, and a word read as two sixteen-bit samples holds a pair (the first input with
 *        the third, the second with the fourth).
 */
int frame_place_of_the_same_word(int place);

#ifdef __cplusplus
}
#endif
