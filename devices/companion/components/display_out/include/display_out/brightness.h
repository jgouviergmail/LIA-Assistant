/*
 * display_out - how bright the panel is: a level for each moment of the companion's life, under
 * a ceiling, reached by small steps; at rest the level follows the face's mood a little (the
 * light is the one effect that costs no drawing). Portable C: it runs unchanged in the host
 * tests.
 */
#pragma once

#include <stdbool.h>

#include "eyes/eyes.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int active_percent;    /**< While the companion listens. */
    int rest_percent;      /**< At rest, its eyes open. */
    int asleep_percent;    /**< While its eyes sleep. */
    int mood_swing_percent;    /**< At rest: how much more a glad face glows, a sour one less. */
    int startled_lift_percent; /**< At rest: how much a startled face lights up. */
    int ceiling_percent;   /**< Above no level. */
    int step_percent;      /**< The most it moves in a frame. */
    int fast_step_percent; /**< The same, to go through dark and back quickly. */
} brightness_config_t;

typedef struct {
    bool lit;        /**< The first frame is on the panel: dark until then. */
    bool fading_out; /**< Going dark for good, before a restart. */
    bool want_dark;  /**< Something must change out of sight (the status card coming or going). */
    bool listening;
    bool asleep;
    float glad;      /**< What the mood gives the light, -1 (sour, tired) to 1 (glad), beyond
                          read as its bound; it lights a face at rest only. */
    bool startled;   /**< The face is startled or surprised: at rest, it lights up. */
} brightness_moment_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void brightness_config_default(brightness_config_t *cfg);

/**
 * @brief What the face gives the light: its mood where it shows it (at rest, with no card in its
 *        place; a tired face dims as a sour one does) and whether it is surprised or startled.
 *        Sets `glad` and `startled` only.
 */
void brightness_face(brightness_moment_t *moment, const eyes_status_t *face,
                     const eyes_mood_t *mood, bool card);

/** @brief The brightness a moment calls for, in percent, never above the ceiling. */
int brightness_wanted(const brightness_config_t *cfg, const brightness_moment_t *moment);

/** @brief One frame's way from `current` towards `wanted`, never beyond it. */
int brightness_step(const brightness_config_t *cfg, int current, int wanted, bool fast);

#ifdef __cplusplus
}
#endif
