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

#include "constants.h"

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
    e->kept_top = eyes_follow(e, e->kept_top, e->occupied_top, dt_ms, BAND_CHANGE_MS);
    e->kept_bottom = eyes_follow(e, e->kept_bottom, e->occupied_bottom, dt_ms, BAND_CHANGE_MS);
    /* Each way out closes; a scene that still asks for it, where it is free, opens it again
     * this frame (eyes_stage_keep). */
    e->offstage_px = eyes_follow(e, e->offstage_px, 0.0f, dt_ms, OFFSTAGE_CLOSES_MS);
    e->offstage_top_px = eyes_follow(e, e->offstage_top_px, 0.0f, dt_ms, OFFSTAGE_CLOSES_MS);
    e->offstage_bottom_px = eyes_follow(e, e->offstage_bottom_px, 0.0f, dt_ms, OFFSTAGE_CLOSES_MS);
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

/*
 * A round screen (screen_round): the visible area is the disc inscribed in the screen's square.
 * Each eye is held by its rounded box (its bend counted in its height, as above), the farthest of
 * whose points from the disc's centre must stay within the disc. Moving a box along a line, that
 * distance is a convex function of the move, so the moves that keep a pair in the disc are one
 * interval: halving it finds its end.
 */
typedef struct {
    float x;
    float y;
    float radius;
} disc_t;

/** Halvings of a move: a sixty-five-thousandth of it, under a hundredth of a pixel. */
#define DISC_SEARCH_STEPS 16

static disc_t disc_of(const eyes_config_t *cfg, float inset)
{
    return (disc_t){
        .x = 0.5f * (float)cfg->screen_w,
        .y = 0.5f * (float)cfg->screen_h,
        .radius = 0.5f * fminf((float)cfg->screen_w, (float)cfg->screen_h) - inset,
    };
}

/* How far the farthest point of an eye, moved by (ox, oy), is from the disc's centre. */
static float reach_of(const eyes_shape_t *eye, float ox, float oy, const disc_t *disc)
{
    const float corner = clampf(eye->radius, 0.0f, fminf(eye->hw, eye->hh));
    const float top = eye->cy + oy - above(eye);
    const float bottom = eye->cy + oy + below(eye);
    /* Each held at nothing from below by a test a figure that is not a number goes through: an
     * eye that is nowhere is in no disc (fmaxf would answer 0 for it: at the disc's middle). */
    const float across = fabsf(eye->cx + ox - disc->x) + eye->hw - corner;
    const float down = fabsf(0.5f * (top + bottom) - disc->y) + 0.5f * (bottom - top) - corner;
    const float x = across < 0.0f ? 0.0f : across;
    const float y = down < 0.0f ? 0.0f : down;
    return sqrtf(x * x + y * y) + corner;
}

static bool pair_in_disc(const eyes_pose_t *pose, float ox, float oy, const disc_t *disc)
{
    return reach_of(&pose->eye[EYES_LEFT], ox, oy, disc) <= disc->radius &&
           reach_of(&pose->eye[EYES_RIGHT], ox, oy, disc) <= disc->radius;
}

bool eyes_stage_in_disc(const eyes_t *e, const eyes_pose_t *pose, float inset_px)
{
    const disc_t disc = disc_of(&e->cfg, inset_px);
    return pair_in_disc(pose, 0.0f, 0.0f, &disc);
}

/* The longest move along (dir_x, dir_y), up to `most`, that keeps the pair in the disc; 0 when
 * it is not in it where it is. */
static float room_along(const eyes_pose_t *pose, float dir_x, float dir_y, float most,
                        const disc_t *disc)
{
    if (!pair_in_disc(pose, 0.0f, 0.0f, disc)) {
        return 0.0f;
    }
    if (pair_in_disc(pose, most * dir_x, most * dir_y, disc)) {
        return most;
    }
    float inside = 0.0f;
    float outside = most;
    for (int step = 0; step < DISC_SEARCH_STEPS; step++) {
        const float middle = 0.5f * (inside + outside);
        if (pair_in_disc(pose, middle * dir_x, middle * dir_y, disc)) {
            inside = middle;
        } else {
            outside = middle;
        }
    }
    return inside;
}

/* The pair brought back towards the disc's centre, its two eyes together, by the least that puts
 * both in; a scene that takes the eyes away opens the disc as it opens the edges. */
static void keep_pair_in_disc(const eyes_t *e, eyes_pose_t *pose)
{
    disc_t disc = disc_of(&e->cfg, e->cfg.safe_margin_px);
    disc.radius += e->offstage_px;
    if (pair_in_disc(pose, 0.0f, 0.0f, &disc)) {
        return;
    }
    const float away_x = 0.5f * (pose->eye[EYES_LEFT].cx + pose->eye[EYES_RIGHT].cx) - disc.x;
    const float away_y = 0.5f * (pose->eye[EYES_LEFT].cy + pose->eye[EYES_RIGHT].cy) - disc.y;
    const float away = sqrtf(away_x * away_x + away_y * away_y);
    float back = away; /* a pair too large for the disc anywhere goes to its middle */
    if (away > 0.0f) {
        eyes_pose_t moved = *pose;
        for (int side = 0; side < EYES_COUNT; side++) {
            moved.eye[side].cx -= away_x;
            moved.eye[side].cy -= away_y;
        }
        /* From the middle, how far out along the way the pair came it may stay. */
        back = away - room_along(&moved, away_x / away, away_y / away, away, &disc);
    }
    const float scale = away > 0.0f ? back / away : 0.0f;
    for (int side = 0; side < EYES_COUNT; side++) {
        pose->eye[side].cx -= away_x * scale;
        pose->eye[side].cy -= away_y * scale;
    }
}

void eyes_stage_rest_pair(const eyes_t *e, float spread, eyes_pose_t *out)
{
    const eyes_config_t *cfg = &e->cfg;
    *out = (eyes_pose_t){0};
    for (int side = 0; side < EYES_COUNT; side++) {
        out->eye[side] = (eyes_shape_t){
            .cx = 0.5f * (float)cfg->screen_w + (side == EYES_LEFT ? -0.5f : 0.5f) * spread,
            .cy = cfg->center_y_px,
            .hw = cfg->half_width_px,
            .hh = cfg->half_height_px,
            .radius = EYES_RADIUS_RATIO * fminf(cfg->half_width_px, cfg->half_height_px),
        };
    }
}

/*
 * Whether the pair at rest fits is the disc's own answer (eyes_stage_in_disc), as for any pose.
 * How far it may then move is a closed case of reach_of: two unbent boxes, alike, either side of
 * the disc's middle. The farthest point of the eye on the way is its corner's circle: its centre
 * (across, down) from the disc's, plus the corner. Each room is where that centre meets the
 * circle the corner leaves it, read off Pythagoras: no search, each frame gravity asks. The test
 * holds each room to the disc's answer: moved by it the pair fits, a little further it does not.
 * To either side and up: nothing makes the pair fall down the screen (eyes.c, gravity_pull).
 */
void eyes_stage_round_rooms(const eyes_t *e, float spread, float floor_px, float *room_x,
                            float *room_up)
{
    const eyes_config_t *cfg = &e->cfg;
    eyes_pose_t rest;
    eyes_stage_rest_pair(e, spread, &rest);
    *room_x = 0.0f;
    *room_up = 0.0f;
    if (!eyes_stage_in_disc(e, &rest, floor_px)) {
        return; /* past the arc where it rests (or no number): nowhere to fall to */
    }
    const disc_t disc = disc_of(cfg, floor_px);
    const float corner = rest.eye[EYES_RIGHT].radius;
    const float reach = disc.radius - corner; /* where a corner's centre may be */
    const float across = fabsf(0.5f * spread) + cfg->half_width_px - corner;
    const float tall = cfg->half_height_px - corner;
    const float lower = cfg->center_y_px - disc.y; /* the pair's line under the disc's middle */
    const float down = fabsf(lower) + tall;
    const float most = (float)(cfg->screen_w > cfg->screen_h ? cfg->screen_w : cfg->screen_h);
    /* The disc said it fits: what is under each root is not negative but for a rounding. */
    const float half_chord = sqrtf(fmaxf(reach * reach - across * across, 0.0f)) - tall;
    *room_x = clampf(sqrtf(fmaxf(reach * reach - down * down, 0.0f)) - across, 0.0f, most);
    *room_up = clampf(half_chord + lower, 0.0f, most);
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
    if (e->cfg.screen_round) {
        keep_pair_in_disc(e, pose);
    }
}
