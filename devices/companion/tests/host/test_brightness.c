/* sources: components/display_out/src components/eyes_core/src components/texts/src */
/* How bright the panel is, moment by moment, and how it gets there. */
#include <math.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "display_out/brightness.h"
#include "test.h"

static brightness_config_t s_cfg;

static int wanted(bool lit, bool fading_out, bool want_dark, bool listening, bool asleep)
{
    const brightness_moment_t moment = {.lit = lit, .fading_out = fading_out,
                                        .want_dark = want_dark, .listening = listening,
                                        .asleep = asleep};
    return brightness_wanted(&s_cfg, &moment);
}

static void each_moment_has_its_level(void)
{
    brightness_config_default(&s_cfg);
    CHECK(wanted(true, false, false, true, false) == DISPLAY_BRIGHTNESS_ACTIVE_PERCENT);
    CHECK(wanted(true, false, false, false, false) == DISPLAY_BRIGHTNESS_REST_PERCENT);
    CHECK(wanted(true, false, false, false, true) == DISPLAY_BRIGHTNESS_ASLEEP_PERCENT);
    /* Asleep wins over listening: closed eyes are not lit up. */
    CHECK(wanted(true, false, false, true, true) == DISPLAY_BRIGHTNESS_ASLEEP_PERCENT);
    /* Dark: before the first frame, before a restart, while something changes out of sight. */
    CHECK(wanted(false, false, false, true, false) == 0);
    CHECK(wanted(true, true, false, true, false) == 0);
    CHECK(wanted(true, false, true, true, false) == 0);
    /* Sleeping is dimmer than resting, which is dimmer than listening. */
    CHECK(DISPLAY_BRIGHTNESS_ASLEEP_PERCENT < DISPLAY_BRIGHTNESS_REST_PERCENT);
    CHECK(DISPLAY_BRIGHTNESS_REST_PERCENT < DISPLAY_BRIGHTNESS_ACTIVE_PERCENT);
}

static void no_level_goes_above_the_ceiling(void)
{
    brightness_config_default(&s_cfg);
    s_cfg.ceiling_percent = 40;
    CHECK(wanted(true, false, false, true, false) == 40);
    CHECK(wanted(true, false, false, false, false) == 40);
    CHECK(wanted(true, false, false, false, true) == DISPLAY_BRIGHTNESS_ASLEEP_PERCENT);
    /* A ceiling outside 0..100 is read as its bound. */
    s_cfg.ceiling_percent = 250;
    CHECK(wanted(true, false, false, true, false) == DISPLAY_BRIGHTNESS_ACTIVE_PERCENT);
    s_cfg.active_percent = 180;
    CHECK(wanted(true, false, false, true, false) == 100);
    s_cfg.ceiling_percent = -5;
    CHECK(wanted(true, false, false, true, false) == 0);
}

static void it_moves_by_small_steps_and_stops_where_it_is_asked(void)
{
    brightness_config_default(&s_cfg);
    int level = 0;
    int frames = 0;
    int largest = 0;
    while (level != DISPLAY_BRIGHTNESS_ACTIVE_PERCENT && frames < 1000) {
        const int next = brightness_step(&s_cfg, level, DISPLAY_BRIGHTNESS_ACTIVE_PERCENT, false);
        largest = abs(next - level) > largest ? abs(next - level) : largest;
        level = next;
        frames++;
    }
    CHECK(level == DISPLAY_BRIGHTNESS_ACTIVE_PERCENT);
    CHECK(largest == DISPLAY_BRIGHTNESS_STEP_PERCENT);
    CHECK(frames == DISPLAY_BRIGHTNESS_ACTIVE_PERCENT / DISPLAY_BRIGHTNESS_STEP_PERCENT);
    /* Fast, down to dark: a few frames, and not one below zero. */
    frames = 0;
    while (level != 0 && frames < 1000) {
        level = brightness_step(&s_cfg, level, 0, true);
        CHECK(level >= 0);
        frames++;
    }
    CHECK(level == 0);
    CHECK(frames <= 12);
    /* Never past what is asked, whatever the step. */
    CHECK(brightness_step(&s_cfg, 48, 50, true) == 50);
    CHECK(brightness_step(&s_cfg, 52, 50, true) == 50);
    CHECK(brightness_step(&s_cfg, 50, 50, false) == 50);
}

/* At rest, a face of `glad` (-1 sour .. 1 glad), startled or not. */
static int at_rest(float glad, bool startled)
{
    const brightness_moment_t moment = {.lit = true, .glad = glad, .startled = startled};
    return brightness_wanted(&s_cfg, &moment);
}

/* At rest the light follows the face: a glad one glows a little more, a sour one a little less,
 * by no more than the swing; a startled one lights up. No drawing in it: the panel's level. */
static void at_rest_the_light_follows_the_mood(void)
{
    brightness_config_default(&s_cfg);
    const int rest = DISPLAY_BRIGHTNESS_REST_PERCENT;
    const int swing = DISPLAY_BRIGHTNESS_MOOD_SWING_PERCENT;
    CHECK(swing > 0 && s_cfg.mood_swing_percent == swing);
    CHECK(at_rest(0.0f, false) == rest);
    CHECK(at_rest(1.0f, false) == rest + swing);
    CHECK(at_rest(-1.0f, false) == rest - swing);
    CHECK(at_rest(0.5f, false) == rest + swing / 2);
    CHECK(at_rest(-0.5f, false) == rest - swing / 2);
    /* A mood beyond its range is its bound; one that is no number is none. */
    CHECK(at_rest(7.0f, false) == rest + swing);
    CHECK(at_rest(-7.0f, false) == rest - swing);
    CHECK(at_rest(NAN, false) == rest);
    CHECK(at_rest(NAN, true) == rest + DISPLAY_BRIGHTNESS_STARTLED_LIFT_PERCENT);
    /* Startled: lit up by the lift, on top of the mood. */
    const int lift = DISPLAY_BRIGHTNESS_STARTLED_LIFT_PERCENT;
    CHECK(lift > 0 && s_cfg.startled_lift_percent == lift);
    CHECK(at_rest(0.0f, true) == rest + lift);
    CHECK(at_rest(-1.0f, true) == rest - swing + lift);
}

/* The mood lights nothing but a face at rest, awake: a conversation, sleep and the dark keep
 * their levels. */
static void the_mood_lights_a_face_at_rest_only(void)
{
    brightness_config_default(&s_cfg);
    const brightness_moment_t listening = {.lit = true, .listening = true, .glad = 1.0f,
                                           .startled = true};
    CHECK(brightness_wanted(&s_cfg, &listening) == DISPLAY_BRIGHTNESS_ACTIVE_PERCENT);
    const brightness_moment_t listening_sour = {.lit = true, .listening = true, .glad = -1.0f};
    CHECK(brightness_wanted(&s_cfg, &listening_sour) == DISPLAY_BRIGHTNESS_ACTIVE_PERCENT);
    const brightness_moment_t asleep = {.lit = true, .asleep = true, .glad = -1.0f,
                                        .startled = true};
    CHECK(brightness_wanted(&s_cfg, &asleep) == DISPLAY_BRIGHTNESS_ASLEEP_PERCENT);
    const brightness_moment_t dark = {.lit = true, .want_dark = true, .glad = 1.0f,
                                      .startled = true};
    CHECK(brightness_wanted(&s_cfg, &dark) == 0);
    const brightness_moment_t unlit = {.glad = 1.0f, .startled = true};
    CHECK(brightness_wanted(&s_cfg, &unlit) == 0);
}

/* Whatever the mood, the light stays under the ceiling, and a sour face is never put out. */
static void the_mood_keeps_within_the_ceiling_and_never_puts_the_face_out(void)
{
    brightness_config_default(&s_cfg);
    s_cfg.ceiling_percent = DISPLAY_BRIGHTNESS_REST_PERCENT + 2;
    CHECK(at_rest(1.0f, true) == DISPLAY_BRIGHTNESS_REST_PERCENT + 2);
    brightness_config_default(&s_cfg);
    s_cfg.rest_percent = 3;
    CHECK(at_rest(-1.0f, false) == 1);
    s_cfg.rest_percent = 0; /* a rest set to dark stays dark, whatever the face */
    CHECK(at_rest(-1.0f, false) == 0);
    CHECK(at_rest(0.0f, false) == 0);
    CHECK(at_rest(1.0f, true) == 0);
    /* Swings that are no swing (negative) move nothing. */
    brightness_config_default(&s_cfg);
    s_cfg.mood_swing_percent = -20;
    s_cfg.startled_lift_percent = -20;
    CHECK(at_rest(1.0f, true) == DISPLAY_BRIGHTNESS_REST_PERCENT);
    CHECK(at_rest(-1.0f, false) == DISPLAY_BRIGHTNESS_REST_PERCENT);
}

/* What the face gives the light: its mood where it shows it (at rest, no card in its place),
 * and whether it is startled; one rule for the device and for the simulator. */
static void the_face_gives_the_light_its_mood_where_it_shows_it(void)
{
    const eyes_mood_t glad = {.pleasure = 0.6f};
    const eyes_mood_t sour = {.pleasure = -0.7f};
    eyes_status_t face = {.state = EYES_IDLE, .reaction_scene = EYES_SCENE_NONE};
    brightness_moment_t moment = {.lit = true, .listening = true, .asleep = true};
    brightness_face(&moment, &face, &glad, false);
    CHECK(moment.glad == 0.6f && !moment.startled);
    CHECK(!moment.asleep);                 /* whether its eyes sleep is the face's to say */
    CHECK(moment.lit && moment.listening); /* the rest is the caller's */
    brightness_face(&moment, &face, &sour, false);
    CHECK(moment.glad == -0.7f);
    /* A tired face dims as a sour one does, and the two add up; a lively one shines no more for
     * it: liveliness is in what the face does, not in its light. */
    const eyes_mood_t tired = {.pleasure = 0.1f, .arousal = -0.5f};
    brightness_face(&moment, &face, &tired, false);
    CHECK(fabsf(moment.glad - -0.4f) < 1e-6f);
    const eyes_mood_t sour_and_tired = {.pleasure = -0.7f, .arousal = -0.5f};
    brightness_face(&moment, &face, &sour_and_tired, false);
    CHECK(fabsf(moment.glad - -1.2f) < 1e-6f); /* brightness_wanted() reads it as its bound */
    const eyes_mood_t lively = {.pleasure = 0.6f, .arousal = 0.9f};
    brightness_face(&moment, &face, &lively, false);
    CHECK(moment.glad == 0.6f);
    /* Surprised or startled, it says so; any other reaction does not. */
    for (int scene = EYES_SCENE_NONE; scene < EYES_SCENE_COUNT; scene++) {
        face.reaction_scene = scene;
        brightness_face(&moment, &face, &glad, false);
        CHECK(moment.startled == (scene == EYES_SCENE_SURPRISED || scene == EYES_SCENE_STARTLED ||
                                  scene == EYES_SCENE_BIG_TAKE));
    }
    /* Out of rest the face shows no mood: none for the light either, whatever the state. */
    face.reaction_scene = EYES_SCENE_NONE;
    for (int state = 0; state < EYES_STATE_COUNT; state++) {
        face.state = (eyes_state_t)state;
        brightness_face(&moment, &face, &glad, false);
        CHECK((moment.glad != 0.0f) == (state == EYES_IDLE));
    }
    /* The status card in place of the face: the light is the card's, plain. */
    face.state = EYES_IDLE;
    face.reaction_scene = EYES_SCENE_STARTLED;
    brightness_face(&moment, &face, &glad, true);
    CHECK(moment.glad == 0.0f && !moment.startled);
}

/* Closed eyes are kept dim. Not the status card in their place: a card is read, whatever the eyes
 * behind it do, at the light of a face at rest. So the light bar can always be found again:
 * with the person's level at its lowest, the card is at rest's share of it, never at sleep's. */
static void a_card_is_never_lit_as_closed_eyes_are(void)
{
    brightness_config_default(&s_cfg);
    const eyes_mood_t plain = {0};
    eyes_status_t face = {.state = EYES_IDLE, .reaction_scene = EYES_SCENE_NONE, .asleep = true};
    brightness_moment_t moment = {.lit = true};
    brightness_face(&moment, &face, &plain, false);
    CHECK(moment.asleep);
    CHECK(brightness_wanted(&s_cfg, &moment) == DISPLAY_BRIGHTNESS_ASLEEP_PERCENT);
    brightness_face(&moment, &face, &plain, true);
    CHECK(!moment.asleep);
    CHECK(brightness_wanted(&s_cfg, &moment) == DISPLAY_BRIGHTNESS_REST_PERCENT);
    brightness_config_set_level(&s_cfg, DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT);
    CHECK(brightness_wanted(&s_cfg, &moment) == s_cfg.rest_percent);
    CHECK(s_cfg.rest_percent > s_cfg.asleep_percent);
    /* The card gone, the eyes still closed: dim again; open, the light of rest. */
    brightness_face(&moment, &face, &plain, false);
    CHECK(moment.asleep && brightness_wanted(&s_cfg, &moment) == s_cfg.asleep_percent);
    face.asleep = false;
    brightness_face(&moment, &face, &plain, false);
    CHECK(!moment.asleep && brightness_wanted(&s_cfg, &moment) == s_cfg.rest_percent);
}

/* The three moments at the level `s_cfg` is taken to: listening, at rest (a plain face), asleep. */
typedef struct {
    int listening;
    int rest;
    int asleep;
} moments_t;

static moments_t moments(void)
{
    return (moments_t){.listening = wanted(true, false, false, true, false),
                       .rest = wanted(true, false, false, false, false),
                       .asleep = wanted(true, false, false, false, true)};
}

/* Whether `got` is `share` of `level`, as the template's level has it, to the nearest point. */
static bool keeps_its_share(int got, int share, int level)
{
    return abs(got * DISPLAY_BRIGHTNESS_ACTIVE_PERCENT - share * level) * 2 <=
           DISPLAY_BRIGHTNESS_ACTIVE_PERCENT;
}

/* The person's level (the bar of the status card): the level while the companion listens. Rest,
 * sleep and what the mood moves keep their share of it; at the template's level nothing changes,
 * and going down then back up leaves no trace. */
static void the_person_s_level_takes_every_moment_with_it(void)
{
    brightness_config_t template_cfg;
    brightness_config_default(&template_cfg);
    brightness_config_default(&s_cfg);
    brightness_config_set_level(&s_cfg, DISPLAY_BRIGHTNESS_ACTIVE_PERCENT);
    CHECK(memcmp(&s_cfg, &template_cfg, sizeof(s_cfg)) == 0);
    brightness_config_set_level(&s_cfg, DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT);
    brightness_config_set_level(&s_cfg, 100);
    brightness_config_set_level(&s_cfg, DISPLAY_BRIGHTNESS_ACTIVE_PERCENT);
    CHECK(memcmp(&s_cfg, &template_cfg, sizeof(s_cfg)) == 0);

    int off_its_share = 0;
    int out_of_order = 0;
    int dimmer_when_raised = 0;
    int put_out = 0;
    moments_t below = {0, 0, 0};
    for (int level = DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT; level <= 100; level++) {
        brightness_config_default(&s_cfg);
        brightness_config_set_level(&s_cfg, level);
        const moments_t now = moments();
        off_its_share += now.listening != level ? 1 : 0;
        off_its_share += keeps_its_share(now.rest, DISPLAY_BRIGHTNESS_REST_PERCENT, level) ? 0 : 1;
        off_its_share +=
            keeps_its_share(now.asleep, DISPLAY_BRIGHTNESS_ASLEEP_PERCENT, level) ? 0 : 1;
        off_its_share += keeps_its_share(at_rest(1.0f, false) - now.rest,
                                         DISPLAY_BRIGHTNESS_MOOD_SWING_PERCENT, level)
                             ? 0
                             : 1;
        off_its_share += keeps_its_share(at_rest(0.0f, true) - now.rest,
                                         DISPLAY_BRIGHTNESS_STARTLED_LIFT_PERCENT, level)
                             ? 0
                             : 1;
        out_of_order += now.asleep < now.rest && now.rest < now.listening ? 0 : 1;
        dimmer_when_raised += now.listening < below.listening || now.rest < below.rest ||
                                      now.asleep < below.asleep
                                  ? 1
                                  : 0;
        /* Nothing the person may choose puts the face out: asleep, at rest, sour and tired. */
        put_out += now.asleep < 1 || at_rest(-1.0f, false) < 1 ? 1 : 0;
        below = now;
    }
    CHECK(off_its_share == 0);
    CHECK(out_of_order == 0);
    CHECK(dimmer_when_raised == 0);
    CHECK(put_out == 0);
}

/* A level that is none of the person's is read as its bound, and the ceiling still holds. */
static void the_person_s_level_keeps_within_its_bounds_and_under_the_ceiling(void)
{
    brightness_config_default(&s_cfg);
    brightness_config_set_level(&s_cfg, 0);
    CHECK(wanted(true, false, false, true, false) == DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT);
    brightness_config_set_level(&s_cfg, -40);
    CHECK(wanted(true, false, false, true, false) == DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT);
    brightness_config_set_level(&s_cfg, 250);
    CHECK(wanted(true, false, false, true, false) == 100);
    /* ... for every moment: far beyond the brightest is the brightest, no more. */
    const moments_t beyond = moments();
    brightness_config_set_level(&s_cfg, 100);
    const moments_t brightest = moments();
    CHECK(beyond.rest == brightest.rest && beyond.asleep == brightest.asleep);
    CHECK(beyond.rest < 100);
    /* The ceiling is the caller's: the level leaves it as it is, and no moment goes above it. */
    brightness_config_default(&s_cfg);
    s_cfg.ceiling_percent = 40;
    brightness_config_set_level(&s_cfg, 100);
    CHECK(s_cfg.ceiling_percent == 40);
    CHECK(wanted(true, false, false, true, false) == 40);
    CHECK(at_rest(1.0f, true) == 40);
    /* How fast it fades is not the level's to change. */
    CHECK(s_cfg.step_percent == DISPLAY_BRIGHTNESS_STEP_PERCENT);
    CHECK(s_cfg.fast_step_percent == DISPLAY_BRIGHTNESS_FAST_STEP_PERCENT);
}

/* What the device kept of the person's level is read as a level they may have: under their
 * ceiling (lowered since, it is the ceiling), and no lower than the least the bar goes to. With
 * nothing kept, or a number that is no level, the template's, under the ceiling too. */
static void the_level_the_device_kept_is_read_under_the_ceiling(void)
{
    const int lowest = DISPLAY_BRIGHTNESS_LEVEL_MIN_PERCENT;
    const int template_level = DISPLAY_BRIGHTNESS_ACTIVE_PERCENT;
    CHECK(brightness_level_of(40, 100) == 40);
    CHECK(brightness_level_of(100, 100) == 100);
    CHECK(brightness_level_of(lowest, 100) == lowest);
    CHECK(brightness_level_of(90, 60) == 60);
    /* Nothing kept (the store answers a number that is no percentage), or no level at all. */
    CHECK(brightness_level_of(255, 100) == template_level);
    CHECK(brightness_level_of(-1, 100) == template_level);
    CHECK(brightness_level_of(101, 100) == template_level);
    CHECK(brightness_level_of(lowest - 1, 100) == template_level);
    CHECK(brightness_level_of(255, template_level - 20) == template_level - 20);
    /* A ceiling that is none is read as its bound: the level stays one the bar can show. */
    CHECK(brightness_level_of(50, 0) == lowest);
    CHECK(brightness_level_of(50, 250) == 50);
    CHECK(brightness_level_of(255, 250) == template_level);
}

int main(void)
{
    RUN(a_card_is_never_lit_as_closed_eyes_are);
    RUN(the_level_the_device_kept_is_read_under_the_ceiling);
    RUN(the_person_s_level_takes_every_moment_with_it);
    RUN(the_person_s_level_keeps_within_its_bounds_and_under_the_ceiling);
    RUN(the_face_gives_the_light_its_mood_where_it_shows_it);
    RUN(each_moment_has_its_level);
    RUN(no_level_goes_above_the_ceiling);
    RUN(it_moves_by_small_steps_and_stops_where_it_is_asked);
    RUN(at_rest_the_light_follows_the_mood);
    RUN(the_mood_lights_a_face_at_rest_only);
    RUN(the_mood_keeps_within_the_ceiling_and_never_puts_the_face_out);
    return test_summary("test_brightness");
}
