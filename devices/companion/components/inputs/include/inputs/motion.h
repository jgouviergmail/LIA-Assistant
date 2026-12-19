/*
 * inputs - motions of the device.
 *
 * Fed with the accelerometer's samples, in g and in the screen's axes (x to the right, y down,
 * z out of the screen towards whoever looks at it), it reports shakes, falls and the rest that
 * follows one, being picked up, lying face down and being turned back up, being kept upside
 * down, and keeps the gravity the eyes read a tilt from.
 *
 * An accelerometer at rest reads 1 g pointing up: a device lying screen up reads +1 on z.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "inputs/inputs.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float gravity_ms;
    float posture_ms;
    int shake_swings;
    float shake_level_g;
    float shake_window_ms;
    float shake_quiet_ms;
    float freefall_g;
    float freefall_ms;
    float face_down_cos;
    float face_down_ms;
    float face_up_cos;
    float face_up_ms;
    float rest_level_g;
    float rest_ms;
    float pickup_tilt_deg;
    float pickup_level_g;
    float pickup_ms;
    float upside_cos;
    float upside_ms;
    float landed_ms;
    float landed_within_ms;
} motion_config_t;

/** Most swings a shake is counted over. */
#define MOTION_MAX_SWINGS 8

/* --- Private state: the caller allocates it, only motion.c reads or writes it. ------------- */
typedef struct {
    motion_config_t cfg;
    bool started;
    uint64_t last_us;
    float gravity[3];          /* the acceleration smoothed over gravity_ms */
    float posture[3];          /* the same over posture_ms: the posture right now */
    int8_t swing_sign[3];      /* along each axis, the side of the last swing; 0 before one */
    uint8_t swings[3];         /* swings kept along each axis */
    uint64_t swing_us[3][MOTION_MAX_SWINGS]; /* when, oldest first */
    uint64_t quiet_until;      /* no shake before this */
    bool falling;
    bool fall_reported;
    uint64_t falling_since;
    bool face_down;
    bool turning;              /* the screen faces the other way than face_down says ... */
    uint64_t turning_since;    /* ... since this */
    bool still;
    uint64_t still_since;
    bool at_rest;
    float rest_up[3];          /* which way was up when the device came to rest */
    bool moving;
    uint64_t moving_since;
    bool upside;               /* up is towards the bottom of the screen ... */
    bool upside_reported;      /* ... and this stay was said */
    uint64_t upside_since;
    bool fell;                 /* a fall ended, its landing not said yet ... */
    uint64_t fell_us;          /* ... when */
} motion_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void motion_config_default(motion_config_t *cfg);

void motion_init(motion_t *motion, const motion_config_t *cfg);

/**
 * @brief One sample of the accelerometer.
 *
 * @param t_us When, in microseconds; never earlier than the previous sample.
 * @param ax, ay, az The acceleration, in g, in the screen's axes. Not a number: ignored.
 * @param[out] out Room for INPUTS_MAX_EVENTS events.
 * @return How many events were written.
 */
int motion_feed(motion_t *motion, uint64_t t_us, float ax, float ay, float az,
                inputs_event_t out[INPUTS_MAX_EVENTS]);

/** @brief The gravity seen, smoothed, in g: what a tilt is read from. */
void motion_gravity(const motion_t *motion, float *gx, float *gy, float *gz);

/** @brief The posture right now, in g, smoothed over a few samples only: what the eyes feel. */
void motion_posture(const motion_t *motion, float *px, float *py, float *pz);

/** @brief Nothing moves the device now (it is shaken by less than INPUTS_REST_LEVEL_G): what the
 *  gyroscope's offset is learned from (rotation.h). */
bool motion_still(const motion_t *motion);

#ifdef __cplusplus
}
#endif
