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
    bool asleep;     /**< The eyes sleep, and nothing is to be read in their place
                          (brightness_face). */
    float glad;      /**< What the mood gives the light, -1 (sour, tired) to 1 (glad), beyond
                          read as its bound; it lights a face at rest only. */
    bool startled;   /**< The face is startled or surprised: at rest, it lights up. */
} brightness_moment_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void brightness_config_default(brightness_config_t *cfg);

/**
 * @brief Take a configuration to the person's level: `level_percent` while the companion
 *        listens, from DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT to 100 (beyond, read as its bound).
 *        Rest, sleep and what the mood moves are the template's, at their share of that level:
 *        at DISPLAY_BRIGHTNESS_ACTIVE_PERCENT the levels are the template's own. The ceiling and
 *        the steps are the caller's, left as they are.
 */
void brightness_config_set_level(brightness_config_t *cfg, int level_percent);

/**
 * @brief The person's level from what the device kept of it: one the light bar can show, from
 *        DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT to `ceiling_percent` (the person's ceiling; lowered
 *        since the level was kept, the level is the ceiling). With nothing kept, or a number
 *        that is no level, the template's level (DISPLAY_BRIGHTNESS_ACTIVE_PERCENT), under the
 *        ceiling too.
 */
int brightness_level_of(int kept_percent, int ceiling_percent);

/**
 * @brief What the face gives the light: whether its eyes sleep, its mood where it shows it (at
 *        rest; a tired face dims as a sour one does) and whether it is surprised or startled.
 *        With the status card in its place it gives nothing of these: a card is read, whatever
 *        the eyes behind it do, at the plain light of rest, never at the dim one of closed eyes
 *        (the person's level at its lowest, the card that sets it must still be read). Sets
 *        `asleep`, `glad` and `startled` only.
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
