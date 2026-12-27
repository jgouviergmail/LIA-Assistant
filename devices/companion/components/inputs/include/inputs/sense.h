/*
 * inputs - the task that senses: the touch screen, the motion sensor, the buttons (ESP-IDF side).
 *
 * It reads the touch controller when it signals (and as long as a finger stays on it), the motion
 * sensor at INPUTS_MOTION_HZ and the buttons at INPUTS_BUTTON_HZ, turns what it reads into events
 * with the recognizers of this component, and hands everything to the sink it was given. A sensor
 * the board does not have is simply not read.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"
#include "inputs/inputs.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Where what is sensed goes. Called from the sensing task: each call must be short and never
 *  block. Any of them may be NULL. */
typedef struct {
    /** A gesture, a motion of the device or a press of a button. */
    void (*event)(const inputs_event_t *event, void *ctx);
    /** Where the finger is now, in screen pixels, or that none is on the screen; on change. */
    void (*finger)(bool down, float x, float y, void *ctx);
    /** Which way is up, in g, along the screen's axes (x to the right, y down, z out of the
     *  screen), smoothed over INPUTS_GRAVITY_MS: at the first sample, then at INPUTS_GRAVITY_HZ.
     *  How the device lies. */
    void (*gravity)(float x, float y, float z, void *ctx);
    /** The same, smoothed over a few samples only (INPUTS_POSTURE_MS), at every sample: what the
     *  eyes feel, quickly. */
    void (*posture)(float x, float y, float z, void *ctx);
    /** How the device turns, in degrees a second (board.h, board_motion_t: tip, turn, spin),
     *  the gyroscope's offset taken away (rotation.h): at every sample; zero while the offset
     *  is still being learned. */
    void (*turning)(float tip_dps, float turn_dps, float spin_dps, void *ctx);
    void *ctx;
} sense_sink_t;

/** Figures since the last call to sense_take_stats(). */
typedef struct {
    uint32_t loops;                       /**< Rounds of reading. */
    uint32_t late_loops;                  /**< Rounds that started a period or more late. */
    uint32_t touch_reads;                 /**< Readings of the touch controller. */
    uint32_t touch_failures;              /**< Of which it did not answer or misread (one with no
                                               report, as the 1.75C's between its own, is none). */
    uint32_t motion_samples;              /**< Samples of the motion sensor. */
    uint32_t motion_failures;             /**< Readings of it that failed. */
    uint32_t events[INPUTS_KIND_COUNT];   /**< Events by kind. */
    float up[3];                          /**< The latest posture told, in g. */
    bool turning_known;                   /**< The gyroscope's offset is known: turns are told. */
    float turn_peak_dps[3];               /**< The fastest turn about each axis (tip, turn,
                                               spin), with its sign. */
    uint32_t stack_left;                  /**< Least stack the task ever had left, in bytes. */
} sense_stats_t;

/**
 * @brief Start the sensing task. The board must be initialised.
 *
 * @return ESP_OK, ESP_ERR_INVALID_STATE when already started, ESP_ERR_NO_MEM.
 */
esp_err_t sense_start(const sense_sink_t *sink);

/** @brief The figures gathered since the last call, which starts a new count. */
void sense_take_stats(sense_stats_t *out);

#ifdef __cplusplus
}
#endif
