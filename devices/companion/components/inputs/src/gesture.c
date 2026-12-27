/*
 * inputs - touch gestures.
 *
 * One touch is followed from the moment a finger lands to the moment it lifts (or is not heard of
 * for a while): how long, how far from where it landed, how long its path, the box the path
 * fits in, and how much the path turned, read piece by piece every few pixels so that a
 * finger's tremor is not taken for turning.
 */
#include "inputs/gesture.h"

#include <math.h>
#include <string.h>

#include "constants.h"

#define PI 3.14159265f
/** A flick goes straight: it ends at least this share of its path away from where it began. */
#define FLICK_STRAIGHT 0.8f
/** A piece of the path that heads this far from the one before is a turn back, radians. */
#define TURN_BACK (120.0f * PI / 180.0f)

static float elapsed_ms(uint64_t now_us, uint64_t then_us)
{
    return now_us > then_us ? (float)(now_us - then_us) * 0.001f : 0.0f;
}

static float higher(float a, float b)
{
    return a > b ? a : b;
}

static float lower(float a, float b)
{
    return a < b ? a : b;
}

void gesture_config_default(gesture_config_t *cfg)
{
    *cfg = (gesture_config_t){
        .tap_max_ms = INPUTS_TAP_MAX_MS,
        .tap_max_move_px = INPUTS_TAP_MAX_MOVE_PX,
        .double_tap_ms = INPUTS_DOUBLE_TAP_MS,
        .long_press_ms = INPUTS_LONG_PRESS_MS,
        .stroke_min_move_px = INPUTS_STROKE_MIN_MOVE_PX,
        .stroke_min_ms = INPUTS_STROKE_MIN_MS,
        .stroke_max_speed_px_s = INPUTS_STROKE_MAX_SPEED_PX_S,
        .circle_min_turn_deg = INPUTS_CIRCLE_MIN_TURN_DEG,
        .circle_step_px = INPUTS_CIRCLE_STEP_PX,
        .circle_max_turn_step_deg = INPUTS_CIRCLE_MAX_TURN_STEP_DEG,
        .circle_min_size_px = INPUTS_CIRCLE_MIN_SIZE_PX,
        .flick_min_move_px = INPUTS_FLICK_MIN_MOVE_PX,
        .tickle_reversals = INPUTS_TICKLE_REVERSALS,
        .tickle_turns_per_s = INPUTS_TICKLE_TURNS_PER_S,
        .long_hold_ms = INPUTS_LONG_HOLD_MS,
        .lost_ms = INPUTS_TOUCH_LOST_MS,
    };
}

void gesture_config_scale(gesture_config_t *cfg, float scale)
{
    if (!(scale > 0.0f) || !isfinite(scale)) {
        return;
    }
    cfg->tap_max_move_px *= scale;
    cfg->stroke_min_move_px *= scale;
    cfg->stroke_max_speed_px_s *= scale;
    cfg->circle_step_px *= scale;
    cfg->circle_min_size_px *= scale;
    cfg->flick_min_move_px *= scale;
}

void gesture_init(gesture_t *gesture, const gesture_config_t *cfg)
{
    memset(gesture, 0, sizeof(*gesture));
    gesture->cfg = *cfg;
}

static int emit(inputs_event_t out[INPUTS_MAX_EVENTS], int count, inputs_kind_t kind, float x,
                float y)
{
    if (count < INPUTS_MAX_EVENTS) {
        out[count++] = (inputs_event_t){.kind = kind, .x = x, .y = y};
    }
    return count;
}

/* The finger lifted, last heard of at `end_us`: what was the touch? */
static int lift(gesture_t *g, uint64_t end_us, inputs_event_t out[INPUTS_MAX_EVENTS])
{
    const gesture_config_t *cfg = &g->cfg;
    g->down = false;
    if (g->long_fired || g->circle_fired || g->tickle_fired) {
        return 0; /* it has said what it was */
    }
    const float held_ms = elapsed_ms(end_us, g->down_us);
    if (held_ms < cfg->tap_max_ms && g->farthest < cfg->tap_max_move_px) {
        if (g->tap_waiting && elapsed_ms(end_us, g->tap_us) < cfg->double_tap_ms) {
            g->tap_waiting = false; /* the next tap starts a new series */
            return emit(out, 0, INPUTS_DOUBLE_TAP, g->start_x, g->start_y);
        }
        g->tap_waiting = true;
        g->tap_us = end_us;
        return emit(out, 0, INPUTS_TAP, g->start_x, g->start_y);
    }
    /* A caress goes somewhere: the box its path fits in, not the path, whose length a finger's
     * tremor alone makes grow. Its speed is the path's: a fast scrub is no caress. */
    const float reach = higher(g->max_x - g->min_x, g->max_y - g->min_y);
    const float speed_px_s = held_ms > 0.0f ? g->travelled / (held_ms * 0.001f) : 0.0f;
    if (reach >= cfg->stroke_min_move_px && held_ms >= cfg->stroke_min_ms &&
        speed_px_s <= cfg->stroke_max_speed_px_s) {
        return emit(out, 0, INPUTS_STROKE, g->x, g->y);
    }
    /* A flick: a swipe that is no caress, shorter than one or faster than any, and it went
     * somewhere, straight (out and back is nowhere). Said where it began, with the way it
     * went. */
    const float away_x = g->x - g->start_x;
    const float away_y = g->y - g->start_y;
    const float away = hypotf(away_x, away_y);
    const bool brisk = held_ms < cfg->stroke_min_ms || speed_px_s > cfg->stroke_max_speed_px_s;
    if (brisk && away > 0.0f && away >= cfg->flick_min_move_px &&
        away >= FLICK_STRAIGHT * g->travelled) {
        const int count = emit(out, 0, INPUTS_FLICK, g->start_x, g->start_y);
        out[0].dx = away_x / away;
        out[0].dy = away_y / away;
        return count;
    }
    return 0;
}

static int check_long_press(gesture_t *g, uint64_t t_us, inputs_event_t out[INPUTS_MAX_EVENTS],
                            int count)
{
    const gesture_config_t *cfg = &g->cfg;
    if (!g->down || g->circle_fired || g->tickle_fired || !(g->farthest < cfg->tap_max_move_px)) {
        return count;
    }
    const float held_ms = elapsed_ms(t_us, g->down_us);
    if (!g->long_fired && held_ms >= cfg->long_press_ms) {
        g->long_fired = true;
        count = emit(out, count, INPUTS_LONG_PRESS, g->start_x, g->start_y);
    }
    /* Still held, still there: said once more. */
    if (g->long_fired && !g->hold_fired && held_ms >= cfg->long_hold_ms) {
        g->hold_fired = true;
        count = emit(out, count, INPUTS_LONG_HOLD, g->start_x, g->start_y);
    }
    return count;
}

static void land(gesture_t *g, uint64_t t_us, float x, float y)
{
    g->down = true;
    g->down_us = t_us;
    g->last_us = t_us;
    g->start_x = x;
    g->start_y = y;
    g->x = x;
    g->y = y;
    g->travelled = 0.0f;
    g->farthest = 0.0f;
    g->min_x = x;
    g->max_x = x;
    g->min_y = y;
    g->max_y = y;
    g->long_fired = false;
    g->hold_fired = false;
    g->circle_fired = false;
    g->tickle_fired = false;
    g->reversals = 0;
    g->anchor_x = x;
    g->anchor_y = y;
    g->heading_known = false;
    g->turned = 0.0f;
}

/* A new piece of the path once it is long enough: how much did the path turn, and did it turn
 * back? */
static int follow_turn(gesture_t *g, uint64_t t_us, inputs_event_t out[INPUTS_MAX_EVENTS],
                       int count)
{
    const gesture_config_t *cfg = &g->cfg;
    const float dx = g->x - g->anchor_x;
    const float dy = g->y - g->anchor_y;
    if (dx * dx + dy * dy < cfg->circle_step_px * cfg->circle_step_px) {
        return count;
    }
    const float heading = atan2f(dy, dx);
    if (g->heading_known) {
        float delta = heading - g->heading;
        if (delta > PI) {
            delta -= 2.0f * PI;
        } else if (delta <= -PI) {
            delta += 2.0f * PI;
        }
        /* A circle turns a little at a time; a turn back (rubbing) is no part of one. */
        if (fabsf(delta) <= cfg->circle_max_turn_step_deg * PI / 180.0f) {
            g->turned += delta;
        } else if (fabsf(delta) >= TURN_BACK) {
            g->reversals++;
        }
    }
    g->heading = heading;
    g->heading_known = true;
    g->anchor_x = g->x;
    g->anchor_y = g->y;
    if (!g->circle_fired && !g->long_fired && !g->tickle_fired &&
        fabsf(g->turned) >= cfg->circle_min_turn_deg * PI / 180.0f &&
        g->max_x - g->min_x >= cfg->circle_min_size_px &&
        g->max_y - g->min_y >= cfg->circle_min_size_px) {
        g->circle_fired = true;
        count = emit(out, count, INPUTS_CIRCLE, g->x, g->y);
    }
    /* Turned back again and again, often enough since the finger landed, however fast it goes:
     * a tickle, as soon as it is one. Once it has left its spot: a finger trembling where it
     * landed turns back too, and is a touch held still (a tap's allowance, as for a long
     * press). */
    const float held_s = elapsed_ms(t_us, g->down_us) * 0.001f;
    if (!g->tickle_fired && !g->circle_fired && !g->long_fired &&
        g->farthest >= cfg->tap_max_move_px && g->reversals >= cfg->tickle_reversals &&
        (float)g->reversals >= cfg->tickle_turns_per_s * held_s) {
        g->tickle_fired = true;
        count = emit(out, count, INPUTS_TICKLE, g->x, g->y);
    }
    return count;
}

int gesture_feed(gesture_t *g, uint64_t t_us, bool down, float x, float y,
                 inputs_event_t out[INPUTS_MAX_EVENTS])
{
    if (!down) {
        return g->down ? lift(g, t_us, out) : 0;
    }
    if (!isfinite(x) || !isfinite(y)) {
        /* Still touched, but not where: the finger is heard of, its place is not taken. */
        if (g->down) {
            g->last_us = t_us;
        }
        return check_long_press(g, t_us, out, 0);
    }
    if (!g->down) {
        land(g, t_us, x, y);
        return 0;
    }
    g->travelled += hypotf(x - g->x, y - g->y);
    g->x = x;
    g->y = y;
    g->last_us = t_us;
    g->farthest = higher(g->farthest, hypotf(x - g->start_x, y - g->start_y));
    g->min_x = lower(g->min_x, x);
    g->max_x = higher(g->max_x, x);
    g->min_y = lower(g->min_y, y);
    g->max_y = higher(g->max_y, y);
    const int count = follow_turn(g, t_us, out, 0);
    return check_long_press(g, t_us, out, count);
}

int gesture_tick(gesture_t *g, uint64_t t_us, inputs_event_t out[INPUTS_MAX_EVENTS])
{
    if (!g->down) {
        return 0;
    }
    if (elapsed_ms(t_us, g->last_us) >= g->cfg.lost_ms) {
        return lift(g, g->last_us, out);
    }
    return check_long_press(g, t_us, out, 0);
}

bool gesture_finger(const gesture_t *g, float *x, float *y)
{
    *x = g->x;
    *y = g->y;
    return g->down;
}
