/*
 * eyes_core - the face: what is sensed, the springs, the geometry of the frame, what changed.
 *
 * The director says what the face is asked to show; this file takes the animated values there
 * and turns them into two eye shapes and the shapes of the gags, snapped to a grid so that a
 * change nobody could see costs no transfer.
 *
 * What makes the eyes look alive rather than computed is mostly here: nothing jumps (every
 * value goes through a spring or a follower), the two eyes are never perfectly in step, the lids
 * follow the gaze, a blink and a hop flatten the eye a little, and a voice moves it smoothly.
 */
#include "eyes_internal.h"

#include <math.h>
#include <string.h>

#include "constants.h"
#include "eyes/eyes_profile.h"

/* A measurement build times the update section by section (eyes_profile.h); in use, the marks
 * are nothing. */
#if EYES_PROFILE_SECTIONS
static uint32_t (*s_profile_clock)(void);
static eyes_profile_t s_profile;
static uint32_t s_profile_at;

#define PROFILE_BEGIN()                                                                  \
    do {                                                                                 \
        if (s_profile_clock != NULL) {                                                   \
            s_profile_at = s_profile_clock();                                            \
            s_profile.updates++;                                                         \
        }                                                                                \
    } while (0)
#define PROFILE_MARK(section)                                                            \
    do {                                                                                 \
        if (s_profile_clock != NULL) {                                                   \
            const uint32_t profile_now = s_profile_clock();                              \
            s_profile.ticks[section] += profile_now - s_profile_at;                      \
            s_profile_at = profile_now;                                                  \
        }                                                                                \
    } while (0)

void eyes_profile_set_clock(uint32_t (*clock)(void))
{
    s_profile_clock = clock;
    memset(&s_profile, 0, sizeof(s_profile));
}

void eyes_profile_take(eyes_profile_t *out)
{
    *out = s_profile;
    memset(&s_profile, 0, sizeof(s_profile));
}

const char *eyes_profile_name(eyes_section_t section)
{
    static const char *const k_names[EYES_SECTION_COUNT] = {
        "sensed", "mood", "director", "rest", "gains", "drive", "acting", "stage", "pose", "shapes",
    };
    return (unsigned)section < EYES_SECTION_COUNT ? k_names[section] : "?";
}

uint32_t eyes_profile_now(void)
{
    return s_profile_clock != NULL ? s_profile_clock() : 0u;
}

void eyes_profile_drawn(eyes_drawn_t part, uint32_t ticks)
{
    s_profile.drawn[part] += ticks;
}

void eyes_profile_prepared(void)
{
    s_profile.eyes_prepared++;
}

const char *eyes_profile_drawn_name(eyes_drawn_t part)
{
    static const char *const k_names[EYES_DRAWN_COUNT] = {
        "outline", "cells", "blur", "clear", "ramps", "flats", "blocks",
    };
    return (unsigned)part < EYES_DRAWN_COUNT ? k_names[part] : "?";
}
#else
#define PROFILE_BEGIN() ((void)0)
#define PROFILE_MARK(section) ((void)0)
#endif

#define PI 3.1415927f
#define TWO_PI 6.2831853f
/** A step longer than this is a stalled clock; it is played as this much. */
#define MAX_STEP_US 1000000u
/** A value that follows another has arrived once this close. */
#define ARRIVED 1.0e-4f
/** Ages stop counting here, far past anything that reads them. */
#define AGE_CAP_MS 1.0e6f
/** A shape of a gag smaller than this is off screen. */
#define SPRITE_GONE 0.02f
/** Grids the shapes of the gags are snapped to. */
#define SPRITE_SCALE_QUANTUM (1.0f / 64.0f)
#define SPRITE_ANGLE_QUANTUM (1.0f / 128.0f)
/** How long breathing takes to change its depth when the face falls asleep or wakes. */
#define BREATH_CHANGE_MS 800.0f
/** A voice that makes the eyes taller makes them this much narrower, for each part taller. */
#define VOICE_NARROWING 0.3f
/** Bounds of what a tool may ask of the edges while the face runs. */
#define SOFTNESS_MAX_PX 12.0f
#define FILLET_MAX_PX 32.0f
/** The fastest turn a hand gives a device, degrees a second: a reading beyond is that. */
#define MAX_TURN_DPS 2000.0f
/** However a tool sets it, a fast look never draws an eye out by more than this. */
#define STRETCH_MAX 0.5f
/** Turned, an eye is wholly held by the edge it fell against from this much of gravity along the
 *  screen (in g): flattened or drawn out, it keeps that side where it is. */
#define EDGE_HOLDS_FULL_G 0.4f

/* How each shape of a gag is shown: one cycle of its own animation, and its full size. */
typedef struct {
    float period_ms;
    float scale; /* 1 = the mask's own size */
} sprite_show_t;

static const sprite_show_t k_sprite_show[] = {
    [EYES_SPRITE_NONE] = {1000.0f, 0.0f},
    [EYES_SPRITE_HEART] = {900.0f, 1.15f},  /* a heartbeat */
    [EYES_SPRITE_SPIRAL] = {1600.0f, 1.2f}, /* one turn */
    [EYES_SPRITE_DROP] = {2400.0f, 0.45f},  /* the slide down the temple */
    [EYES_SPRITE_CROSS] = {1000.0f, 1.0f},  /* nothing: playing dead is not moving */
    [EYES_SPRITE_STAR] = {1500.0f, 0.60f},  /* once round the head */
};

_Static_assert(sizeof(k_sprite_show) / sizeof(k_sprite_show[0]) == EYES_SPRITE_KIND_COUNT,
               "every shape has its row");

static float clampf(float value, float low, float high)
{
    return value < low ? low : (value > high ? high : value);
}

/* NaN and values below zero answer 0; values above one answer 1. */
static float unit(float value)
{
    return value >= 0.0f ? (value <= 1.0f ? value : 1.0f) : 0.0f;
}

/* NaN answers 0; the rest is brought into -1..1. */
static float signed_unit(float value)
{
    if (value >= -1.0f) {
        return value <= 1.0f ? value : 1.0f;
    }
    return value < -1.0f ? -1.0f : 0.0f;
}

/* A rate of turn, in degrees a second, kept to what a hand can do; one that is not a number is
 * no turn. */
static float rate_of(float dps)
{
    return isfinite(dps) ? clampf(dps, -MAX_TURN_DPS, MAX_TURN_DPS) : 0.0f;
}

/* A value brought into a range; one that is not a number answers the low end. */
static float within(float value, float low, float high)
{
    return value >= low ? (value <= high ? value : high) : low;
}

static float wrap_unit(float phase)
{
    return phase - floorf(phase);
}

static float snap(float value, float quantum)
{
    return quantum > 0.0f ? roundf(value / quantum) * quantum : value;
}

/* The share of its way a follower of `time_ms` covers in `dt_ms`, kept for as long as the step
 * lasts: one for each time in use, whatever follows by it (eyes_kept_steps_t). A time changed
 * while it runs is another time; one more than are kept takes the place of the oldest. */
static float share_of(eyes_t *e, float dt_ms, float time_ms)
{
    eyes_kept_steps_t *kept = &e->kept;
    if (kept->follow_dt_ms != dt_ms) {
        kept->follow_dt_ms = dt_ms;
        kept->follow_count = 0;
        kept->follow_next = 0;
    }
    for (int i = 0; i < kept->follow_count; i++) {
        if (kept->follow[i].time_ms == time_ms) {
            return kept->follow[i].share;
        }
    }
    const float share = 1.0f - expf(-dt_ms / time_ms);
    uint8_t place = kept->follow_count;
    if (place < EYES_KEPT_FOLLOWS) {
        kept->follow_count++;
    } else {
        place = kept->follow_next;
        kept->follow_next = (uint8_t)((kept->follow_next + 1u) % EYES_KEPT_FOLLOWS);
    }
    kept->follow[place] = (eyes_kept_follow_t){.time_ms = time_ms, .share = share};
    kept->follows_worked_out++;
    return share;
}

float eyes_follow(eyes_t *e, float value, float target, float dt_ms, float time_ms)
{
    if (fabsf(target - value) < ARRIVED || !(time_ms > 0.0f)) {
        return target;
    }
    return value + (target - value) * share_of(e, dt_ms, time_ms);
}

static void at_least(float *value, float floor_value)
{
    if (!(*value >= floor_value)) { /* also true of a value that is not a number */
        *value = floor_value;
    }
}

/* --- Configuration -------------------------------------------------------------------------- */

void eyes_config_default(eyes_config_t *cfg, int screen_w, int screen_h)
{
    *cfg = (eyes_config_t){
        .screen_w = screen_w,
        .screen_h = screen_h,
        .spacing_px = EYES_SPACING_PX,
        .center_y_px = 0.5f * (float)screen_h - EYES_CENTER_ABOVE_MIDDLE_PX,
        .half_width_px = EYES_HALF_WIDTH_PX,
        .half_height_px = EYES_HALF_HEIGHT_PX,
        .gaze_range_x_px = EYES_GAZE_RANGE_X_PX,
        .gaze_range_y_px = EYES_GAZE_RANGE_Y_PX,
        .gaze_perspective = EYES_GAZE_PERSPECTIVE,
        .gaze_lid_follow = EYES_GAZE_LID_FOLLOW,
        .gaze_open_follow = EYES_GAZE_OPEN_FOLLOW,
        .gaze_home_percent = EYES_GAZE_HOME_PERCENT,
        .finger_gain = EYES_FINGER_GAIN,
        .finger_linger_ms = EYES_FINGER_LINGER_MS,
        .touch_margin_px = EYES_TOUCH_MARGIN_PX,
        .safe_margin_px = EYES_SAFE_MARGIN_PX,
        .render_quantum_px = EYES_RENDER_QUANTUM_PX,
        .edge_softness_px = EYES_EDGE_SOFTNESS_PX,
        .fillet_px = EYES_FILLET_PX,
        .lid_arch = EYES_LID_ARCH,
        .shape_spring = {EYES_SHAPE_SPRING_HZ, EYES_SHAPE_SPRING_DAMPING},
        .gaze_spring = {EYES_GAZE_SPRING_HZ, EYES_GAZE_SPRING_DAMPING},
        .gaze_slow_spring = {EYES_GAZE_SLOW_SPRING_HZ, EYES_GAZE_SLOW_SPRING_DAMPING},
        .lid_spring = {EYES_LID_SPRING_HZ, EYES_LID_SPRING_DAMPING},
        .motion_spring = {EYES_MOTION_SPRING_HZ, EYES_MOTION_SPRING_DAMPING},
        .snap_spring = {EYES_SNAP_SPRING_HZ, EYES_SNAP_SPRING_DAMPING},
        .ooze_spring = {EYES_OOZE_SPRING_HZ, EYES_OOZE_SPRING_DAMPING},
        .second_eye_lag_ms = EYES_SECOND_EYE_LAG_MS,
        .squash_gain = EYES_SQUASH_GAIN,
        .squash_max = EYES_SQUASH_MAX,
        .motion_squash_height = EYES_MOTION_SQUASH_HEIGHT,
        .motion_squash_width = EYES_MOTION_SQUASH_WIDTH,
        .jelly_spring = {EYES_JELLY_SPRING_HZ, EYES_JELLY_SPRING_DAMPING},
        .jelly_landing = EYES_JELLY_LANDING,
        .jelly_poke = EYES_JELLY_POKE,
        .jelly_blink_pop = EYES_JELLY_BLINK_POP,
        .gaze_lead_ms = EYES_GAZE_LEAD_MS,
        .gaze_lead_max_px = EYES_GAZE_LEAD_MAX_PX,
        .gaze_lid_lag_ms = EYES_GAZE_LID_LAG_MS,
        .depth_spread = EYES_DEPTH_SPREAD,
        .glance_min = EYES_GLANCE_MIN,
        .glance_wind_up = EYES_GLANCE_WIND_UP,
        .glance_wind_up_ms = EYES_GLANCE_WIND_UP_MS,
        .glance_arc = EYES_GLANCE_ARC,
        .glance_arc_ms = EYES_GLANCE_ARC_MS,
        .offstage_reach = EYES_OFFSTAGE_REACH,
        .blink_min_ms = EYES_BLINK_MIN_MS,
        .blink_max_ms = EYES_BLINK_MAX_MS,
        .blink_close_ms = EYES_BLINK_CLOSE_MS,
        .blink_hold_ms = EYES_BLINK_HOLD_MS,
        .blink_open_ms = EYES_BLINK_OPEN_MS,
        .blink_offset_min_ms = EYES_BLINK_OFFSET_MIN_MS,
        .blink_offset_max_ms = EYES_BLINK_OFFSET_MAX_MS,
        .blink_double_percent = EYES_BLINK_DOUBLE_PERCENT,
        .blink_double_gap_min_ms = EYES_BLINK_DOUBLE_GAP_MIN_MS,
        .blink_double_gap_max_ms = EYES_BLINK_DOUBLE_GAP_MAX_MS,
        .blink_partial_percent = EYES_BLINK_PARTIAL_PERCENT,
        .blink_partial_depth = EYES_BLINK_PARTIAL_DEPTH,
        .blink_squash = EYES_BLINK_SQUASH,
        .blink_line_px = EYES_BLINK_LINE_PX,
        .blink_meet = EYES_BLINK_MEET,
        .blink_bend = EYES_BLINK_BEND,
        .blink_saccade_jump = EYES_BLINK_SACCADE_JUMP,
        .blink_face_change = EYES_BLINK_FACE_CHANGE,
        .blink_face_change_min_ms = EYES_BLINK_FACE_CHANGE_MIN_MS,
        .saccade_min_ms = EYES_SACCADE_MIN_MS,
        .saccade_max_ms = EYES_SACCADE_MAX_MS,
        .micro_saccade_min_ms = EYES_MICRO_SACCADE_MIN_MS,
        .micro_saccade_max_ms = EYES_MICRO_SACCADE_MAX_MS,
        .micro_saccade_reach = EYES_MICRO_SACCADE_REACH,
        .idle_scene_min_ms = EYES_IDLE_SCENE_MIN_MS,
        .idle_scene_max_ms = EYES_IDLE_SCENE_MAX_MS,
        .scene_encore_percent = EYES_SCENE_ENCORE_PERCENT,
        .scene_encore_min_ms = EYES_SCENE_ENCORE_MIN_MS,
        .scene_encore_max_ms = EYES_SCENE_ENCORE_MAX_MS,
        .scene_tempo_min = EYES_SCENE_TEMPO_MIN,
        .scene_tempo_max = EYES_SCENE_TEMPO_MAX,
        .scene_reach_min = EYES_SCENE_REACH_MIN,
        .scene_reach_max = EYES_SCENE_REACH_MAX,
        .sleep_after_ms = EYES_SLEEP_AFTER_MS,
        .drowsy_ms = EYES_DROWSY_MS,
        .drowsy_blink_slowness = EYES_DROWSY_BLINK_SLOWNESS,
        .drowsy_blink_rate = EYES_DROWSY_BLINK_RATE,
        .breath_period_ms = EYES_BREATH_PERIOD_MS,
        .breath_variation = EYES_BREATH_VARIATION,
        .breath_depth_variation = EYES_BREATH_DEPTH_VARIATION,
        .breath_inhale_share = EYES_BREATH_INHALE_SHARE,
        .breath_amplitude_px = EYES_BREATH_AMPLITUDE_PX,
        .breath_scale = EYES_BREATH_SCALE,
        .breath_width_share = EYES_BREATH_WIDTH_SHARE,
        .sleep_breath_period_ms = EYES_SLEEP_BREATH_PERIOD_MS,
        .sleep_breath_amplitude_px = EYES_SLEEP_BREATH_AMPLITUDE_PX,
        .drift_range_px = EYES_DRIFT_RANGE_PX,
        .drift_period_x_s = EYES_DRIFT_PERIOD_X_S,
        .drift_period_y_s = EYES_DRIFT_PERIOD_Y_S,
        .tilt_adapt_ms = EYES_TILT_ADAPT_MS,
        .marble_roll_full_g = EYES_MARBLE_ROLL_FULL_G,
        .marble_fling = EYES_MARBLE_FLING,
        .gravity_floor_px = EYES_GRAVITY_FLOOR_PX,
        .upside_down_from_g = EYES_UPSIDE_DOWN_FROM_G,
        .gravity_squeeze_px = EYES_GRAVITY_SQUEEZE_PX,
        .gravity_min_space_px = EYES_GRAVITY_MIN_SPACE_PX,
        .gravity_fall_px_s2 = EYES_GRAVITY_FALL_PX_S2,
        .gravity_bounce = EYES_GRAVITY_BOUNCE,
        .gravity_spring = {EYES_GRAVITY_SPRING_HZ, EYES_GRAVITY_SPRING_DAMPING},
        .tap_memory_ms = EYES_TAP_MEMORY_MS,
        .taps_to_annoy = EYES_TAPS_TO_ANNOY,
        .taps_to_anger = EYES_TAPS_TO_ANGER,
        .strokes_to_love = EYES_STROKES_TO_LOVE,
        .dizzy_ms = EYES_DIZZY_MS,
        .sound_attack_ms = EYES_SOUND_ATTACK_MS,
        .sound_release_ms = EYES_SOUND_RELEASE_MS,
        .speak_open_gain = EYES_SPEAK_OPEN_GAIN,
        .hear_open_gain = EYES_HEAR_OPEN_GAIN,
        .speak_smile_gain = EYES_SPEAK_SMILE_GAIN,
        .speak_bob_px = EYES_SPEAK_BOB_PX,
        .speak_beat_px = EYES_SPEAK_BEAT_PX,
        .phrase_ms = EYES_PHRASE_MS,
        .emphasis_level = EYES_EMPHASIS_LEVEL,
        .emphasis_gain = EYES_EMPHASIS_GAIN,
        .emphasis_every_ms = EYES_EMPHASIS_EVERY_MS,
        .emphasis_fade_ms = EYES_EMPHASIS_FADE_MS,
        .listen_level = EYES_LISTEN_LEVEL,
        .listen_nod_min_ms = EYES_LISTEN_NOD_MIN_MS,
        .listen_nod_max_ms = EYES_LISTEN_NOD_MAX_MS,
        .mood_rest = {EYES_MOOD_REST_PLEASURE, EYES_MOOD_REST_AROUSAL, EYES_MOOD_REST_DOMINANCE,
                      EYES_MOOD_REST_CURIOSITY, EYES_MOOD_REST_ENGAGEMENT},
        .mood_settle_ms = {EYES_MOOD_PLEASURE_SETTLE_MS, EYES_MOOD_AROUSAL_SETTLE_MS,
                           EYES_MOOD_DOMINANCE_SETTLE_MS, EYES_MOOD_CURIOSITY_SETTLE_MS,
                           EYES_MOOD_ENGAGEMENT_SETTLE_MS},
        .mood_day_swing = EYES_MOOD_DAY_SWING,
        .mood_bond_swing = EYES_MOOD_BOND_SWING,
        .sprites = NULL,
    };
}

/* A duration the engine divides by is never zero, whatever the configuration says. */
static void sanitize(eyes_config_t *cfg)
{
    if (cfg->screen_w < 2) {
        cfg->screen_w = 2;
    }
    if (cfg->screen_h < 2) {
        cfg->screen_h = 2;
    }
    at_least(&cfg->blink_close_ms, 1.0f);
    at_least(&cfg->blink_open_ms, 1.0f);
    at_least(&cfg->breath_period_ms, 1.0f);
    at_least(&cfg->sleep_breath_period_ms, 1.0f);
    /* A breath has both halves, and no draw makes one last nothing. */
    cfg->breath_inhale_share = within(cfg->breath_inhale_share, 0.1f, 0.9f);
    cfg->breath_variation = within(cfg->breath_variation, 0.0f, 0.5f);
    cfg->breath_depth_variation = within(cfg->breath_depth_variation, 0.0f, 0.5f);
    at_least(&cfg->drift_period_x_s, 1.0f);
    at_least(&cfg->drift_period_y_s, 1.0f);
    at_least(&cfg->tilt_adapt_ms, 1.0f);
    at_least(&cfg->marble_roll_full_g, 0.05f);
    at_least(&cfg->sound_attack_ms, 1.0f);
    at_least(&cfg->sound_release_ms, 1.0f);
    at_least(&cfg->emphasis_fade_ms, 1.0f);
    /* A performance stays the scene it is: its pace and its reach within bounds, in order. */
    cfg->scene_tempo_min = within(cfg->scene_tempo_min, 0.5f, 2.0f);
    cfg->scene_tempo_max = within(cfg->scene_tempo_max, cfg->scene_tempo_min, 2.0f);
    cfg->scene_reach_min = within(cfg->scene_reach_min, 0.25f, 1.5f);
    cfg->scene_reach_max = within(cfg->scene_reach_max, cfg->scene_reach_min, 1.5f);
    cfg->scene_encore_percent = within(cfg->scene_encore_percent, 0.0f, 100.0f);
    at_least(&cfg->scene_encore_min_ms, 0.0f);
    at_least(&cfg->scene_encore_max_ms, cfg->scene_encore_min_ms);
    /* A mood rests inside its bounds, and leans back to its rest in some time. */
    cfg->mood_rest.pleasure = signed_unit(cfg->mood_rest.pleasure);
    cfg->mood_rest.arousal = signed_unit(cfg->mood_rest.arousal);
    cfg->mood_rest.dominance = signed_unit(cfg->mood_rest.dominance);
    cfg->mood_rest.curiosity = unit(cfg->mood_rest.curiosity);
    cfg->mood_rest.engagement = unit(cfg->mood_rest.engagement);
    at_least(&cfg->mood_settle_ms.pleasure, 1.0f);
    at_least(&cfg->mood_settle_ms.arousal, 1.0f);
    at_least(&cfg->mood_settle_ms.dominance, 1.0f);
    at_least(&cfg->mood_settle_ms.curiosity, 1.0f);
    at_least(&cfg->mood_settle_ms.engagement, 1.0f);
    cfg->mood_day_swing = within(cfg->mood_day_swing, 0.0f, 1.0f);
    cfg->mood_bond_swing = within(cfg->mood_bond_swing, 0.0f, 1.0f);
    /* The acting's settings are bounded where they are read (acting.c, compose_eyes): a tool
     * changes them while the face runs. */
}

eyes_config_t *eyes_tunables(eyes_t *e)
{
    return &e->cfg;
}

/* --- The frame's geometry ------------------------------------------------------------------- */

static float drift_of(const eyes_t *e, float phase)
{
    return e->cfg.drift_range_px * sinf(TWO_PI * phase);
}

/* How far the device is turned from standing: 0 upright, 1 a quarter turn or more. It grows
 * slowly at first, so a slight tilt hardly makes the eyes fall. */
static float turned_of(float gravity_x, float gravity_y)
{
    const float strength = sqrtf(gravity_x * gravity_x + gravity_y * gravity_y);
    return strength > 0.0f ? unit(1.0f - gravity_y / strength) : 0.0f;
}

/* How far upside down the device is held, 0..1: not at all until gravity pulls towards the top
 * edge by the setting's much, wholly standing on its head. But for a scene it is the one thing
 * that takes the eyes from their height (the owner, 2026-12-22): lying on a desk that leans
 * towards its top edge, or taken in hand from there, the device is not upside down. */
static float upside_down_of(const eyes_config_t *cfg, float gravity_y)
{
    const float from = within(cfg->upside_down_from_g, 0.0f, 0.95f);
    return unit((-gravity_y - from) / (1.0f - from));
}

/* The breath that begins: its length and depth, never quite those of the last one. */
static void next_breath(eyes_t *e)
{
    const eyes_config_t *cfg = &e->cfg;
    const float period_ms =
        e->asleep ? cfg->sleep_breath_period_ms
                  : cfg->breath_period_ms * eyes_mood_pace(e, EYES_MOOD_BREATH_PACE);
    e->breath_length_ms =
        period_ms *
        (1.0f + eyes_rng_range(&e->breath_rng, -cfg->breath_variation, cfg->breath_variation));
    e->breath_depth = 1.0f + eyes_rng_range(&e->breath_rng, -cfg->breath_depth_variation,
                                            cfg->breath_depth_variation);
}

/* One breath, from its start: in, the quicker part, then out; from -1 to 1 and back, eased at
 * both turns (no jerk where the breath changes direction). */
static float breath_shape(float phase, float inhale_share)
{
    if (phase < inhale_share) {
        return -cosf(PI * phase / inhale_share);
    }
    return cosf(PI * (phase - inhale_share) / (1.0f - inhale_share));
}

/* The lift a loud moment of speech gives the eyes: up in a tenth of a second, down as gently. */
static float emphasis_of(const eyes_t *e)
{
    const float rise_ms = 0.5f * e->cfg.emphasis_fade_ms;
    const float t = e->emphasis_age_ms / rise_ms;
    return t < 12.0f ? t * expf(1.0f - t) : 0.0f;
}

static void compose_eyes(eyes_t *e, const eyes_directive_t *d)
{
    const eyes_config_t *cfg = &e->cfg;
    /* Where the gaze takes the eyes (a scene may take them off the screen: further than its
     * range), and what it makes of their shape (within its range: an eye that leaves the screen
     * is the eye it was at the edge). */
    const float look_x = e->look_x.value;
    const float look_y = e->look_y.value;
    const float seen_x = clampf(look_x, -1.0f, 1.0f);
    const float merge = unit(e->merge.value);
    const float breath = breath_shape(e->breath_phase, cfg->breath_inhale_share) *
                         e->breath_depth * e->breath_share;
    const float squash = clampf(e->squash.value, -1.0f, 1.0f);

    /* A fast move of the gaze draws the eyes out along it and squeezes them across by as much:
     * the smear an animator draws, the same eye pulled (its area kept). */
    const float most = clampf(cfg->squash_max, 0.0f, STRETCH_MAX);
    const float along_x = fminf(fabsf(e->look_x.velocity) * fmaxf(cfg->squash_gain, 0.0f), most);
    const float along_y = fminf(fabsf(e->look_y.velocity) * fmaxf(cfg->squash_gain, 0.0f), most);
    const float stretch_x = (1.0f + along_x) / (1.0f + along_y);
    const float stretch_y = (1.0f + along_y) / (1.0f + along_x);

    /* A voice makes the eyes taller with its loudness; while speaking, it lifts the whole face
     * syllable by syllable, an accent (a loud moment) beats it up and makes the eyes taller for
     * an instant, and the smile follows the words. */
    float open = 0.0f;
    float smile = 0.0f;
    float lift = 0.0f;
    float bob = 0.0f;
    if (d->sound == EYES_SOUND_MIC) {
        open = cfg->hear_open_gain * e->mic_envelope;
    } else if (d->sound == EYES_SOUND_VOICE) {
        open = cfg->speak_open_gain * e->voice_envelope;
        smile = cfg->speak_smile_gain * e->voice_envelope;
        const float accent = emphasis_of(e);
        lift = cfg->emphasis_gain * accent;
        bob = cfg->speak_bob_px * e->voice_envelope + cfg->speak_beat_px * accent;
    }

    /* The lids follow the gaze, a moment after the eye: lower when it goes down, the eyes taller
     * when it goes up. */
    const float lid_look = e->lid_look_y;
    const float lids_down = cfg->gaze_lid_follow * (lid_look > 0.0f ? lid_look : 0.0f);
    const float gaze_open = 1.0f + cfg->gaze_open_follow * (lid_look < 0.0f ? -lid_look : 0.0f);

    /* A breath in swells the eyes and lifts them; a breath out lets them down. */
    const float width = (1.0f - VOICE_NARROWING * open) * stretch_x *
                        (1.0f + cfg->breath_scale * cfg->breath_width_share * breath) *
                        (1.0f + cfg->motion_squash_width * squash);
    const float height = (1.0f + open) * (1.0f + lift) * stretch_y * gaze_open *
                         (1.0f + cfg->breath_scale * breath) *
                         (1.0f - cfg->motion_squash_height * squash);
    const float centre_x = 0.5f * (float)cfg->screen_w + look_x * cfg->gaze_range_x_px +
                           drift_of(e, e->drift_phase_x) + e->offset_x.value;
    const float centre_y = cfg->center_y_px + look_y * cfg->gaze_range_y_px +
                           drift_of(e, e->drift_phase_y) - e->breath_reach_px * breath +
                           e->offset_y.value - bob;
    /* In a look to a side the eye on that side leads; the other is this far behind. */
    const float lead = eyes_acting_lead_px(e);
    /* The edge the eyes have fallen against, when the device is turned: the low side, or the top
     * upside down (gravity_pull), as wholly as they are on their way to it; standing or lying
     * flat, none. */
    const float turned = turned_of(e->inputs.gravity_x, e->inputs.gravity_y);
    const float hold_x = turned * e->inputs.gravity_x / EDGE_HOLDS_FULL_G;
    const float hold_y = -upside_down_of(cfg, e->inputs.gravity_y) / EDGE_HOLDS_FULL_G;
    float blinks[EYES_COUNT];
    float aside[EYES_COUNT]; /* how far each eye is from its place in the pair, across ... */
    float below[EYES_COUNT]; /* ... and down */
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_channels_t *c = &e->channels[side];
        const float outwards = side == EYES_LEFT ? -1.0f : 1.0f;
        blinks[side] = eyes_blink_amount(e, side);
        /* The eye on the side of the gaze is bigger, the other smaller. */
        const float size = 1.0f + outwards * cfg->gaze_perspective * seen_x;
        eyes_shape_t *shape = &e->pose_next.eye[side];
        shape->hw = cfg->half_width_px * fmaxf(c->sx.value, 0.0f) * size * width;
        shape->hh = cfg->half_height_px * fmaxf(c->sy.value, 0.0f) * size * height *
                    (1.0f - cfg->blink_squash * blinks[side]);
        /* An eye is jelly: a blow leaves it wider and shorter, or the reverse, for a moment,
         * against what holds it. Where gravity took it, and the look it trails in, move it too. */
        float held_x;
        float held_y;
        eyes_acting_shape(e, side, hold_x, hold_y, &shape->hw, &shape->hh, &held_x, &held_y);
        const float behind = side == EYES_LEFT ? fmaxf(lead, 0.0f) : fminf(lead, 0.0f);
        aside[side] = e->drop_x[side].value + held_x - behind;
        below[side] = e->drop_y[side].value + held_y;
    }
    /* Whatever brings the eyes closer, the one above falls onto the other no closer than a dark
     * space, however wide the two are now. Eyes that grow part, as a face that comes near. */
    const float spacing = eyes_acting_spacing(e);
    const float widths = e->pose_next.eye[EYES_LEFT].hw + e->pose_next.eye[EYES_RIGHT].hw;
    const float closest = fmaxf(spacing - widths - fmaxf(cfg->gravity_min_space_px, 0.0f), 0.0f);
    const float closer = aside[EYES_LEFT] - aside[EYES_RIGHT];
    const float spread = closer > closest ? 0.5f * (closer - closest) : 0.0f;
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_channels_t *c = &e->channels[side];
        const float outwards = side == EYES_LEFT ? -1.0f : 1.0f;
        eyes_shape_t *shape = &e->pose_next.eye[side];
        shape->cx = centre_x + outwards * 0.5f * spacing * (1.0f - merge) + aside[side] +
                    outwards * spread;
        shape->cy = centre_y + c->dy.value * cfg->half_height_px + below[side];
        /* A bent eye reaches past its box, up or down: where it may be counts that reach. */
        shape->bend = (c->bend.value + cfg->blink_bend * blinks[side]) * cfg->half_height_px;
    }
    /* On the screen and out of what else is on it, but for a scene that takes them off it. */
    eyes_stage_keep(e, &e->pose_next, d->offstage);
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_channels_t *c = &e->channels[side];
        const float blink = blinks[side];
        eyes_shape_t *shape = &e->pose_next.eye[side];
        shape->radius = unit(c->radius.value) * fminf(shape->hw, shape->hh);

        /* A blink brings the two lids together on a thin line, a little below the middle of
         * the eye: a closed eye is a line that hangs slightly, never an absent eye. A lid that
         * an expression already holds beyond that place stays, and the other one comes to it. */
        const float tall = 2.0f * shape->hh;
        const float line = tall > 0.0f ? unit(cfg->blink_line_px / tall) : 0.0f;
        const float lid = unit(c->lid_top.value + lids_down);
        const float cheek = unit(c->lid_bottom.value + smile);
        const float top_closed =
            fmaxf(lid, fminf(unit(cfg->blink_meet) - 0.5f * line, 1.0f - cheek - line));
        const float bottom_closed = fmaxf(cheek, 1.0f - top_closed - line);
        shape->lid_top = lid + (top_closed - lid) * blink;
        shape->lid_bottom = cheek + (bottom_closed - cheek) * blink;
        shape->lid_top_tilt = c->tilt.value * (1.0f - blink);
        shape->lid_bottom_curve = clampf(c->curve.value, -1.0f, 2.0f) * (1.0f - blink);
        /* A lowered lid is an arc, the more so the more it hides; closed, it is the line. */
        shape->lid_top_arch =
            within(cfg->lid_arch, 0.0f, 1.0f) * shape->lid_top * tall * (1.0f - blink);
        shape->fillet = within(cfg->fillet_px, 0.0f, FILLET_MAX_PX);
    }
    e->pose_next.softness = within(cfg->edge_softness_px, 1.0f, SOFTNESS_MAX_PX);
    eyes_pose_quantize(&e->pose_next, cfg->render_quantum_px);
    e->frame_ready = false;
}

/* The outlines of the frame to draw: built for the eyes whose shape changed since the last
 * frame that was drawn, and only when a frame is drawn. */
void eyes_prepare(eyes_t *e)
{
    if (e->frame_ready) {
        return;
    }
    const eyes_pose_t *pose = &e->pose_next;
    const bool softened = pose->softness != e->pose_built.softness;
    for (int side = 0; side < EYES_COUNT; side++) {
        if (softened ||
            memcmp(&pose->eye[side], &e->pose_built.eye[side], sizeof(pose->eye[side])) != 0) {
            eyes_frame_build_eye(&pose->eye[side], (eyes_side_t)side, pose->softness,
                                 &e->frame_next);
            e->outlines_built++;
        }
    }
    e->pose_built = *pose;
    e->frame_ready = true;
}

uint32_t eyes_outlines_built(const eyes_t *e)
{
    return e->outlines_built;
}

/* --- The shapes of the gags ----------------------------------------------------------------- */

/* A smooth pulse over part of a cycle. */
static float pulse(float phase, float start, float width)
{
    const float u = (phase - start) / width;
    if (u <= 0.0f || u >= 1.0f) {
        return 0.0f;
    }
    const float s = sinf(PI * u);
    return s * s;
}

static void place(eyes_t *e, int slot, uint8_t kind, float x, float y, float scale, float angle)
{
    const float quantum = e->cfg.render_quantum_px;
    const float snapped = snap(scale, SPRITE_SCALE_QUANTUM);
    if (!(snapped > 0.0f)) {
        return;
    }
    e->sprites_next[slot] = (eyes_sprite_instance_t){
        .kind = kind,
        .x = snap(x, quantum),
        .y = snap(y, quantum),
        .scale = snapped,
        .angle = snap(angle, SPRITE_ANGLE_QUANTUM),
    };
}

static void compose_sprites(eyes_t *e, const eyes_directive_t *d, const eyes_spring_gain_t *shape,
                            float dt_ms)
{
    const eyes_config_t *cfg = &e->cfg;
    memset(e->sprites_next, 0, sizeof(e->sprites_next));
    if (cfg->sprites == NULL) {
        return;
    }
    if (d->sprite != EYES_SPRITE_NONE && d->sprite < EYES_SPRITE_KIND_COUNT) {
        if (e->sprite_kind != d->sprite) {
            e->sprite_kind = d->sprite;
            e->sprite_phase = 0.0f;
        }
        e->sprite_scale.target = 1.0f;
    } else {
        e->sprite_scale.target = 0.0f;
    }
    eyes_spring_apply(&e->sprite_scale, shape);
    if (e->sprite_kind == EYES_SPRITE_NONE) {
        return;
    }
    if (e->sprite_scale.target == 0.0f && e->sprite_scale.value < SPRITE_GONE) {
        /* Shrunk away: the shape is gone until a scene asks for one again. */
        e->sprite_kind = EYES_SPRITE_NONE;
        e->sprite_scale.value = 0.0f;
        e->sprite_scale.velocity = 0.0f;
        return;
    }
    const sprite_show_t *show = &k_sprite_show[e->sprite_kind];
    e->sprite_phase = wrap_unit(e->sprite_phase + dt_ms / show->period_ms);
    const float phase = e->sprite_phase;
    const float size = show->scale * fmaxf(e->sprite_scale.value, 0.0f);
    /* The shapes stand where the eyes are at rest, gravity (the marbles) included, and move as
     * the face's motion moves it: dizzy spirals reel with the head. */
    const float centre_x = 0.5f * (float)cfg->screen_w + drift_of(e, e->drift_phase_x) +
                           0.5f * (e->drop_x[EYES_LEFT].value + e->drop_x[EYES_RIGHT].value) +
                           e->offset_x.value;
    const float centre_y = cfg->center_y_px + drift_of(e, e->drift_phase_y) +
                           0.5f * (e->drop_y[EYES_LEFT].value + e->drop_y[EYES_RIGHT].value) +
                           e->offset_y.value;
    const float apart = 0.5f * fmaxf(cfg->spacing_px - (e->drop_x[EYES_LEFT].value -
                                                         e->drop_x[EYES_RIGHT].value),
                                     0.0f);
    switch (e->sprite_kind) {
    case EYES_SPRITE_HEART: {
        /* Two beats close together, then a rest; each heart leans outwards. */
        const float beat =
            1.0f + 0.12f * (pulse(phase, 0.0f, 0.22f) + 0.6f * pulse(phase, 0.28f, 0.22f));
        place(e, 0, EYES_SPRITE_HEART, centre_x - apart, centre_y, size * beat, -0.14f);
        place(e, 1, EYES_SPRITE_HEART, centre_x + apart, centre_y, size * beat, 0.14f);
        break;
    }
    case EYES_SPRITE_SPIRAL:
        /* The two spirals turn in opposite directions. */
        place(e, 0, EYES_SPRITE_SPIRAL, centre_x - apart, centre_y, size, TWO_PI * phase);
        place(e, 1, EYES_SPRITE_SPIRAL, centre_x + apart, centre_y, size, -TWO_PI * phase);
        break;
    case EYES_SPRITE_DROP:
        /* One drop, beside the right eye, sliding down. */
        place(e, 2, EYES_SPRITE_DROP, centre_x + apart + 0.9f * cfg->half_width_px,
              centre_y - 0.95f * cfg->half_height_px + 70.0f * phase, size, 0.0f);
        break;
    case EYES_SPRITE_CROSS:
        /* A cross for each eye, and not a move: once they are there, nothing is redrawn. */
        place(e, 0, EYES_SPRITE_CROSS, centre_x - apart, centre_y, size, 0.0f);
        place(e, 1, EYES_SPRITE_CROSS, centre_x + apart, centre_y, size, 0.0f);
        break;
    case EYES_SPRITE_STAR:
        /* Three stars going round over the eyes, on a ring seen from its side: the one in front
         * is the biggest, the ones behind smaller; each turns on itself. Low enough to pass under
         * the light and the hour, with eyes that look down a little (the scene's to do). */
        for (int i = 0; i < EYES_MAX_SPRITES; i++) {
            const float turn = TWO_PI * (phase + (float)i / (float)EYES_MAX_SPRITES);
            const float near = 0.5f + 0.5f * sinf(turn);
            place(e, i, EYES_SPRITE_STAR, centre_x + 1.3f * apart * cosf(turn),
                  centre_y - (1.72f - 0.22f * sinf(turn)) * cfg->half_height_px,
                  size * (0.62f + 0.38f * near), -2.0f * turn);
        }
        break;
    default:
        break;
    }
}

/* --- Animated values ------------------------------------------------------------------------ */

/* This frame's step of each kind of spring (eyes_spring.h: a face has some thirty springs and
 * these eight sets of parameters) and the share the eye that trails hears of: worked out when the
 * time between two frames or one of those settings changed, kept otherwise (eyes_kept_steps_t).
 * A display that keeps its rate gives the same step frame after frame. */
static const eyes_gains_t *steps_for(eyes_t *e, uint32_t dt_us, float dt_ms, float dt_s)
{
    const eyes_config_t *cfg = &e->cfg;
    eyes_kept_steps_t *kept = &e->kept;
    const eyes_spring_params_t springs[EYES_SPRING_KINDS] = {
        cfg->shape_spring,  cfg->lid_spring,     cfg->gaze_spring, cfg->gaze_slow_spring,
        cfg->motion_spring, cfg->gravity_spring, cfg->snap_spring, cfg->ooze_spring};
    if (kept->dt_us == dt_us && kept->lag_ms == cfg->second_eye_lag_ms &&
        memcmp(kept->springs, springs, sizeof(springs)) == 0) {
        return &kept->gains;
    }
    kept->dt_us = dt_us;
    kept->lag_ms = cfg->second_eye_lag_ms;
    memcpy(kept->springs, springs, sizeof(springs));
    eyes_spring_gain(&cfg->shape_spring, dt_s, &kept->gains.shape);
    eyes_spring_gain(&cfg->lid_spring, dt_s, &kept->gains.lid);
    eyes_spring_gain(&cfg->gaze_spring, dt_s, &kept->gains.gaze);
    eyes_spring_gain(&cfg->gaze_slow_spring, dt_s, &kept->gains.gaze_slow);
    eyes_spring_gain(&cfg->motion_spring, dt_s, &kept->gains.motion);
    eyes_spring_gain(&cfg->gravity_spring, dt_s, &kept->gains.gravity);
    eyes_spring_gain(&cfg->snap_spring, dt_s, &kept->gains.snap);
    eyes_spring_gain(&cfg->ooze_spring, dt_s, &kept->gains.ooze);
    kept->trailing =
        cfg->second_eye_lag_ms > 0.0f ? 1.0f - expf(-dt_ms / cfg->second_eye_lag_ms) : 1.0f;
    kept->worked_out++;
    return &kept->gains;
}

uint32_t eyes_steps_worked_out(const eyes_t *e)
{
    return e->kept.worked_out;
}

uint32_t eyes_follows_worked_out(const eyes_t *e)
{
    return e->kept.follows_worked_out;
}

static void spring_to(eyes_spring_t *spring, float target, const eyes_spring_gain_t *gain)
{
    spring->target = target;
    eyes_spring_apply(spring, gain);
}

/* The same for a value of an eye's shape: the eye that trails hears of a new place gradually,
 * `share` of the way each frame, and exactly once it is nearly there. */
static void shape_to(eyes_spring_t *spring, float target, float share,
                     const eyes_spring_gain_t *gain)
{
    const float gap = target - spring->target;
    spring->target = share >= 1.0f || fabsf(gap) < ARRIVED ? target : spring->target + gap * share;
    eyes_spring_apply(spring, gain);
}

/* --- The eyes as marbles: the rest they roll from ------------------------------------------- */

/** What is felt is smoothed over this long to tell how still the device is; it is still while
 *  what it feels stays this close to that (in g, both axes together), and settled once still
 *  this long. Moved from upright to flat or back, the rest follows over this time. */
#define MARBLE_CALM_MS 300.0f
#define MARBLE_STILL_G 0.03f
#define MARBLE_STILL_MS 800.0f
#define MARBLE_REBASE_MS 150.0f

typedef enum {
    POSTURE_UPRIGHT,
    POSTURE_FLAT,
    POSTURE_OTHER, /* on a side, upside down, in between */
} posture_kind_t;

/* How much of a posture is upright (1) and how much flat (1), to tell how the eyes roll. */
static float upright_share(float rest_x, float rest_y)
{
    const float held = sqrtf(rest_x * rest_x + rest_y * rest_y);
    if (!(held > 0.0f)) {
        return 0.0f;
    }
    /* Within 20 degrees of upright, whole; none from 35. */
    const float leaning = (rest_y / held - 0.8192f) / (0.9397f - 0.8192f);
    return unit(leaning) * unit(held / 0.5f);
}

static float flat_share(float rest_x, float rest_y)
{
    return 1.0f - unit(sqrtf(rest_x * rest_x + rest_y * rest_y) / 0.4f);
}

static posture_kind_t posture_kind(float gravity_x, float gravity_y)
{
    if (upright_share(gravity_x, gravity_y) >= 0.5f) {
        return POSTURE_UPRIGHT;
    }
    return flat_share(gravity_x, gravity_y) >= 0.5f ? POSTURE_FLAT : POSTURE_OTHER;
}

/*
 * Gravity: where the pair of eyes rests for the way the device is turned. Upright, the eyes are
 * where the face puts them; turned a quarter or more, they fall to the low edge, the eye above
 * onto the other; lying flat, nothing pulls them.
 *
 * And the two eyes are marbles (the owner, 17/12: « deux billes sur un plateau, je bouge le
 * plateau, elles bougent avec le mouvement »): what the device feels beyond the posture it has
 * settled into (a tilt or a push: the accelerometer feels both) rolls them at once, ACROSS the
 * screen, left and right: standing, along their place as on a shelf; lying flat, to the side
 * of the tray that is low. Held on a side, the fall above has them: no roll from a rest that
 * is neither. A twirl flings each one outwards, away from the other (`fling`, for each eye).
 *
 * They keep their HEIGHT through all of it (the owner, 2026-12-22: « sauf scène ou tête en bas,
 * laisser les yeux bien centrés verticalement. Notamment quand le device est posé à plat et que
 * je le prends en main »): no tilt, lift, push or twirl moves the pair up or down. One posture
 * does, upside down (upside_down_of): they fall to the top edge, which is then the low one.
 */
static void gravity_pull(const eyes_t *e, float *fall_x, float *fall_y, float *squeeze,
                         float *fling)
{
    const eyes_config_t *cfg = &e->cfg;
    const float gx = e->inputs.gravity_x;
    const float gy = e->inputs.gravity_y;
    /* Gravity's share in the screen's plane scales the fall: lying flat, none. */
    const float turned = turned_of(gx, gy);
    const float closest = fmaxf(cfg->spacing_px - 2.0f * cfg->half_width_px, 0.0f);
    *squeeze = clampf(cfg->gravity_squeeze_px, 0.0f, closest) * turned * fabsf(gx);
    const float floor_px = fmaxf(cfg->gravity_floor_px, 0.0f);
    float room_x;
    float room_up;
    if (cfg->screen_round) {
        /* The low edge is the disc's arc: the pair lands on it, wherever gravity takes it. */
        eyes_stage_round_rooms(e, cfg->spacing_px - *squeeze, floor_px, &room_x, &room_up);
    } else {
        const float reach_x = 0.5f * (cfg->spacing_px - *squeeze) + cfg->half_width_px;
        room_x = fmaxf(0.5f * (float)cfg->screen_w - floor_px - reach_x, 0.0f);
        room_up = fmaxf(cfg->center_y_px - cfg->half_height_px - floor_px, 0.0f);
    }
    const float change_x = (gx - e->gravity_rest_x) / cfg->marble_roll_full_g;
    /* Along the shelf while it stands, upright still; across the tray while it lies. */
    const float upright =
        upright_share(e->gravity_rest_x, e->gravity_rest_y) * upright_share(gx, gy);
    const float flat = flat_share(e->gravity_rest_x, e->gravity_rest_y);
    const float roll_x = clampf((upright + flat) * change_x, -1.0f, 1.0f);
    *fall_x = clampf(turned * gx * room_x + roll_x * room_x, -room_x, room_x);
    *fall_y = -upside_down_of(cfg, gy) * room_up;
    /* Twirled, the bowl holding each eye (the gravity spring) lets the turn's pull outwards,
     * the square of the turn (radians a second) times the distance from the axis, move it by
     * that pull over the bowl's stiffness; never off the screen. Turned in the screen's plane
     * or round its upright axis, each eye is flung away from the other. */
    const float spin = e->inputs.spin_dps * (PI / 180.0f);
    const float turn = e->inputs.turn_dps * (PI / 180.0f);
    const float bowl = TWO_PI * cfg->gravity_spring.frequency_hz;
    const float give = cfg->marble_fling / (bowl * bowl);
    const float across = give * (spin * spin + turn * turn) * 0.5f * cfg->spacing_px;
    *fling = clampf(across, 0.0f, fmaxf(room_x - fabsf(*fall_x), 0.0f));
}

/* Below this much pull along an axis, gravity does not make an eye fall: it is carried. */
#define FALL_MIN_PULL 0.2f
/* A place less than this far below an eye at rest is reached on the spring, not by a fall. */
#define FALL_MIN_PX 0.5f
/* A landing slower than this, in pixels per second, is a stop, not a bounce. */
#define BOUNCE_MIN_SPEED 40.0f
/* A fall is played in steps no longer than this, whatever the frame: no landing is missed. */
#define FALL_STEP_S 0.004f

/* Gravity along one axis of one eye. Towards a place lower down (the way gravity pulls) the eye
 * falls, faster and faster, and bounces when it lands, keeping a share of its speed; towards a
 * place higher up, or with little gravity along the axis, a spring carries it there. Returns the
 * speed it landed at this frame, in pixels a second (its hardest landing; 0 for none). */
static float fall_to(eyes_spring_t *body, float place, float pull, const eyes_config_t *cfg,
                     const eyes_spring_gain_t *carried, float dt_s)
{
    body->target = place;
    const float down = pull > 0.0f ? 1.0f : -1.0f;
    const float above = (place - body->value) * down; /* how far above its place it is */
    const bool rising = body->velocity * down < 0.0f;  /* going up, as after a bounce */
    const bool dropping = body->velocity * down > 0.0f;
    /* An eye still moving, up or down, falls until it lands, however close to its place: a
     * spring handed its speed would fly past it (measured 2026-12-17: 18 pixels). */
    const bool falls = fabsf(pull) >= FALL_MIN_PULL &&
                       (above > FALL_MIN_PX || (above >= 0.0f && (rising || dropping)));
    if (!falls) {
        eyes_spring_apply(body, carried);
        return 0.0f;
    }
    const float accel = fmaxf(cfg->gravity_fall_px_s2, 0.0f) * pull;
    const float keep = clampf(cfg->gravity_bounce, 0.0f, 0.9f);
    float landed = 0.0f;
    for (float left = dt_s; left > 0.0f;) {
        const float step = left < FALL_STEP_S ? left : FALL_STEP_S;
        left -= step;
        body->velocity += accel * step;
        body->value += body->velocity * step;
        if ((place - body->value) * down <= 0.0f && body->velocity * down > 0.0f) {
            /* Landed: on its place, going back up with a share of its speed, or at rest. */
            body->value = place;
            landed = fmaxf(landed, fabsf(body->velocity));
            const float speed = fabsf(body->velocity) * keep;
            body->velocity = speed >= BOUNCE_MIN_SPEED ? -down * speed : 0.0f;
            if (body->velocity == 0.0f) {
                break;
            }
        }
    }
    return landed;
}

static void drive(eyes_t *e, const eyes_directive_t *d, const eyes_gains_t *gains, float dt_s)
{
    const eyes_config_t *cfg = &e->cfg;
    const eyes_expr_t *expression = eyes_expr_get(d->expression);
    /* In a change of face one eye, drawn each time, trails the other by a moment: two eyes
     * never move as one machine. */
    if (d->expression != e->driven_expression || d->mirror != e->driven_mirror) {
        e->driven_expression = d->expression;
        e->driven_mirror = d->mirror;
        e->late_eye = (uint8_t)(eyes_rng_next(&e->rng) & 1u);
    }
    const float trailing = e->kept.trailing;
    /* A gag may give the change of face a pace of its own: the whole of it, lids included. */
    const eyes_spring_gain_t *pace = d->snap ? &gains->snap : d->ooze ? &gains->ooze : NULL;
    const eyes_spring_gain_t *shape = pace != NULL ? pace : &gains->shape;
    const eyes_spring_gain_t *lid = pace != NULL ? pace : &gains->lid;
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_expr_eye_t *to = &expression->eye[d->mirror ? 1 - side : side];
        eyes_channels_t *c = &e->channels[side];
        const float share = side == e->late_eye ? trailing : 1.0f;
        shape_to(&c->sx, to->sx, share, shape);
        shape_to(&c->sy, to->sy, share, shape);
        shape_to(&c->radius, to->radius, share, shape);
        shape_to(&c->dy, to->dy, share, shape);
        shape_to(&c->bend, to->bend, share, shape);
        shape_to(&c->lid_top, to->lid_top, share, lid);
        shape_to(&c->tilt, to->tilt, share, lid);
        shape_to(&c->lid_bottom, to->lid_bottom, share, lid);
        shape_to(&c->curve, to->curve, share, lid);
    }
    const eyes_spring_gain_t *gaze = d->slow_gaze ? &gains->gaze_slow : &gains->gaze;
    if (d->jump) {
        /* Behind the screen, from one of its sides to the other: there at once, and nothing of
         * the way across is ever drawn. */
        e->look_x = (eyes_spring_t){.value = d->look_x, .target = d->look_x};
        e->look_y = (eyes_spring_t){.value = d->look_y, .target = d->look_y};
    }
    spring_to(&e->look_x, d->look_x, gaze);
    spring_to(&e->look_y, d->look_y, gaze);
    spring_to(&e->offset_x, d->offset_x, &gains->motion);
    spring_to(&e->offset_y, d->offset_y, &gains->motion);
    spring_to(&e->squash, d->squash, &gains->motion);
    spring_to(&e->merge, d->merge ? 1.0f : 0.0f, &gains->shape);
    /* Eyes an expression makes wider are a face that comes near: they part as they grow. */
    spring_to(&e->depth, eyes_acting_depth(expression), shape);
    float fall_x;
    float fall_y;
    float squeeze;
    float fling;
    gravity_pull(e, &fall_x, &fall_y, &squeeze, &fling);
    for (int side = 0; side < EYES_COUNT; side++) {
        /* The eye above falls onto the other: each eye's place is half the squeeze inwards; a
         * twirl flings each one outwards. */
        const float inwards = side == EYES_LEFT ? 1.0f : -1.0f;
        const float landed_x =
            fall_to(&e->drop_x[side], fall_x + inwards * (0.5f * squeeze - fling),
                    e->inputs.gravity_x, cfg, &gains->gravity, dt_s);
        const float landed_y =
            fall_to(&e->drop_y[side], fall_y, e->inputs.gravity_y, cfg, &gains->gravity, dt_s);
        /* An eye that lands is jelly: it flattens against what it fell on. */
        eyes_acting_landed(e, side, landed_x, landed_y);
    }
}

/* --- Public --------------------------------------------------------------------------------- */

void eyes_init(eyes_t *e, const eyes_config_t *cfg, uint32_t seed)
{
    memset(e, 0, sizeof(*e));
    e->cfg = *cfg;
    sanitize(&e->cfg);
    e->rng = eyes_rng_seed(seed);
    e->breath_rng = eyes_rng_seed(seed ^ 0x9E3779B9u);
    e->state = EYES_IDLE;
    e->expression = EYES_EXPR_NEUTRAL;
    e->breath_reach_px = e->cfg.breath_amplitude_px;
    e->breath_share = 1.0f;
    next_breath(e);
    e->emphasis_age_ms = AGE_CAP_MS;
    eyes_mood_reset(e);
    eyes_react_reset(e);
    eyes_director_reset(e);
    eyes_acting_reset(e);
    eyes_stage_reset(e);
    /* The face starts with its eyes closed, and opens them. */
    const eyes_expr_t *closed = eyes_expr_get(EYES_EXPR_CLOSED);
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_expr_eye_t *from = &closed->eye[side];
        eyes_channels_t *c = &e->channels[side];
        c->sx.value = c->sx.target = from->sx;
        c->sy.value = c->sy.target = from->sy;
        c->radius.value = c->radius.target = from->radius;
        c->dy.value = c->dy.target = from->dy;
        c->bend.value = c->bend.target = from->bend;
    }
    const eyes_directive_t still = {.expression = EYES_EXPR_NEUTRAL};
    compose_eyes(e, &still);
}

void eyes_feed(eyes_t *e, const eyes_inputs_t *inputs)
{
    const bool finger_down =
        inputs->finger_down && isfinite(inputs->finger_x) && isfinite(inputs->finger_y);
    e->inputs = (eyes_inputs_t){
        .mic_level = unit(inputs->mic_level),
        .voice_level = unit(inputs->voice_level),
        .gravity_x = signed_unit(inputs->gravity_x),
        .gravity_y = signed_unit(inputs->gravity_y),
        .turn_dps = rate_of(inputs->turn_dps),
        .spin_dps = rate_of(inputs->spin_dps),
        .finger_down = finger_down,
        .finger_x = finger_down ? clampf(inputs->finger_x, 0.0f, (float)e->cfg.screen_w) : 0.0f,
        .finger_y = finger_down ? clampf(inputs->finger_y, 0.0f, (float)e->cfg.screen_h) : 0.0f,
    };
    if (!e->gravity_known) {
        /* The posture the device is found in is its upright: only a change is a tilt. */
        e->gravity_known = true;
        e->gravity_rest_x = e->inputs.gravity_x;
        e->gravity_rest_y = e->inputs.gravity_y;
        e->gravity_calm_x = e->inputs.gravity_x;
        e->gravity_calm_y = e->inputs.gravity_y;
    }
}

void eyes_update(eyes_t *e, uint32_t dt_us)
{
    if (dt_us == 0u) {
        return;
    }
    if (dt_us > MAX_STEP_US) {
        dt_us = MAX_STEP_US;
    }
    const eyes_config_t *cfg = &e->cfg;
    const float dt_ms = (float)dt_us * 1.0e-3f;
    const float dt_s = (float)dt_us * 1.0e-6f;

    PROFILE_BEGIN();
    /* What is sensed: sound levels rise fast and fall slowly. */
    const eyes_inputs_t *in = &e->inputs;
    e->mic_envelope = eyes_follow(
        e, e->mic_envelope, in->mic_level, dt_ms,
        in->mic_level > e->mic_envelope ? cfg->sound_attack_ms : cfg->sound_release_ms);
    e->voice_envelope = eyes_follow(
        e, e->voice_envelope, in->voice_level, dt_ms,
        in->voice_level > e->voice_envelope ? cfg->sound_attack_ms : cfg->sound_release_ms);
    PROFILE_MARK(EYES_SECTION_SENSED);

    eyes_mood_update(e, dt_ms);
    eyes_react_update(e, dt_ms);
    PROFILE_MARK(EYES_SECTION_MOOD);
    eyes_directive_t directive;
    eyes_director_update(e, dt_ms, &directive);
    PROFILE_MARK(EYES_SECTION_DIRECTOR);

    /* A loud moment of speech lifts the eyes, not more often than every so often. */
    e->emphasis_age_ms =
        e->emphasis_age_ms + dt_ms < AGE_CAP_MS ? e->emphasis_age_ms + dt_ms : AGE_CAP_MS;
    if (directive.sound == EYES_SOUND_VOICE && e->voice_envelope >= cfg->emphasis_level &&
        e->emphasis_age_ms >= cfg->emphasis_every_ms) {
        e->emphasis_age_ms = 0.0f;
    }

    /* The rest the eyes roll from: the posture the device keeps when still, upright or lying
     * flat, whatever the stand; never one it is held in on a side or upside down (back upright,
     * nothing is owed: the eyes are home at once). Moved from upright to flat or back, the new
     * posture is the rest at once: the old one means nothing there. */
    e->gravity_calm_x = eyes_follow(e, e->gravity_calm_x, in->gravity_x, dt_ms, MARBLE_CALM_MS);
    e->gravity_calm_y = eyes_follow(e, e->gravity_calm_y, in->gravity_y, dt_ms, MARBLE_CALM_MS);
    const float stirred = fabsf(in->gravity_x - e->gravity_calm_x) +
                          fabsf(in->gravity_y - e->gravity_calm_y);
    e->still_ms = stirred < MARBLE_STILL_G ? fminf(e->still_ms + dt_ms, AGE_CAP_MS) : 0.0f;
    const posture_kind_t now = posture_kind(in->gravity_x, in->gravity_y);
    if (now != POSTURE_OTHER) {
        const bool moved_over = now != posture_kind(e->gravity_rest_x, e->gravity_rest_y);
        const bool settles = e->still_ms >= MARBLE_STILL_MS;
        if (moved_over || settles) {
            const float over_ms = moved_over ? MARBLE_REBASE_MS : cfg->tilt_adapt_ms;
            e->gravity_rest_x = eyes_follow(e, e->gravity_rest_x, in->gravity_x, dt_ms, over_ms);
            e->gravity_rest_y = eyes_follow(e, e->gravity_rest_y, in->gravity_y, dt_ms, over_ms);
        }
    }

    /* Breathing is slower and deeper asleep, each breath its own (its length and depth drawn as
     * it begins); a conversation holds its breath, the last one dying away as it starts (the
     * owner's decision, 2026-12-22: a face held between two beats); the whole face drifts to
     * spare the screen. */
    e->breath_share = eyes_follow(e, e->breath_share,
                                  eyes_state_converses(e->state) ? 0.0f : 1.0f, dt_ms,
                                  BREATH_CHANGE_MS);
    const float breath_reach_px =
        e->asleep ? cfg->sleep_breath_amplitude_px : cfg->breath_amplitude_px;
    e->breath_reach_px =
        eyes_follow(e, e->breath_reach_px, breath_reach_px, dt_ms, BREATH_CHANGE_MS);
    const float breath_ms = directive.hold ? 0.0f : dt_ms; /* a pose held: no breath moves it */
    const float breath_phase = e->breath_phase + breath_ms / e->breath_length_ms;
    if (breath_phase >= 1.0f) {
        next_breath(e);
    }
    e->breath_phase = wrap_unit(breath_phase);
    e->drift_phase_x = wrap_unit(e->drift_phase_x + dt_s / cfg->drift_period_x_s);
    e->drift_phase_y = wrap_unit(e->drift_phase_y + dt_s / cfg->drift_period_y_s);
    PROFILE_MARK(EYES_SECTION_REST);

    const eyes_gains_t *gains = steps_for(e, dt_us, dt_ms, dt_s);
    PROFILE_MARK(EYES_SECTION_GAINS);
    drive(e, &directive, gains, dt_s);
    PROFILE_MARK(EYES_SECTION_DRIVE);
    /* A look that takes the eyes off the screen is a place, not a gaze: the lids follow the
     * gaze, and stay as they are for a face that looks ahead. */
    eyes_acting_update(e, dt_ms, dt_s, directive.offstage ? 0.0f : e->look_y.value);
    PROFILE_MARK(EYES_SECTION_ACTING);
    eyes_stage_update(e, dt_ms);
    PROFILE_MARK(EYES_SECTION_STAGE);
    compose_eyes(e, &directive);
    PROFILE_MARK(EYES_SECTION_POSE);
    compose_sprites(e, &directive, &gains->shape, dt_ms);
    PROFILE_MARK(EYES_SECTION_SHAPES);
}

static bool same_sprite(const eyes_sprite_instance_t *a, const eyes_sprite_instance_t *b)
{
    return a->kind == b->kind && a->x == b->x && a->y == b->y && a->scale == b->scale &&
           a->angle == b->angle;
}

/* The smallest rectangle holding two; both have even coordinates, so the result has too. */
static eyes_rect_t rect_union(const eyes_rect_t *a, const eyes_rect_t *b)
{
    const int x0 = a->x < b->x ? a->x : b->x;
    const int y0 = a->y < b->y ? a->y : b->y;
    const int x1 = a->x + a->w > b->x + b->w ? a->x + a->w : b->x + b->w;
    const int y1 = a->y + a->h > b->y + b->h ? a->y + a->h : b->y + b->h;
    return (eyes_rect_t){
        .x = (int16_t)x0, .y = (int16_t)y0, .w = (int16_t)(x1 - x0), .h = (int16_t)(y1 - y0)};
}

int eyes_dirty_rects(const eyes_t *e, eyes_rect_t out[EYES_MAX_FRAME_RECTS])
{
    const int screen_w = e->cfg.screen_w;
    const int screen_h = e->cfg.screen_h;
    int count = eyes_pose_dirty_rects(&e->pose_presented, &e->pose_next, screen_w, screen_h, out);
    for (int i = 0; i < EYES_MAX_SPRITES; i++) {
        const eyes_sprite_instance_t *before = &e->sprites_presented[i];
        const eyes_sprite_instance_t *after = &e->sprites_next[i];
        if (same_sprite(before, after)) {
            continue;
        }
        eyes_rect_t old_rect;
        eyes_rect_t new_rect;
        const bool had = eyes_sprite_bounds(e->cfg.sprites, before, screen_w, screen_h, &old_rect);
        const bool has = eyes_sprite_bounds(e->cfg.sprites, after, screen_w, screen_h, &new_rect);
        if (had && has) {
            out[count++] = rect_union(&old_rect, &new_rect);
        } else if (had) {
            out[count++] = old_rect;
        } else if (has) {
            out[count++] = new_rect;
        }
    }
    return count;
}

float eyes_pending_px(const eyes_t *e)
{
    float change = eyes_pose_change_px(&e->pose_presented, &e->pose_next);
    for (int i = 0; i < EYES_MAX_SPRITES; i++) {
        const float shape = eyes_sprite_change_px(e->cfg.sprites, &e->sprites_presented[i],
                                                  &e->sprites_next[i]);
        change = shape > change ? shape : change;
    }
    return change;
}

void eyes_render_band(eyes_t *e, const eyes_rect_t *band, uint8_t *coverage, int stride)
{
    /* The outlines are worked out for a band an eye reaches. Another one is black whatever the
     * eyes do: the display redraws its other layers there at frames where the eyes' own change
     * waits, and those must not cost what the wait saves. */
    const eyes_pose_t *pose = &e->pose_next;
    if (eyes_shape_reaches(&pose->eye[EYES_LEFT], pose->softness, band) ||
        eyes_shape_reaches(&pose->eye[EYES_RIGHT], pose->softness, band)) {
        eyes_prepare(e);
        eyes_raster_band(&e->frame_next, band, coverage, stride);
    } else if (!eyes_raster_clear(band, coverage, stride)) {
        return;
    }
    if (e->cfg.sprites == NULL) {
        return;
    }
    for (int i = 0; i < EYES_MAX_SPRITES; i++) {
        eyes_sprite_draw(e->cfg.sprites, &e->sprites_next[i], band, coverage, stride);
    }
}

void eyes_presented(eyes_t *e)
{
    e->pose_presented = e->pose_next;
    memcpy(e->sprites_presented, e->sprites_next, sizeof(e->sprites_presented));
}

void eyes_get_status(const eyes_t *e, eyes_status_t *out)
{
    *out = (eyes_status_t){
        .state = e->state,
        .rest_scene = e->rest.scene,
        .reaction_scene = e->reaction.scene,
        .expression = e->expression,
        .sprite = EYES_SPRITE_NONE,
        .blinking = {e->blink[EYES_LEFT].active, e->blink[EYES_RIGHT].active},
        .drowsy = e->drowsy,
        .asleep = e->asleep,
        .offstage = eyes_stage_away(e),
        .look_x = e->look_x.value,
        .look_y = e->look_y.value,
        .drift_x = drift_of(e, e->drift_phase_x),
        .drift_y = drift_of(e, e->drift_phase_y),
    };
    for (int i = 0; i < EYES_MAX_SPRITES; i++) {
        if (e->sprites_next[i].kind != EYES_SPRITE_NONE) {
            out->sprite = e->sprites_next[i].kind;
        }
    }
}

const eyes_pose_t *eyes_pose(const eyes_t *e)
{
    return &e->pose_next;
}

const eyes_sprite_instance_t *eyes_shapes(const eyes_t *e)
{
    return e->sprites_next;
}

eyes_zone_t eyes_zone_at(const eyes_t *e, float x, float y)
{
    /* The eyes' places as they are now, with their size at rest: a closed eye is still an eye.
     * The margin is on the outer sides only, so the space between the eyes keeps its width. */
    const eyes_config_t *cfg = &e->cfg;
    const eyes_shape_t *left = &e->pose_next.eye[EYES_LEFT];
    const eyes_shape_t *right = &e->pose_next.eye[EYES_RIGHT];
    const float hw = cfg->half_width_px;
    const float reach_y = cfg->half_height_px + cfg->touch_margin_px;
    if (fabsf(y - left->cy) <= reach_y && x >= left->cx - hw - cfg->touch_margin_px &&
        x <= left->cx + hw) {
        return EYES_ZONE_LEFT_EYE;
    }
    if (fabsf(y - right->cy) <= reach_y && x >= right->cx - hw &&
        x <= right->cx + hw + cfg->touch_margin_px) {
        return EYES_ZONE_RIGHT_EYE;
    }
    if (x > left->cx + hw && x < right->cx - hw &&
        fabsf(y - 0.5f * (left->cy + right->cy)) <= reach_y) {
        return EYES_ZONE_BETWEEN;
    }
    return EYES_ZONE_ELSEWHERE;
}
