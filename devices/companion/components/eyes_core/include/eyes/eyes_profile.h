/*
 * eyes_core - where a frame's update goes, section by section: a measurement build only
 * (EYES_PROFILE_SECTIONS in config/constants.h; 0 in use, and nothing of this is compiled: the
 * engine keeps no state outside the eyes_t its caller owns).
 *
 * The port gives a clock (processor cycles on the device); eyes_update() reads it at each
 * section's end and adds what the section took. One face at a time: the sums are the engine's own.
 */
#pragma once

#include <stdint.h>

#include "constants.h"

#ifdef __cplusplus
extern "C" {
#endif

#if EYES_PROFILE_SECTIONS

typedef enum {
    EYES_SECTION_SENSED = 0, /* the sound levels' envelopes */
    EYES_SECTION_MOOD,       /* the mood and the memory of what repeats */
    EYES_SECTION_DIRECTOR,   /* scenes, sleep, gaze and blinks: what this frame shows */
    EYES_SECTION_REST,       /* the posture's rest, breathing, the screen's drift */
    EYES_SECTION_GAINS,      /* this frame's step of each kind of spring */
    EYES_SECTION_DRIVE,      /* the springs, gravity's falls */
    EYES_SECTION_ACTING,     /* wobbles, what trails */
    EYES_SECTION_STAGE,      /* where the eyes may be */
    EYES_SECTION_POSE,       /* the two eyes' shapes */
    EYES_SECTION_SHAPES,     /* the shapes of a gag */
    EYES_SECTION_COUNT,
} eyes_section_t;

/* Where preparing and drawing an eye go (raster.c): the same clock, summed over the same time. */
typedef enum {
    EYES_DRAWN_OUTLINE = 0, /* preparing: the shape sampled, its corners rounded */
    EYES_DRAWN_CELLS,       /* ... each column of pixels' span of light */
    EYES_DRAWN_BLUR,        /* ... the columns under the blur, together */
    EYES_DRAWN_CLEAR,       /* drawing: the band blackened */
    EYES_DRAWN_RAMPS,       /* ... a column's soft rows */
    EYES_DRAWN_FLATS,       /* ... a column's whole rows, one by one */
    EYES_DRAWN_BLOCKS,      /* ... the columns white all the way, filled together */
    EYES_DRAWN_COUNT,
} eyes_drawn_t;

typedef struct {
    uint32_t ticks[EYES_SECTION_COUNT]; /* by the port's clock */
    uint32_t updates;                   /* frames they were summed over */
    uint32_t drawn[EYES_DRAWN_COUNT];   /* by the same clock, over the same time */
    uint32_t eyes_prepared;             /* eyes prepared meanwhile */
} eyes_profile_t;

/** @brief Give the clock sections are timed with; it may wrap. NULL: nothing is timed. */
void eyes_profile_set_clock(uint32_t (*clock)(void));

/** @brief What each section took since the last call, and over how many updates. */
void eyes_profile_take(eyes_profile_t *out);

/** @brief A section's name, for a log. */
const char *eyes_profile_name(eyes_section_t section);

/** @brief The clock's reading, 0 without a clock: for raster.c's own sections. */
uint32_t eyes_profile_now(void);

/** @brief Add what a part of preparing or drawing took. */
void eyes_profile_drawn(eyes_drawn_t part, uint32_t ticks);

/** @brief An eye was prepared. */
void eyes_profile_prepared(void);

/** @brief A part's name, for a log. */
const char *eyes_profile_drawn_name(eyes_drawn_t part);

#endif /* EYES_PROFILE_SECTIONS */

#ifdef __cplusplus
}
#endif
