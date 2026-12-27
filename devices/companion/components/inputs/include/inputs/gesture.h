/*
 * inputs - touch gestures.
 *
 * Fed with the touch controller's samples (is a finger down, and where), it reports taps,
 * double taps, long presses (and one that goes on), caresses, circles, flicks and tickles. A tap
 * is reported as soon as the finger lifts: a second tap right after it is then also reported, as
 * a double tap, so the first reaction is never delayed waiting for a second. One touch makes at
 * most one gesture of its own (a long press and its going on, a circle, a tickle, a caress or a
 * flick), or the tap or double tap of a short one.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "inputs/inputs.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float tap_max_ms;
    float tap_max_move_px;
    float double_tap_ms;
    float long_press_ms;
    float stroke_min_move_px;
    float stroke_min_ms;
    float stroke_max_speed_px_s;
    float circle_min_turn_deg;
    float circle_step_px;
    float circle_max_turn_step_deg;
    float circle_min_size_px;
    float flick_min_move_px;
    int tickle_reversals;     /**< A tickle turns back this many times, ... */
    float tickle_turns_per_s; /**< ... this many times a second since the finger landed. */
    float long_hold_ms;
    float lost_ms; /**< A finger not heard of for this long is taken as lifted. */
} gesture_config_t;

/* --- Private state: the caller allocates it, only gesture.c reads or writes it. ------------ */
typedef struct {
    gesture_config_t cfg;
    bool down;
    uint64_t down_us;     /* when the finger touched */
    uint64_t last_us;     /* when it was last heard of */
    float start_x;
    float start_y;
    float x;
    float y;
    float travelled;      /* length of its path */
    float farthest;       /* how far it went from where it touched */
    float min_x;          /* the box its path fits in */
    float max_x;
    float min_y;
    float max_y;
    bool long_fired;      /* this touch was a long press */
    bool hold_fired;      /* ... that went on */
    bool circle_fired;    /* this touch drew a circle */
    bool tickle_fired;    /* this touch was a tickle */
    int reversals;        /* how many times its path turned back */
    float anchor_x;       /* where the current piece of the path began */
    float anchor_y;
    bool heading_known;
    float heading;        /* direction of the last piece of the path, radians */
    float turned;         /* how much the path has turned, radians, signed */
    bool tap_waiting;     /* a tap was reported: a second one soon after is a double tap */
    uint64_t tap_us;      /* when that tap's finger lifted */
} gesture_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void gesture_config_default(gesture_config_t *cfg);

/**
 * @brief Read a finger's motion alike on another panel: its distances and speeds, written in the
 *        1.8's pixels, multiplied by `scale`, that panel's pixels for one of the 1.8's
 *        (board_display_touch_scale). Its times stay. A scale that is no size changes nothing.
 */
void gesture_config_scale(gesture_config_t *cfg, float scale);

void gesture_init(gesture_t *gesture, const gesture_config_t *cfg);

/**
 * @brief One sample of the touch controller.
 *
 * @param t_us When, in microseconds; never earlier than the previous sample.
 * @param down Whether a finger is on the screen.
 * @param x, y Where, in screen pixels; read only while a finger is down.
 * @param[out] out Room for INPUTS_MAX_EVENTS events.
 * @return How many events were written.
 */
int gesture_feed(gesture_t *gesture, uint64_t t_us, bool down, float x, float y,
                 inputs_event_t out[INPUTS_MAX_EVENTS]);

/**
 * @brief Time passes with no sample: a long press is reported, a finger not heard of for a while
 * is lifted.
 */
int gesture_tick(gesture_t *gesture, uint64_t t_us, inputs_event_t out[INPUTS_MAX_EVENTS]);

/** @brief Whether a finger is on the screen, as the recognizer sees it. */
bool gesture_finger(const gesture_t *gesture, float *x, float *y);

#ifdef __cplusplus
}
#endif
