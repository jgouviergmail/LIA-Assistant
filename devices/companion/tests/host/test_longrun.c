/* sources: components/eyes_core/src */
/* A month without a restart: thirty simulated days of rest, events and conversation states,
 * then two hours at frame rate. Nothing may drift, overflow or stop living. */
#include "eyes/eyes.h"

#include "constants.h"
#include "test.h"

#define SCREEN_W 368
#define SCREEN_H 448

static eyes_sprites_t s_sprites;
static eyes_t s_eyes;
static uint32_t s_rng = 0x5EED5EEDu;

static uint32_t random_below(uint32_t bound)
{
    s_rng ^= s_rng << 13;
    s_rng ^= s_rng >> 17;
    s_rng ^= s_rng << 5;
    return s_rng % bound;
}

typedef struct {
    long not_finite;
    long outside;
    long away_long; /* off the screen for longer than a scene that leaves it lasts */
    long away;      /* steps on which a scene had the eyes off the screen: it does happen */
    long drifted;
    long moody; /* a mood out of its bounds, or that is no number */
    long sized; /* steps on which both eyes had a size: the checks above looked at something */
    float away_ms; /* how long the eyes have been off the screen, this time */
} faults_t;

/** The longest the eyes may be let off the screen at a stretch: a scene that leaves it lasts some
 *  six seconds, and they are back within one more. */
#define AWAY_MOST_MS 12000.0f

static void check_invariants(faults_t *faults, float step_ms)
{
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    eyes_status_t status;
    eyes_get_status(&s_eyes, &status);
    /* An eye is off the screen only while a scene took the eyes there, and never for long. */
    faults->away_ms = status.offstage ? faults->away_ms + step_ms : 0.0f;
    faults->away += status.offstage ? 1 : 0;
    if (faults->away_ms > AWAY_MOST_MS) {
        faults->away_long++;
    }
    if (pose->eye[EYES_LEFT].hw > 0.0f && pose->eye[EYES_LEFT].hh > 0.0f &&
        pose->eye[EYES_RIGHT].hw > 0.0f && pose->eye[EYES_RIGHT].hh > 0.0f) {
        faults->sized++;
    }
    for (int side = 0; side < EYES_COUNT; side++) {
        const eyes_shape_t *eye = &pose->eye[side];
        if (!isfinite(eye->cx) || !isfinite(eye->cy) || !isfinite(eye->hw) ||
            !isfinite(eye->hh) || !isfinite(eye->radius) || !isfinite(eye->lid_top) ||
            !isfinite(eye->lid_top_tilt) || !isfinite(eye->lid_bottom) ||
            !isfinite(eye->lid_bottom_curve)) {
            faults->not_finite++;
        }
        if (!status.offstage && eye->hw > 0.0f && eye->hh > 0.0f &&
            (eye->cx - eye->hw < 0.0f || eye->cx + eye->hw > (float)SCREEN_W ||
             eye->cy - eye->hh < 0.0f || eye->cy + eye->hh > (float)SCREEN_H)) {
            faults->outside++;
        }
    }
    if (!isfinite(status.drift_x) || !isfinite(status.drift_y) ||
        fabsf(status.drift_x) > EYES_DRIFT_RANGE_PX + 0.01f ||
        fabsf(status.drift_y) > EYES_DRIFT_RANGE_PX + 0.01f) {
        faults->drifted++;
    }
    eyes_mood_t mood;
    eyes_get_mood(&s_eyes, &mood);
    /* Written so that a value that is no number counts as out of bounds. */
    if (!(mood.pleasure >= -1.0f && mood.pleasure <= 1.0f && mood.arousal >= -1.0f &&
          mood.arousal <= 1.0f && mood.dominance >= -1.0f && mood.dominance <= 1.0f &&
          mood.curiosity >= 0.0f && mood.curiosity <= 1.0f && mood.engagement >= 0.0f &&
          mood.engagement <= 1.0f)) {
        faults->moody++;
    }
}

static void thirty_days_leave_the_face_sound(void)
{
    faults_t faults = {0};
    const long steps = 30L * 24L * 3600L * 4L; /* a quarter of a second per step */
    for (long step = 0; step < steps; step++) {
        if (step % 360 == 0) {
            const eyes_event_t event = {
                .kind = (eyes_event_kind_t)random_below(EYES_EV_KIND_COUNT),
                .x = (float)random_below(SCREEN_W),
                .y = (float)random_below(SCREEN_H),
            };
            eyes_post_event(&s_eyes, &event);
        }
        if (step % 2400 == 0) {
            eyes_set_state(&s_eyes, (eyes_state_t)random_below(EYES_STATE_COUNT));
        }
        if (step % 240 == 0) {
            /* The clock goes round, minute by minute, thirty times; now and then it is lost. */
            const float hour = (float)(step / 240 % 1440) / 60.0f;
            eyes_set_hour(&s_eyes, step % 86400 == 0 ? -1.0f : hour);
        }
        eyes_update(&s_eyes, 250000u);
        eyes_presented(&s_eyes);
        check_invariants(&faults, 250.0f);
    }
    CHECK(faults.not_finite == 0);
    CHECK(faults.outside == 0);
    CHECK(faults.away_long == 0);
    CHECK(faults.away > 100); /* in a month the eyes did leave the screen, and came back */
    CHECK(faults.drifted == 0);
    CHECK(faults.moody == 0);
    CHECK(faults.sized > steps / 2);
}

static void after_a_month_the_eyes_still_live(void)
{
    faults_t faults = {0};
    eyes_set_state(&s_eyes, EYES_IDLE);
    const eyes_event_t face_up = {.kind = EYES_EV_FACE_UP};
    eyes_post_event(&s_eyes, &face_up);
    int blinks = 0;
    int scenes = 0;
    bool was_blinking = false;
    int previous_scene = EYES_SCENE_NONE;
    for (long frame = 0; frame < 2L * 3600L * 60L; frame++) {
        if (frame % (60 * 60) == 0) {
            /* A button press a minute keeps the face awake. */
            const eyes_event_t button = {.kind = EYES_EV_BUTTON};
            eyes_post_event(&s_eyes, &button);
        }
        eyes_update(&s_eyes, 16667u);
        eyes_presented(&s_eyes);
        check_invariants(&faults, 16.667f);
        eyes_status_t status;
        eyes_get_status(&s_eyes, &status);
        if (status.blinking[EYES_LEFT] && !was_blinking) {
            blinks++;
        }
        was_blinking = status.blinking[EYES_LEFT];
        if (status.rest_scene != EYES_SCENE_NONE && status.rest_scene != previous_scene) {
            scenes++;
        }
        previous_scene = status.rest_scene;
    }
    CHECK(blinks > 500);
    CHECK(scenes > 50);
    CHECK(faults.not_finite == 0);
    CHECK(faults.outside == 0);
    CHECK(faults.away_long == 0);
    CHECK(faults.drifted == 0);
    CHECK(faults.moody == 0);
}

int main(void)
{
    eyes_sprites_bake(&s_sprites, 1.0f);
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    eyes_init(&s_eyes, &cfg, 20261215u);
    RUN(thirty_days_leave_the_face_sound);
    RUN(after_a_month_the_eyes_still_live);
    return test_summary("test_longrun");
}
