/* sources: components/eyes_core/src */
/* The face's mood: it leans back to its rest in its own time, the hour of the day moves that
 * rest, nothing can take it out of its bounds, and it comes back from a restart sound. */
#include "eyes/eyes.h"

#include <string.h>

#include "constants.h"
#include "test.h"

#define SCREEN_W 368
#define SCREEN_H 448
#define FRAME_US 16667u

static eyes_t s_eyes;
static eyes_t s_other;
static uint32_t s_rng = 0xC0FFEE11u;

static uint32_t random_below(uint32_t bound)
{
    s_rng ^= s_rng << 13;
    s_rng ^= s_rng >> 17;
    s_rng ^= s_rng << 5;
    return s_rng % bound;
}

static void start(eyes_t *eyes, uint32_t seed)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    eyes_init(eyes, &cfg, seed);
}

static eyes_mood_t mood_of(const eyes_t *eyes)
{
    eyes_mood_t mood;
    eyes_get_mood(eyes, &mood);
    return mood;
}

/* Time goes by, in steps of `step_us`. */
static void wait(eyes_t *eyes, float seconds, uint32_t step_us)
{
    for (float left_us = seconds * 1.0e6f; left_us > 0.0f; left_us -= (float)step_us) {
        eyes_update(eyes, step_us);
        eyes_presented(eyes);
    }
}

static bool within_bounds(const eyes_mood_t *mood)
{
    return mood->pleasure >= -1.0f && mood->pleasure <= 1.0f && mood->arousal >= -1.0f &&
           mood->arousal <= 1.0f && mood->dominance >= -1.0f && mood->dominance <= 1.0f &&
           mood->curiosity >= 0.0f && mood->curiosity <= 1.0f && mood->engagement >= 0.0f &&
           mood->engagement <= 1.0f;
}

static void a_new_face_is_in_its_resting_mood(void)
{
    start(&s_eyes, 1);
    const eyes_mood_t mood = mood_of(&s_eyes);
    CHECK(mood.pleasure == EYES_MOOD_REST_PLEASURE);
    CHECK(mood.arousal == EYES_MOOD_REST_AROUSAL);
    CHECK(mood.dominance == EYES_MOOD_REST_DOMINANCE);
    CHECK(mood.curiosity == EYES_MOOD_REST_CURIOSITY);
    CHECK(mood.engagement == EYES_MOOD_REST_ENGAGEMENT);
    /* Left alone for an hour, it is still there. */
    wait(&s_eyes, 3600.0f, 1000000u);
    const eyes_mood_t later = mood_of(&s_eyes);
    CHECK_NEAR(later.pleasure, EYES_MOOD_REST_PLEASURE, 0.001f);
    CHECK_NEAR(later.arousal, EYES_MOOD_REST_AROUSAL, 0.001f);
    CHECK_NEAR(later.curiosity, EYES_MOOD_REST_CURIOSITY, 0.001f);
}

static void each_axis_leans_back_to_its_rest_in_its_own_time(void)
{
    /* After an axis's own time, what separated it from its rest is down to a little over a
     * third (1/e), whatever the others do. */
    start(&s_eyes, 2);
    const eyes_mood_t far = {
        .pleasure = -0.9f, .arousal = 0.8f, .dominance = -0.7f, .curiosity = 1.0f,
        .engagement = 1.0f};
    const struct {
        float settle_ms;
        float rest;
        float from;
    } axes[] = {
        {EYES_MOOD_PLEASURE_SETTLE_MS, EYES_MOOD_REST_PLEASURE, far.pleasure},
        {EYES_MOOD_AROUSAL_SETTLE_MS, EYES_MOOD_REST_AROUSAL, far.arousal},
        {EYES_MOOD_DOMINANCE_SETTLE_MS, EYES_MOOD_REST_DOMINANCE, far.dominance},
        {EYES_MOOD_CURIOSITY_SETTLE_MS, EYES_MOOD_REST_CURIOSITY, far.curiosity},
        {EYES_MOOD_ENGAGEMENT_SETTLE_MS, EYES_MOOD_REST_ENGAGEMENT, far.engagement},
    };
    for (unsigned axis = 0; axis < sizeof(axes) / sizeof(axes[0]); axis++) {
        start(&s_eyes, 2);
        eyes_set_mood(&s_eyes, &far);
        wait(&s_eyes, axes[axis].settle_ms / 1000.0f, 250000u);
        const eyes_mood_t now = mood_of(&s_eyes);
        const float values[] = {now.pleasure, now.arousal, now.dominance, now.curiosity,
                                now.engagement};
        const float left = (values[axis] - axes[axis].rest) / (axes[axis].from - axes[axis].rest);
        CHECK_NEAR(left, 0.3679f, 0.02f);
    }
}

static void a_mood_changes_the_same_at_any_frame_rate(void)
{
    const eyes_mood_t far = {
        .pleasure = 0.9f, .arousal = -0.8f, .dominance = 0.6f, .curiosity = 0.0f,
        .engagement = 0.9f};
    start(&s_eyes, 3);
    start(&s_other, 3);
    eyes_set_mood(&s_eyes, &far);
    eyes_set_mood(&s_other, &far);
    wait(&s_eyes, 60.0f, FRAME_US);
    wait(&s_other, 60.0f, 2u * FRAME_US);
    const eyes_mood_t fast = mood_of(&s_eyes);
    const eyes_mood_t slow = mood_of(&s_other);
    CHECK_NEAR(fast.pleasure, slow.pleasure, 0.002f);
    CHECK_NEAR(fast.arousal, slow.arousal, 0.002f);
    CHECK_NEAR(fast.dominance, slow.dominance, 0.002f);
    CHECK_NEAR(fast.curiosity, slow.curiosity, 0.002f);
    CHECK_NEAR(fast.engagement, slow.engagement, 0.002f);
}

static void the_hour_moves_the_rest_of_the_arousal(void)
{
    /* Drowsy in the small hours, at its liveliest late in the morning, a dip after lunch,
     * winding down in the evening. An hour nobody knows moves nothing. */
    const float hours[] = {3.0f, 11.0f, 14.0f, 17.0f, 22.5f};
    float rest[sizeof(hours) / sizeof(hours[0])];
    for (unsigned i = 0; i < sizeof(hours) / sizeof(hours[0]); i++) {
        start(&s_eyes, 4);
        eyes_set_hour(&s_eyes, hours[i]);
        wait(&s_eyes, 20.0f * EYES_MOOD_AROUSAL_SETTLE_MS / 1000.0f, 1000000u);
        rest[i] = mood_of(&s_eyes).arousal;
    }
    CHECK(rest[0] < -0.3f);              /* the small hours */
    CHECK(rest[1] > 0.15f);              /* late morning */
    CHECK(rest[2] < rest[1] - 0.15f);    /* after lunch */
    CHECK(rest[3] > rest[2]);            /* the afternoon picks up */
    CHECK(rest[4] < rest[3] - 0.2f);     /* the evening */
    const float unknown[] = {-1.0f, 24.5f, 1000.0f, NAN, INFINITY};
    for (unsigned i = 0; i < sizeof(unknown) / sizeof(unknown[0]); i++) {
        start(&s_eyes, 4);
        eyes_set_hour(&s_eyes, 3.0f);
        eyes_set_hour(&s_eyes, unknown[i]);
        wait(&s_eyes, 20.0f * EYES_MOOD_AROUSAL_SETTLE_MS / 1000.0f, 1000000u);
        CHECK_NEAR(mood_of(&s_eyes).arousal, EYES_MOOD_REST_AROUSAL, 0.001f);
    }
}

static void the_bond_moves_where_the_pleasure_rests(void)
{
    /* A face that knows its person well leans back to a gladder place, one that misses them to
     * a sourer one, by as much; the other axes do not move. */
    const float long_enough = 20.0f * EYES_MOOD_PLEASURE_SETTLE_MS / 1000.0f;
    const struct {
        float bond;
        float moved; /* in swings */
    } cases[] = {
        {1.0f, 1.0f},  {-1.0f, -1.0f}, {0.5f, 0.5f},     {-0.2f, -0.2f}, {0.0f, 0.0f},
        {5.0f, 1.0f},  {-7.0f, -1.0f}, /* out of its range: brought in */
        {NAN, 0.0f},   {INFINITY, 0.0f}, {-INFINITY, 0.0f}, /* no warmth at all: none */
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        start(&s_eyes, 30);
        eyes_set_bond(&s_eyes, 1.0f);
        eyes_set_bond(&s_eyes, cases[i].bond);
        wait(&s_eyes, long_enough, 1000000u);
        const eyes_mood_t mood = mood_of(&s_eyes);
        CHECK_NEAR(mood.pleasure, EYES_MOOD_REST_PLEASURE + cases[i].moved * EYES_MOOD_BOND_SWING,
                   0.002f);
        CHECK_NEAR(mood.arousal, EYES_MOOD_REST_AROUSAL, 0.001f);
        CHECK_NEAR(mood.dominance, EYES_MOOD_REST_DOMINANCE, 0.001f);
        CHECK_NEAR(mood.curiosity, EYES_MOOD_REST_CURIOSITY, 0.001f);
        CHECK_NEAR(mood.engagement, EYES_MOOD_REST_ENGAGEMENT, 0.001f);
        CHECK(within_bounds(&mood));
    }
    /* A new face knows nobody. */
    start(&s_eyes, 31);
    wait(&s_eyes, long_enough, 1000000u);
    CHECK_NEAR(mood_of(&s_eyes).pleasure, EYES_MOOD_REST_PLEASURE, 0.001f);
    /* It is where the mood RESTS that moves, not the mood: said to a face, the bond changes
     * nothing at once. */
    start(&s_eyes, 32);
    eyes_set_bond(&s_eyes, 1.0f);
    CHECK(mood_of(&s_eyes).pleasure == EYES_MOOD_REST_PLEASURE);
    /* A setting of no swing: the bond moves nothing. */
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.mood_bond_swing = 0.0f;
    eyes_init(&s_eyes, &cfg, 33);
    eyes_set_bond(&s_eyes, 1.0f);
    wait(&s_eyes, long_enough, 1000000u);
    CHECK_NEAR(mood_of(&s_eyes).pleasure, EYES_MOOD_REST_PLEASURE, 0.001f);
    /* With the rest as it is set, the warmest bond takes the face close to contentment and not
     * into it (a face content of itself would have nothing left to be glad of): once pleased it
     * stays content, for its rest is above where contentment ends. The coldest leaves it short
     * of sulking: it sulks for a reason, and comes out of it. */
    CHECK(EYES_MOOD_REST_PLEASURE + EYES_MOOD_BOND_SWING < EYES_MOOD_CONTENT_ABOVE - 0.01f);
    CHECK(EYES_MOOD_REST_PLEASURE + EYES_MOOD_BOND_SWING > EYES_MOOD_CONTENT_UNTIL + 0.05f);
    CHECK(EYES_MOOD_REST_PLEASURE - EYES_MOOD_BOND_SWING > EYES_MOOD_SULK_UNTIL + 0.03f);
}

static void the_day_has_no_seam_at_midnight(void)
{
    /* A minute before midnight and a minute after: the same rest, nearly. */
    float rest[2];
    const float hours[2] = {23.98f, 0.02f};
    for (int i = 0; i < 2; i++) {
        start(&s_eyes, 5);
        eyes_set_hour(&s_eyes, hours[i]);
        wait(&s_eyes, 20.0f * EYES_MOOD_AROUSAL_SETTLE_MS / 1000.0f, 1000000u);
        rest[i] = mood_of(&s_eyes).arousal;
    }
    CHECK_NEAR(rest[0], rest[1], 0.01f);
}

static void a_mood_given_back_is_made_sound(void)
{
    /* After a restart the mood kept is given back: whatever was kept, the face has a mood
     * within its bounds, and what is not a number is the rest. */
    start(&s_eyes, 6);
    const eyes_mood_t wild = {
        .pleasure = 12.0f, .arousal = -40.0f, .dominance = NAN, .curiosity = -3.0f,
        .engagement = INFINITY};
    eyes_set_mood(&s_eyes, &wild);
    const eyes_mood_t mood = mood_of(&s_eyes);
    CHECK(mood.pleasure == 1.0f);
    CHECK(mood.arousal == -1.0f);
    CHECK(mood.dominance == EYES_MOOD_REST_DOMINANCE);
    CHECK(mood.curiosity == 0.0f);
    CHECK(mood.engagement == EYES_MOOD_REST_ENGAGEMENT);
    eyes_set_mood(&s_eyes, NULL); /* nothing kept: nothing changes */
    const eyes_mood_t after = mood_of(&s_eyes);
    CHECK(memcmp(&mood, &after, sizeof(mood)) == 0);
}

static void nothing_takes_a_mood_out_of_its_bounds(void)
{
    /* Ten thousand events, states, moods given back and jumps of the clock, in any order. */
    start(&s_eyes, 7);
    int out = 0;
    for (int i = 0; i < 10000; i++) {
        switch (random_below(5)) {
        case 0: {
            const eyes_event_t event = {
                .kind = (eyes_event_kind_t)random_below(EYES_EV_KIND_COUNT),
                .x = (float)random_below(SCREEN_W),
                .y = (float)random_below(SCREEN_H)};
            eyes_post_event(&s_eyes, &event);
            break;
        }
        case 1:
            eyes_set_state(&s_eyes, (eyes_state_t)random_below(EYES_STATE_COUNT));
            break;
        case 2: {
            const eyes_mood_t given = {
                .pleasure = (float)random_below(600) / 100.0f - 3.0f,
                .arousal = (float)random_below(600) / 100.0f - 3.0f,
                .dominance = (float)random_below(600) / 100.0f - 3.0f,
                .curiosity = (float)random_below(600) / 100.0f - 3.0f,
                .engagement = (float)random_below(600) / 100.0f - 3.0f};
            eyes_set_mood(&s_eyes, &given);
            break;
        }
        case 3:
            eyes_set_hour(&s_eyes, (float)random_below(3000) / 100.0f - 3.0f);
            break;
        default:
            break;
        }
        eyes_update(&s_eyes, 1u + random_below(2000000u));
        eyes_presented(&s_eyes);
        const eyes_mood_t mood = mood_of(&s_eyes);
        out += within_bounds(&mood) ? 0 : 1;
    }
    CHECK(out == 0);
}

static void a_mood_is_within_its_bounds_the_instant_something_is_felt(void)
{
    /* Read at once, before the face moves again: a mood kept through a restart is read at any
     * moment. */
    start(&s_eyes, 9);
    const eyes_mood_t low = {.pleasure = -0.98f, .arousal = 0.95f, .dominance = -0.97f,
                             .curiosity = 0.5f, .engagement = 0.99f};
    eyes_set_mood(&s_eyes, &low);
    const eyes_event_t fall = {.kind = EYES_EV_FREEFALL};
    eyes_post_event(&s_eyes, &fall);
    const eyes_mood_t felt = mood_of(&s_eyes);
    CHECK(within_bounds(&felt));
    CHECK(felt.pleasure == -1.0f && felt.arousal == 1.0f && felt.dominance == -1.0f);
}

static void the_same_seed_and_events_give_the_same_mood(void)
{
    start(&s_eyes, 8);
    start(&s_other, 8);
    int different = 0;
    for (int i = 0; i < 3000; i++) {
        if (i % 37 == 0) {
            const eyes_event_t event = {
                .kind = (eyes_event_kind_t)random_below(EYES_EV_KIND_COUNT), .x = 120.0f,
                .y = 200.0f};
            eyes_post_event(&s_eyes, &event);
            eyes_post_event(&s_other, &event);
        }
        eyes_update(&s_eyes, FRAME_US);
        eyes_update(&s_other, FRAME_US);
        const eyes_mood_t a = mood_of(&s_eyes);
        const eyes_mood_t b = mood_of(&s_other);
        different += memcmp(&a, &b, sizeof(a)) != 0 ? 1 : 0;
    }
    CHECK(different == 0);
}

/* --- What a mood shows ---------------------------------------------------------------------- */

static eyes_status_t status_of(const eyes_t *eyes)
{
    eyes_status_t out;
    eyes_get_status(eyes, &out);
    return out;
}

/* A face with no scene of its own and no sleep, its eyes open, at rest. */
static void start_at_rest(eyes_t *eyes, uint32_t seed)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.idle_scene_min_ms = -1.0f;
    cfg.sleep_after_ms = -1.0f;
    eyes_init(eyes, &cfg, seed);
    wait(eyes, 2.0f, FRAME_US);
}

/* The mood held where it is given for `seconds` (it would lean back to its rest otherwise). */
static void hold(eyes_t *eyes, const eyes_mood_t *mood, float seconds)
{
    for (float left = seconds; left > 0.0f; left -= 0.5f) {
        eyes_set_mood(eyes, mood);
        wait(eyes, 0.5f, FRAME_US);
    }
}

static eyes_mood_t resting(void)
{
    return (eyes_mood_t){EYES_MOOD_REST_PLEASURE, EYES_MOOD_REST_AROUSAL, EYES_MOOD_REST_DOMINANCE,
                         EYES_MOOD_REST_CURIOSITY, EYES_MOOD_REST_ENGAGEMENT};
}

static void the_face_at_rest_is_the_mood_s(void)
{
    start_at_rest(&s_eyes, 20);
    CHECK(status_of(&s_eyes).expression == EYES_EXPR_NEUTRAL);
    eyes_mood_t mood = resting();
    mood.pleasure = 0.6f;
    hold(&s_eyes, &mood, 1.0f);
    CHECK(status_of(&s_eyes).expression == EYES_EXPR_CONTENT);
    mood.pleasure = -0.6f;
    hold(&s_eyes, &mood, 1.0f);
    CHECK(status_of(&s_eyes).expression == EYES_EXPR_SULKY);
    mood = resting();
    mood.arousal = -0.7f;
    hold(&s_eyes, &mood, 1.0f);
    CHECK(status_of(&s_eyes).expression == EYES_EXPR_WEARY);
    /* Sour and tired: sour shows. */
    mood.pleasure = -0.6f;
    hold(&s_eyes, &mood, 1.0f);
    CHECK(status_of(&s_eyes).expression == EYES_EXPR_SULKY);
    /* Left alone long enough, the plain face again. */
    wait(&s_eyes, 1800.0f, 500000u);
    CHECK(status_of(&s_eyes).expression == EYES_EXPR_NEUTRAL);
}

static void a_mood_on_a_bound_does_not_flicker(void)
{
    /* A pleasure that hovers around the bound where the face turns sulky: taken once, the
     * sulky face is kept until the mood is clearly better. */
    start_at_rest(&s_eyes, 21);
    eyes_mood_t mood = resting();
    int changes = 0;
    uint8_t before = status_of(&s_eyes).expression;
    for (int i = 0; i < 400; i++) {
        mood.pleasure = EYES_MOOD_SULK_BELOW + ((i & 1) != 0 ? 0.03f : -0.03f);
        eyes_set_mood(&s_eyes, &mood);
        eyes_update(&s_eyes, FRAME_US);
        const uint8_t now = status_of(&s_eyes).expression;
        changes += now != before ? 1 : 0;
        before = now;
    }
    CHECK(changes == 1);
    CHECK(before == EYES_EXPR_SULKY);
}

static void no_mood_shows_an_alarm_at_rest(void)
{
    /* Whatever the mood, the face at rest is one of its own four: never the sad face that says
     * something failed, never the wide one that says « I am listening ». */
    start_at_rest(&s_eyes, 22);
    int strange = 0;
    for (int p = -10; p <= 10; p += 2) {
        for (int a = -10; a <= 10; a += 2) {
            for (int d = -10; d <= 10; d += 5) {
                const eyes_mood_t mood = {0.1f * (float)p, 0.1f * (float)a, 0.1f * (float)d,
                                          (float)((p + a + 20) % 11) / 10.0f,
                                          (float)((a + d + 20) % 11) / 10.0f};
                eyes_set_mood(&s_eyes, &mood);
                eyes_update(&s_eyes, FRAME_US);
                const uint8_t face = status_of(&s_eyes).expression;
                strange += face == EYES_EXPR_NEUTRAL || face == EYES_EXPR_CONTENT ||
                                   face == EYES_EXPR_SULKY || face == EYES_EXPR_WEARY
                               ? 0
                               : 1;
            }
        }
    }
    CHECK(strange == 0);
}

static void only_at_rest_does_a_mood_show(void)
{
    /* A state keeps its face, its gaze, its blinks, its breath, and what a shake does to it,
     * whatever the mood: two faces alike but for their mood play every state's film alike, frame
     * for frame, through a fit of dizziness and back. */
    const eyes_mood_t moods[] = {
        {-0.9f, -0.9f, -0.9f, 0.0f, 0.0f}, {0.9f, 0.9f, 0.9f, 1.0f, 1.0f},
        {-0.9f, 0.9f, 0.0f, 0.5f, 0.5f},   {0.9f, -0.9f, 0.0f, 0.5f, 0.5f},
    };
    const eyes_mood_t rest = resting();
    for (int state = EYES_IDLE + 1; state < EYES_STATE_COUNT; state++) {
        long different = 0;
        for (unsigned m = 0; m < sizeof(moods) / sizeof(moods[0]); m++) {
            start(&s_eyes, 23);
            start(&s_other, 23);
            wait(&s_eyes, 1.0f, FRAME_US);
            wait(&s_other, 1.0f, FRAME_US);
            eyes_set_state(&s_eyes, (eyes_state_t)state);
            eyes_set_state(&s_other, (eyes_state_t)state);
            for (int i = 0; i < 12 * 60; i++) {
                if (i % 30 == 0) {
                    eyes_set_mood(&s_eyes, &rest);
                    eyes_set_mood(&s_other, &moods[m]);
                }
                if (i == 6 * 60) {
                    const eyes_event_t shake = {.kind = EYES_EV_SHAKE};
                    eyes_post_event(&s_eyes, &shake);
                    eyes_post_event(&s_other, &shake);
                }
                eyes_update(&s_eyes, FRAME_US);
                eyes_update(&s_other, FRAME_US);
                different += memcmp(eyes_pose(&s_eyes), eyes_pose(&s_other),
                                    sizeof(eyes_pose_t)) != 0
                                 ? 1
                                 : 0;
            }
        }
        CHECK(different == 0);
    }
}

static void a_lively_face_breathes_faster(void)
{
    /* Breaths counted on the eyes' width (a breath swells them; a blink leaves it alone, and the
     * pop that follows one, which does not, is held), the gaze held by a finger at the middle of
     * the face. */
    int breaths[2];
    for (int i = 0; i < 2; i++) {
        eyes_mood_t mood = resting();
        mood.arousal = i == 0 ? 0.8f : -0.8f;
        start_at_rest(&s_eyes, 28);
        eyes_tunables(&s_eyes)->jelly_blink_pop = 0.0f;
        const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = 212.0f,
                                     .gravity_y = 1.0f};
        eyes_feed(&s_eyes, &ahead);
        hold(&s_eyes, &mood, 3.0f);
        float least = 1.0e9f;
        float most = 0.0f;
        for (int f = 0; f < 20 * 60; f++) { /* the range of a few breaths first */
            if (f % 30 == 0) {
                eyes_set_mood(&s_eyes, &mood);
            }
            eyes_update(&s_eyes, FRAME_US);
            const float width = eyes_pose(&s_eyes)->eye[EYES_LEFT].hw;
            least = fminf(least, width);
            most = fmaxf(most, width);
        }
        const float middle = 0.5f * (least + most);
        breaths[i] = 0;
        bool above = false;
        for (int f = 0; f < 180 * 60; f++) {
            if (f % 30 == 0) {
                eyes_set_mood(&s_eyes, &mood);
            }
            eyes_update(&s_eyes, FRAME_US);
            const float width = eyes_pose(&s_eyes)->eye[EYES_LEFT].hw;
            /* A breath: the width crosses its middle upwards, from clearly under it. */
            if (!above && width > middle + 0.15f * (most - least)) {
                above = true;
                breaths[i]++;
            } else if (above && width < middle - 0.15f * (most - least)) {
                above = false;
            }
        }
    }
    printf("     in three minutes: %d breaths lively, %d tired\n", breaths[0], breaths[1]);
    CHECK(breaths[0] > 30 && breaths[1] > 25);
    CHECK((float)breaths[0] > 1.25f * (float)breaths[1]);
}

/* How many blinks and how many moves of the gaze a face makes in ten minutes of a mood. */
typedef struct {
    int blinks;
    int looks;
} liveliness_t;

static liveliness_t liveliness_in(const eyes_mood_t *mood, uint32_t seed)
{
    liveliness_t count = {0, 0};
    start_at_rest(&s_eyes, seed);
    bool was_blinking = false;
    float look_x = status_of(&s_eyes).look_x;
    float settled_x = look_x;
    for (int i = 0; i < 600 * 60; i++) {
        if (i % 30 == 0) {
            eyes_set_mood(&s_eyes, mood);
        }
        eyes_update(&s_eyes, FRAME_US);
        eyes_presented(&s_eyes);
        const eyes_status_t now = status_of(&s_eyes);
        count.blinks += now.blinking[EYES_LEFT] && !was_blinking ? 1 : 0;
        was_blinking = now.blinking[EYES_LEFT];
        /* A move of the gaze: it has left where it had settled by a tenth of its range. */
        if (fabsf(now.look_x - settled_x) > 0.1f && fabsf(now.look_x - look_x) < 0.002f) {
            count.looks++;
            settled_x = now.look_x;
        }
        look_x = now.look_x;
    }
    return count;
}

static void a_lively_face_blinks_and_looks_around_more(void)
{
    eyes_mood_t lively = resting();
    lively.arousal = 0.8f;
    eyes_mood_t drowsy = resting();
    drowsy.arousal = -0.3f; /* tired, not yet the weary face */
    const liveliness_t up = liveliness_in(&lively, 24);
    const liveliness_t down = liveliness_in(&drowsy, 24);
    printf("     in ten minutes: %d blinks and %d looks lively, %d and %d tired\n", up.blinks,
           up.looks, down.blinks, down.looks);
    CHECK(up.blinks > down.blinks + down.blinks / 5);
    CHECK(up.looks > down.looks + down.looks / 5);
    /* Lively or tired, still a face: it blinks every two to eight seconds on average. */
    CHECK(up.blinks < 300 && down.blinks > 75);
}

static void a_curious_face_looks_further(void)
{
    float widest[2];
    for (int i = 0; i < 2; i++) {
        eyes_mood_t mood = resting();
        mood.curiosity = i == 0 ? 0.0f : 1.0f;
        start_at_rest(&s_eyes, 25);
        widest[i] = 0.0f;
        for (int f = 0; f < 300 * 60; f++) {
            if (f % 30 == 0) {
                eyes_set_mood(&s_eyes, &mood);
            }
            eyes_update(&s_eyes, FRAME_US);
            eyes_presented(&s_eyes);
            widest[i] = fmaxf(widest[i], fabsf(status_of(&s_eyes).look_x));
        }
    }
    CHECK(widest[1] > 1.2f * widest[0]);
}

static void a_tired_face_dozes_off_sooner(void)
{
    float dozed_after_s[2] = {-1.0f, -1.0f};
    for (int i = 0; i < 2; i++) {
        eyes_config_t cfg;
        eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
        cfg.idle_scene_min_ms = -1.0f;
        eyes_init(&s_eyes, &cfg, 26);
        eyes_mood_t mood = resting();
        mood.arousal = i == 0 ? 0.0f : -0.6f;
        for (int f = 0; f < 600 * 60 && dozed_after_s[i] < 0.0f; f++) {
            if (f % 30 == 0) {
                eyes_set_mood(&s_eyes, &mood);
            }
            eyes_update(&s_eyes, FRAME_US);
            eyes_presented(&s_eyes);
            if (status_of(&s_eyes).drowsy) {
                dozed_after_s[i] = (float)f / 60.0f;
            }
        }
    }
    CHECK_NEAR(dozed_after_s[0], (float)EYES_SLEEP_AFTER_MS / 1000.0f, 1.0f);
    CHECK(dozed_after_s[1] > 60.0f);
    CHECK(dozed_after_s[1] < 0.8f * dozed_after_s[0]);
}

static void a_sulking_face_looks_away_from_the_finger(void)
{
    /* A finger on the right of the screen: a face at peace turns its eyes to it, wide; a
     * sulking one keeps its sulk and looks the other way. Until it is made up with. */
    const eyes_inputs_t finger = {.finger_down = true, .finger_x = 330.0f, .finger_y = 212.0f,
                                  .gravity_y = 1.0f};
    start_at_rest(&s_eyes, 27);
    eyes_feed(&s_eyes, &finger);
    wait(&s_eyes, 1.5f, FRAME_US);
    CHECK(status_of(&s_eyes).look_x > 0.5f);
    CHECK(status_of(&s_eyes).expression == EYES_EXPR_ATTENTIVE);

    start_at_rest(&s_eyes, 27);
    eyes_mood_t sour = resting();
    sour.pleasure = -0.6f;
    eyes_set_mood(&s_eyes, &sour);
    eyes_feed(&s_eyes, &finger);
    hold(&s_eyes, &sour, 1.5f);
    CHECK(status_of(&s_eyes).look_x < -0.3f);
    CHECK(status_of(&s_eyes).expression == EYES_EXPR_SULKY);
}

int main(void)
{
    RUN(the_face_at_rest_is_the_mood_s);
    RUN(a_mood_on_a_bound_does_not_flicker);
    RUN(no_mood_shows_an_alarm_at_rest);
    RUN(only_at_rest_does_a_mood_show);
    RUN(a_lively_face_breathes_faster);
    RUN(a_lively_face_blinks_and_looks_around_more);
    RUN(a_curious_face_looks_further);
    RUN(a_tired_face_dozes_off_sooner);
    RUN(a_sulking_face_looks_away_from_the_finger);
    RUN(a_new_face_is_in_its_resting_mood);
    RUN(each_axis_leans_back_to_its_rest_in_its_own_time);
    RUN(a_mood_changes_the_same_at_any_frame_rate);
    RUN(the_hour_moves_the_rest_of_the_arousal);
    RUN(the_bond_moves_where_the_pleasure_rests);
    RUN(the_day_has_no_seam_at_midnight);
    RUN(a_mood_given_back_is_made_sound);
    RUN(nothing_takes_a_mood_out_of_its_bounds);
    RUN(a_mood_is_within_its_bounds_the_instant_something_is_felt);
    RUN(the_same_seed_and_events_give_the_same_mood);
    return test_summary("test_mood");
}
