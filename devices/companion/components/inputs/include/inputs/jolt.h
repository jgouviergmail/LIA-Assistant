/*
 * inputs - jolts, measured (bring-up).
 *
 * A knock on the table and a device set down are told from a tap on the screen, a shake or a
 * walk by figures nobody has yet read on this device: how hard, for how long, along which axis,
 * from what rest. This follows what moves the device beyond gravity and, each time a jolt ends,
 * says those figures; the sensing task logs them when INPUTS_LOG_JOLTS is on. No event comes of
 * it: the recognizers wait for the traces (COMPANION_QUALITY).
 *
 * Portable C, tested on a PC.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float level_g;  /**< What moves the device beyond gravity is a jolt from this much. */
    float quiet_ms; /**< A jolt is over once it has stayed under it this long. */
} jolt_config_t;

/** One jolt, once it is over. */
typedef struct {
    float peak_g;      /**< The most it moved the device, beyond gravity. */
    float duration_ms; /**< From its first sample over the level to its last. */
    int axis;          /**< The axis of that peak: 0 x, 1 y, 2 z (the screen's). */
    bool rested;       /**< The device was at rest when it began. */
} jolt_t;

/* --- Private state: the caller allocates it, only jolt.c reads or writes it. --------------- */
typedef struct {
    jolt_config_t cfg;
    bool on;
    uint64_t from_us;
    uint64_t last_us; /* its last sample over the level */
    jolt_t now;
} jolt_trace_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void jolt_config_default(jolt_config_t *cfg);

void jolt_init(jolt_trace_t *trace, const jolt_config_t *cfg);

/**
 * @brief One sample.
 *
 * @param t_us When, in microseconds; never earlier than the previous sample.
 * @param moved What moves the device beyond gravity, in g, in the screen's axes. Not a number:
 *              the sample is ignored.
 * @param at_rest Whether the device was at rest just before (motion_still()).
 * @param[out] out The jolt that has just ended, when one has.
 * @return Whether a jolt has just ended.
 */
bool jolt_feed(jolt_trace_t *trace, uint64_t t_us, const float moved[3], bool at_rest,
               jolt_t *out);

#ifdef __cplusplus
}
#endif
