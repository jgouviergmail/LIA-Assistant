/*
 * eyes_core - the stage: where the eyes may be.
 *
 * On the screen, and out of the bands something else occupies: a line of text or the listening
 * dot is drawn « the lighter wins », so an eye over it would erase it. A scene may take the eyes
 * off the screen, through an edge nothing occupies: by the sides, by the top, by the bottom,
 * each a way out of its own.
 *
 * No wall here moves the eyes in one frame. A band comes and goes over a moment. A way out opens
 * for a look that has not gone through it yet (the look is held in the gaze's range until then,
 * so no eye is ever pressed against a wall that opens), and shuts by closing behind the eyes,
 * slower than they travel: they come back on their own motion, and whatever lingers is brought
 * in by it.
 */
#include "eyes_internal.h"

#include <math.h>

/** A band that comes or goes moves what the eyes keep out of in about this long. */
#define BAND_CHANGE_MS 120.0f
/** A band is never more than this share of the screen's height. */
#define BAND_MOST 0.33f
/** How far past an edge a scene may take the eyes: further than any look reaches. */
#define OFFSTAGE_ROOM_PX 4096.0f
/** Once nothing holds it open, that room closes in about this long (a hundredth of it is left
 *  after some four times that): eyes on their way back are ahead of it. */
#define OFFSTAGE_CLOSES_MS 80.0f
/** The furthest a look that leaves the screen goes, in gaze ranges, whatever the configuration
 *  says of its reach: past this the eyes are long gone. */
#define OFFSTAGE_LOOK_MAX 8.0f

typedef struct {
    float min_x;
    float max_x;
    float min_y;
    float max_y;
} bounds_t;

static float clampf(float value, float low, float high)
{
    return value < low ? low : (value > high ? high : value);
}

/* A band as it may be asked for: nothing for what is no size (not a number, or less than
 * nothing), never most of the screen. */
static float band_of(const eyes_t *e, float asked_px)
{
    if (!(asked_px > 0.0f)) {
        return 0.0f;
    }
    const float most = BAND_MOST * (float)e->cfg.screen_h;
    return asked_px < most ? asked_px : most;
}

/* Whether a way out by the top or the bottom is free: nothing is kept out of there, not even
 * the last of a band that is going. */
static bool free_of(float kept_px)
{
    return !(kept_px > 0.0f);
}

void eyes_stage_reset(eyes_t *e)
{
    e->occupied_top = 0.0f;
    e->occupied_bottom = 0.0f;
    e->kept_top = 0.0f;
    e->kept_bottom = 0.0f;
    e->offstage_px = 0.0f;
    e->offstage_top_px = 0.0f;
    e->offstage_bottom_px = 0.0f;
}

bool eyes_stage_away(const eyes_t *e)
{
    /* The sides open with any way out, and close no sooner than another. */
    return e->offstage_px > 0.0f;
}

void eyes_set_occupied(eyes_t *e, float top_px, float bottom_px)
{
    e->occupied_top = band_of(e, top_px);
    e->occupied_bottom = band_of(e, bottom_px);
}

void eyes_stage_update(eyes_t *e, float dt_ms)
{
    e->kept_top = eyes_follow(e->kept_top, e->occupied_top, dt_ms, BAND_CHANGE_MS);
    e->kept_bottom = eyes_follow(e->kept_bottom, e->occupied_bottom, dt_ms, BAND_CHANGE_MS);
    /* Each way out closes; a scene that still asks for it, where it is free, opens it again
     * this frame (eyes_stage_keep). */
    e->offstage_px = eyes_follow(e->offstage_px, 0.0f, dt_ms, OFFSTAGE_CLOSES_MS);
    e->offstage_top_px = eyes_follow(e->offstage_top_px, 0.0f, dt_ms, OFFSTAGE_CLOSES_MS);
    e->offstage_bottom_px = eyes_follow(e->offstage_bottom_px, 0.0f, dt_ms, OFFSTAGE_CLOSES_MS);
}

void eyes_stage_look(const eyes_t *e, bool leaves, float *look_x, float *look_y)
{
    const float away = leaves ? OFFSTAGE_LOOK_MAX : 1.0f;
    *look_x = clampf(*look_x, -away, away);
    *look_y = clampf(*look_y, free_of(e->kept_top) ? -away : -1.0f,
                     free_of(e->kept_bottom) ? away : 1.0f);
}

/* Where the eyes are held while nothing takes them off the screen. */
static bounds_t on_screen(const eyes_t *e)
{
    const eyes_config_t *cfg = &e->cfg;
    const float margin = cfg->safe_margin_px;
    return (bounds_t){
        .min_x = margin,
        .max_x = (float)cfg->screen_w - margin,
        .min_y = fmaxf(margin, e->kept_top),
        .max_y = (float)cfg->screen_h - fmaxf(margin, e->kept_bottom),
    };
}

/* How far an eye reaches above its centre, and below: its half height, and its bend (a bent eye
 * has its middle higher, or lower, than its box). */
static float above(const eyes_shape_t *eye)
{
    return eye->hh + (eye->bend < 0.0f ? -eye->bend : 0.0f);
}

static float below(const eyes_shape_t *eye)
{
    return eye->hh + (eye->bend > 0.0f ? eye->bend : 0.0f);
}

/* The two eyes are kept inside as a pair first: an eye pushed against an edge brings the other
 * along, never onto it. */
static void keep_pair_inside(eyes_pose_t *pose, const bounds_t *bounds)
{
    const eyes_shape_t *left = &pose->eye[EYES_LEFT];
    const eyes_shape_t *right = &pose->eye[EYES_RIGHT];
    const float low_x = fminf(left->cx - left->hw, right->cx - right->hw);
    const float high_x = fmaxf(left->cx + left->hw, right->cx + right->hw);
    const float low_y = fminf(left->cy - above(left), right->cy - above(right));
    const float high_y = fmaxf(left->cy + below(left), right->cy + below(right));
    /* A pair wider or taller than its room is left to keep_inside(), which caps each eye. */
    float shift_x = 0.0f;
    float shift_y = 0.0f;
    if (high_x - low_x <= bounds->max_x - bounds->min_x) {
        shift_x = low_x < bounds->min_x
                      ? bounds->min_x - low_x
                      : (high_x > bounds->max_x ? bounds->max_x - high_x : 0.0f);
    }
    if (high_y - low_y <= bounds->max_y - bounds->min_y) {
        shift_y = low_y < bounds->min_y
                      ? bounds->min_y - low_y
                      : (high_y > bounds->max_y ? bounds->max_y - high_y : 0.0f);
    }
    for (int side = 0; side < EYES_COUNT; side++) {
        pose->eye[side].cx += shift_x;
        pose->eye[side].cy += shift_y;
    }
}

/* An eye never leaves its room: its size is cut to it (what its bend reaches counted in its
 * height), then its centre brought back. */
static void keep_inside(eyes_shape_t *shape, const bounds_t *bounds)
{
    const float room_y = bounds->max_y - bounds->min_y - fabsf(shape->bend);
    shape->hw = clampf(shape->hw, 0.0f, 0.5f * (bounds->max_x - bounds->min_x));
    shape->hh = clampf(shape->hh, 0.0f, room_y > 0.0f ? 0.5f * room_y : 0.0f);
    shape->cx = clampf(shape->cx, bounds->min_x + shape->hw, bounds->max_x - shape->hw);
    shape->cy = clampf(shape->cy, bounds->min_y + above(shape), bounds->max_y - below(shape));
}

void eyes_stage_keep(eyes_t *e, eyes_pose_t *pose, bool leaves)
{
    if (leaves) {
        /* Through the sides, and through the top or the bottom where it is free. A way that
         * something comes to is no longer held open: it closes, as all do once the scene ends. */
        e->offstage_px = OFFSTAGE_ROOM_PX;
        if (free_of(e->kept_top)) {
            e->offstage_top_px = OFFSTAGE_ROOM_PX;
        }
        if (free_of(e->kept_bottom)) {
            e->offstage_bottom_px = OFFSTAGE_ROOM_PX;
        }
    }
    bounds_t bounds = on_screen(e);
    bounds.min_x -= e->offstage_px;
    bounds.max_x += e->offstage_px;
    bounds.min_y -= e->offstage_top_px;
    bounds.max_y += e->offstage_bottom_px;
    keep_pair_inside(pose, &bounds);
    for (int side = 0; side < EYES_COUNT; side++) {
        keep_inside(&pose->eye[side], &bounds);
    }
}
