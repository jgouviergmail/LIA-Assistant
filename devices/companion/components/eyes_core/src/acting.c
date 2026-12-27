/*
 * eyes_core - the acting: how what the director decided is moved.
 *
 * Pose arithmetic only: nothing here draws, and nothing here decides what the face does. An eye is
 * jelly (a landing, a finger or a blink gives its shape a blow, and it wobbles back with its area
 * kept, pressed against what holds it); in a look to a side the eye on that side leads, and the
 * lids arrive after the eye; eyes that grow part; and a look the face decides on its own winds up
 * and travels on a curve. Every value is exact at any frame time, and at rest none costs a frame.
 */
#include "eyes_internal.h"

#include <math.h>

#define PI 3.1415927f
/** The most blows deform an eye, however many add up, and the fastest they move its shape (a
 *  share of its size, and that a second). */
#define JELLY_MAX 0.22f
#define JELLY_SPEED_MAX 30.0f
/** A landing slower than this, in pixels a second, is not felt: an eye that settles on its place,
 *  or that the tremor of a hand makes fall a few pixels, does not wobble (and costs no frame).
 *  What a harder one gives counts from there, so nothing starts with a jump. */
#define LANDING_FELT_FROM 450.0f

static float clampf(float value, float low, float high)
{
    return value < low ? low : (value > high ? high : value);
}

void eyes_acting_reset(eyes_t *e)
{
    for (int side = 0; side < EYES_COUNT; side++) {
        e->jelly[side] = (eyes_spring_t){0};
    }
    e->depth = (eyes_spring_t){.value = 1.0f, .target = 1.0f};
    e->trail_x = e->look_x.value;
    e->lid_look_y = e->look_y.value;
    eyes_acting_glance_stop(e);
}

void eyes_acting_update(eyes_t *e, float dt_ms, float dt_s, float gaze_y)
{
    const eyes_config_t *cfg = &e->cfg;
    const eyes_spring_t *left = &e->jelly[EYES_LEFT];
    const eyes_spring_t *right = &e->jelly[EYES_RIGHT];
    if (left->value != 0.0f || left->velocity != 0.0f || right->value != 0.0f ||
        right->velocity != 0.0f) {
        /* Worked out when an eye wobbles only: most frames, none does. */
        eyes_spring_gain_t gain;
        eyes_spring_gain(&cfg->jelly_spring, dt_s, &gain);
        for (int side = 0; side < EYES_COUNT; side++) {
            eyes_spring_t *jelly = &e->jelly[side];
            eyes_spring_apply(jelly, &gain);
            if (!isfinite(jelly->value) || !isfinite(jelly->velocity)) {
                *jelly = (eyes_spring_t){0}; /* a spring set to no number: no wobble at all */
            }
        }
    }
    e->trail_x = eyes_follow(e, e->trail_x, e->look_x.value, dt_ms, cfg->gaze_lead_ms);
    e->lid_look_y = eyes_follow(e, e->lid_look_y, gaze_y, dt_ms, cfg->gaze_lid_lag_ms);
}

void eyes_acting_blow(eyes_t *e, int side, float blow)
{
    /* However hard (or of no measure at all: the next step of the spring makes it sound), a
     * blow is a blow. */
    eyes_spring_t *jelly = &e->jelly[side];
    jelly->velocity = clampf(jelly->velocity + blow, -JELLY_SPEED_MAX, JELLY_SPEED_MAX);
}

/* What of a landing's speed is felt: nothing of a soft one. */
static float felt_of(float speed)
{
    const float over = fabsf(speed) - LANDING_FELT_FROM;
    return over > 0.0f ? over : 0.0f;
}

void eyes_acting_landed(eyes_t *e, int side, float speed_x, float speed_y)
{
    /* Along the width the eye is pressed narrower (and taller); along the height, shorter (and
     * wider). */
    const float blow = e->cfg.jelly_landing * (felt_of(speed_y) - felt_of(speed_x));
    if (blow != 0.0f) {
        eyes_acting_blow(e, side, blow);
    }
}

void eyes_acting_shape(const eyes_t *e, int side, float hold_x, float hold_y, float *hw,
                       float *hh, float *shift_x, float *shift_y)
{
    *shift_x = 0.0f;
    *shift_y = 0.0f;
    const float jelly = clampf(e->jelly[side].value, -JELLY_MAX, JELLY_MAX);
    if (jelly == 0.0f) {
        return;
    }
    const float wide = *hw * (1.0f + jelly);
    const float tall = *hh / (1.0f + jelly);
    /* The side an edge holds the eye by stays where it is: pressed against it, not shrunk in
     * mid-air. Held by nothing, the eye changes around its middle. */
    *shift_x = clampf(hold_x, -1.0f, 1.0f) * (*hw - wide);
    *shift_y = clampf(hold_y, -1.0f, 1.0f) * (*hh - tall);
    *hw = wide;
    *hh = tall;
}

float eyes_acting_depth(const eyes_expr_t *expression)
{
    const float width = 0.5f * (expression->eye[EYES_LEFT].sx + expression->eye[EYES_RIGHT].sx);
    /* Eyes with no width are not far away: the shape of a gag stands where they were. */
    return width > 0.0f ? width : 1.0f;
}

float eyes_acting_spacing(const eyes_t *e)
{
    const float spread = clampf(e->cfg.depth_spread, 0.0f, 1.0f);
    return e->cfg.spacing_px * (1.0f + spread * (e->depth.value - 1.0f));
}

float eyes_acting_lead_px(const eyes_t *e)
{
    const float most = e->cfg.gaze_lead_max_px > 0.0f ? e->cfg.gaze_lead_max_px : 0.0f;
    return clampf((e->look_x.value - e->trail_x) * e->cfg.gaze_range_x_px, -most, most);
}

void eyes_acting_glance_start(eyes_t *e, float from_x, float from_y, float to_x, float to_y)
{
    const eyes_config_t *cfg = &e->cfg;
    const float across = to_x - from_x;
    const float down = to_y - from_y;
    e->glance_on = sqrtf(across * across + down * down) >= cfg->glance_min;
    e->glance_from_x = from_x;
    e->glance_from_y = from_y;
    e->glance_ms = 0.0f;
}

void eyes_acting_glance(eyes_t *e, float dt_ms, float *x, float *y)
{
    if (!e->glance_on) {
        return;
    }
    const eyes_config_t *cfg = &e->cfg;
    const float wind_up = clampf(cfg->glance_wind_up, 0.0f, 0.5f);
    const float wind_up_ms = wind_up > 0.0f && cfg->glance_wind_up_ms > 0.0f
                                 ? cfg->glance_wind_up_ms
                                 : 0.0f;
    e->glance_ms += dt_ms;
    const float across = *x - e->glance_from_x;
    const float down = *y - e->glance_from_y;
    if (e->glance_ms < wind_up_ms) {
        /* The anticipation: a little the other way first, which says a move is coming. */
        *x = e->glance_from_x - wind_up * across;
        *y = e->glance_from_y - wind_up * down;
        return;
    }
    const float on_its_way_ms = e->glance_ms - wind_up_ms;
    if (!(on_its_way_ms < cfg->glance_arc_ms)) {
        e->glance_on = false; /* arrived: the look is the plain one from here */
        return;
    }
    /* An arc, not a ruler's line: the gaze dips on its way across, deepest half way. */
    *y += clampf(cfg->glance_arc, 0.0f, 0.5f) * fabsf(across) *
          sinf(PI * on_its_way_ms / cfg->glance_arc_ms);
}

void eyes_acting_glance_stop(eyes_t *e)
{
    e->glance_on = false;
}
