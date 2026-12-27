/*
 * eyes_core - the director: which scene plays, when the eyes blink, where they look.
 *
 * Each frame it advances the scripts and the timers, then says what the face shows. The face of
 * the moment comes from the lowest layer that has one (sleep, the loop of the conversation
 * state, a scene played at rest, the state itself); a reaction, when one plays, takes its place
 * or, for the light ones, only adds its motion on top.
 */
#include "eyes_internal.h"

#include <math.h>
#include <stddef.h>

#include "constants.h"

#define PI 3.1415927f
#define TWO_PI 6.2831853f
/** Ages stop counting here, far past anything that reads them: they cannot overflow. */
#define AGE_CAP_MS 1.0e6f
/** Most steps one frame may cross; a frame is a second at most, a step a tenth at least. */
#define MAX_STEPS_PER_FRAME 64
/** A tiny shift of the gaze is flatter than it is wide: eyes rest on a line more than on a
 *  point. */
#define MICRO_SACCADE_FLATNESS 0.6f
/** A phrase's end brings no blink this soon after another one: never two in a row. */
#define PHRASE_BLINK_GAP_MS 500.0f
/** A hop's three parts, as shares of its cycle: the crouch ends here, the landing starts here. */
#define HOP_CROUCH 0.2f
#define HOP_LANDING 0.75f
/** Where in a lid's way back up the eye is given its pop: the overshoot peaks as the lid arrives. */
#define BLINK_POP_AT 0.75f
/** How far a flick knocks the gaze, as a share of its range. */
#define FLICK_KNOCK 0.9f
/** However it is set, the gaze does not stay on a finger that left longer than this. */
#define LINGER_MAX_MS 2000.0f

static float clampf(float value, float low, float high)
{
    return value < low ? low : (value > high ? high : value);
}

static float finite_or(float value, float fallback)
{
    return isfinite(value) ? value : fallback;
}

static void age(float *age_ms, float dt_ms)
{
    *age_ms = *age_ms + dt_ms < AGE_CAP_MS ? *age_ms + dt_ms : AGE_CAP_MS;
}

static float smooth(float u)
{
    return u * u * (3.0f - 2.0f * u);
}

/* Where a point of the screen is, as a gaze: -1..1 on both axes, seen from where the eyes rest
 * (gravity may have moved them). */
static void gaze_towards(const eyes_t *e, float x, float y, float *look_x, float *look_y)
{
    const eyes_config_t *cfg = &e->cfg;
    const float half_w = 0.5f * (float)cfg->screen_w;
    const float half_h = 0.5f * (float)cfg->screen_h;
    const float from_x = half_w + 0.5f * (e->drop_x[EYES_LEFT].value + e->drop_x[EYES_RIGHT].value);
    const float from_y =
        cfg->center_y_px + 0.5f * (e->drop_y[EYES_LEFT].value + e->drop_y[EYES_RIGHT].value);
    *look_x = clampf((x - from_x) / half_w * cfg->finger_gain, -1.0f, 1.0f);
    *look_y = clampf((y - from_y) / half_h * cfg->finger_gain, -1.0f, 1.0f);
}

/* --- Blinks --------------------------------------------------------------------------------- */

float eyes_blink_amount(const eyes_t *e, int side)
{
    const eyes_blink_t *blink = &e->blink[side];
    if (!blink->active) {
        return 0.0f;
    }
    const float close_ms = e->cfg.blink_close_ms * blink->slowness;
    const float open_ms = e->cfg.blink_open_ms * blink->slowness;
    float t = blink->t_ms;
    if (t < close_ms) {
        return blink->depth * smooth(t / close_ms);
    }
    t -= close_ms;
    if (t < blink->hold_ms) {
        return blink->depth;
    }
    t -= blink->hold_ms;
    return t < open_ms ? blink->depth * smooth(1.0f - t / open_ms) : 0.0f;
}

static bool blink_busy(const eyes_t *e)
{
    return e->blink[EYES_LEFT].pending || e->blink[EYES_LEFT].active ||
           e->blink[EYES_RIGHT].pending || e->blink[EYES_RIGHT].active;
}

static void blink_one(eyes_t *e, int side, float delay_ms, float hold_ms, float slowness,
                      float depth)
{
    eyes_blink_t *blink = &e->blink[side];
    const float closed = eyes_blink_amount(e, side); /* 0 unless a blink is under way */
    blink->hold_ms = hold_ms;
    blink->slowness = slowness;
    blink->depth = depth;
    if (closed > 0.0f || !(delay_ms > 0.0f)) {
        /* Start now, from where the lid is: an eye already closing is not reopened first.
         * The closing curve is inverted to find the time that gives the current closure. */
        const float done = depth > 0.0f ? clampf(closed / depth, 0.0f, 1.0f) : 1.0f;
        blink->pending = false;
        blink->active = true;
        blink->delay_ms = 0.0f;
        blink->t_ms =
            e->cfg.blink_close_ms * slowness * (0.5f - sinf(asinf(1.0f - 2.0f * done) / 3.0f));
    } else {
        blink->pending = true;
        blink->active = false;
        blink->delay_ms = delay_ms;
        blink->t_ms = 0.0f;
    }
}

/* Both eyes blink, one a few tens of milliseconds after the other. */
static void blink_both(eyes_t *e, float slowness, float depth)
{
    const eyes_config_t *cfg = &e->cfg;
    const int leader = (eyes_rng_next(&e->rng) & 1u) != 0u ? EYES_LEFT : EYES_RIGHT;
    const float offset_ms =
        eyes_rng_range(&e->rng, cfg->blink_offset_min_ms, cfg->blink_offset_max_ms);
    blink_one(e, leader, 0.0f, cfg->blink_hold_ms * slowness, slowness, depth);
    blink_one(e, 1 - leader, offset_ms, cfg->blink_hold_ms * slowness, slowness, depth);
    e->since_blink_ms = 0.0f;
}

/* Below this height (share of the height at rest) an eye is closed or tiny: no blink to hide
 * its change. */
#define FACE_CHANGE_OPEN_SY 0.4f

/* How much the face changes from one expression to another, on the eye that changes most. */
static float face_change(uint8_t from, bool from_mirror, uint8_t to, bool to_mirror)
{
    const eyes_expr_t *before = eyes_expr_get(from);
    const eyes_expr_t *after = eyes_expr_get(to);
    float most = 0.0f;
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_expr_eye_t *a = &before->eye[from_mirror ? 1 - side : side];
        const eyes_expr_eye_t *b = &after->eye[to_mirror ? 1 - side : side];
        if (a->sy < FACE_CHANGE_OPEN_SY || b->sy < FACE_CHANGE_OPEN_SY) {
            return 0.0f;
        }
        const float change = fabsf(a->sx - b->sx) + fabsf(a->sy - b->sy) +
                             fabsf(a->lid_top - b->lid_top) + fabsf(a->lid_bottom - b->lid_bottom) +
                             2.0f * fabsf(a->tilt - b->tilt);
        most = fmaxf(most, change);
    }
    return most;
}

static void blink_rearm(eyes_t *e)
{
    const eyes_config_t *cfg = &e->cfg;
    /* Drowsy eyes blink sooner; at rest, a lively face more often than a tired one. */
    const float rate =
        (e->drowsy ? cfg->drowsy_blink_rate : 1.0f) * eyes_mood_pace(e, EYES_MOOD_BLINK_PACE);
    e->blink_in_ms = rate * eyes_rng_range(&e->rng, cfg->blink_min_ms, cfg->blink_max_ms);
}

static void blink_advance(eyes_t *e, float dt_ms)
{
    for (int side = 0; side < EYES_COUNT; side++) {
        eyes_blink_t *blink = &e->blink[side];
        if (blink->pending) {
            blink->delay_ms -= dt_ms;
            if (blink->delay_ms <= 0.0f) {
                blink->pending = false;
                blink->active = true;
                blink->t_ms = -blink->delay_ms;
            }
        } else if (blink->active) {
            /* As the lid nears the end of its way back up, the eye is given the blow that makes
             * it open a little too far, and settle: the more so the deeper and quicker the
             * blink. Once per reopening, whatever the frame. Not in a conversation: the pop
             * costs frames (three to five more eyes worked out a second, measured), and those
             * are the conversation's. */
            const float pops_at_ms =
                e->cfg.blink_close_ms * blink->slowness + blink->hold_ms +
                BLINK_POP_AT * e->cfg.blink_open_ms * blink->slowness;
            const bool before = blink->t_ms < pops_at_ms;
            blink->t_ms += dt_ms;
            if (before && blink->t_ms >= pops_at_ms && !eyes_state_converses(e->state)) {
                eyes_acting_blow(e, side,
                                 -e->cfg.jelly_blink_pop * blink->depth / blink->slowness);
            }
        }
        const float whole_ms =
            (e->cfg.blink_close_ms + e->cfg.blink_open_ms) * blink->slowness + blink->hold_ms;
        if (blink->active && blink->t_ms >= whole_ms) {
            blink->active = false;
        }
    }
}

/* The blinks the face makes on its own: one every few seconds; some doubled, some half made. */
static void blink_schedule(eyes_t *e, float dt_ms, bool allowed)
{
    const eyes_config_t *cfg = &e->cfg;
    const float slowness = e->drowsy ? cfg->drowsy_blink_slowness : 1.0f;
    age(&e->since_blink_ms, dt_ms);
    if (e->blink_again) {
        if (blink_busy(e)) {
            return;
        }
        e->blink_gap_ms -= dt_ms;
        if (e->blink_gap_ms > 0.0f) {
            return;
        }
        e->blink_again = false;
        if (allowed) {
            blink_both(e, slowness, 1.0f);
        }
        blink_rearm(e);
        return;
    }
    e->blink_in_ms -= dt_ms;
    if (e->blink_in_ms > 0.0f || blink_busy(e)) {
        return;
    }
    if (!allowed) {
        blink_rearm(e);
        return;
    }
    const bool partial = eyes_rng_unit(&e->rng) * 100.0f < cfg->blink_partial_percent;
    blink_both(e, slowness, partial ? cfg->blink_partial_depth : 1.0f);
    if (!partial && eyes_rng_unit(&e->rng) * 100.0f < cfg->blink_double_percent) {
        e->blink_again = true;
        e->blink_gap_ms =
            eyes_rng_range(&e->rng, cfg->blink_double_gap_min_ms, cfg->blink_double_gap_max_ms);
    } else {
        blink_rearm(e);
    }
}

/* --- Scripts -------------------------------------------------------------------------------- */

static void script_clear(eyes_script_t *script)
{
    script->scene = EYES_SCENE_NONE;
    script->played = EYES_SCENE_NONE;
    script->step = 0;
    script->loop = false;
    script->mirror = false;
    script->step_ms = 0.0f;
    script->tempo = 1.0f;
    script->reach = 1.0f;
}

static const eyes_step_t *script_step(const eyes_script_t *script)
{
    const eyes_scene_t *scene = eyes_scene_get(script->played);
    return scene != NULL && script->step < scene->count ? &scene->steps[script->step] : NULL;
}

/* How long a step lasts in this performance of its scene. */
static float step_duration(const eyes_t *e, const eyes_script_t *script, const eyes_step_t *step)
{
    const float duration_ms = (step->flags & EYES_STEP_DIZZY_TIME) != 0
                                  ? e->cfg.dizzy_ms
                                  : (float)step->duration_ms * script->tempo;
    return duration_ms < 1.0f ? 1.0f : duration_ms;
}

/* What a step does once, as it starts. */
static void step_enter(eyes_t *e, const eyes_script_t *script)
{
    const eyes_step_t *step = script_step(script);
    if (step == NULL) {
        return;
    }
    if ((step->flags & EYES_STEP_BLINK) != 0 && !blink_busy(e)) {
        blink_both(e, 1.0f, 1.0f);
        blink_rearm(e);
    }
    const unsigned winks = step->flags & (EYES_STEP_WINK_LEFT | EYES_STEP_WINK_RIGHT);
    if (winks != 0) {
        const bool left = ((winks & EYES_STEP_WINK_LEFT) != 0) != script->mirror;
        const float hold_ms =
            step_duration(e, script, step) - e->cfg.blink_close_ms - e->cfg.blink_open_ms;
        blink_one(e, left ? EYES_LEFT : EYES_RIGHT, 0.0f, hold_ms > 0.0f ? hold_ms : 0.0f, 1.0f,
                  1.0f);
        e->since_blink_ms = 0.0f;
    }
}

/* Start a scene; `tempo` and `reach` are this performance's (1: as written, for an answer to
 * something or the face of a state). */
static void script_start(eyes_t *e, eyes_script_t *script, int scene_id, bool loop, float tempo,
                         float reach)
{
    /* The face plays the scene asked for, and says so; its steps may be its variant for this
     * screen: the look at its light goes where the dot is. */
    const int played = scene_id == EYES_SCENE_CHECK_LIGHT && e->cfg.light_on_top
                           ? EYES_SCENE_CHECK_LIGHT_TOP
                           : scene_id;
    const eyes_scene_t *scene = eyes_scene_get(played);
    if (scene == NULL) {
        script_clear(script);
        return;
    }
    script->scene = (int16_t)scene_id;
    script->played = (int16_t)played;
    script->step = 0;
    script->loop = loop;
    script->step_ms = 0.0f;
    script->tempo = tempo;
    script->reach = reach;
    script->mirror = scene->side == EYES_SIDE_MIRRORED ||
                     (scene->side == EYES_SIDE_RANDOM && (eyes_rng_next(&e->rng) & 1u) != 0u);
    step_enter(e, script);
}

/* Returns false once the script has played its last step. */
static bool script_advance(eyes_t *e, eyes_script_t *script, float dt_ms)
{
    const eyes_scene_t *scene = eyes_scene_get(script->played);
    if (scene == NULL) {
        script_clear(script);
        return false;
    }
    script->step_ms += dt_ms;
    for (int crossed = 0; crossed < MAX_STEPS_PER_FRAME; crossed++) {
        const float duration_ms = step_duration(e, script, &scene->steps[script->step]);
        if (script->step_ms < duration_ms) {
            return true;
        }
        script->step_ms -= duration_ms;
        if (script->step + 1 < scene->count) {
            script->step++;
        } else if (script->loop) {
            script->step = 0;
        } else {
            script_clear(script);
            return false;
        }
        step_enter(e, script);
    }
    script->step_ms = 0.0f;
    return true;
}

/* --- Scenes at rest, reactions -------------------------------------------------------------- */

static void rest_rearm(eyes_t *e)
{
    const eyes_config_t *cfg = &e->cfg;
    if (cfg->idle_scene_min_ms >= 0.0f) {
        /* A lively face plays its little scenes more often than a tired one. */
        e->idle_scene_in_ms =
            eyes_mood_pace(e, EYES_MOOD_SCENE_PACE) *
            eyes_rng_range(&e->rng, cfg->idle_scene_min_ms, cfg->idle_scene_max_ms);
    }
}

/* A scene of rest was cut short: the long pause again, and no phrase under way. */
static void rest_stop(eyes_t *e)
{
    if (e->rest.scene != EYES_SCENE_NONE) {
        script_clear(&e->rest);
        e->second_beat = false;
        rest_rearm(e);
    }
}

/* A scene of rest played to its end. Scenes come in phrases, not at a clock's pace: about one in
 * three is followed, a moment later, by a second one; then the long pause again. */
static void rest_ended(eyes_t *e)
{
    const eyes_config_t *cfg = &e->cfg;
    const bool encore =
        !e->second_beat && eyes_rng_unit(&e->rng) * 100.0f < cfg->scene_encore_percent;
    e->second_beat = encore;
    if (!encore) {
        rest_rearm(e);
        return;
    }
    e->idle_scene_in_ms =
        eyes_rng_range(&e->rng, cfg->scene_encore_min_ms, cfg->scene_encore_max_ms);
}

/* A scene of rest starts: no two performances of it are alike, each drawn a little quicker or
 * slower, its looks a little shorter or further. */
static void rest_start(eyes_t *e, int scene)
{
    const eyes_config_t *cfg = &e->cfg;
    eyes_cast_played(e, scene);
    const float tempo = eyes_rng_range(&e->rng, cfg->scene_tempo_min, cfg->scene_tempo_max);
    const float reach = eyes_rng_range(&e->rng, cfg->scene_reach_min, cfg->scene_reach_max);
    script_start(e, &e->rest, scene, false, tempo, reach);
}

/* A reaction takes the place of the one playing; the next frame stops the scene of rest. */
static void reaction_start(eyes_t *e, int scene)
{
    if (eyes_scene_get(scene) != NULL) {
        script_start(e, &e->reaction, scene, false, 1.0f, 1.0f);
    }
}

static void listen_nod_rearm(eyes_t *e)
{
    e->listen_nod_in_ms =
        eyes_rng_range(&e->rng, e->cfg.listen_nod_min_ms, e->cfg.listen_nod_max_ms);
}

/* The ways a listening face shows it follows what is said, each a motion over that face. */
static const int16_t k_listen_beats[] = {
    EYES_SCENE_LISTEN_TILT,
    EYES_SCENE_LISTEN_NOD,
    EYES_SCENE_BLINK,
};

/* The next one: any but the last, so that no two in a row are the same. */
static int listen_beat(eyes_t *e)
{
    const uint32_t count = sizeof(k_listen_beats) / sizeof(k_listen_beats[0]);
    const uint32_t further = 1u + eyes_rng_next(&e->rng) % (count - 1u);
    e->listen_beat = (uint8_t)((e->listen_beat + further) % count);
    return k_listen_beats[e->listen_beat];
}

/* --- Public: what the companion does, what happens ------------------------------------------ */

void eyes_set_state(eyes_t *e, eyes_state_t state)
{
    if ((unsigned)state >= EYES_STATE_COUNT || state == e->state) {
        return;
    }
    const eyes_state_def_t *def = eyes_state_get(state);
    /* What the change is to the mood: a conversation that begins (not each of its turns), one
     * that ends as it should, something that failed. */
    if (eyes_state_converses(state) && !eyes_state_converses(e->state)) {
        (void)eyes_react(e, EYES_STIM_GREETED, EYES_ZONE_ELSEWHERE);
    } else if (state == EYES_ENDING) {
        (void)eyes_react(e, EYES_STIM_PARTED, EYES_ZONE_ELSEWHERE);
    } else if (state == EYES_ERROR) {
        (void)eyes_react(e, EYES_STIM_FAILED, EYES_ZONE_ELSEWHERE);
    }
    e->state = state;
    e->rest_ms = 0.0f;
    /* The gaze goes to the new state's resting point first, then wanders from there. */
    e->wander_x = 0.0f;
    e->wander_y = 0.0f;
    e->micro_x = 0.0f;
    e->micro_y = 0.0f;
    eyes_acting_glance_stop(e);
    e->saccade_in_ms = def->saccade_min_ms > 0 ? (float)def->saccade_min_ms : e->cfg.saccade_min_ms;
    listen_nod_rearm(e);
    if (def->loop_scene != EYES_SCENE_NONE) {
        script_start(e, &e->state_loop, def->loop_scene, true, 1.0f, 1.0f);
    } else {
        script_clear(&e->state_loop);
    }
    /* A turn that was being offered is taken, or the conversation has moved on: the offer ends
     * there, and the face of the new state answers it (it hears the person from its first
     * frame). */
    if (e->reaction.scene == EYES_SCENE_HAND_OVER) {
        script_clear(&e->reaction);
    }
    /* A greeting owed to who woke the eyes is not said after that: a conversation that begins is
     * the greeting, and the night that falls is no time for one. */
    e->owed = 0;
    reaction_start(e, def->entry_scene);
}

/* The stimulus of who comes, for an event that says so; EYES_STIM_COUNT for any other. */
static eyes_stimulus_t greeting_of(eyes_event_kind_t kind)
{
    return kind == EYES_EV_HELLO     ? EYES_STIM_HELLO
           : kind == EYES_EV_REUNION ? EYES_STIM_REUNION
                                     : EYES_STIM_COUNT;
}

/* The stimulus of an act of the face's own, asked for by an event that is not something done to
 * it (the day's surprise, a battery running low); EYES_STIM_COUNT for any other. */
static eyes_stimulus_t own_act_of(eyes_event_kind_t kind)
{
    return kind == EYES_EV_SURPRISE      ? EYES_STIM_SURPRISE
           : kind == EYES_EV_BATTERY_LOW ? EYES_STIM_RUNNING_LOW
                                         : EYES_STIM_COUNT;
}

/* Whether an event is the device moved roughly, rather than touched: sleeping eyes it wakes
 * start awake. */
static bool moves_roughly(eyes_event_kind_t kind)
{
    return kind == EYES_EV_SHAKE || kind == EYES_EV_PICKUP || kind == EYES_EV_FREEFALL ||
           kind == EYES_EV_SPIN;
}

void eyes_post_event(eyes_t *e, const eyes_event_t *event)
{
    if (event == NULL || (unsigned)event->kind >= EYES_EV_KIND_COUNT) {
        return;
    }
    if (event->kind == EYES_EV_FACE_DOWN) {
        e->face_down = true;
        return;
    }
    /* Who comes and what the face does of its own accord are things of rest: in a conversation, an
     * error or the night they are nothing (a conversation greets on its own, and is no time for a
     * trick). */
    const eyes_stimulus_t greeting = greeting_of(event->kind);
    const bool comes = greeting != EYES_STIM_COUNT;
    const eyes_stimulus_t own_act = own_act_of(event->kind);
    const bool acts = own_act != EYES_STIM_COUNT;
    if ((comes || acts) && e->state != EYES_IDLE) {
        return;
    }
    if (acts) {
        /* Not something done to the face: it wakes nobody, and does not count as someone being
         * there. Asleep, the day's surprise is missed; the agony of a battery is kept for whoever
         * wakes the eyes (it mostly runs low while nobody looks). */
        if (!e->asleep) {
            reaction_start(e, eyes_react(e, own_act, EYES_ZONE_ELSEWHERE));
        } else if (own_act == EYES_STIM_RUNNING_LOW) {
            e->owed = (uint8_t)(1 + (int)own_act);
        }
        return;
    }
    e->rest_ms = 0.0f;
    if (event->kind == EYES_EV_FACE_UP) {
        e->face_down = false; /* the next frame sees the eyes no longer asleep, and wakes them */
        return;
    }
    if (e->state == EYES_SLEEP || e->face_down) {
        return;
    }
    if (e->asleep || (comes && eyes_scene_wakes(e->reaction.scene))) {
        /* Sleeping eyes are woken, and whatever woke them is spent on that. Who comes is owed
         * their greeting all the same: it is said once the eyes are awake (eyes_update). */
        if (e->asleep) {
            reaction_start(e, eyes_react_wake(e, moves_roughly(event->kind)));
        }
        if (comes) {
            e->owed = (uint8_t)(1 + (int)greeting);
        }
        return;
    }
    const eyes_config_t *cfg = &e->cfg;
    const float x = finite_or(event->x, 0.5f * (float)cfg->screen_w);
    const float y = finite_or(event->y, cfg->center_y_px);
    gaze_towards(e, x, y, &e->event_look_x, &e->event_look_y);
    /* What the event is to the face (a tap is not the same thing on an eye, between the two and
     * beside them); what it feels and how it answers is react.c's. */
    eyes_zone_t zone = EYES_ZONE_ELSEWHERE;
    eyes_stimulus_t stimulus = EYES_STIM_COUNT;
    switch (event->kind) {
    case EYES_EV_TAP:
        zone = eyes_zone_at(e, x, y);
        stimulus = zone == EYES_ZONE_BETWEEN     ? EYES_STIM_BOOP
                   : zone == EYES_ZONE_ELSEWHERE ? EYES_STIM_CALL
                                                 : EYES_STIM_POKE;
        if (stimulus == EYES_STIM_POKE) {
            /* An eye is jelly: under the finger it spreads, whatever the face makes of it. */
            eyes_acting_blow(e, zone == EYES_ZONE_LEFT_EYE ? EYES_LEFT : EYES_RIGHT,
                             cfg->jelly_poke);
        }
        break;
    case EYES_EV_DOUBLE_TAP:
        stimulus = EYES_STIM_TICKLE;
        break;
    case EYES_EV_LONG_PRESS:
        stimulus = EYES_STIM_HUG;
        break;
    case EYES_EV_STROKE:
        stimulus = EYES_STIM_STROKE;
        break;
    case EYES_EV_CIRCLE:
    case EYES_EV_SPIN:
        stimulus = EYES_STIM_WHIRL;
        break;
    case EYES_EV_SHAKE:
        stimulus = EYES_STIM_SHAKE;
        break;
    case EYES_EV_PICKUP:
        stimulus = EYES_STIM_LIFT;
        break;
    case EYES_EV_FREEFALL:
        stimulus = EYES_STIM_DROP;
        break;
    case EYES_EV_BUTTON:
        stimulus = EYES_STIM_BUTTON;
        break;
    case EYES_EV_FLICK:
        /* Knocked the way the finger went: that is where the eyes are sent, not where it
         * touched. A way that is no number knocks them nowhere. */
        e->event_look_x = FLICK_KNOCK * clampf(finite_or(event->dx, 0.0f), -1.0f, 1.0f);
        e->event_look_y = FLICK_KNOCK * clampf(finite_or(event->dy, 0.0f), -1.0f, 1.0f);
        stimulus = EYES_STIM_FLICK;
        break;
    case EYES_EV_TICKLE:
        stimulus = EYES_STIM_TICKLE;
        break;
    case EYES_EV_LONG_HOLD:
        stimulus = EYES_STIM_CUDDLE;
        break;
    case EYES_EV_UPSIDE_DOWN:
        stimulus = EYES_STIM_UPSIDE;
        break;
    case EYES_EV_LANDED:
        stimulus = EYES_STIM_RELIEF;
        break;
    case EYES_EV_HELLO:
    case EYES_EV_REUNION:
        stimulus = greeting;
        break;
    case EYES_EV_SURPRISE: /* answered above: the face's own acts */
    case EYES_EV_BATTERY_LOW:
    case EYES_EV_FACE_DOWN: /* answered above: asleep, and awake again */
    case EYES_EV_FACE_UP:
    case EYES_EV_KIND_COUNT:
        break;
    }
    e->owed = 0; /* something else happened to the face first: that is what is answered */
    reaction_start(e, eyes_react(e, stimulus, zone));
}

void eyes_play_scene(eyes_t *e, eyes_scene_id_t scene)
{
    if ((int)scene < 0 || (int)scene >= EYES_SCENE_COUNT) {
        return;
    }
    e->rest_ms = 0.0f;
    reaction_start(e, scene);
}

/* --- Gaze ----------------------------------------------------------------------------------- */

/*
 * The gaze at rest: it moves to a new place around its resting point every few seconds, and
 * between two moves it is never quite still.
 */
static void wander(eyes_t *e, float dt_ms, const eyes_state_def_t *def, float reach,
                   bool blink_allowed)
{
    const eyes_config_t *cfg = &e->cfg;
    if (def->wander_x == 0 && def->wander_y == 0) {
        e->wander_x = 0.0f;
        e->wander_y = 0.0f;
        e->micro_x = 0.0f;
        e->micro_y = 0.0f;
        return;
    }
    e->micro_in_ms -= dt_ms;
    if (e->micro_in_ms <= 0.0f) {
        const float micro = cfg->micro_saccade_reach * reach;
        e->micro_x = eyes_rng_range(&e->rng, -micro, micro);
        e->micro_y = MICRO_SACCADE_FLATNESS * eyes_rng_range(&e->rng, -micro, micro);
        e->micro_in_ms =
            eyes_rng_range(&e->rng, cfg->micro_saccade_min_ms, cfg->micro_saccade_max_ms);
    }
    e->saccade_in_ms -= dt_ms;
    if (e->saccade_in_ms > 0.0f) {
        return;
    }
    const float range_x = (float)def->wander_x * 0.01f * reach;
    const float range_y = (float)def->wander_y * 0.01f * reach;
    /* At rest, a face taken up with someone comes back to them more often. */
    const float home =
        def->home_percent > 0
            ? (float)def->home_percent
            : cfg->gaze_home_percent + (e->state == EYES_IDLE
                                            ? EYES_MOOD_ENGAGED_HOME_PERCENT * e->mood.engagement
                                            : 0.0f);
    float x;
    float y;
    if (eyes_rng_unit(&e->rng) * 100.0f < home) {
        /* Back to the resting point, or nearly: the person in front is looked at most. */
        x = 0.1f * range_x * eyes_rng_range(&e->rng, -1.0f, 1.0f);
        y = 0.1f * range_y * eyes_rng_range(&e->rng, -1.0f, 1.0f);
    } else {
        /* Two draws averaged: places near the centre come more often than the edges. */
        x = 0.5f * range_x *
            (eyes_rng_range(&e->rng, -1.0f, 1.0f) + eyes_rng_range(&e->rng, -1.0f, 1.0f));
        y = 0.5f * range_y *
            (eyes_rng_range(&e->rng, -1.0f, 1.0f) + eyes_rng_range(&e->rng, -1.0f, 1.0f));
    }
    /* A wide jump of the gaze comes with a blink, if the last one is old enough. */
    const float jump = fmaxf(fabsf(x - e->wander_x), fabsf(y - e->wander_y));
    if (jump >= cfg->blink_saccade_jump && blink_allowed && !e->blink_again && !blink_busy(e) &&
        e->since_blink_ms >= cfg->blink_min_ms) {
        blink_both(e, 1.0f, 1.0f);
        blink_rearm(e);
    }
    /* A look the face decides on its own is acted as one when it is wide enough (a wind-up, a
     * curve). Not in a conversation, where the gaze moves by the state's rule, as written: what
     * the acting adds for its own sake costs frames, and those are the conversation's. */
    if (!eyes_state_converses(e->state)) {
        eyes_acting_glance_start(e, e->wander_x, e->wander_y, x, y);
    }
    e->wander_x = x;
    e->wander_y = y;
    const float min_ms = def->saccade_min_ms > 0 ? (float)def->saccade_min_ms : cfg->saccade_min_ms;
    const float max_ms = def->saccade_max_ms > 0 ? (float)def->saccade_max_ms : cfg->saccade_max_ms;
    e->saccade_in_ms =
        eyes_mood_pace(e, EYES_MOOD_GAZE_PACE) * eyes_rng_range(&e->rng, min_ms, max_ms);
}

/*
 * A scripted motion: it moves the eyes by a few pixels, or takes the gaze for a ride around
 * where the face was looking. What it asks goes through springs: started or cut short anywhere
 * in its cycle, the eyes still glide.
 */
static void apply_motion(eyes_t *e, uint8_t motion, float dt_ms, bool mirror, bool drives_gaze,
                         eyes_directive_t *out)
{
    const eyes_motion_def_t *def = eyes_motion_get(motion);
    if (motion != e->motion) {
        e->motion = motion;
        e->motion_ms = 0.0f;
    } else {
        /* The clock wraps on the motion's own cycle: it cannot drift or overflow. */
        e->motion_ms += dt_ms;
        e->motion_ms -= def->period_ms * floorf(e->motion_ms / def->period_ms);
    }
    if (motion == EYES_MOTION_NONE) {
        return;
    }
    const float reach = def->reach;
    const float phase = e->motion_ms / def->period_ms;
    const float turn = TWO_PI * phase;
    const float side = mirror ? -1.0f : 1.0f;
    float look_x = 0.0f;
    float look_y = 0.0f;
    switch (motion) {
    case EYES_MOTION_BOUNCE: {
        /* One hop a cycle; flattened on landing, drawn out at the top. */
        const float hop = sinf(PI * phase);
        out->offset_y = -reach * hop;
        out->squash = 1.0f - 1.6f * hop;
        break;
    }
    case EYES_MOTION_SHAKE:
    case EYES_MOTION_SWAY:
        out->offset_x = reach * sinf(turn);
        break;
    case EYES_MOTION_NOD: {
        /* Down first, and a little flatter at the bottom. */
        const float dip = sinf(turn);
        out->offset_y = reach * dip;
        out->squash = 0.5f * (dip > 0.0f ? dip : 0.0f);
        break;
    }
    case EYES_MOTION_TREMBLE:
        /* Two rhythms on each axis that only meet again after a whole cycle: a shiver. */
        out->offset_x = reach * (0.6f * sinf(10.0f * turn) + 0.4f * sinf(7.0f * turn));
        out->offset_y = reach * (0.6f * sinf(9.0f * turn + 1.0f) + 0.4f * sinf(13.0f * turn));
        break;
    case EYES_MOTION_SPIN:
        /* From the top, round. */
        look_x = side * reach * sinf(turn);
        look_y = -reach * cosf(turn);
        break;
    case EYES_MOTION_THROB:
        /* Squeezed, then drawn out, as steady as an engine. */
        out->squash = reach * sinf(turn);
        break;
    case EYES_MOTION_WOBBLE:
        /* A figure of eight, wider than tall: a head reeling. */
        out->offset_x = side * reach * sinf(turn);
        out->offset_y = 0.6f * reach * sinf(2.0f * turn + 0.7f);
        break;
    case EYES_MOTION_SCAN:
        look_x = side * reach * sinf(turn);
        break;
    case EYES_MOTION_READ: {
        /* Four lines a cycle: left to right, then back while moving one line down. */
        const float line = floorf(phase * 4.0f);
        const float along = phase * 4.0f - line;
        look_x = reach * (2.0f * fminf(along / 0.84f, 1.0f) - 1.0f);
        look_y = 0.13f * (line - 1.5f);
        break;
    }
    case EYES_MOTION_FLY:
        /* Two rhythms that only meet again after a whole cycle. */
        look_x = side * reach * sinf(7.0f * turn);
        look_y = 0.75f * reach * sinf(11.0f * turn + 1.3f);
        break;
    case EYES_MOTION_HOP:
        /* As an animator draws a hop: a crouch first, down and flattened (the anticipation that
         * says a jump is coming), the jump drawn out, then the landing, flattened again. */
        if (phase < HOP_CROUCH) {
            const float crouch = sinf(PI * phase / HOP_CROUCH);
            out->offset_y = 0.25f * reach * crouch;
            out->squash = 0.8f * crouch;
        } else if (phase < HOP_LANDING) {
            const float along = (phase - HOP_CROUCH) / (HOP_LANDING - HOP_CROUCH);
            const float height = sinf(PI * along);
            out->offset_y = -reach * height;
            out->squash = -0.6f * height * (1.0f - along);
        } else {
            out->squash = 0.7f * sinf(PI * (phase - HOP_LANDING) / (1.0f - HOP_LANDING));
        }
        break;
    default:
        break;
    }
    if (drives_gaze) {
        out->look_x += look_x;
        out->look_y += look_y;
    }
}

/* --- The frame ------------------------------------------------------------------------------ */

void eyes_director_reset(eyes_t *e)
{
    script_clear(&e->rest);
    script_clear(&e->reaction);
    script_clear(&e->state_loop);
    eyes_cast_reset(e);
    e->since_blink_ms = 0.0f;
    e->motion = EYES_MOTION_NONE;
    for (int side = 0; side < EYES_COUNT; side++) {
        e->blink[side].slowness = 1.0f;
        e->blink[side].depth = 1.0f;
    }
    blink_rearm(e);
    rest_rearm(e);
    listen_nod_rearm(e);
    e->saccade_in_ms = eyes_rng_range(&e->rng, e->cfg.saccade_min_ms, e->cfg.saccade_max_ms);
    e->micro_in_ms =
        eyes_rng_range(&e->rng, e->cfg.micro_saccade_min_ms, e->cfg.micro_saccade_max_ms);
}

/* What a step shows, laid over what the directive already holds. */
static void show_step(const eyes_t *e, const eyes_script_t *script, const eyes_step_t *step,
                      eyes_directive_t *out, bool *look_given)
{
    out->expression = step->expression;
    out->mirror = script->mirror != ((step->flags & EYES_STEP_MIRROR) != 0);
    out->sprite = step->sprite;
    out->sound = EYES_SOUND_NONE;
    out->merge = (step->flags & EYES_STEP_MERGE) != 0;
    out->slow_gaze = (step->flags & EYES_STEP_SLOW) != 0;
    out->offstage = (step->flags & EYES_STEP_OFFSTAGE) != 0;
    out->jump = (step->flags & EYES_STEP_JUMP) != 0;
    out->snap = (step->flags & EYES_STEP_SNAP) != 0;
    out->ooze = (step->flags & EYES_STEP_OOZE) != 0;
    out->hold = (step->flags & EYES_STEP_HOLD) != 0;
    if ((step->flags & EYES_STEP_LOOK_EVENT) != 0) {
        out->look_x = e->event_look_x;
        out->look_y = e->event_look_y;
        *look_given = true;
    } else if ((step->flags & EYES_STEP_LOOK_FREE) == 0) {
        /* As far as this performance goes (the frame keeps the gaze within its range); a look
         * that leaves the screen goes as far as it takes to leave it, in every performance. */
        const float reach = out->offstage ? e->cfg.offstage_reach : script->reach;
        out->look_x = (out->mirror ? -0.01f : 0.01f) * (float)step->look_x * reach;
        out->look_y = 0.01f * (float)step->look_y * reach;
        *look_given = true;
    }
}

void eyes_director_update(eyes_t *e, float dt_ms, eyes_directive_t *out)
{
    const eyes_config_t *cfg = &e->cfg;
    const eyes_state_def_t *def = eyes_state_get(e->state);
    const bool touched = e->inputs.finger_down;

    blink_advance(e, dt_ms);

    /* The reaction, if one plays. */
    if (e->reaction.scene != EYES_SCENE_NONE) {
        script_advance(e, &e->reaction, dt_ms);
    }

    /* Sleep: asked for, lying face down, or after a long rest that nothing disturbed; a tired
     * face dozes off sooner, a lively one later. */
    const bool sleeps_alone = e->state == EYES_IDLE && cfg->sleep_after_ms >= 0.0f;
    const float sleep_after_ms = cfg->sleep_after_ms * eyes_mood_pace(e, -EYES_MOOD_SLEEP_PACE);
    if (touched || !sleeps_alone) {
        e->rest_ms = 0.0f;
    } else {
        const float cap_ms = sleep_after_ms + cfg->drowsy_ms + 1.0f;
        e->rest_ms = e->rest_ms + dt_ms < cap_ms ? e->rest_ms + dt_ms : cap_ms;
    }
    bool asleep = e->state == EYES_SLEEP || e->face_down;
    bool drowsy = false;
    if (!asleep && sleeps_alone) {
        asleep = e->rest_ms >= sleep_after_ms + cfg->drowsy_ms;
        drowsy = !asleep && e->rest_ms >= sleep_after_ms;
    }
    if (e->asleep && !asleep && e->reaction.scene == EYES_SCENE_NONE) {
        reaction_start(e, eyes_react_wake(e, false));
    }
    const bool yawns = drowsy && !e->drowsy;
    e->asleep = asleep;
    e->drowsy = drowsy;
    /* Who came while the eyes slept is greeted now that they are awake and have nothing else to
     * show: after the waking up, not over it. So is the agony they kept. */
    if (e->owed != 0 && !asleep && e->reaction.scene == EYES_SCENE_NONE) {
        const eyes_stimulus_t owed = (eyes_stimulus_t)(e->owed - 1);
        e->owed = 0;
        reaction_start(e, eyes_react(e, owed, EYES_ZONE_ELSEWHERE));
    }

    /* While the person speaks, a nod now and then, or another of its ways: the eyes follow
     * what is said. */
    if (e->state == EYES_HEARING && !asleep && e->mic_envelope >= cfg->listen_level) {
        e->listen_nod_in_ms -= dt_ms;
        if (e->listen_nod_in_ms <= 0.0f && e->reaction.scene == EYES_SCENE_NONE) {
            reaction_start(e, listen_beat(e));
            listen_nod_rearm(e);
        }
    }
    const bool reacting = e->reaction.scene != EYES_SCENE_NONE;

    /* While it speaks, where a phrase ends (a pause after enough words) a speaker blinks. */
    bool phrase_ended = false;
    if (e->state == EYES_SPEAKING && !asleep) {
        if (e->voice_envelope >= cfg->listen_level) {
            age(&e->speech_run_ms, dt_ms);
        } else if (e->voice_envelope < 0.5f * cfg->listen_level) {
            phrase_ended = e->speech_run_ms >= cfg->phrase_ms;
            e->speech_run_ms = 0.0f;
        }
    } else {
        e->speech_run_ms = 0.0f;
    }

    /* The loop of the conversation state. */
    if (e->state_loop.scene != EYES_SCENE_NONE) {
        script_advance(e, &e->state_loop, dt_ms);
    }

    /* The scenes of rest: one now and then, a yawn when sleep comes. */
    const bool at_rest = e->state == EYES_IDLE && !asleep && !reacting && !touched;
    if (e->rest.scene != EYES_SCENE_NONE) {
        if (!at_rest) {
            rest_stop(e);
        } else if (!script_advance(e, &e->rest, dt_ms)) {
            rest_ended(e);
        }
    } else if (at_rest && cfg->idle_scene_min_ms >= 0.0f) {
        if (yawns) {
            rest_start(e, EYES_SCENE_YAWN);
        } else if (!drowsy) {
            e->idle_scene_in_ms -= dt_ms;
            if (e->idle_scene_in_ms <= 0.0f) {
                rest_start(e, eyes_cast_scene(e));
            }
        }
    }

    /* The face of the moment: the state, or the lowest layer that replaces it. */
    *out = (eyes_directive_t){
        .expression = def->expression,
        .look_x = (float)def->look_x * 0.01f,
        .look_y = (float)def->look_y * 0.01f,
        .sprite = EYES_SPRITE_NONE,
        .sound = def->sound,
    };
    uint8_t motion = def->motion;
    bool blink_allowed = true;
    bool look_given = false; /* a layer says where to look: no wandering, no finger */
    /* At rest the mood shows: its face wherever a layer asks for the plain one, a gaze that
     * wanders further when curious. A conversation state keeps its face and its gaze. */
    const bool mood_shows = e->state == EYES_IDLE && !asleep && !drowsy;
    const uint8_t rest_face = eyes_mood_face(e);
    const bool sulks = mood_shows && rest_face == EYES_EXPR_SULKY;
    float wander_reach =
        mood_shows ? 1.0f + EYES_MOOD_CURIOSITY_REACH * (e->mood.curiosity - cfg->mood_rest.curiosity)
                   : 1.0f;
    const eyes_script_t *under = NULL;
    if (asleep) {
        const eyes_state_def_t *asleep_def = eyes_state_get(EYES_SLEEP);
        out->expression = asleep_def->expression;
        out->look_x = (float)asleep_def->look_x * 0.01f;
        out->look_y = (float)asleep_def->look_y * 0.01f;
        out->sound = EYES_SOUND_NONE;
        motion = EYES_MOTION_NONE;
        look_given = true;
    } else if (e->state_loop.scene != EYES_SCENE_NONE) {
        under = &e->state_loop;
    } else if (e->rest.scene != EYES_SCENE_NONE) {
        under = &e->rest;
    } else if (e->state == EYES_IDLE) {
        if (drowsy) {
            out->expression = EYES_EXPR_SLEEPY;
            out->look_y = 0.3f;
            out->slow_gaze = true;
            wander_reach = 0.3f;
        } else if (touched && !sulks) {
            out->expression = EYES_EXPR_ATTENTIVE;
        }
    }
    const eyes_step_t *step = under != NULL ? script_step(under) : NULL;
    if (step != NULL) {
        show_step(e, under, step, out, &look_given);
        out->sound = def->sound; /* the loop of a state keeps the state's voice */
        motion = step->motion;
        blink_allowed = (step->flags & EYES_STEP_NO_BLINK) == 0;
    }

    /* A reaction takes the place of that face, or only adds its motion on top of it. */
    step = reacting ? script_step(&e->reaction) : NULL;
    if (step != NULL) {
        if ((step->flags & EYES_STEP_OVERLAY) == 0) {
            /* A step that does not say where to look keeps the gaze of the face under it. */
            show_step(e, &e->reaction, step, out, &look_given);
        }
        motion = step->motion;
        blink_allowed = (step->flags & EYES_STEP_NO_BLINK) == 0;
    }
    if (mood_shows && out->expression == EYES_EXPR_NEUTRAL) {
        out->expression = rest_face;
    }
    if (out->expression == EYES_EXPR_CLOSED || out->expression == EYES_EXPR_HIDDEN) {
        blink_allowed = false;
    }

    /* Where to look when no layer says: at the finger, or around the resting point. A sulking
     * face turns from the finger instead: it has not forgiven yet. */
    if (!look_given && !touched && !(e->linger_ms > 0.0f)) {
        wander(e, dt_ms, def, wander_reach, blink_allowed);
        float around_x = e->wander_x;
        float around_y = e->wander_y;
        eyes_acting_glance(e, dt_ms, &around_x, &around_y);
        out->look_x += around_x + e->micro_x;
        out->look_y += around_y + e->micro_y;
    } else {
        /* Something else has the gaze: a look of the face's own that was under way is dropped. */
        eyes_acting_glance_stop(e);
        if (look_given) {
            e->linger_ms = 0.0f; /* a layer says where to look: nothing lingers */
        } else if (touched) {
            gaze_towards(e, e->inputs.finger_x, e->inputs.finger_y, &out->look_x, &out->look_y);
            if (sulks) {
                out->look_x *= -EYES_MOOD_SULK_LOOK_AWAY;
                out->look_y *= -EYES_MOOD_SULK_LOOK_AWAY;
            }
            e->finger_look_x = out->look_x;
            e->finger_look_y = out->look_y;
            e->linger_ms = clampf(cfg->finger_linger_ms, 0.0f, LINGER_MAX_MS);
        } else {
            /* The finger has just gone: the gaze stays where it was a moment. */
            out->look_x = e->finger_look_x;
            out->look_y = e->finger_look_y;
            e->linger_ms -= dt_ms;
        }
    }
    apply_motion(e, motion, dt_ms, out->mirror, look_given || !touched, out);

    /* How the device is moved moves the eyes as marbles (eyes.c, gravity_pull), not the gaze.
     * The gaze stays within its range, but for a look that takes the eyes off the screen, where
     * the stage lets them through. */
    eyes_stage_look(e, out->offstage, &out->look_x, &out->look_y);

    if (phrase_ended && blink_allowed && !blink_busy(e) && !e->blink_again &&
        e->since_blink_ms >= PHRASE_BLINK_GAP_MS) {
        blink_both(e, 1.0f, 1.0f);
        blink_rearm(e);
    }

    /* A large change of face comes with a blink that hides it: the eyes close as it starts and
     * open on the new face. */
    if (blink_allowed && !blink_busy(e) && !e->blink_again &&
        e->since_blink_ms >= e->cfg.blink_face_change_min_ms &&
        face_change(e->driven_expression, e->driven_mirror, out->expression, out->mirror) >=
            e->cfg.blink_face_change) {
        blink_both(e, 1.0f, 1.0f);
        blink_rearm(e);
    }
    blink_schedule(e, dt_ms, blink_allowed);
    e->expression = out->expression;
}
