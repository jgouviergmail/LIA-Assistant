/*
 * inputs - turns of the device, from its gyroscope.
 *
 * Fed with the gyroscope's samples, in degrees per second about three axes (whichever: board.h
 * says which), with whether the accelerometer finds the device still (motion_still), it gives
 * the rates of the turns, the sensor's own offset taken away and its noise cut, and reports a
 * spin when the device is twirled round.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "inputs/inputs.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float first_ms;      /**< Still this long, the offset is taken: the mean of what was read. */
    float first_max_dps; /**< ... from readings below this only. */
    float follow_ms;     /**< Then it is followed over this time, while still ... */
    float track_dps;     /**< ... from readings this close to it only. */
    float deadband_dps;  /**< Rates below this, the offset taken away, read nothing. */
    float spin_deg;      /**< Turned this far, recently: a spin. */
    float spin_memory_ms; /**< How long a turn counts towards a spin, about. */
    float spin_quiet_ms;  /**< No spin told again within this. */
} rotation_config_t;

/* --- Private state: the caller allocates it, only rotation.c reads or writes it. ----------- */
typedef struct {
    rotation_config_t cfg;
    bool started;
    uint64_t last_us;
    bool offset_known;
    float offset[3];
    float calm_ms;   /* how long the device has been still, before the offset is known */
    float sum[3];    /* what was read meanwhile, summed */
    uint32_t summed;
    float rate[3];   /* the latest rates, offset taken away, noise cut */
    float spun_deg;  /* the recent turns, fading */
    uint64_t quiet_until;
} rotation_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void rotation_config_default(rotation_config_t *cfg);

void rotation_init(rotation_t *rotation, const rotation_config_t *cfg);

/**
 * @brief One sample of the gyroscope.
 *
 * @param t_us When, in microseconds; never earlier than the previous sample.
 * @param dps The rates read, in degrees per second. One that is not a number: the sample is
 *            ignored.
 * @param still The accelerometer finds the device still: what the offset is learned from.
 * @param[out] out Room for INPUTS_MAX_EVENTS events.
 * @return How many events were written.
 */
int rotation_feed(rotation_t *rotation, uint64_t t_us, const float dps[3], bool still,
                  inputs_event_t out[INPUTS_MAX_EVENTS]);

/** @brief The latest rates, in degrees per second: zero until the offset is known. */
void rotation_rates(const rotation_t *rotation, float dps[3]);

/** @brief The offset is known: the rates tell the turns. */
bool rotation_ready(const rotation_t *rotation);

#ifdef __cplusplus
}
#endif
