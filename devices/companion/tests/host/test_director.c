/* sources: components/eyes_core/src */
/* The face as a whole: what it does at rest, how it reacts, what a conversation state shows,
 * and the two properties the display relies on (every change is declared, nothing leaves the
 * screen). Time is simulated: a test plays minutes in milliseconds. */
#include "eyes/eyes.h"

#include <string.h>

#include "../../components/eyes_core/src/eyes_internal.h" /* the table of expressions */
#include "constants.h"
#include "test.h"

#define SCREEN_W 368
#define SCREEN_H 448
#define FRAME_US 16667u
#define LEFT_EYE_X (0.5f * (float)SCREEN_W - 0.5f * EYES_SPACING_PX)
#define EYES_Y (0.5f * (float)SCREEN_H - EYES_CENTER_ABOVE_MIDDLE_PX)

static eyes_sprites_t s_sprites;
static eyes_t s_eyes;
static eyes_t s_other;
static uint8_t s_shown[SCREEN_W * SCREEN_H];
static uint8_t s_next[SCREEN_W * SCREEN_H];
static const eyes_rect_t k_screen = {.x = 0, .y = 0, .w = SCREEN_W, .h = SCREEN_H};

typedef struct {
    bool scenes;      /* little scenes at rest */
    bool fast_scenes; /* ... every half second, to see many of them */
    bool sleep;       /* falls asleep on its own */
    bool fast_sleep;  /* ... after four seconds */
} options_t;

static void start(eyes_t *eyes, uint32_t seed, options_t options)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    if (!options.scenes) {
        cfg.idle_scene_min_ms = -1.0f;
    } else if (options.fast_scenes) {
        cfg.idle_scene_min_ms = 500.0f;
        cfg.idle_scene_max_ms = 900.0f;
    }
    if (!options.sleep) {
        cfg.sleep_after_ms = -1.0f;
    } else if (options.fast_sleep) {
        cfg.sleep_after_ms = 4000.0f;
        cfg.drowsy_ms = 1000.0f;
    }
    eyes_init(eyes, &cfg, seed);
}

static void frame(eyes_t *eyes, uint32_t dt_us)
{
    eyes_update(eyes, dt_us);
    eyes_presented(eyes);
}

static void advance(eyes_t *eyes, float seconds)
{
    const int frames = (int)(seconds * 1000000.0f / (float)FRAME_US);
    for (int i = 0; i < frames; i++) {
        frame(eyes, FRAME_US);
    }
}

static eyes_status_t status(const eyes_t *eyes)
{
    eyes_status_t out;
    eyes_get_status(eyes, &out);
    return out;
}

static void post(eyes_t *eyes, eyes_event_kind_t kind, float x, float y)
{
    const eyes_event_t event = {.kind = kind, .x = x, .y = y};
    eyes_post_event(eyes, &event);
}

static float left_height(const eyes_t *eyes)
{
    return eyes_pose(eyes)->eye[EYES_LEFT].hh;
}

/* A point of the face as the eyes are now: they move, a finger aims at what it sees. */
typedef struct {
    float x;
    float y;
} point_t;

static point_t on_eye(const eyes_t *eyes, eyes_side_t side)
{
    const eyes_shape_t *eye = &eyes_pose(eyes)->eye[side];
    return (point_t){eye->cx, eye->cy};
}

static point_t between_the_eyes(const eyes_t *eyes)
{
    const point_t left = on_eye(eyes, EYES_LEFT);
    const point_t right = on_eye(eyes, EYES_RIGHT);
    return (point_t){0.5f * (left.x + right.x), 0.5f * (left.y + right.y)};
}

static point_t above_the_eyes(const eyes_t *eyes)
{
    return (point_t){between_the_eyes(eyes).x, 24.0f};
}

static void wait_for_open_eyes(eyes_t *eyes)
{
    int waited = 0;
    while ((status(eyes).blinking[EYES_LEFT] || status(eyes).blinking[EYES_RIGHT]) &&
           waited++ < 120) {
        frame(eyes, FRAME_US);
    }
}

/* --- Life at rest -------------------------------------------------------------------------- */

static void a_new_face_opens_its_eyes(void)
{
    start(&s_eyes, 1, (options_t){0});
    /* Closed, not absent: two thin lines are on screen from the first frame. */
    CHECK(left_height(&s_eyes) > 1.0f && left_height(&s_eyes) < 20.0f);
    CHECK(eyes_pose(&s_eyes)->eye[EYES_LEFT].hw > 30.0f);
    advance(&s_eyes, 1.0f);
    CHECK(left_height(&s_eyes) > 60.0f);
}

static void a_new_face_has_two_open_eyes_side_by_side(void)
{
    start(&s_eyes, 1, (options_t){0});
    advance(&s_eyes, 1.0f);
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    CHECK(pose->eye[EYES_LEFT].cx < pose->eye[EYES_RIGHT].cx);
    CHECK_NEAR(pose->eye[EYES_RIGHT].cx - pose->eye[EYES_LEFT].cx, EYES_SPACING_PX, 12.0f);
    CHECK(pose->eye[EYES_LEFT].hh > 60.0f && pose->eye[EYES_RIGHT].hh > 60.0f);
    CHECK(status(&s_eyes).state == EYES_IDLE);
}

static void the_eyes_blink_every_two_to_six_seconds(void)
{
    start(&s_eyes, 2, (options_t){0});
    int blinks = 0;
    int out_of_range = 0;
    float since_last_ms = 0.0f;
    bool was_blinking = false;
    for (int i = 0; i < 600 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        since_last_ms += (float)FRAME_US / 1000.0f;
        const bool blinking = status(&s_eyes).blinking[EYES_LEFT];
        if (blinking && !was_blinking) {
            /* The second blink of a doubled one comes right after the first: not an interval. */
            const bool doubled = since_last_ms < 900.0f;
            if (blinks > 0 && !doubled && (since_last_ms < 1900.0f || since_last_ms > 6600.0f)) {
                out_of_range++;
            }
            blinks++;
            since_last_ms = 0.0f;
        }
        was_blinking = blinking;
    }
    CHECK(blinks >= 100);
    CHECK(out_of_range == 0);
}

static void the_two_eyes_blink_25_to_40_ms_apart(void)
{
    start(&s_eyes, 3, (options_t){0});
    int pairs = 0;
    int out_of_range = 0;
    float left_started_ms = -1.0f;
    float right_started_ms = -1.0f;
    bool was_left = false;
    bool was_right = false;
    for (int ms = 0; ms < 120000; ms++) {
        frame(&s_eyes, 1000u); /* one millisecond per step: the offset must be resolved */
        const eyes_status_t now = status(&s_eyes);
        if (now.blinking[EYES_LEFT] && !was_left) {
            left_started_ms = (float)ms;
        }
        if (now.blinking[EYES_RIGHT] && !was_right) {
            right_started_ms = (float)ms;
        }
        if (left_started_ms >= 0.0f && right_started_ms >= 0.0f) {
            const float apart = fabsf(left_started_ms - right_started_ms);
            if (apart < 23.5f || apart > 41.5f) {
                out_of_range++;
            }
            pairs++;
            left_started_ms = -1.0f;
            right_started_ms = -1.0f;
        }
        was_left = now.blinking[EYES_LEFT];
        was_right = now.blinking[EYES_RIGHT];
    }
    CHECK(pairs >= 15);
    CHECK(out_of_range == 0);
}

/* What an eye shows between its two lids, at its middle, in pixels. */
static float opening(const eyes_t *eyes, eyes_side_t side)
{
    const eyes_shape_t *eye = &eyes_pose(eyes)->eye[side];
    return (1.0f - eye->lid_top - eye->lid_bottom) * 2.0f * eye->hh;
}

static long lit_pixels(const uint8_t *frame_pixels, int x0, int x1)
{
    long lit = 0;
    for (int y = 0; y < SCREEN_H; y++) {
        for (int x = x0; x < x1; x++) {
            lit += frame_pixels[y * SCREEN_W + x] > 0 ? 1 : 0;
        }
    }
    return lit;
}

static void a_blink_closes_the_eyes_to_a_line_never_to_nothing(void)
{
    start(&s_eyes, 3, (options_t){0});
    float least_open[EYES_COUNT] = {1000.0f, 1000.0f};
    float lid_when_closed[EYES_COUNT] = {0.0f, 0.0f};
    float bend_when_closed = 0.0f;
    long least_lit = 1000000;
    for (int i = 0; i < 30 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        for (int side = 0; side < EYES_COUNT; side++) {
            const float open = opening(&s_eyes, (eyes_side_t)side);
            if (open < least_open[side]) {
                least_open[side] = open;
                lid_when_closed[side] = eyes_pose(&s_eyes)->eye[side].lid_top;
                bend_when_closed = eyes_pose(&s_eyes)->eye[side].bend;
            }
        }
        if (status(&s_eyes).blinking[EYES_LEFT]) {
            /* Whatever the instant of a blink, the left eye is on screen. */
            eyes_render_band(&s_eyes, &k_screen, s_next, SCREEN_W);
            const long lit = lit_pixels(s_next, 0, SCREEN_W / 2);
            least_lit = lit < least_lit ? lit : least_lit;
        }
    }
    for (int side = 0; side < EYES_COUNT; side++) {
        /* A line a few pixels thick, where the two lids meet: lower than the eye's middle. */
        CHECK(least_open[side] >= 3.0f && least_open[side] <= 9.0f);
        CHECK(lid_when_closed[side] > 0.5f && lid_when_closed[side] < 0.7f);
    }
    /* A straight line, as the lids are straight. */
    CHECK(fabsf(bend_when_closed) < 0.5f);
    CHECK(least_lit > 300);
}

static void a_lowered_lid_is_a_straight_cut(void)
{
    start(&s_eyes, 3, (options_t){0});
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    CHECK(eyes_pose(&s_eyes)->eye[EYES_LEFT].lid_top_arch < 0.5f);
    /* Heavy lids: a straight edge across the eye, not an arc. */
    eyes_play_scene(&s_eyes, EYES_SCENE_ANNOYED);
    advance(&s_eyes, 0.9f);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    CHECK(eye->lid_top > 0.3f);
    CHECK(eye->lid_top_arch < 0.5f);
}

/* The face's register: squares and rectangles, more or less rounded, squashed, stretched or bent
 * a little, cut straight by their lids (level or slanted). Never an almond (a lower lid curved
 * down in its middle), never a triangle (a slanted lid that leaves the eye's low corner hardly
 * open). Read from the table of expressions, for every eye that is open. */
static void every_face_is_a_rectangle_cut_straight(void)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    CHECK(cfg.lid_arch == 0.0f);
    for (int id = 0; id < EYES_EXPR_COUNT; id++) {
        for (int side = 0; side < EYES_COUNT; side++) {
            const eyes_expr_eye_t *eye = &eyes_expr_get((uint8_t)id)->eye[side];
            CHECK(eye->curve >= 0.0f);
            if (eye->sy < 0.25f) {
                continue; /* a line or nothing */
            }
            /* What the lids leave open at the eye's two corners, as a share of its height. */
            const float hw = cfg.half_width_px * eye->sx;
            const float hh = cfg.half_height_px * eye->sy;
            const float drop = 2.0f * fabsf(eye->tilt) * hw / (2.0f * hh);
            const float high = 1.0f - eye->lid_top - eye->lid_bottom;
            const float low = high - drop;
            if (!(low >= 0.3f && low >= 0.5f * high)) {
                printf("     expression %d, eye %d: open %.2f at one corner, %.2f at the other\n",
                       id, side, (double)high, (double)low);
            }
            CHECK(low >= 0.3f && low >= 0.5f * high);
        }
    }
}

static bool blinking_now(const eyes_t *eyes)
{
    return status(eyes).blinking[EYES_LEFT] || status(eyes).blinking[EYES_RIGHT];
}

/* Blinks that start from a change of state on (at the change itself, then over `frames`
 * frames). */
static int blinks_from_state(eyes_t *eyes, eyes_state_t state, int frames)
{
    bool was = blinking_now(eyes);
    eyes_set_state(eyes, state);
    bool is = blinking_now(eyes);
    int starts = is && !was ? 1 : 0;
    was = is;
    for (int i = 0; i < frames; i++) {
        frame(eyes, FRAME_US);
        is = blinking_now(eyes);
        starts += is && !was ? 1 : 0;
        was = is;
    }
    return starts;
}

/* A face whose eyes are open and have not blinked for a second; `rule` false takes the blink of
 * a change of face away (the twin it is measured against). */
static void settle_open(eyes_t *eyes, uint32_t seed, bool rule)
{
    start(eyes, seed, (options_t){0});
    if (!rule) {
        eyes_tunables(eyes)->blink_face_change = 1.0e9f;
    }
    advance(eyes, 1.5f);
    wait_for_open_eyes(eyes);
    int still = 0;
    for (int i = 0; i < 1200 && still < 60; i++) {
        frame(eyes, FRAME_US);
        still = blinking_now(eyes) ? 0 : still + 1;
    }
}

static void a_big_change_of_face_comes_with_a_blink(void)
{
    /* As animators do: the eyes close as the face starts to change and open on the new one.
     * From rest to reading, a face that changes much and whose own scenes do not blink. */
    settle_open(&s_eyes, 81, true);
    settle_open(&s_other, 81, false);
    CHECK(blinks_from_state(&s_eyes, EYES_LOOKUP_READING, 6) ==
          blinks_from_state(&s_other, EYES_LOOKUP_READING, 6) + 1);
}

static void a_small_change_of_face_comes_without_one(void)
{
    settle_open(&s_eyes, 82, true);
    settle_open(&s_other, 82, false);
    CHECK(blinks_from_state(&s_eyes, EYES_ATTENTIVE, 30) ==
          blinks_from_state(&s_other, EYES_ATTENTIVE, 30));
}

static void changes_of_face_in_a_row_blink_once(void)
{
    /* Reading, then speaking half a second later: the first blink is over, but a second one so
     * soon after it would flutter. */
    settle_open(&s_eyes, 83, true);
    settle_open(&s_other, 83, false);
    int with_rule = blinks_from_state(&s_eyes, EYES_LOOKUP_READING, 30);
    with_rule += blinks_from_state(&s_eyes, EYES_SPEAKING, 24);
    int without = blinks_from_state(&s_other, EYES_LOOKUP_READING, 30);
    without += blinks_from_state(&s_other, EYES_SPEAKING, 24);
    CHECK(with_rule == without + 1);
}

static void some_blinks_are_doubled_but_not_most(void)
{
    start(&s_eyes, 4, (options_t){0});
    int blinks = 0;
    int doubled = 0;
    float since_last_ms = 10000.0f;
    bool was_blinking = false;
    for (int i = 0; i < 1800 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        since_last_ms += (float)FRAME_US / 1000.0f;
        const bool blinking = status(&s_eyes).blinking[EYES_LEFT];
        if (blinking && !was_blinking) {
            if (since_last_ms < 900.0f) {
                doubled++;
            } else {
                blinks++;
            }
            since_last_ms = 0.0f;
        }
        was_blinking = blinking;
    }
    CHECK(doubled * 100 > blinks * 4);
    CHECK(doubled * 100 < blinks * 25);
}

static void scenes_at_rest_vary_and_never_repeat_back_to_back(void)
{
    start(&s_eyes, 5, (options_t){.scenes = true, .fast_scenes = true});
    int seen[EYES_SCENE_IDLE_COUNT] = {0};
    int played = 0;
    int repeats = 0;
    int out_of_family = 0;
    int previous = EYES_SCENE_NONE;
    int last_played = EYES_SCENE_NONE;
    for (int i = 0; i < 1800 * 30; i++) {
        frame(&s_eyes, 2 * FRAME_US);
        const int scene = status(&s_eyes).rest_scene;
        if (scene != EYES_SCENE_NONE && scene != previous) {
            if (scene < 0 || scene >= EYES_SCENE_IDLE_COUNT) {
                out_of_family++;
            } else {
                seen[scene]++;
            }
            if (scene == last_played) {
                repeats++;
            }
            last_played = scene;
            played++;
        }
        previous = scene;
    }
    CHECK(played > 100);
    CHECK(repeats == 0);
    CHECK(out_of_family == 0);
    /* A face at peace plays every scene that takes no mood, and none of those that take one
     * (which mood draws which: test_react.c). */
    for (int scene = 0; scene < EYES_SCENE_IDLE_COUNT; scene++) {
        CHECK(scene < EYES_SCENE_MOOD_FIRST ? seen[scene] > 0 : seen[scene] == 0);
    }
}

/* At rest the face is never still: it breathes, seen (the owner's choice, 17/12, and what an
 * AMOLED needs). What it costs is what is redrawn: the eyes alone, on average less than the two of
 * them cover (measured: 2026-12-17, 61 % of the frames still before breathing was seen, 30 %
 * after; the area is the budget, the frames are not). */
static void rest_redraws_no_more_than_the_eyes(void)
{
    start(&s_eyes, 6, (options_t){0});
    advance(&s_eyes, 2.0f);
    float area = 0.0f;
    const int frames = 60 * 60;
    for (int i = 0; i < frames; i++) {
        eyes_update(&s_eyes, FRAME_US);
        eyes_rect_t rects[EYES_MAX_FRAME_RECTS];
        const int count = eyes_dirty_rects(&s_eyes, rects);
        for (int r = 0; r < count; r++) {
            area += (float)rects[r].w * (float)rects[r].h;
        }
        eyes_presented(&s_eyes);
    }
    const float screen = (float)SCREEN_W * (float)SCREEN_H;
    const float each_frame = area / (float)frames;
    /* Two eyes at rest, with the soft edge around them. */
    const float eyes = 2.0f * (2.0f * EYES_HALF_WIDTH_PX + 2.0f * EYES_EDGE_SOFTNESS_PX) *
                       (2.0f * EYES_HALF_HEIGHT_PX + 2.0f * EYES_EDGE_SOFTNESS_PX);
    printf("     at rest, %.1f %% of the screen redrawn a frame on average (the eyes: %.1f %%)\n",
           (double)(100.0f * each_frame / screen), (double)(100.0f * eyes / screen));
    CHECK(each_frame < eyes);
}

static void the_eyes_fall_asleep_after_a_long_rest_and_wake_when_touched(void)
{
    start(&s_eyes, 7, (options_t){.sleep = true, .fast_sleep = true});
    advance(&s_eyes, 3.5f);
    CHECK(!status(&s_eyes).drowsy && !status(&s_eyes).asleep);
    advance(&s_eyes, 1.0f);
    CHECK(status(&s_eyes).drowsy && !status(&s_eyes).asleep);
    CHECK(status(&s_eyes).expression == EYES_EXPR_SLEEPY);
    advance(&s_eyes, 2.5f);
    CHECK(status(&s_eyes).asleep);
    CHECK(status(&s_eyes).expression == EYES_EXPR_CLOSED);
    CHECK(left_height(&s_eyes) < 10.0f);
    post(&s_eyes, EYES_EV_TAP, 184.0f, 80.0f);
    advance(&s_eyes, 0.1f);
    CHECK(!status(&s_eyes).asleep);
    advance(&s_eyes, 2.0f);
    CHECK(left_height(&s_eyes) > 50.0f);
}

static void a_finger_on_the_screen_keeps_the_eyes_awake(void)
{
    start(&s_eyes, 8, (options_t){.sleep = true, .fast_sleep = true});
    const eyes_inputs_t touching = {.finger_down = true, .finger_x = 184.0f, .finger_y = 212.0f};
    eyes_feed(&s_eyes, &touching);
    advance(&s_eyes, 10.0f);
    CHECK(!status(&s_eyes).drowsy && !status(&s_eyes).asleep);
}

/* --- Reactions ----------------------------------------------------------------------------- */

static void a_reaction_interrupts_the_scene_played_at_rest(void)
{
    start(&s_eyes, 9, (options_t){.scenes = true, .fast_scenes = true});
    int waited = 0;
    while (status(&s_eyes).rest_scene == EYES_SCENE_NONE && waited++ < 600) {
        frame(&s_eyes, FRAME_US);
    }
    CHECK(status(&s_eyes).rest_scene != EYES_SCENE_NONE);
    post(&s_eyes, EYES_EV_SHAKE, 0.0f, 0.0f);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_DIZZY);
    CHECK(status(&s_eyes).rest_scene == EYES_SCENE_NONE);
}

static void a_shake_makes_the_eyes_dizzy_for_three_seconds(void)
{
    start(&s_eyes, 10, (options_t){0});
    advance(&s_eyes, 1.0f);
    post(&s_eyes, EYES_EV_SHAKE, 0.0f, 0.0f);
    advance(&s_eyes, 0.5f);
    CHECK(status(&s_eyes).sprite == EYES_SPRITE_SPIRAL);
    advance(&s_eyes, 2.3f);
    CHECK(status(&s_eyes).sprite == EYES_SPRITE_SPIRAL);
    advance(&s_eyes, 2.0f);
    CHECK(status(&s_eyes).sprite == EYES_SPRITE_NONE);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
    CHECK(left_height(&s_eyes) > 50.0f);
}

static void taps_on_an_eye_wink_then_annoy_then_anger(void)
{
    start(&s_eyes, 11, (options_t){0});
    advance(&s_eyes, 1.0f);
    const int expected[6] = {EYES_SCENE_WINK_LEFT, EYES_SCENE_WINK_LEFT, EYES_SCENE_ANNOYED,
                             EYES_SCENE_ANNOYED,   EYES_SCENE_ANNOYED,   EYES_SCENE_ANGRY};
    for (int tap = 0; tap < 6; tap++) {
        const point_t eye = on_eye(&s_eyes, EYES_LEFT);
        post(&s_eyes, EYES_EV_TAP, eye.x, eye.y);
        frame(&s_eyes, FRAME_US);
        CHECK(status(&s_eyes).reaction_scene == expected[tap]);
        advance(&s_eyes, 0.4f);
    }
    /* Left alone a few seconds, the count is forgotten, not the offence: pushed to anger, the
     * face is sour for minutes, and a poke gets a look askance instead of a wink. */
    advance(&s_eyes, 6.0f);
    point_t other = on_eye(&s_eyes, EYES_RIGHT);
    post(&s_eyes, EYES_EV_TAP, other.x, other.y);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_SIDE_EYE);
    /* Made up with (three strokes), it winks again. */
    advance(&s_eyes, 6.0f);
    for (int stroke = 0; stroke < 3; stroke++) {
        post(&s_eyes, EYES_EV_STROKE, 184.0f, EYES_Y);
        advance(&s_eyes, 1.5f);
    }
    advance(&s_eyes, 6.0f);
    other = on_eye(&s_eyes, EYES_RIGHT);
    post(&s_eyes, EYES_EV_TAP, other.x, other.y);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_WINK_RIGHT);
}

static void a_touch_is_placed_on_the_face_as_it_is_now(void)
{
    start(&s_eyes, 19, (options_t){0});
    /* A finger at the centre of the face holds the gaze straight ahead. */
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 1.5f);
    const point_t left = on_eye(&s_eyes, EYES_LEFT);
    const point_t right = on_eye(&s_eyes, EYES_RIGHT);
    const point_t middle = between_the_eyes(&s_eyes);
    const point_t above = above_the_eyes(&s_eyes);
    CHECK(eyes_zone_at(&s_eyes, left.x, left.y) == EYES_ZONE_LEFT_EYE);
    CHECK(eyes_zone_at(&s_eyes, right.x, right.y) == EYES_ZONE_RIGHT_EYE);
    CHECK(eyes_zone_at(&s_eyes, middle.x, middle.y) == EYES_ZONE_BETWEEN);
    CHECK(eyes_zone_at(&s_eyes, above.x, above.y) == EYES_ZONE_ELSEWHERE);
    /* A finger just outside an eye (its place now, its size at rest: a closed eye is still an
     * eye) still touches it; a point that is not a number, nothing. */
    const float just_outside = 0.5f * EYES_TOUCH_MARGIN_PX;
    CHECK(eyes_zone_at(&s_eyes, left.x - EYES_HALF_WIDTH_PX - just_outside, left.y) ==
          EYES_ZONE_LEFT_EYE);
    CHECK(eyes_zone_at(&s_eyes, right.x, right.y + EYES_HALF_HEIGHT_PX + just_outside) ==
          EYES_ZONE_RIGHT_EYE);
    CHECK(eyes_zone_at(&s_eyes, NAN, NAN) == EYES_ZONE_ELSEWHERE);
    /* The eyes look far left: the place that was between them is now on the right eye. */
    const eyes_inputs_t far_left = {.finger_down = true, .finger_x = 0.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &far_left);
    advance(&s_eyes, 1.5f);
    CHECK(eyes_zone_at(&s_eyes, middle.x, middle.y) == EYES_ZONE_RIGHT_EYE);
}

static void a_wink_closes_one_eye_only(void)
{
    start(&s_eyes, 12, (options_t){0});
    advance(&s_eyes, 1.0f);
    wait_for_open_eyes(&s_eyes);
    const point_t eye = on_eye(&s_eyes, EYES_LEFT);
    post(&s_eyes, EYES_EV_TAP, eye.x, eye.y);
    float least_open_left = 1000.0f;
    float least_open_right = 1000.0f;
    for (int i = 0; i < 30; i++) {
        frame(&s_eyes, FRAME_US);
        least_open_left = fminf(least_open_left, opening(&s_eyes, EYES_LEFT));
        least_open_right = fminf(least_open_right, opening(&s_eyes, EYES_RIGHT));
    }
    /* One eye closed to a line, the other one open. */
    CHECK(least_open_left < 9.0f);
    CHECK(least_open_right > 40.0f);
}

static void the_other_wink_closes_the_other_eye(void)
{
    start(&s_eyes, 12, (options_t){0});
    advance(&s_eyes, 1.0f);
    wait_for_open_eyes(&s_eyes);
    const point_t eye = on_eye(&s_eyes, EYES_RIGHT);
    post(&s_eyes, EYES_EV_TAP, eye.x, eye.y);
    float least_open_left = 1000.0f;
    float least_open_right = 1000.0f;
    for (int i = 0; i < 30; i++) {
        frame(&s_eyes, FRAME_US);
        least_open_left = fminf(least_open_left, opening(&s_eyes, EYES_LEFT));
        least_open_right = fminf(least_open_right, opening(&s_eyes, EYES_RIGHT));
    }
    CHECK(least_open_right < 9.0f);
    CHECK(least_open_left > 40.0f);
}

static void a_dozing_face_wakes_instead_of_reacting(void)
{
    start(&s_eyes, 40, (options_t){.sleep = true, .fast_sleep = true});
    advance(&s_eyes, 7.0f);
    CHECK(status(&s_eyes).asleep);
    const point_t eye = on_eye(&s_eyes, EYES_LEFT);
    post(&s_eyes, EYES_EV_TAP, eye.x, eye.y);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_WAKE_UP);
}

static void sleep_comes_with_a_yawn(void)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = 60000.0f; /* no other scene before sleep comes */
    cfg.idle_scene_max_ms = 60001.0f;
    cfg.sleep_after_ms = 3000.0f;
    cfg.drowsy_ms = 4000.0f;
    eyes_init(&s_eyes, &cfg, 41);
    advance(&s_eyes, 2.8f);
    CHECK(status(&s_eyes).rest_scene == EYES_SCENE_NONE);
    advance(&s_eyes, 0.4f);
    CHECK(status(&s_eyes).drowsy);
    CHECK(status(&s_eyes).rest_scene == EYES_SCENE_YAWN);
    advance(&s_eyes, 6.0f);
    CHECK(status(&s_eyes).asleep);
    CHECK(status(&s_eyes).rest_scene == EYES_SCENE_NONE);
}

static void an_error_and_an_ending_are_shown_as_they_start(void)
{
    start(&s_eyes, 42, (options_t){0});
    advance(&s_eyes, 0.5f);
    eyes_set_state(&s_eyes, EYES_ERROR);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_REFUSE);
    advance(&s_eyes, 3.0f);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
    CHECK(status(&s_eyes).expression == EYES_EXPR_SAD);
    eyes_set_state(&s_eyes, EYES_ENDING);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_GOODBYE);
    /* Saying the same state again starts nothing over. */
    advance(&s_eyes, 3.0f);
    eyes_set_state(&s_eyes, EYES_ENDING);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
}

static void thinking_looks_one_way_then_the_other(void)
{
    start(&s_eyes, 43, (options_t){0});
    advance(&s_eyes, 0.5f);
    eyes_set_state(&s_eyes, EYES_THINKING);
    advance(&s_eyes, 1.2f);
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    CHECK(status(&s_eyes).expression == EYES_EXPR_THINKING);
    CHECK(status(&s_eyes).look_x < -0.3f && status(&s_eyes).look_y < -0.3f);
    CHECK(pose->eye[EYES_LEFT].lid_top > pose->eye[EYES_RIGHT].lid_top + 0.1f);
    /* The second half is the first one mirrored: the other side, the other eye half closed. */
    advance(&s_eyes, 2.2f);
    CHECK(status(&s_eyes).look_x > 0.3f && status(&s_eyes).look_y < -0.3f);
    CHECK(pose->eye[EYES_RIGHT].lid_top > pose->eye[EYES_LEFT].lid_top + 0.1f);
    /* And it goes on for as long as the state lasts. */
    advance(&s_eyes, 2.2f);
    CHECK(status(&s_eyes).look_x < -0.3f);
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    advance(&s_eyes, 1.0f);
    CHECK(fabsf(status(&s_eyes).look_x) < 0.3f && status(&s_eyes).look_y > -0.3f);
}

static void the_cyclops_scene_brings_the_two_eyes_together(void)
{
    start(&s_eyes, 44, (options_t){0});
    advance(&s_eyes, 0.5f);
    eyes_play_scene(&s_eyes, EYES_SCENE_CYCLOPS);
    float closest = 1000.0f;
    for (int i = 0; i < 4 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_pose_t *pose = eyes_pose(&s_eyes);
        closest = fminf(closest, pose->eye[EYES_RIGHT].cx - pose->eye[EYES_LEFT].cx);
    }
    CHECK(closest < 20.0f);
    CHECK_NEAR(eyes_pose(&s_eyes)->eye[EYES_RIGHT].cx - eyes_pose(&s_eyes)->eye[EYES_LEFT].cx,
               EYES_SPACING_PX, 12.0f);
}

static void a_laugh_makes_the_eyes_hop(void)
{
    start(&s_eyes, 45, (options_t){0});
    /* A finger at the centre of the face holds the gaze still before the laugh. */
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 1.5f);
    eyes_play_scene(&s_eyes, EYES_SCENE_LAUGH);
    advance(&s_eyes, 0.5f); /* the expression has settled; only the hops move the eyes now */
    float highest = 1000.0f;
    float lowest = 0.0f;
    for (int i = 0; i < 60; i++) {
        frame(&s_eyes, FRAME_US);
        const float y = eyes_pose(&s_eyes)->eye[EYES_LEFT].cy;
        highest = fminf(highest, y);
        lowest = fmaxf(lowest, y);
    }
    CHECK(lowest - highest > 4.0f);
}

/* On a screen this small a motion of a few pixels reads as the picture trembling, not as a nod:
 * every motion of the face travels a sixth of an eye's height at least, and a hop or a nod
 * squashes the eyes so that it shows (the owner, 17/12: « exagérés mais justes », « sur cette
 * surface d'affichage la subtilité n'est pas possible »). */
static void every_motion_reads_on_a_small_screen(void)
{
    static const struct {
        eyes_scene_id_t scene;
        bool sideways; /* the face moves left and right */
        bool squashes; /* the motion flattens the eyes and draws them out */
    } k_cases[] = {
        {EYES_SCENE_LAUGH, false, true},        /* hops */
        {EYES_SCENE_ACKNOWLEDGE, false, false}, /* a nod (its face changes as it nods) */
        {EYES_SCENE_REFUSE, true, false},      /* « no » */
        {EYES_SCENE_PLEASED, true, false},     /* contentment, swaying */
    };
    for (unsigned c = 0; c < sizeof(k_cases) / sizeof(k_cases[0]); c++) {
        start(&s_eyes, 91u + c, (options_t){0});
        const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
        eyes_feed(&s_eyes, &ahead);
        advance(&s_eyes, 1.5f);
        eyes_play_scene(&s_eyes, k_cases[c].scene);
        advance(&s_eyes, 0.25f); /* the face of the scene settles */
        float low = 0.0f;
        float high = 0.0f;
        float least = 1000.0f;
        float most = 0.0f;
        for (int i = 0; i < 72; i++) { /* 1.2 s: the slowest motion's whole cycle at least */
            frame(&s_eyes, FRAME_US);
            const float offset =
                k_cases[c].sideways ? s_eyes.offset_x.value : s_eyes.offset_y.value;
            low = fminf(low, offset);
            high = fmaxf(high, offset);
            if (!status(&s_eyes).blinking[EYES_LEFT]) {
                least = fminf(least, left_height(&s_eyes));
                most = fmaxf(most, left_height(&s_eyes));
            }
        }
        printf("     scene %d moves the face %.1f px, its eyes' height by %.0f %%\n",
               (int)k_cases[c].scene, (double)(high - low),
               (double)(100.0f * (most - least) / least));
        CHECK(high - low >= EYES_HALF_HEIGHT_PX / 3.0f);
        if (k_cases[c].squashes) {
            CHECK(most >= 1.15f * least);
        }
    }
}

static void a_scripted_motion_ends_without_a_jump(void)
{
    /* The nod of a goodbye stops while the eyes are away from their place: they glide back. */
    start(&s_eyes, 50, (options_t){0});
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 1.5f);
    eyes_play_scene(&s_eyes, EYES_SCENE_GOODBYE);
    float previous = eyes_pose(&s_eyes)->eye[EYES_LEFT].cy;
    float biggest_step = 0.0f;
    float reach = 0.0f;
    const float rest = previous;
    for (int i = 0; i < 150; i++) {
        frame(&s_eyes, FRAME_US);
        const float y = eyes_pose(&s_eyes)->eye[EYES_LEFT].cy;
        biggest_step = fmaxf(biggest_step, fabsf(y - previous));
        reach = fmaxf(reach, fabsf(y - rest));
        previous = y;
    }
    CHECK(reach > 4.0f);        /* it did nod */
    CHECK(biggest_step < 3.0f); /* and never moved by more than a nod does in one frame */
}

static void a_hop_flattens_the_eyes_as_they_land(void)
{
    /* Like a ball: squashed on landing, drawn out at the top of the hop. */
    start(&s_eyes, 47, (options_t){0});
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 1.5f);
    eyes_play_scene(&s_eyes, EYES_SCENE_LAUGH);
    advance(&s_eyes, 0.5f);
    float least = 1000.0f;
    float most = 0.0f;
    for (int i = 0; i < 50; i++) {
        frame(&s_eyes, FRAME_US);
        if (!status(&s_eyes).blinking[EYES_LEFT]) {
            least = fminf(least, left_height(&s_eyes));
            most = fmaxf(most, left_height(&s_eyes));
        }
    }
    printf("     during a laugh the eyes' height goes from %.1f to %.1f px\n", (double)least,
           (double)most);
    CHECK(most > least * 1.10f);
}

static void a_hop_cut_short_lands_softly(void)
{
    /* A laugh's hops stop in mid air, at the top of one: the eyes come down, they do not drop. */
    start(&s_eyes, 48, (options_t){0});
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 1.5f);
    eyes_play_scene(&s_eyes, EYES_SCENE_LAUGH);
    advance(&s_eyes, 1.8f); /* the hops end at 1.9 s */
    float previous = eyes_pose(&s_eyes)->eye[EYES_LEFT].cy;
    float biggest_step = 0.0f;
    for (int i = 0; i < 24; i++) {
        frame(&s_eyes, FRAME_US);
        const float y = eyes_pose(&s_eyes)->eye[EYES_LEFT].cy;
        biggest_step = fmaxf(biggest_step, fabsf(y - previous));
        previous = y;
    }
    printf("     when the hops stop the eyes move %.2f px in one frame at most\n",
           (double)biggest_step);
    /* Dropped, the eyes would fall the whole height of a hop at once; landing, they come down
     * over several frames, the change of face at the same time included: never more than four
     * tenths of a hop in one frame. */
    CHECK(biggest_step < 0.42f * eyes_motion_get(EYES_MOTION_BOUNCE)->reach);
}

static void a_daydream_glides_to_where_it_looks(void)
{
    /* A dreamy look drifts up slowly instead of jumping there. */
    start(&s_eyes, 49, (options_t){0});
    advance(&s_eyes, 1.0f);
    wait_for_open_eyes(&s_eyes);
    const float from = status(&s_eyes).look_y;
    eyes_play_scene(&s_eyes, EYES_SCENE_DAYDREAM);
    advance(&s_eyes, 0.15f);
    const float early = status(&s_eyes).look_y - from;
    advance(&s_eyes, 1.35f);
    const float later = status(&s_eyes).look_y - from;
    printf("     a daydream's gaze has gone %.0f %% of the way in 150 ms\n",
           (double)(100.0f * early / later));
    CHECK(later < -0.5f);
    CHECK(early > 0.6f * later); /* both are upwards, so negative: less than 60 % of the way */
}

static void between_two_moves_the_gaze_is_never_quite_still(void)
{
    /* With no move of the gaze for minutes, it still shifts a little now and then. */
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = -1.0f;
    cfg.sleep_after_ms = -1.0f;
    cfg.saccade_min_ms = 1.0e6f;
    cfg.saccade_max_ms = 1.0e6f + 1.0f;
    eyes_init(&s_eyes, &cfg, 52);
    advance(&s_eyes, 1.0f);
    int shifts = 0;
    bool shifting = false;
    float widest = 0.0f;
    float previous_x = status(&s_eyes).look_x;
    float previous_y = status(&s_eyes).look_y;
    for (int i = 0; i < 100; i++) {
        advance(&s_eyes, 0.1f);
        const float x = status(&s_eyes).look_x;
        const float y = status(&s_eyes).look_y;
        const bool moves = fabsf(x - previous_x) > 0.003f || fabsf(y - previous_y) > 0.003f;
        shifts += moves && !shifting ? 1 : 0;
        shifting = moves;
        widest = fmaxf(widest, fmaxf(fabsf(x), fabsf(y)));
        previous_x = x;
        previous_y = y;
    }
    CHECK(shifts >= 4);    /* in ten seconds */
    CHECK(widest < 0.08f); /* small: the person is still looked at */
}

/* Dizzy, the spirals in place of the eyes are not pinned: they wander round, the head going
 * round too (the owner, 17/12: « faire aussi bouger les yeux pendant l'affichage de la
 * spirale »), twirled for real or with a finger. */
static void dizzy_spirals_wander_while_they_turn(void)
{
    const eyes_event_kind_t causes[] = {EYES_EV_SPIN, EYES_EV_CIRCLE};
    for (unsigned c = 0; c < sizeof(causes) / sizeof(causes[0]); c++) {
        start(&s_eyes, 95u + c, (options_t){0});
        advance(&s_eyes, 0.5f);
        post(&s_eyes, causes[c], 184.0f, EYES_Y);
        advance(&s_eyes, 0.6f); /* the spirals are out */
        float low_x = 1000.0f;
        float high_x = -1000.0f;
        float low_y = 1000.0f;
        float high_y = -1000.0f;
        for (int i = 0; i < 90; i++) {
            frame(&s_eyes, FRAME_US);
            CHECK(status(&s_eyes).sprite == EYES_SPRITE_SPIRAL);
            const float x = 0.5f * (s_eyes.sprites_next[0].x + s_eyes.sprites_next[1].x);
            const float y = 0.5f * (s_eyes.sprites_next[0].y + s_eyes.sprites_next[1].y);
            low_x = fminf(low_x, x);
            high_x = fmaxf(high_x, x);
            low_y = fminf(low_y, y);
            high_y = fmaxf(high_y, y);
        }
        CHECK(high_x - low_x > 20.0f);
        CHECK(high_y - low_y > 10.0f);
    }
}

static void dizzy_spirals_keep_turning(void)
{
    start(&s_eyes, 46, (options_t){0});
    advance(&s_eyes, 0.5f);
    post(&s_eyes, EYES_EV_SHAKE, 0.0f, 0.0f);
    advance(&s_eyes, 1.0f);
    int moving = 0;
    int with_two_shapes = 0;
    for (int i = 0; i < 60; i++) {
        eyes_update(&s_eyes, FRAME_US);
        eyes_rect_t rects[EYES_MAX_FRAME_RECTS];
        const int count = eyes_dirty_rects(&s_eyes, rects);
        moving += count > 0 ? 1 : 0;
        with_two_shapes += count >= 2 ? 1 : 0;
        eyes_presented(&s_eyes);
    }
    CHECK(moving > 54);
    CHECK(with_two_shapes > 54);
}

static void each_event_has_its_reaction(void)
{
    /* What a face in its resting mood answers, the first time (react.c: its mood and what
     * repeats change the answer; a tickle has two). */
    const struct {
        eyes_event_kind_t kind;
        bool above; /* touched above the eyes rather than between them */
        int scene;
        int or_scene;
    } cases[] = {
        {EYES_EV_TAP, false, EYES_SCENE_SURPRISED, EYES_SCENE_SURPRISED},
        {EYES_EV_TAP, true, EYES_SCENE_GLANCE, EYES_SCENE_GLANCE},
        {EYES_EV_DOUBLE_TAP, false, EYES_SCENE_LAUGH, EYES_SCENE_HAPPY_BOUNCE},
        {EYES_EV_LONG_PRESS, false, EYES_SCENE_LOVE, EYES_SCENE_LOVE},
        {EYES_EV_STROKE, false, EYES_SCENE_PLEASED, EYES_SCENE_PLEASED},
        {EYES_EV_CIRCLE, false, EYES_SCENE_DIZZY, EYES_SCENE_DIZZY},
        {EYES_EV_SPIN, false, EYES_SCENE_DIZZY, EYES_SCENE_DIZZY},
        {EYES_EV_SHAKE, false, EYES_SCENE_DIZZY, EYES_SCENE_DIZZY},
        {EYES_EV_PICKUP, false, EYES_SCENE_STARTLED, EYES_SCENE_STARTLED},
        {EYES_EV_FREEFALL, false, EYES_SCENE_PANIC, EYES_SCENE_PANIC},
        {EYES_EV_BUTTON, false, EYES_SCENE_ACKNOWLEDGE, EYES_SCENE_ACKNOWLEDGE},
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        start(&s_eyes, 13 + i, (options_t){0});
        advance(&s_eyes, 0.5f);
        const point_t where =
            cases[i].above ? above_the_eyes(&s_eyes) : between_the_eyes(&s_eyes);
        post(&s_eyes, cases[i].kind, where.x, where.y);
        frame(&s_eyes, FRAME_US);
        CHECK(status(&s_eyes).reaction_scene == cases[i].scene ||
              status(&s_eyes).reaction_scene == cases[i].or_scene);
        /* Every reaction ends, and leaves two open eyes. */
        advance(&s_eyes, 8.0f);
        CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
        CHECK(status(&s_eyes).sprite == EYES_SPRITE_NONE);
        CHECK(left_height(&s_eyes) > 40.0f);
    }
}

static void every_scene_plays_and_ends_on_two_open_eyes(void)
{
    for (int scene = 0; scene < EYES_SCENE_COUNT; scene++) {
        start(&s_eyes, 100u + (uint32_t)scene, (options_t){0});
        advance(&s_eyes, 0.5f);
        eyes_play_scene(&s_eyes, (eyes_scene_id_t)scene);
        frame(&s_eyes, FRAME_US);
        CHECK(status(&s_eyes).reaction_scene == scene);
        for (int i = 0; i < 15 * 60 && status(&s_eyes).reaction_scene == scene; i++) {
            frame(&s_eyes, FRAME_US);
        }
        CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
        advance(&s_eyes, 2.0f); /* the eyes come back to their places */
        CHECK(status(&s_eyes).sprite == EYES_SPRITE_NONE);
        CHECK(left_height(&s_eyes) > 50.0f);
        CHECK_NEAR(eyes_pose(&s_eyes)->eye[EYES_RIGHT].cx - eyes_pose(&s_eyes)->eye[EYES_LEFT].cx,
                   EYES_SPACING_PX, 12.0f);
    }
}

static void a_scene_that_does_not_exist_is_ignored(void)
{
    start(&s_eyes, 20, (options_t){0});
    advance(&s_eyes, 0.5f);
    eyes_play_scene(&s_eyes, EYES_SCENE_NONE);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
    /* The first id past the public ones is a loop the engine keeps for itself. */
    eyes_play_scene(&s_eyes, (eyes_scene_id_t)EYES_SCENE_COUNT);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
    eyes_play_scene(&s_eyes, (eyes_scene_id_t)(EYES_SCENE_COUNT + 50));
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
}

static void three_strokes_in_a_row_bring_hearts(void)
{
    start(&s_eyes, 21, (options_t){0});
    advance(&s_eyes, 0.5f);
    for (int stroke = 0; stroke < 2; stroke++) {
        post(&s_eyes, EYES_EV_STROKE, 184.0f, EYES_Y);
        frame(&s_eyes, FRAME_US);
        CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_PLEASED);
        advance(&s_eyes, 0.8f);
    }
    post(&s_eyes, EYES_EV_STROKE, 184.0f, EYES_Y);
    advance(&s_eyes, 0.6f);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_LOVE);
    CHECK(status(&s_eyes).sprite == EYES_SPRITE_HEART);
}

static void events_do_not_wake_a_face_asked_to_sleep(void)
{
    /* The caller owns that sleep (night hours): it ends when the caller says so. */
    start(&s_eyes, 22, (options_t){0});
    eyes_set_state(&s_eyes, EYES_SLEEP);
    advance(&s_eyes, 2.0f);
    post(&s_eyes, EYES_EV_TAP, LEFT_EYE_X, EYES_Y);
    post(&s_eyes, EYES_EV_SHAKE, 0.0f, 0.0f);
    advance(&s_eyes, 1.0f);
    CHECK(status(&s_eyes).asleep);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
    CHECK(left_height(&s_eyes) < 10.0f);
}

static void lying_face_down_sleeps_until_turned_back(void)
{
    start(&s_eyes, 30, (options_t){0});
    advance(&s_eyes, 0.5f);
    post(&s_eyes, EYES_EV_FACE_DOWN, 0.0f, 0.0f);
    advance(&s_eyes, 1.5f);
    CHECK(status(&s_eyes).asleep);
    advance(&s_eyes, 30.0f);
    CHECK(status(&s_eyes).asleep);
    post(&s_eyes, EYES_EV_FACE_UP, 0.0f, 0.0f);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_WAKE_UP);
    advance(&s_eyes, 2.0f);
    CHECK(!status(&s_eyes).asleep);
    CHECK(left_height(&s_eyes) > 50.0f);
}

/* --- What is sensed ------------------------------------------------------------------------ */

static void the_gaze_follows_a_finger(void)
{
    start(&s_eyes, 31, (options_t){0});
    eyes_inputs_t inputs = {.finger_down = true, .finger_x = 20.0f, .finger_y = 212.0f};
    eyes_feed(&s_eyes, &inputs);
    advance(&s_eyes, 1.5f);
    CHECK(eyes_pose(&s_eyes)->eye[EYES_LEFT].cx < LEFT_EYE_X - 15.0f);
    inputs.finger_x = 348.0f;
    eyes_feed(&s_eyes, &inputs);
    advance(&s_eyes, 1.5f);
    CHECK(eyes_pose(&s_eyes)->eye[EYES_LEFT].cx > LEFT_EYE_X + 15.0f);
    inputs.finger_x = 184.0f;
    inputs.finger_y = 20.0f;
    eyes_feed(&s_eyes, &inputs);
    advance(&s_eyes, 1.5f);
    CHECK(eyes_pose(&s_eyes)->eye[EYES_LEFT].cy < EYES_Y - 15.0f);
}

static void the_eye_on_the_side_of_the_gaze_is_bigger(void)
{
    start(&s_eyes, 47, (options_t){0});
    eyes_inputs_t finger = {.finger_down = true, .finger_x = 0.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &finger);
    advance(&s_eyes, 1.5f);
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    CHECK(pose->eye[EYES_LEFT].hw > pose->eye[EYES_RIGHT].hw * 1.08f);
    CHECK(pose->eye[EYES_LEFT].hh > pose->eye[EYES_RIGHT].hh * 1.08f);
    finger.finger_x = 368.0f;
    eyes_feed(&s_eyes, &finger);
    advance(&s_eyes, 1.5f);
    CHECK(pose->eye[EYES_RIGHT].hw > pose->eye[EYES_LEFT].hw * 1.08f);
}

static void the_face_breathes_and_drifts(void)
{
    start(&s_eyes, 49, (options_t){0});
    /* A finger at the centre of the face holds the gaze still: what moves is the face. */
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 1.5f);
    float top = 1000.0f;
    float bottom = 0.0f;
    for (int i = 0; i < 10 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        const float y = eyes_pose(&s_eyes)->eye[EYES_LEFT].cy;
        top = fminf(top, y);
        bottom = fmaxf(bottom, y);
    }
    /* Ten seconds: two breaths and more, each rising and falling twice its reach (give or take
     * its depth), and hardly any drift yet. */
    const float deepest = (1.0f + EYES_BREATH_DEPTH_VARIATION) * EYES_BREATH_AMPLITUDE_PX;
    CHECK(bottom - top > 1.3f * EYES_BREATH_AMPLITUDE_PX && bottom - top < 2.0f * deepest + 2.5f);
    float left = 1000.0f;
    float right = -1000.0f;
    float unexplained = 0.0f;
    const float start_x = eyes_pose(&s_eyes)->eye[EYES_LEFT].cx - status(&s_eyes).drift_x;
    for (int i = 0; i < 120 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        const float drift = status(&s_eyes).drift_x;
        left = fminf(left, drift);
        right = fmaxf(right, drift);
        unexplained = fmaxf(
            unexplained, fabsf(eyes_pose(&s_eyes)->eye[EYES_LEFT].cx - drift - start_x));
    }
    /* Two minutes: the whole face moved sideways by most of its range, and nothing else did. */
    CHECK(right - left > 8.0f);
    CHECK(unexplained < 0.5f);
}

/* Smaller eyes are for travelling the whole screen (the owner, 17/12: « améliorer l'usage de tout
 * l'espace de l'écran pour gagner en dynamisme »): a full look carries an eye by more than its own
 * width, the pair reaches the screen's sides and its top, and never the line of the notices. */
static void the_eyes_travel_the_whole_screen(void)
{
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    CHECK(cfg.gaze_range_x_px >= 1.2f * cfg.half_width_px);
    CHECK(cfg.gaze_range_y_px >= 1.2f * cfg.half_height_px);
    /* Fully to a side, the leading eye (grown by the perspective) comes within a few pixels of
     * the edge, without being pushed back by it. */
    const float outer = 0.5f * cfg.spacing_px + cfg.half_width_px * (1.0f + cfg.gaze_perspective) +
                        cfg.gaze_range_x_px;
    const float side_room = (float)SCREEN_W - cfg.safe_margin_px - (0.5f * (float)SCREEN_W + outer);
    CHECK(side_room >= 0.0f && side_room < 6.0f);
    /* Fully down, breathing in and drifted, the eyes stay above the notices' line; fully up,
     * opened by the gaze, below the screen's top. */
    const float swell = 1.0f + cfg.breath_scale * (1.0f + EYES_BREATH_DEPTH_VARIATION);
    const float lowest = cfg.center_y_px + cfg.gaze_range_y_px + cfg.half_height_px * swell +
                         cfg.drift_range_px + cfg.breath_amplitude_px;
    const float notice_top = (float)SCREEN_H - (float)DISPLAY_NOTICE_BASELINE_PX - 20.0f;
    CHECK(lowest <= notice_top);
    const float highest = cfg.center_y_px - cfg.gaze_range_y_px -
                          cfg.half_height_px * (1.0f + cfg.gaze_open_follow) * swell -
                          cfg.drift_range_px - cfg.breath_amplitude_px;
    CHECK(highest >= cfg.safe_margin_px);
}

/* The left eye's size, a frame at a time, a finger at the face's centre holding the gaze still:
 * what changes is the breath. The frames of a blink are left out (-1). */
static int breath_trace(eyes_state_t state, uint32_t seed, float seconds, float *hw, float *hh,
                        int room)
{
    start(&s_eyes, seed, (options_t){0});
    /* A blink leaves its frames out of the trace; the pop that follows it (test_acting) outlasts
     * the blink and would be read as a breath: it is held. */
    eyes_tunables(&s_eyes)->jelly_blink_pop = 0.0f;
    eyes_set_state(&s_eyes, state);
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 2.0f);
    const int wanted = (int)(seconds * 60.0f);
    const int frames = wanted < room ? wanted : room;
    for (int i = 0; i < frames; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
        const bool blink = now.blinking[EYES_LEFT] || now.blinking[EYES_RIGHT];
        hw[i] = blink ? -1.0f : eye->hw;
        hh[i] = blink ? -1.0f : eye->hh;
    }
    return frames;
}

/* The frames where a trace is at its highest (or lowest) within half a second around, the first
 * of a plateau (sizes are drawn by quarters of a pixel); frames left out are skipped. */
static int breath_extrema(const float *values, int n, bool highest, int *out, int room)
{
    const int around = 30;
    int count = 0;
    for (int i = around; i < n - around && count < room; i++) {
        if (values[i] < 0.0f) {
            continue;
        }
        bool extreme = true;
        for (int j = i - around; j <= i + around && extreme; j++) {
            if (j == i || values[j] < 0.0f) {
                continue;
            }
            const bool beyond = highest ? values[j] > values[i] : values[j] < values[i];
            extreme = !beyond && !(values[j] == values[i] && j < i);
        }
        if (extreme) {
            out[count++] = i;
            i += around;
        }
    }
    return count;
}

static float trace_spread(const float *values, int n)
{
    float low = 1.0e9f;
    float high = 0.0f;
    for (int i = 0; i < n; i++) {
        if (values[i] >= 0.0f) {
            low = fminf(low, values[i]);
            high = fmaxf(high, values[i]);
        }
    }
    return (high - low) / low;
}

/* Breathing is seen in the eyes' size, at rest: they swell, taller more than wider, then deflate.
 * Seen: on this screen a few pixels are not (the owner, 17/12: no subtlety). */
static void the_eyes_swell_as_they_breathe(void)
{
    static float hw[60 * 6];
    static float hh[60 * 6];
    const int n = breath_trace(EYES_IDLE, 50u, 6.0f, hw, hh, 60 * 6);
    const float taller = trace_spread(hh, n);
    const float wider = trace_spread(hw, n);
    CHECK(taller > 0.08f && taller < 0.16f); /* seen, and still a breath */
    CHECK(wider > 0.045f && wider < taller);
}

/* Mean, shortest and longest time between successive extrema, in milliseconds. */
typedef struct {
    float mean_ms;
    float shortest_ms;
    float longest_ms;
} breaths_t;

static breaths_t breaths_of(const int *at, int count)
{
    breaths_t out = {.mean_ms = 0.0f, .shortest_ms = 1.0e9f, .longest_ms = 0.0f};
    for (int i = 1; i < count; i++) {
        const float ms = (float)(at[i] - at[i - 1]) * (float)FRAME_US / 1000.0f;
        out.mean_ms += ms / (float)(count - 1);
        out.shortest_ms = fminf(out.shortest_ms, ms);
        out.longest_ms = fmaxf(out.longest_ms, ms);
    }
    return out;
}

/* No two breaths alike, as in a living thing: their length varies around the configured one. */
static void breathing_is_never_a_metronome(void)
{
    static float hw[60 * 40];
    static float hh[60 * 40];
    const int n = breath_trace(EYES_IDLE, 52, 40.0f, hw, hh, 60 * 40);
    int peaks[24];
    const int count = breath_extrema(hh, n, true, peaks, 24);
    CHECK(count >= 7);
    const breaths_t breaths = breaths_of(peaks, count);
    CHECK(fabsf(breaths.mean_ms - EYES_BREATH_PERIOD_MS) < 0.15f * EYES_BREATH_PERIOD_MS);
    CHECK(breaths.longest_ms - breaths.shortest_ms > 0.05f * breaths.mean_ms);
}

/* A breath in is quicker than a breath out. */
static void breathing_in_is_quicker_than_breathing_out(void)
{
    static float hw[60 * 30];
    static float hh[60 * 30];
    const int n = breath_trace(EYES_IDLE, 53, 30.0f, hw, hh, 60 * 30);
    int peaks[16];
    int troughs[16];
    const int highs = breath_extrema(hh, n, true, peaks, 16);
    const int lows = breath_extrema(hh, n, false, troughs, 16);
    float in_ms = 0.0f;
    float out_ms = 0.0f;
    int ins = 0;
    int outs = 0;
    for (int t = 0; t < lows; t++) {
        for (int p = 0; p < highs; p++) {
            if (peaks[p] > troughs[t]) {
                in_ms += (float)(peaks[p] - troughs[t]);
                ins++;
                break;
            }
        }
    }
    for (int p = 0; p < highs; p++) {
        for (int t = 0; t < lows; t++) {
            if (troughs[t] > peaks[p]) {
                out_ms += (float)(troughs[t] - peaks[p]);
                outs++;
                break;
            }
        }
    }
    CHECK(ins >= 4 && outs >= 4);
    CHECK(in_ms / (float)ins < 0.8f * (out_ms / (float)outs));
}

/* A conversation holds its breath (the owner's decision, 2026-12-22: the listening face held,
 * still between two beats, where it breathed livelier than at rest until then): a pose that
 * does not move sends nothing to the screen, and what moves in a conversation is what means
 * something. The last breath dies away as the conversation starts; back at rest, it breathes. */
static void a_conversation_holds_its_breath(void)
{
    static float hw[60 * 30];
    static float hh[60 * 30];
    const int settled = 60 * 3; /* the last breath has died away */
    /* The states whose face is otherwise still here (no sound is fed): one that plays a loop
     * of its own, as thinking does, changes its eyes' size by that loop. */
    const eyes_state_t held[] = {EYES_ATTENTIVE, EYES_HEARING, EYES_SPEAKING};
    for (unsigned s = 0; s < sizeof(held) / sizeof(held[0]); s++) {
        const int n = breath_trace(held[s], 54u + s, 30.0f, hw, hh, 60 * 30);
        CHECK(trace_spread(hh + settled, n - settled) < 0.01f);
        CHECK(trace_spread(hw + settled, n - settled) < 0.01f);
    }
    /* At rest, the same face breathes; and it breathes again once a conversation has ended. */
    int n = breath_trace(EYES_IDLE, 54u, 30.0f, hw, hh, 60 * 30);
    CHECK(trace_spread(hh, n) > 0.08f);
    eyes_set_state(&s_eyes, EYES_ATTENTIVE);
    advance(&s_eyes, 5.0f);
    eyes_set_state(&s_eyes, EYES_IDLE);
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 4.0f);
    n = 0;
    for (int i = 0; i < 60 * 10; i++, n++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        hh[i] = now.blinking[EYES_LEFT] || now.blinking[EYES_RIGHT]
                    ? -1.0f
                    : eyes_pose(&s_eyes)->eye[EYES_LEFT].hh;
    }
    CHECK(trace_spread(hh, n) > 0.08f);
}

static void the_posture_at_start_is_not_a_tilt(void)
{
    start(&s_eyes, 36, (options_t){0});
    start(&s_other, 36, (options_t){0});
    const eyes_inputs_t lying_tilted = {.gravity_x = 0.6f, .gravity_y = 0.3f};
    eyes_feed(&s_eyes, &lying_tilted);
    advance(&s_eyes, 0.4f);
    advance(&s_other, 0.4f);
    CHECK_NEAR(status(&s_eyes).look_x, status(&s_other).look_x, 0.01f);
    CHECK_NEAR(status(&s_eyes).look_y, status(&s_other).look_y, 0.01f);
}

/* Gravity. Turned on a side or upside down, the eyes fall to the edge that is low, the one above
 * onto the other; standing upright or lying flat, nothing pulls them. Measured against a twin
 * face (same seed: the same film but for gravity) whose gaze, like this one's, moves nothing. */
static void gaze_moves_nothing(eyes_t *eyes)
{
    eyes_config_t *cfg = eyes_tunables(eyes);
    cfg->gaze_range_x_px = 0.0f;
    cfg->gaze_range_y_px = 0.0f;
    cfg->gaze_perspective = 0.0f;
    cfg->gaze_lid_follow = 0.0f;
    cfg->gaze_open_follow = 0.0f;
    cfg->squash_gain = 0.0f; /* nor does a fast look draw the eyes out (test_acting) */
}

static void start_twins(uint32_t seed)
{
    start(&s_eyes, seed, (options_t){0});
    start(&s_other, seed, (options_t){0});
    gaze_moves_nothing(&s_eyes);
    gaze_moves_nothing(&s_other);
    /* The breath, which has its own tests, is held: an eye against an edge breathes from that
     * edge, its twin from its centre, and their places would differ by the breath alone. So is
     * the jelly an eye is made of (test_acting): a marble's place is read here, and a landing or
     * a blink that flattens an eye against an edge moves its centre. */
    eyes_t *twins[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        eyes_config_t *cfg = eyes_tunables(twins[i]);
        cfg->breath_scale = 0.0f;
        cfg->jelly_landing = 0.0f;
        cfg->jelly_blink_pop = 0.0f;
    }
}

/* This face held with gravity (x, y), its twin upright, for a while. */
static void hold_twins(float gravity_x, float gravity_y, float seconds)
{
    const eyes_inputs_t held = {.gravity_x = gravity_x, .gravity_y = gravity_y};
    const eyes_inputs_t upright = {.gravity_y = 1.0f};
    eyes_feed(&s_eyes, &held);
    eyes_feed(&s_other, &upright);
    advance(&s_eyes, seconds);
    advance(&s_other, seconds);
}

static float pair_x(const eyes_t *eyes)
{
    const eyes_pose_t *pose = eyes_pose(eyes);
    return 0.5f * (pose->eye[EYES_LEFT].cx + pose->eye[EYES_RIGHT].cx);
}

static float pair_y(const eyes_t *eyes)
{
    const eyes_pose_t *pose = eyes_pose(eyes);
    return 0.5f * (pose->eye[EYES_LEFT].cy + pose->eye[EYES_RIGHT].cy);
}

/* The dark space between the two eyes. */
static float space_between(const eyes_t *eyes)
{
    const eyes_pose_t *pose = eyes_pose(eyes);
    return (pose->eye[EYES_RIGHT].cx - pose->eye[EYES_RIGHT].hw) -
           (pose->eye[EYES_LEFT].cx + pose->eye[EYES_LEFT].hw);
}

/* --- The two eyes are marbles (the owner, 17/12: « deux billes sur un plateau, je bouge le
 * plateau, elles bougent avec le mouvement ») ------------------------------------------------ */

/* Pushed sideways, the device leaves its eyes behind at once, then they come back: a push to
 * the right is felt as gravity to the left. */
static void a_push_leaves_the_eyes_behind_at_once(void)
{
    start_twins(89);
    hold_twins(0.0f, 1.0f, 1.0f);
    const eyes_inputs_t pushed = {.gravity_x = -0.4f, .gravity_y = 1.0f};
    const eyes_inputs_t upright = {.gravity_y = 1.0f};
    float behind = 0.0f;
    int first = -1;
    for (int i = 0; i < 90; i++) {
        eyes_feed(&s_eyes, i < 6 ? &pushed : &upright); /* a tenth of a second */
        eyes_feed(&s_other, &upright);
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        const float moved = pair_x(&s_eyes) - pair_x(&s_other);
        behind = fminf(behind, moved);
        first = first < 0 && moved < -1.0f ? i : first;
    }
    CHECK(first >= 0 && first <= 3); /* at once */
    CHECK(behind < -20.0f);          /* and well seen: not marbles in syrup (the owner, 17/12) */
    advance(&s_eyes, 2.0f);
    advance(&s_other, 2.0f);
    CHECK(fabsf(pair_x(&s_eyes) - pair_x(&s_other)) < 1.0f);
}

/* Lying flat, the screen is a tray the eyes roll across, to the side that is low; whichever way
 * it leans they keep their height (the owner, 2026-12-22: « sauf scène ou tête en bas, laisser
 * les yeux bien centrés verticalement »). */
static void on_a_flat_tray_the_eyes_roll_across_and_keep_their_height(void)
{
    start_twins(90);
    const eyes_inputs_t flat = {.gravity_x = 0.0f, .gravity_y = 0.0f};
    eyes_feed(&s_eyes, &flat);
    eyes_feed(&s_other, &flat);
    advance(&s_eyes, 1.0f);
    advance(&s_other, 1.0f);
    const eyes_inputs_t tilted = {.gravity_x = 0.25f, .gravity_y = 0.2f}; /* right, bottom low */
    eyes_feed(&s_eyes, &tilted);
    advance(&s_eyes, 0.5f);
    advance(&s_other, 0.5f);
    CHECK(pair_x(&s_eyes) - pair_x(&s_other) > 10.0f);
    CHECK(fabsf(pair_y(&s_eyes) - pair_y(&s_other)) < 1.0f);
    /* The bottom edge alone low, then the top one (short of upside down): neither way. */
    const float leans[] = {0.3f, -0.3f};
    for (unsigned i = 0; i < sizeof(leans) / sizeof(leans[0]); i++) {
        const eyes_inputs_t leaning = {.gravity_x = 0.0f, .gravity_y = leans[i]};
        float most = 0.0f;
        eyes_feed(&s_eyes, &leaning);
        for (int f = 0; f < 90; f++) {
            frame(&s_eyes, FRAME_US);
            frame(&s_other, FRAME_US);
            most = fmaxf(most, fabsf(pair_y(&s_eyes) - pair_y(&s_other)));
        }
        CHECK(most < 1.0f);
    }
}

/* Taken in hand from the desk it lay on, held to be looked at, then put back: the eyes keep
 * their height all the way (the owner, 2026-12-22: « notamment quand le device est posé à plat
 * et que je le prends en main »). The postures are the ones the owner's device felt that day:
 * on its desk, 0.13 g towards its top edge; in the hand, the bottom edge low by 0.80 g, a little
 * to one side. A hand is no machine: the way up starts on a jerk, the hold trembles. They still
 * roll across with the hand: it is their height that is kept, not the eyes that are frozen. */
static void taken_in_hand_from_a_desk_the_eyes_keep_their_height(void)
{
    start_twins(101);
    const eyes_inputs_t on_the_desk = {.gravity_x = -0.03f, .gravity_y = -0.134f};
    const eyes_inputs_t upright = {.gravity_y = 1.0f};
    eyes_feed(&s_eyes, &on_the_desk);
    eyes_feed(&s_other, &upright);
    advance(&s_eyes, 2.0f);
    advance(&s_other, 2.0f);
    CHECK(fabsf(pair_y(&s_eyes) - pair_y(&s_other)) < 1.0f); /* lying there, already */
    float most_y = 0.0f;
    float most_x = 0.0f;
    for (int i = 0; i < 6 * 60; i++) {
        const float t = (float)i / 60.0f;
        /* How far into the hand: up over 0.8 s, held two seconds, back down over 0.8 s. */
        const float up = t < 0.8f   ? t / 0.8f
                         : t < 2.8f ? 1.0f
                         : t < 3.6f ? (3.6f - t) / 0.8f
                                    : 0.0f;
        const float eased = up * up * (3.0f - 2.0f * up);
        const float tremor = eased * 0.05f * sinf(2.0f * 3.14159265f * 3.0f * t);
        const float jerk = t < 0.1f ? -0.15f : 0.0f; /* the hand's first pull, towards the top */
        const eyes_inputs_t held = {
            .gravity_x = -0.03f + eased * 0.158f + tremor,
            .gravity_y = -0.134f + eased * 0.934f + jerk + tremor,
        };
        eyes_feed(&s_eyes, &held);
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        most_y = fmaxf(most_y, fabsf(pair_y(&s_eyes) - pair_y(&s_other)));
        most_x = fmaxf(most_x, fabsf(pair_x(&s_eyes) - pair_x(&s_other)));
    }
    CHECK(most_y < 1.0f);
    CHECK(most_x > 5.0f);
}

/* The eyes fall to the top edge once the device is well upside down, and not before: lying on a
 * desk that leans towards its top edge is not upside down (the owner's, measured 2026-12-22:
 * 0.13 g towards it). From there on, the further upside down, the higher, up to the top edge. */
static void the_eyes_fall_to_the_top_only_once_well_upside_down(void)
{
    start_twins(102);
    hold_twins(0.0f, 1.0f, 1.0f);
    const float from = eyes_tunables(&s_eyes)->upside_down_from_g;
    hold_twins(-0.03f, -0.134f, 5.0f);
    CHECK(fabsf(pair_y(&s_eyes) - pair_y(&s_other)) < 1.0f);
    hold_twins(0.0f, -0.9f * from, 5.0f);
    CHECK(fabsf(pair_y(&s_eyes) - pair_y(&s_other)) < 1.0f);
    float last = 0.0f;
    for (int step = 1; step <= 4; step++) {
        hold_twins(0.0f, -(from + (1.0f - from) * (float)step / 4.0f), 5.0f);
        const float rise = pair_y(&s_other) - pair_y(&s_eyes);
        CHECK(rise > last + 8.0f);
        last = rise;
    }
    CHECK(last > 60.0f); /* on its head: against the top edge (the test before this one's) */
    /* A setting off its range is brought back into it: on its head the device has its eyes at
     * the top whatever was asked. */
    const float off_range[] = {5.0f, 1.0f, -1.0f, nanf("")};
    for (unsigned i = 0; i < sizeof(off_range) / sizeof(off_range[0]); i++) {
        hold_twins(0.0f, 1.0f, 3.0f);
        eyes_tunables(&s_eyes)->upside_down_from_g = off_range[i];
        hold_twins(0.0f, -1.0f, 5.0f);
        CHECK(pair_y(&s_other) - pair_y(&s_eyes) > 60.0f);
    }
}

/* Moved about in the hand, the device does not settle: a tilt held while it moves keeps the eyes
 * rolled, as marbles stay down the slope (it settles once at rest). */
static void a_tilt_held_in_a_moving_hand_keeps_them_rolled(void)
{
    start_twins(100);
    hold_twins(0.0f, 1.0f, 1.0f);
    const float angle = 15.0f * 3.14159265f / 180.0f;
    const eyes_inputs_t upright = {.gravity_y = 1.0f};
    for (int i = 0; i < 4 * 60; i++) {
        const float jiggle = 0.08f * sinf(2.0f * 3.14159265f * 3.0f * (float)i / 60.0f);
        const eyes_inputs_t held = {.gravity_x = sinf(angle) + jiggle, .gravity_y = cosf(angle)};
        eyes_feed(&s_eyes, &held);
        eyes_feed(&s_other, &upright);
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
    }
    CHECK(pair_x(&s_eyes) - pair_x(&s_other) > 12.0f);
}

/* Upright, the eyes rest on their place as on a shelf: the device carried up or down does not
 * make them jump. */
static void upright_a_lift_does_not_make_the_eyes_jump(void)
{
    start_twins(91);
    hold_twins(0.0f, 1.0f, 1.0f);
    const eyes_inputs_t heavier = {.gravity_y = 1.4f};
    const eyes_inputs_t lighter = {.gravity_y = 0.6f};
    const eyes_inputs_t upright = {.gravity_y = 1.0f};
    float most = 0.0f;
    for (int i = 0; i < 90; i++) {
        eyes_feed(&s_eyes, i < 8 ? &heavier : i < 16 ? &lighter : &upright);
        eyes_feed(&s_other, &upright);
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        most = fmaxf(most, fabsf(pair_y(&s_eyes) - pair_y(&s_other)));
        most = fmaxf(most, fabsf(pair_x(&s_eyes) - pair_x(&s_other)));
    }
    CHECK(most < 1.5f);
}

/* Twirled in the screen's plane, or spun round its upright axis, the eyes are flung apart,
 * outwards; still again, they come back. */
static void twirled_the_eyes_are_flung_apart(void)
{
    const eyes_inputs_t twirls[] = {
        {.gravity_y = 1.0f, .spin_dps = 720.0f},
        {.gravity_y = 1.0f, .turn_dps = -720.0f},
    };
    for (unsigned t = 0; t < sizeof(twirls) / sizeof(twirls[0]); t++) {
        start_twins(92u + t);
        hold_twins(0.0f, 1.0f, 1.0f);
        eyes_feed(&s_eyes, &twirls[t]);
        advance(&s_eyes, 1.0f);
        advance(&s_other, 1.0f);
        CHECK(space_between(&s_eyes) - space_between(&s_other) > 30.0f);
        const eyes_inputs_t upright = {.gravity_y = 1.0f};
        eyes_feed(&s_eyes, &upright);
        advance(&s_eyes, 2.0f);
        advance(&s_other, 2.0f);
        CHECK(fabsf(space_between(&s_eyes) - space_between(&s_other)) < 2.0f);
    }
}

/* Twirled, the eyes are flung apart, across: the pair keeps its height, however fast the turn
 * (it rests a little above the screen's middle, and a turn would fling it further from it). */
static void twirled_the_pair_keeps_its_height(void)
{
    const eyes_inputs_t twirls[] = {
        {.gravity_y = 1.0f, .spin_dps = 720.0f},
        {.gravity_y = 1.0f, .spin_dps = -1500.0f},
        {.gravity_y = 1.0f, .turn_dps = 900.0f},
    };
    for (unsigned t = 0; t < sizeof(twirls) / sizeof(twirls[0]); t++) {
        start_twins(99u + t);
        hold_twins(0.0f, 1.0f, 1.0f);
        eyes_feed(&s_eyes, &twirls[t]);
        float most = 0.0f;
        for (int f = 0; f < 60; f++) {
            frame(&s_eyes, FRAME_US);
            frame(&s_other, FRAME_US);
            most = fmaxf(most, fabsf(pair_y(&s_eyes) - pair_y(&s_other)));
        }
        CHECK(most < 1.0f);
    }
}

/* However hard it is shaken, the two eyes stay on the screen, a dark space between them. */
static void shaken_hard_the_eyes_stay_on_the_screen_and_apart(void)
{
    start_twins(93);
    hold_twins(0.0f, 1.0f, 1.0f);
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    for (int i = 0; i < 180; i++) {
        const float side = (i / 4) % 2 == 0 ? 1.0f : -1.0f;
        const eyes_inputs_t shaken = {.gravity_x = 1.5f * side,
                                      .gravity_y = 1.0f - 0.8f * side,
                                      .spin_dps = 400.0f * side};
        eyes_feed(&s_eyes, &shaken);
        frame(&s_eyes, FRAME_US);
        const eyes_pose_t *pose = eyes_pose(&s_eyes);
        for (int eye = 0; eye < EYES_COUNT; eye++) {
            const eyes_shape_t *shape = &pose->eye[eye];
            CHECK(shape->cx - shape->hw >= cfg.safe_margin_px - 0.5f);
            CHECK(shape->cx + shape->hw <= (float)SCREEN_W - cfg.safe_margin_px + 0.5f);
            CHECK(shape->cy - shape->hh >= cfg.safe_margin_px - 0.5f);
            CHECK(shape->cy + shape->hh <= (float)SCREEN_H - cfg.safe_margin_px + 0.5f);
        }
        CHECK(space_between(&s_eyes) >= cfg.gravity_min_space_px - 0.5f);
    }
}

/* A device at rest keeps its eyes at rest: the sensor's own noise moves nothing. */
static void a_still_device_keeps_still_eyes(void)
{
    start_twins(94);
    hold_twins(0.0f, 1.0f, 1.0f);
    float most = 0.0f;
    uint32_t draw = 12345u;
    for (int i = 0; i < 300; i++) {
        draw = draw * 1664525u + 1013904223u;
        const float noise_x = 0.01f * ((float)(draw >> 16 & 0xFFu) / 127.5f - 1.0f);
        const float noise_y = 0.01f * ((float)(draw >> 24) / 127.5f - 1.0f);
        const eyes_inputs_t noisy = {.gravity_x = noise_x, .gravity_y = 1.0f + noise_y};
        const eyes_inputs_t upright = {.gravity_y = 1.0f};
        eyes_feed(&s_eyes, &noisy);
        eyes_feed(&s_other, &upright);
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        most = fmaxf(most, fabsf(pair_x(&s_eyes) - pair_x(&s_other)));
    }
    CHECK(most < 0.8f);
}

static void turned_on_a_side_the_eyes_fall_to_the_low_edge_one_onto_the_other(void)
{
    for (int side = -1; side <= 1; side += 2) { /* -1: left edge down, +1: right edge down */
        start_twins(66);
        hold_twins(0.0f, 1.0f, 1.0f);
        hold_twins((float)side, 0.0f, 10.0f);
        CHECK((pair_x(&s_eyes) - pair_x(&s_other)) * (float)side > 30.0f);
        /* The low eye rests near the edge, inside the screen. */
        const eyes_shape_t *low = &eyes_pose(&s_eyes)->eye[side > 0 ? EYES_RIGHT : EYES_LEFT];
        const float to_edge = side > 0 ? (float)SCREEN_W - (low->cx + low->hw) : low->cx - low->hw;
        /* A little away from the edge, whatever the slow drift of the face: not in a corner. */
        CHECK(to_edge > 9.0f && to_edge < 30.0f);
        /* The eye above fell onto the other: the space between them shrank, and stays. */
        CHECK(space_between(&s_eyes) < space_between(&s_other) - 20.0f);
        CHECK(space_between(&s_eyes) > 6.0f);
        CHECK_NEAR(pair_y(&s_eyes), pair_y(&s_other), 2.0f);
        /* They stay fallen as long as the device stays turned: gravity is not forgotten. */
        advance(&s_eyes, 20.0f);
        advance(&s_other, 20.0f);
        CHECK((pair_x(&s_eyes) - pair_x(&s_other)) * (float)side > 30.0f);
    }
}

static void upside_down_the_eyes_fall_to_the_top_edge_side_by_side(void)
{
    start_twins(67);
    hold_twins(0.0f, 1.0f, 1.0f);
    hold_twins(0.0f, -1.0f, 10.0f);
    CHECK(pair_y(&s_other) - pair_y(&s_eyes) > 60.0f);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    CHECK(eye->cy - eye->hh > 9.0f && eye->cy - eye->hh < 30.0f);
    /* Side by side to gravity: neither falls onto the other. */
    CHECK_NEAR(pair_x(&s_eyes), pair_x(&s_other), 2.0f);
    CHECK_NEAR(space_between(&s_eyes), space_between(&s_other), 2.0f);
}

static void standing_upright_or_lying_flat_nothing_pulls_the_eyes(void)
{
    start_twins(68);
    const eyes_inputs_t flat = {.gravity_x = 0.0f, .gravity_y = 0.0f};
    const eyes_inputs_t upright = {.gravity_y = 1.0f};
    eyes_feed(&s_eyes, &flat);
    eyes_feed(&s_other, &upright);
    advance(&s_eyes, 10.0f);
    advance(&s_other, 10.0f);
    CHECK_NEAR(pair_x(&s_eyes), pair_x(&s_other), 0.5f);
    CHECK_NEAR(pair_y(&s_eyes), pair_y(&s_other), 0.5f);
    CHECK_NEAR(space_between(&s_eyes), space_between(&s_other), 0.5f);
}

/* A slight tilt rolls the two eyes down the slope at once, as marbles; held, the tilt becomes
 * the posture and the face settles back, whatever the stand. */
static void a_slight_tilt_rolls_them_at_once_then_the_face_settles(void)
{
    start_twins(69);
    hold_twins(0.0f, 1.0f, 1.0f);
    const float angle = 15.0f * 3.14159265f / 180.0f;
    hold_twins(sinf(angle), cosf(angle), 0.4f);
    CHECK(pair_x(&s_eyes) - pair_x(&s_other) > 15.0f); /* the right side is low */
    hold_twins(sinf(angle), cosf(angle), 10.0f);
    CHECK(fabsf(pair_x(&s_eyes) - pair_x(&s_other)) < 2.0f);
    CHECK(fabsf(pair_y(&s_eyes) - pair_y(&s_other)) < 2.0f);
    CHECK(fabsf(space_between(&s_eyes) - space_between(&s_other)) < 2.0f);
}

static void lying_almost_flat_they_barely_move(void)
{
    start_twins(73);
    hold_twins(0.0f, 1.0f, 1.0f);
    /* Screen up, the table leaning a few degrees to the right: little of gravity is in the
     * screen's plane, so little pulls the eyes, though it pulls them to the right. */
    hold_twins(0.1f, 0.0f, 10.0f);
    const float fell = pair_x(&s_eyes) - pair_x(&s_other);
    CHECK(fell > 0.5f && fell < 8.0f);
}

static void fallen_eyes_pushed_against_the_edge_never_overlap(void)
{
    /* Fallen to the right, then drawn further right by a finger at the edge: the eye against the
     * edge brings the other along instead of letting it fall onto it. */
    start(&s_eyes, 74, (options_t){0});
    const eyes_inputs_t upright = {.gravity_y = 1.0f};
    eyes_feed(&s_eyes, &upright);
    advance(&s_eyes, 1.0f);
    const eyes_inputs_t fallen = {.gravity_x = 1.0f};
    eyes_feed(&s_eyes, &fallen);
    advance(&s_eyes, 10.0f);
    const eyes_inputs_t drawn = {.gravity_x = 1.0f, .finger_down = true, .finger_x = 368.0f,
                                 .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &drawn);
    float closest = 1000.0f;
    for (int i = 0; i < 3 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        closest = fminf(closest, space_between(&s_eyes));
    }
    /* Touched, the eyes widen (an attentive face, the eye on the side of the gaze bigger): the
     * one above still stops a dark space short of the other (less what the 0.25 px grid takes). */
    CHECK(closest > eyes_tunables(&s_eyes)->gravity_min_space_px - 0.5f);
}

/* How far one eye of this face is from the same eye of its twin, along x or y, frame by frame
 * for a second after `held` is given to this face alone; then once both have settled. */
typedef struct {
    float drop[60];
    float settled;
    int landed;  /* first frame nine tenths of the way there (a landing between two frames
                    bounces before it is seen), -1 if none */
    int halfway; /* first frame half way there, -1 if none */
} fall_t;

static fall_t watch_fall(const eyes_inputs_t *held, eyes_side_t side, bool along_y)
{
    fall_t fall = {.landed = -1, .halfway = -1};
    eyes_feed(&s_eyes, held);
    for (int i = 0; i < 60; i++) {
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[side];
        const eyes_shape_t *twin = &eyes_pose(&s_other)->eye[side];
        fall.drop[i] = along_y ? eye->cy - twin->cy : eye->cx - twin->cx;
    }
    advance(&s_eyes, 5.0f);
    advance(&s_other, 5.0f);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[side];
    const eyes_shape_t *twin = &eyes_pose(&s_other)->eye[side];
    fall.settled = along_y ? eye->cy - twin->cy : eye->cx - twin->cx;
    const float start = fall.drop[0];
    for (int i = 0; i < 60; i++) {
        const float done = (fall.drop[i] - start) / (fall.settled - start);
        if (fall.halfway < 0 && done >= 0.5f) {
            fall.halfway = i;
        }
        if (fall.landed < 0 && done >= 0.9f) {
            fall.landed = i;
        }
    }
    return fall;
}

static void turned_the_eyes_fall_faster_and_faster_and_bounce(void)
{
    start_twins(70);
    hold_twins(0.0f, 1.0f, 1.0f);
    /* The right edge down: the right eye is the one below. */
    const eyes_inputs_t turned = {.gravity_x = 1.0f};
    const fall_t fall = watch_fall(&turned, EYES_RIGHT, false);
    /* Quickly there: within a quarter of a second. */
    CHECK(fall.landed >= 0 && fall.landed <= 15);
    /* Faster and faster, as things fall: the second half of the way takes less time than the
     * first (a spring sliding into place does the opposite). */
    CHECK(fall.halfway >= 0 && fall.landed - fall.halfway < fall.halfway);
    /* Then it bounces off the edge, a few pixels, and settles; like a thing landing, never past
     * the place where it lands (a spring would overshoot it, then come back). */
    float highest = fall.settled;
    float furthest = fall.drop[0];
    float biggest_step = fabsf(fall.drop[0]);
    for (int i = 1; i < 60; i++) {
        if (i > fall.landed) {
            highest = fminf(highest, fall.drop[i]);
        }
        furthest = fmaxf(furthest, fall.drop[i]);
        biggest_step = fmaxf(biggest_step, fabsf(fall.drop[i] - fall.drop[i - 1]));
    }
    CHECK(fall.settled - highest > 2.0f && fall.settled - highest < 15.0f);
    CHECK(furthest <= fall.settled + 0.5f);
    /* Never a jump from one frame to the next: never faster than falling that far at the
     * configured gravity lets it go (a quarter of margin); a jump straight to its place would
     * cover the whole way in a frame. */
    const float way = fabsf(fall.settled - fall.drop[0]);
    const float fastest = sqrtf(2.0f * EYES_GRAVITY_FALL_PX_S2 * way) / 60.0f;
    CHECK(biggest_step < 1.25f * fastest && biggest_step < 0.75f * way);
}

static void the_eye_above_lands_after_the_one_below(void)
{
    start_twins(75);
    hold_twins(0.0f, 1.0f, 1.0f);
    const eyes_inputs_t turned = {.gravity_x = 1.0f};
    const fall_t below = watch_fall(&turned, EYES_RIGHT, false);
    start_twins(75);
    hold_twins(0.0f, 1.0f, 1.0f);
    const fall_t above = watch_fall(&turned, EYES_LEFT, false);
    CHECK(below.landed >= 0 && above.landed > below.landed);
    /* Like the one below, it lands on its place and never flies past it (2026-12-17: arriving
     * within half a pixel of it at the end of a frame, it was handed to a spring at full speed
     * and flew 18 pixels past, pushing the other eye into the edge). */
    float furthest = above.drop[0];
    for (int i = 1; i < 60; i++) {
        furthest = fmaxf(furthest, above.drop[i]);
    }
    CHECK(furthest <= above.settled + 0.5f);
}

static void upright_again_the_eyes_go_quickly_back_to_their_place(void)
{
    start_twins(76);
    hold_twins(0.0f, 1.0f, 1.0f);
    hold_twins(1.0f, 0.0f, 3.0f);
    const eyes_inputs_t upright = {.gravity_y = 1.0f};
    const fall_t back = watch_fall(&upright, EYES_RIGHT, false);
    CHECK(fabsf(back.settled) < 1.0f);
    /* Back within a little over a third of a second, but not in a snap: a marble has weight
     * (its own spring, softer than the one of the face's scripted motions). */
    CHECK(back.landed >= 5 && back.landed <= 22);
    float past = 0.0f;
    for (int i = 0; i < 60; i++) {
        past = fminf(past, back.drop[i]);
    }
    /* And it passes its place by a pixel or two before it settles, never by much. */
    CHECK(past <= -0.75f);
    CHECK(past > -6.0f);
}

static void turned_back_from_upside_down_they_fall_back_down_and_bounce(void)
{
    start_twins(77);
    hold_twins(0.0f, 1.0f, 1.0f);
    hold_twins(0.0f, -1.0f, 3.0f);
    const eyes_inputs_t upright = {.gravity_y = 1.0f};
    const fall_t fall = watch_fall(&upright, EYES_LEFT, true);
    CHECK(fabsf(fall.settled) < 1.0f);
    CHECK(fall.landed >= 0 && fall.landed <= 18);
    CHECK(fall.halfway >= 0 && fall.landed - fall.halfway < fall.halfway);
    float highest = 0.0f;
    float furthest = fall.drop[0];
    for (int i = 0; i < 60; i++) {
        if (i > fall.landed) {
            highest = fminf(highest, fall.drop[i]);
        }
        furthest = fmaxf(furthest, fall.drop[i]);
    }
    CHECK(highest < -2.0f && highest > -15.0f);
    /* Back on its place, never past it: it bounced. */
    CHECK(furthest <= fall.settled + 0.5f);
}

static void fallen_eyes_look_from_where_they_are(void)
{
    /* With a gaze that moves them, a finger in the middle of the screen draws the eyes fallen
     * to the right towards the left, and leaves the upright ones looking straight ahead. */
    start(&s_eyes, 71, (options_t){0});
    start(&s_other, 71, (options_t){0});
    eyes_inputs_t fallen = {.gravity_y = 1.0f};
    eyes_inputs_t upright = {.gravity_y = 1.0f};
    eyes_feed(&s_eyes, &fallen);
    eyes_feed(&s_other, &upright);
    advance(&s_eyes, 1.0f);
    advance(&s_other, 1.0f);
    fallen = (eyes_inputs_t){.gravity_x = 1.0f, .finger_down = true, .finger_x = 184.0f,
                             .finger_y = EYES_Y};
    upright = (eyes_inputs_t){.gravity_y = 1.0f, .finger_down = true, .finger_x = 184.0f,
                              .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &fallen);
    eyes_feed(&s_other, &upright);
    advance(&s_eyes, 10.0f);
    advance(&s_other, 10.0f);
    CHECK(status(&s_eyes).look_x < -0.15f);
    CHECK(fabsf(status(&s_other).look_x) < 0.05f);
}

static void a_reaction_s_shapes_appear_where_the_eyes_have_fallen(void)
{
    start_twins(72);
    hold_twins(0.0f, 1.0f, 1.0f);
    hold_twins(1.0f, 0.0f, 10.0f);
    const eyes_shape_t *left = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const eyes_shape_t *right = &eyes_pose(&s_eyes)->eye[EYES_RIGHT];
    post(&s_eyes, EYES_EV_LONG_PRESS, left->cx, left->cy);
    advance(&s_eyes, 1.0f);
    CHECK(status(&s_eyes).sprite == EYES_SPRITE_HEART);
    CHECK_NEAR(s_eyes.sprites_next[0].x, left->cx, 12.0f);
    CHECK_NEAR(s_eyes.sprites_next[1].x, right->cx, 12.0f);
}

/* Frames on which an eye is not made of numbers, or is not wholly on screen. */
static int broken_frames(eyes_t *eyes, float seconds)
{
    int broken = 0;
    const int frames = (int)(seconds * 1000000.0f / (float)FRAME_US);
    for (int f = 0; f < frames; f++) {
        frame(eyes, FRAME_US);
        const eyes_pose_t *pose = eyes_pose(eyes);
        for (int side = 0; side < EYES_COUNT; side++) {
            const eyes_shape_t *eye = &pose->eye[side];
            if (!isfinite(eye->cx) || !isfinite(eye->cy) || !isfinite(eye->hw) ||
                !isfinite(eye->hh) || !isfinite(eye->radius) || !isfinite(eye->lid_top) ||
                eye->cx - eye->hw < 0.0f || eye->cx + eye->hw > (float)SCREEN_W ||
                eye->cy - eye->hh < 0.0f || eye->cy + eye->hh > (float)SCREEN_H) {
                broken++;
            }
        }
    }
    return broken;
}

static void inputs_that_are_not_numbers_never_reach_the_pose(void)
{
    const float bad[] = {NAN, INFINITY, -INFINITY, 1.0e30f, -1.0e30f};
    const eyes_state_t states[] = {EYES_SPEAKING, EYES_HEARING, EYES_IDLE};
    int broken = 0;
    for (unsigned s = 0; s < sizeof(states) / sizeof(states[0]); s++) {
        start(&s_eyes, 37, (options_t){0});
        eyes_set_state(&s_eyes, states[s]);
        for (unsigned i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
            /* Levels and posture alone, long enough for no reaction to hide them... */
            const eyes_inputs_t levels = {
                .mic_level = bad[i],
                .voice_level = bad[i],
                .gravity_x = bad[i],
                .gravity_y = bad[i],
                .turn_dps = bad[i],
                .spin_dps = bad[i],
            };
            eyes_feed(&s_eyes, &levels);
            broken += broken_frames(&s_eyes, 1.0f);
            /* ... then a finger, then a touch, at a place that is not one. */
            const eyes_inputs_t finger = {
                .finger_down = true, .finger_x = bad[i], .finger_y = bad[i]};
            eyes_feed(&s_eyes, &finger);
            broken += broken_frames(&s_eyes, 1.0f);
            post(&s_eyes, EYES_EV_TAP, bad[i], bad[i]);
            broken += broken_frames(&s_eyes, 1.5f);
        }
        /* Nothing bad was kept: with clean inputs again, the face is whole. */
        const eyes_inputs_t clean = {.voice_level = 0.5f, .mic_level = 0.5f, .gravity_y = 1.0f};
        eyes_feed(&s_eyes, &clean);
        broken += broken_frames(&s_eyes, 3.0f);
        CHECK(left_height(&s_eyes) > 50.0f);
    }
    CHECK(broken == 0);
}

static void an_eye_pushed_too_far_stays_a_margin_inside_the_screen(void)
{
    /* A gaze range far too wide for the screen: the eyes stop at the safe margin. */
    eyes_config_t cfg;
    eyes_config_default(&cfg, SCREEN_W, SCREEN_H);
    cfg.sprites = &s_sprites;
    cfg.idle_scene_min_ms = -1.0f;
    cfg.sleep_after_ms = -1.0f;
    cfg.gaze_range_x_px = 220.0f;
    cfg.gaze_range_y_px = 300.0f;
    const float corners[4][2] = {{0.0f, 0.0f}, {368.0f, 0.0f}, {0.0f, 448.0f}, {368.0f, 448.0f}};
    for (int corner = 0; corner < 4; corner++) {
        eyes_init(&s_eyes, &cfg, 39);
        const eyes_inputs_t finger = {
            .finger_down = true, .finger_x = corners[corner][0], .finger_y = corners[corner][1]};
        eyes_feed(&s_eyes, &finger);
        advance(&s_eyes, 2.0f);
        const float slack = cfg.safe_margin_px - cfg.render_quantum_px;
        for (int side = 0; side < EYES_COUNT; side++) {
            const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[side];
            CHECK(eye->hw > 30.0f && eye->hh > 40.0f);
            CHECK(eye->cx - eye->hw >= slack);
            CHECK(eye->cx + eye->hw <= (float)SCREEN_W - slack);
            CHECK(eye->cy - eye->hh >= slack);
            CHECK(eye->cy + eye->hh <= (float)SCREEN_H - slack);
        }
        /* It did go to the edge: the margin is what stopped it. */
        const eyes_shape_t *nearest =
            &eyes_pose(&s_eyes)->eye[corner % 2 == 0 ? EYES_LEFT : EYES_RIGHT];
        const float gap_x = corner % 2 == 0 ? nearest->cx - nearest->hw
                                            : (float)SCREEN_W - nearest->cx - nearest->hw;
        CHECK(gap_x < cfg.safe_margin_px + 1.0f);
    }
}

static void a_stalled_clock_is_survived(void)
{
    start(&s_eyes, 38, (options_t){.scenes = true, .fast_scenes = true});
    advance(&s_eyes, 1.0f);
    const eyes_pose_t before = *eyes_pose(&s_eyes);
    eyes_update(&s_eyes, 0u);
    CHECK(memcmp(&before, eyes_pose(&s_eyes), sizeof(before)) == 0);
    /* More than an hour in one step is played as one second: a scene of three seconds that
     * had just started is still playing, and nothing breaks. */
    eyes_play_scene(&s_eyes, EYES_SCENE_LOVE);
    eyes_update(&s_eyes, 4000000000u);
    eyes_presented(&s_eyes);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_LOVE);
    advance(&s_eyes, 5.0f);
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    CHECK(isfinite(pose->eye[EYES_LEFT].cx) && isfinite(pose->eye[EYES_RIGHT].cy));
    CHECK(left_height(&s_eyes) > 50.0f);
}

static void speaking_opens_the_eyes_with_the_voice(void)
{
    start(&s_eyes, 33, (options_t){0});
    start(&s_other, 33, (options_t){0});
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    eyes_set_state(&s_other, EYES_SPEAKING);
    const eyes_inputs_t loud = {.voice_level = 1.0f};
    const eyes_inputs_t silent = {.voice_level = 0.0f};
    eyes_feed(&s_eyes, &loud);
    eyes_feed(&s_other, &silent);
    advance(&s_eyes, 1.0f);
    advance(&s_other, 1.0f);
    CHECK(left_height(&s_eyes) > left_height(&s_other) * 1.05f);
}

static void hearing_opens_the_eyes_with_the_person_s_voice(void)
{
    start(&s_eyes, 34, (options_t){0});
    start(&s_other, 34, (options_t){0});
    eyes_set_state(&s_eyes, EYES_HEARING);
    eyes_set_state(&s_other, EYES_HEARING);
    const eyes_inputs_t loud = {.mic_level = 1.0f};
    const eyes_inputs_t silent = {.mic_level = 0.0f};
    eyes_feed(&s_eyes, &loud);
    eyes_feed(&s_other, &silent);
    advance(&s_eyes, 1.0f);
    advance(&s_other, 1.0f);
    CHECK(left_height(&s_eyes) > left_height(&s_other) * 1.03f);
}

/* Someone talking: bursts of sound of uneven strength, with pauses. The same every run. */
static float talker_level(int frame_index)
{
    const int syllable = frame_index / 9; /* 150 ms */
    const uint32_t draw = (uint32_t)syllable * 2654435761u;
    return (draw >> 28) < 3u ? 0.0f : 0.35f + 0.65f * (float)((draw >> 16) & 0xFFu) / 255.0f;
}

static void a_voice_never_makes_the_eyes_flicker(void)
{
    /* The harshest voice there is: full, silent, full, every tenth of a second. The eyes follow
     * it, and from one frame to the next their height never jumps. */
    const eyes_state_t states[2] = {EYES_SPEAKING, EYES_HEARING};
    for (int s = 0; s < 2; s++) {
        start(&s_eyes, 70, (options_t){0});
        eyes_set_state(&s_eyes, states[s]);
        advance(&s_eyes, 1.5f);
        wait_for_open_eyes(&s_eyes);
        float previous = left_height(&s_eyes);
        float biggest_step = 0.0f;
        float lowest = previous;
        float highest = previous;
        for (int i = 0; i < 90; i++) {
            const float level = (i / 6) % 2 == 0 ? 1.0f : 0.0f;
            const eyes_inputs_t inputs = {.mic_level = level, .voice_level = level};
            eyes_feed(&s_eyes, &inputs);
            frame(&s_eyes, FRAME_US);
            if (status(&s_eyes).blinking[EYES_LEFT]) {
                previous = left_height(&s_eyes);
                continue; /* a blink flattens the eye on purpose */
            }
            const float height = left_height(&s_eyes);
            biggest_step = fmaxf(biggest_step, fabsf(height - previous));
            lowest = fminf(lowest, height);
            highest = fmaxf(highest, height);
            previous = height;
        }
        CHECK(highest - lowest > 1.5f); /* the voice is seen */
        CHECK(biggest_step < 2.2f);     /* three percent of the eye, at most, in a frame */
    }
}

static void a_loud_moment_of_speech_lifts_the_eyes(void)
{
    start(&s_eyes, 71, (options_t){0});
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    eyes_inputs_t voice = {.voice_level = 0.3f};
    eyes_feed(&s_eyes, &voice);
    advance(&s_eyes, 2.5f);
    wait_for_open_eyes(&s_eyes);
    voice.voice_level = 1.0f;
    eyes_feed(&s_eyes, &voice);
    float peak = 0.0f;
    for (int i = 0; i < 30; i++) {
        frame(&s_eyes, FRAME_US);
        peak = fmaxf(peak, left_height(&s_eyes));
    }
    /* Still as loud a second later, the eyes have come back down from the lift. */
    advance(&s_eyes, 1.0f);
    wait_for_open_eyes(&s_eyes);
    CHECK(peak > left_height(&s_eyes) * 1.02f);
}

static void the_smile_follows_the_words(void)
{
    start(&s_eyes, 72, (options_t){0});
    start(&s_other, 72, (options_t){0});
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    eyes_set_state(&s_other, EYES_SPEAKING);
    const eyes_inputs_t loud = {.voice_level = 1.0f};
    eyes_feed(&s_eyes, &loud);
    advance(&s_eyes, 1.5f);
    advance(&s_other, 1.5f);
    CHECK(eyes_pose(&s_eyes)->eye[EYES_LEFT].lid_bottom >
          eyes_pose(&s_other)->eye[EYES_LEFT].lid_bottom + 0.04f);
}

/* --- The phases the owner asked to see alive (17/12) ---------------------------------------- */

/* While it speaks, the face is turned to the person: the gaze holds near them, it never wanders
 * off (the owner's rule for every speaking face: it speaks to someone). */
static void a_speaking_face_looks_at_the_person(void)
{
    start(&s_eyes, 75, (options_t){0});
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    float farthest_x = 0.0f;
    float farthest_y = 0.0f;
    float spread_x = 0.0f;
    const int frames = 60 * 60;
    for (int i = 0; i < 60 + frames; i++) {
        const eyes_inputs_t voice = {.voice_level = talker_level(i)};
        eyes_feed(&s_eyes, &voice);
        frame(&s_eyes, FRAME_US);
        if (i < 60) {
            continue; /* the first second: the gaze arrives from where it was */
        }
        const eyes_status_t now = status(&s_eyes);
        farthest_x = fmaxf(farthest_x, fabsf(now.look_x));
        farthest_y = fmaxf(farthest_y, fabsf(now.look_y));
        spread_x += now.look_x * now.look_x / (float)frames;
    }
    /* A minute of speech: the gaze never far, and on average close (the first face's speech
     * wandered a third of the range: 0.09 of it on average). */
    CHECK(farthest_x < 0.18f && farthest_y < 0.14f);
    CHECK(sqrtf(spread_x) < 0.06f);
}

/* A voice lifts the whole face, syllable by syllable, as a head moves while it speaks: the eyes
 * rise with its loudness and come down in its pauses. */
static void speaking_lifts_the_face_with_the_voice(void)
{
    start(&s_eyes, 79, (options_t){0});
    start(&s_other, 79, (options_t){0});
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    eyes_set_state(&s_other, EYES_SPEAKING);
    /* A steady voice, not loud enough for an accent (which has its own test). */
    const float level = 0.9f * EYES_EMPHASIS_LEVEL;
    const eyes_inputs_t steady = {.voice_level = level};
    eyes_feed(&s_eyes, &steady);
    advance(&s_eyes, 1.5f);
    advance(&s_other, 1.5f);
    const float lifted =
        eyes_pose(&s_other)->eye[EYES_LEFT].cy - eyes_pose(&s_eyes)->eye[EYES_LEFT].cy;
    CHECK(lifted > 0.7f * level * EYES_SPEAK_BOB_PX && lifted < 1.3f * level * EYES_SPEAK_BOB_PX);
}

/* An accent of the voice beats the face: it jumps up as a head beats the stress of a phrase, then
 * comes back to where the voice holds it. Compared with a twin that hears no accent. */
static void an_accent_of_the_voice_beats_the_face(void)
{
    start(&s_eyes, 83, (options_t){0});
    start(&s_other, 83, (options_t){0});
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    eyes_set_state(&s_other, EYES_SPEAKING);
    eyes_inputs_t voice = {.voice_level = 0.3f};
    eyes_feed(&s_eyes, &voice);
    eyes_feed(&s_other, &voice);
    advance(&s_eyes, 2.0f);
    advance(&s_other, 2.0f);
    float beat = 0.0f;
    for (int i = 0; i < 24; i++) { /* 0.4 s, the accent the first quarter of a second */
        voice.voice_level = i < 15 ? 1.0f : 0.3f;
        eyes_feed(&s_eyes, &voice);
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        const float above = eyes_pose(&s_other)->eye[EYES_LEFT].cy -
                            eyes_pose(&s_eyes)->eye[EYES_LEFT].cy -
                            EYES_SPEAK_BOB_PX * (s_eyes.voice_envelope - s_other.voice_envelope);
        beat = fmaxf(beat, above);
    }
    CHECK(beat > 0.7f * EYES_SPEAK_BEAT_PX);
    /* A second later, the face is back where the voice holds it. */
    advance(&s_eyes, 1.0f);
    advance(&s_other, 1.0f);
    const float after = eyes_pose(&s_other)->eye[EYES_LEFT].cy -
                        eyes_pose(&s_eyes)->eye[EYES_LEFT].cy -
                        EYES_SPEAK_BOB_PX * (s_eyes.voice_envelope - s_other.voice_envelope);
    CHECK(fabsf(after) < 0.15f * EYES_SPEAK_BEAT_PX);
}

/* A speaker blinks where its phrases end: most pauses after a phrase hold a blink. */
static void a_speaker_blinks_at_the_end_of_its_phrases(void)
{
    start(&s_eyes, 80, (options_t){0});
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    const int phrase = 120; /* two seconds of words, then 0.8 s of silence */
    const int pause = 48;
    int pauses_with_a_blink = 0;
    int pauses = 0;
    bool was_blinking = false;
    for (int round = 0; round < 10; round++) {
        bool blinked = false;
        for (int i = 0; i < phrase + pause; i++) {
            const bool speaking = i < phrase;
            const float level = speaking ? 0.35f + 0.6f * talker_level(i) : 0.0f;
            const eyes_inputs_t voice = {.voice_level = level};
            eyes_feed(&s_eyes, &voice);
            frame(&s_eyes, FRAME_US);
            const bool blinking = status(&s_eyes).blinking[EYES_LEFT];
            if (!speaking && blinking && !was_blinking) {
                blinked = true;
            }
            was_blinking = blinking;
        }
        if (round > 0) { /* the first phrase starts the face */
            pauses++;
            pauses_with_a_blink += blinked ? 1 : 0;
        }
    }
    CHECK(pauses_with_a_blink * 10 >= pauses * 7);
}

/* Waiting for the session (« Patiente un peu… »): the gaze looks up to one side, then the other,
 * with a hop of impatience each time, then comes back to the person. */
static void waiting_looks_around_and_hops(void)
{
    start(&s_eyes, 81, (options_t){0});
    eyes_set_state(&s_eyes, EYES_CONNECTING);
    float leftmost = 0.0f;
    float rightmost = 0.0f;
    float highest = 0.0f;
    float hop = 0.0f;
    for (int i = 0; i < 8 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        leftmost = fminf(leftmost, now.look_x);
        rightmost = fmaxf(rightmost, now.look_x);
        highest = fminf(highest, now.look_y);
        hop = fminf(hop, s_eyes.offset_y.value);
    }
    CHECK(leftmost < -0.4f && rightmost > 0.4f); /* one side, then the other */
    CHECK(highest < -0.25f);                     /* up, as one waiting does */
    CHECK(hop < -8.0f);                          /* hops, seen */
}

/* Starting (« Initialisation… »): drowsy eyes that look slowly to one side, then the other,
 * blink, then wake up to the person; again, until the start is over. */
static void starting_wakes_up_and_looks_around(void)
{
    start(&s_eyes, 82, (options_t){0});
    eyes_set_state(&s_eyes, EYES_STARTING);
    float leftmost = 0.0f;
    float rightmost = 0.0f;
    bool drowsy = false;
    bool awake = false;
    for (int i = 0; i < 10 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        leftmost = fminf(leftmost, now.look_x);
        rightmost = fmaxf(rightmost, now.look_x);
        drowsy = drowsy || now.expression == EYES_EXPR_SLEEPY;
        awake = awake || now.expression == EYES_EXPR_ATTENTIVE;
    }
    CHECK(leftmost < -0.4f && rightmost > 0.4f);
    CHECK(drowsy && awake);
    CHECK(status(&s_eyes).state == EYES_STARTING);
}

static void a_listening_face_nods_while_the_person_speaks(void)
{
    start(&s_eyes, 73, (options_t){0});
    start(&s_other, 73, (options_t){0});
    eyes_set_state(&s_eyes, EYES_HEARING);
    eyes_set_state(&s_other, EYES_HEARING);
    const eyes_inputs_t speaking = {.mic_level = 0.8f};
    eyes_feed(&s_eyes, &speaking);
    int nods = 0; /* a nod, or another way to show it follows (their own test) */
    int nods_in_silence = 0;
    int faces_lost = 0;
    int previous = EYES_SCENE_NONE;
    for (int i = 0; i < 20 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        const int scene = status(&s_eyes).reaction_scene;
        nods += scene != EYES_SCENE_NONE && previous == EYES_SCENE_NONE ? 1 : 0;
        previous = scene;
        /* The nod is laid over the listening face: it does not replace it. */
        faces_lost += status(&s_eyes).expression != EYES_EXPR_LISTENING ? 1 : 0;
        nods_in_silence += status(&s_other).reaction_scene != EYES_SCENE_NONE ? 1 : 0;
    }
    CHECK(nods >= 3 && nods <= 10);
    CHECK(faces_lost == 0);
    CHECK(nods_in_silence == 0);
}

static void the_lids_follow_the_gaze(void)
{
    start(&s_eyes, 74, (options_t){0});
    /* Heights compared seconds apart: the breath, which has its own tests, is held. */
    eyes_tunables(&s_eyes)->breath_scale = 0.0f;
    eyes_inputs_t finger = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &finger);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    const eyes_shape_t *eye = &eyes_pose(&s_eyes)->eye[EYES_LEFT];
    const float ahead_height = eye->hh;
    CHECK(eye->lid_top < 0.02f);
    /* Looking down, the upper lids come down with the gaze. */
    finger.finger_y = 448.0f;
    eyes_feed(&s_eyes, &finger);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    CHECK(eye->lid_top > 0.12f);
    /* Looking up, the eyes open taller. */
    finger.finger_y = 0.0f;
    eyes_feed(&s_eyes, &finger);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    CHECK(eye->lid_top < 0.02f);
    CHECK(eye->hh > ahead_height * 1.03f);
}

static void the_two_eyes_are_never_quite_in_step(void)
{
    start(&s_eyes, 75, (options_t){0});
    const eyes_inputs_t ahead = {.finger_down = true, .finger_x = 184.0f, .finger_y = EYES_Y};
    eyes_feed(&s_eyes, &ahead);
    advance(&s_eyes, 1.5f);
    wait_for_open_eyes(&s_eyes);
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    CHECK_NEAR(pose->eye[EYES_LEFT].hh, pose->eye[EYES_RIGHT].hh, 0.3f);
    /* A change of face: the second eye arrives a moment after the first. */
    eyes_play_scene(&s_eyes, EYES_SCENE_SURPRISED);
    float apart = 0.0f;
    for (int i = 0; i < 30; i++) {
        frame(&s_eyes, FRAME_US);
        apart = fmaxf(apart, fabsf(pose->eye[EYES_LEFT].hh - pose->eye[EYES_RIGHT].hh));
    }
    printf("     in a change of face, one eye is up to %.1f px ahead of the other\n",
           (double)apart);
    CHECK(apart > 0.5f && apart < 4.0f);
    advance(&s_eyes, 4.0f);
    wait_for_open_eyes(&s_eyes);
    CHECK_NEAR(pose->eye[EYES_LEFT].hh, pose->eye[EYES_RIGHT].hh, 0.3f);
}

/* What a state looks like over a few seconds, in the terms a person tells faces apart by. */
typedef struct {
    float width;      /* mean half width of the two eyes, pixels */
    float height;     /* mean half height */
    float lid_top;    /* mean closure of the upper lids */
    float lid_bottom; /* mean rise of the lower lids */
    float look_x;     /* where the gaze is on average */
    float look_y;
    float roam_x;     /* how far it travels around that */
    float roam_y;
    float uneven;     /* mean difference of height between the two eyes, pixels */
    float pulse;      /* how fast the eyes change size, blinks aside: pixels a second */
    float bounce;     /* how fast the face moves up and down, the gaze aside: pixels a second */
} face_t;

static face_t observe(eyes_state_t state)
{
    start(&s_eyes, 76, (options_t){0});
    eyes_set_state(&s_eyes, state);
    const int settle = 2 * 60;
    const int frames = 9 * 60;
    face_t face = {0};
    float sum_xx = 0.0f;
    float sum_yy = 0.0f;
    float size_before = -1.0f; /* the size of the frame before, when no eye blinked in it */
    float resized = 0.0f;
    int resized_frames = 0;
    float height_before = 0.0f; /* where the face was the frame before, the gaze aside */
    float moved = 0.0f;
    for (int i = 0; i < settle + frames; i++) {
        const float level = talker_level(i);
        const eyes_inputs_t inputs = {.mic_level = level, .voice_level = level, .gravity_y = 1.0f};
        eyes_feed(&s_eyes, &inputs);
        frame(&s_eyes, FRAME_US);
        if (i < settle) {
            continue;
        }
        const eyes_pose_t *pose = eyes_pose(&s_eyes);
        const eyes_status_t now = status(&s_eyes);
        const float size = 0.5f * (pose->eye[EYES_LEFT].hh + pose->eye[EYES_RIGHT].hh);
        const bool blinking = now.blinking[EYES_LEFT] || now.blinking[EYES_RIGHT];
        if (!blinking && size_before >= 0.0f) {
            resized += fabsf(size - size_before);
            resized_frames++;
        }
        size_before = blinking ? -1.0f : size;
        const float height = 0.5f * (pose->eye[EYES_LEFT].cy + pose->eye[EYES_RIGHT].cy) -
                             now.look_y * EYES_GAZE_RANGE_Y_PX;
        moved += i > settle ? fabsf(height - height_before) : 0.0f;
        height_before = height;
        face.width += 0.5f * (pose->eye[EYES_LEFT].hw + pose->eye[EYES_RIGHT].hw);
        face.height += 0.5f * (pose->eye[EYES_LEFT].hh + pose->eye[EYES_RIGHT].hh);
        face.lid_top += 0.5f * (pose->eye[EYES_LEFT].lid_top + pose->eye[EYES_RIGHT].lid_top);
        face.lid_bottom +=
            0.5f * (pose->eye[EYES_LEFT].lid_bottom + pose->eye[EYES_RIGHT].lid_bottom);
        face.look_x += now.look_x;
        face.look_y += now.look_y;
        sum_xx += now.look_x * now.look_x;
        sum_yy += now.look_y * now.look_y;
        face.uneven += fabsf(pose->eye[EYES_LEFT].hh - pose->eye[EYES_RIGHT].hh);
    }
    const float n = (float)frames;
    face.width /= n;
    face.height /= n;
    face.lid_top /= n;
    face.lid_bottom /= n;
    face.look_x /= n;
    face.look_y /= n;
    face.uneven /= n;
    face.roam_x = sqrtf(fmaxf(sum_xx / n - face.look_x * face.look_x, 0.0f));
    face.roam_y = sqrtf(fmaxf(sum_yy / n - face.look_y * face.look_y, 0.0f));
    face.pulse = resized_frames > 0 ? resized / (float)resized_frames * 60.0f : 0.0f;
    face.bounce = moved / (n - 1.0f) * 60.0f;
    return face;
}

/* How far apart two faces are: 1 is the least a person tells apart on a small screen. */
static float apart(const face_t *a, const face_t *b)
{
    const float differences[] = {
        fabsf(a->width - b->width) / (0.08f * EYES_HALF_WIDTH_PX),   /* 8 % of the width */
        fabsf(a->height - b->height) / (0.08f * EYES_HALF_HEIGHT_PX), /* 8 % of the height */
        fabsf(a->lid_top - b->lid_top) / 0.12f,
        fabsf(a->lid_bottom - b->lid_bottom) / 0.10f,
        fabsf(a->look_x - b->look_x) / 0.25f,
        fabsf(a->look_y - b->look_y) / 0.25f,
        fabsf(a->roam_x - b->roam_x) / 0.20f,
        fabsf(a->roam_y - b->roam_y) / 0.20f,
        fabsf(a->uneven - b->uneven) / 6.0f,
        /* Three times what a breath moves the eyes: the least a pulse reads as more than
         * breathing (a voice that animates the eyes is seen first by its rhythm). */
        fabsf(a->pulse - b->pulse) / 10.0f,
        fabsf(a->bounce - b->bounce) / 10.0f, /* the same, for a face that bobs or hops */
    };
    float most = 0.0f;
    for (unsigned i = 0; i < sizeof(differences) / sizeof(differences[0]); i++) {
        most = fmaxf(most, differences[i]);
    }
    return most;
}

static void every_conversation_state_has_a_face_of_its_own(void)
{
    static face_t faces[EYES_STATE_COUNT];
    for (int state = 0; state < EYES_STATE_COUNT; state++) {
        faces[state] = observe((eyes_state_t)state);
    }
    float closest = 1000.0f;
    int closest_a = 0;
    int closest_b = 0;
    int alike = 0;
    for (int a = 0; a < EYES_STATE_COUNT; a++) {
        for (int b = a + 1; b < EYES_STATE_COUNT; b++) {
            const float distance = apart(&faces[a], &faces[b]);
            if (distance < closest) {
                closest = distance;
                closest_a = a;
                closest_b = b;
            }
            /* Twice the least a person tells apart: on this screen a face must be seen as other
             * at a glance (the owner, 17/12: every animation distinct, no subtlety). */
            alike += distance < 2.0f ? 1 : 0;
        }
    }
    printf("     the two closest states are %d and %d, %.2f apart (1 is the least told apart, 2 "
           "asked)\n",
           closest_a, closest_b, (double)closest);
    CHECK(alike == 0);
}

static void searching_is_looks_that_are_held_not_a_jitter(void)
{
    start(&s_eyes, 77, (options_t){0});
    eyes_set_state(&s_eyes, EYES_LOOKUP_EXPLORING);
    advance(&s_eyes, 0.5f);
    float leftmost = 0.0f;
    float rightmost = 0.0f;
    float lowest = 0.0f;
    int held = 0;
    float previous_x = status(&s_eyes).look_x;
    float previous_y = status(&s_eyes).look_y;
    const int frames = 10 * 60;
    for (int i = 0; i < frames; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        leftmost = fminf(leftmost, now.look_x);
        rightmost = fmaxf(rightmost, now.look_x);
        lowest = fmaxf(lowest, now.look_y);
        held += fabsf(now.look_x - previous_x) < 0.004f && fabsf(now.look_y - previous_y) < 0.004f
                    ? 1
                    : 0;
        previous_x = now.look_x;
        previous_y = now.look_y;
    }
    printf("     searching, the gaze rests %d %% of the time\n", held * 100 / frames);
    /* It looks far to both sides and down... */
    CHECK(leftmost < -0.6f && rightmost > 0.6f && lowest > 0.3f);
    /* ... and most of the time the gaze rests on what it looks at. */
    CHECK(held * 100 > frames * 55);
}

static void computing_is_a_gaze_held_up_that_steps_along_a_line(void)
{
    start(&s_eyes, 78, (options_t){0});
    eyes_set_state(&s_eyes, EYES_LOOKUP_CALCULATING);
    advance(&s_eyes, 0.6f);
    int up = 0;
    int steps = 0;
    bool moving = false;
    float previous_x = status(&s_eyes).look_x;
    float leftmost = 0.0f;
    float rightmost = 0.0f;
    const int frames = 10 * 60;
    for (int i = 0; i < frames; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        up += now.look_y < -0.3f ? 1 : 0;
        leftmost = fminf(leftmost, now.look_x);
        rightmost = fmaxf(rightmost, now.look_x);
        const bool moves = fabsf(now.look_x - previous_x) > 0.006f;
        steps += moves && !moving ? 1 : 0;
        moving = moves;
        previous_x = now.look_x;
    }
    printf("     computing, the gaze takes %d steps in ten seconds\n", steps);
    CHECK(up * 100 > frames * 90);                     /* the eyes stay up */
    CHECK(leftmost > -0.5f && rightmost < 0.5f);       /* on a short line */
    CHECK(leftmost < -0.2f && rightmost > 0.2f);
    CHECK(steps >= 18 && steps <= 34);                 /* two to three steps a second */
}

/* How far below its place the face is, the gaze aside: what a nod moves, in pixels. */
static float dipped(const eyes_t *eyes)
{
    const eyes_pose_t *pose = eyes_pose(eyes);
    return 0.5f * (pose->eye[EYES_LEFT].cy + pose->eye[EYES_RIGHT].cy) -
           status(eyes).look_y * EYES_GAZE_RANGE_Y_PX - EYES_Y;
}

/* How far to the right of its place it is, the gaze aside: what a shake or a tilt moves. */
static float aside_px(const eyes_t *eyes)
{
    const eyes_pose_t *pose = eyes_pose(eyes);
    return 0.5f * (pose->eye[EYES_LEFT].cx + pose->eye[EYES_RIGHT].cx) -
           status(eyes).look_x * EYES_GAZE_RANGE_X_PX - 0.5f * (float)SCREEN_W;
}

static void putting_in_order_is_three_places_in_a_row_each_with_a_nod(void)
{
    start(&s_eyes, 81, (options_t){0});
    eyes_set_state(&s_eyes, EYES_LOOKUP_ORGANIZING);
    advance(&s_eyes, 0.5f);
    int down = 0;
    int on_the_left = 0;
    int in_the_middle = 0;
    int on_the_right = 0;
    int nods = 0;
    bool nodding = false;
    const int frames = 11 * 60; /* three rounds */
    for (int i = 0; i < frames; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        down += now.look_y > 0.2f ? 1 : 0;
        on_the_left += now.look_x < -0.6f ? 1 : 0;
        in_the_middle += fabsf(now.look_x) < 0.1f ? 1 : 0;
        on_the_right += now.look_x > 0.6f ? 1 : 0;
        const bool dips = dipped(&s_eyes) > 7.0f;
        nods += dips && !nodding ? 1 : 0;
        nodding = dips;
    }
    printf("     putting in order: %d nods in eleven seconds\n", nods);
    CHECK(down * 100 > frames * 70); /* eyes on the table, but for a look at the row */
    /* Each of the three places is looked at for a good while. */
    CHECK(on_the_left * 100 > frames * 15 && on_the_right * 100 > frames * 15);
    CHECK(in_the_middle * 100 > frames * 15);
    CHECK(nods >= 8 && nods <= 10); /* one for each thing put down */
}

static void writing_to_someone_is_a_face_turned_aside_that_looks_back(void)
{
    start(&s_eyes, 82, (options_t){0});
    eyes_set_state(&s_eyes, EYES_LOOKUP_COMMUNICATING);
    advance(&s_eyes, 0.5f);
    int aside = 0;
    int at_the_person = 0;
    float other_side = 0.0f;
    int nods = 0;
    bool nodding = false;
    const int frames = 12 * 60; /* three rounds */
    for (int i = 0; i < frames; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        aside += now.look_x > 0.6f ? 1 : 0;
        at_the_person += fabsf(now.look_x) < 0.15f && fabsf(now.look_y) < 0.15f ? 1 : 0;
        other_side = fminf(other_side, now.look_x);
        const bool dips = dipped(&s_eyes) > 7.0f;
        nods += dips && !nodding ? 1 : 0;
        nodding = dips;
    }
    CHECK(aside * 100 > frames * 65);        /* turned to the one it writes to */
    CHECK(at_the_person * 100 > frames * 8); /* and back to the person, every round */
    CHECK(at_the_person * 100 < frames * 25);
    CHECK(other_side > -0.1f);               /* one side: someone is there */
    CHECK(nods >= 8 && nods <= 11);          /* it nods along as it speaks to them */
}

static void making_is_eyes_up_and_wide_that_rise_then_a_hop_of_delight(void)
{
    start(&s_eyes, 83, (options_t){0});
    eyes_set_state(&s_eyes, EYES_LOOKUP_CREATING);
    advance(&s_eyes, 0.5f);
    int up = 0;
    int wide = 0;
    int squinting = 0;
    int rising = 0;
    int hops = 0;
    bool hopping = false;
    float highest = 0.0f;
    float aside = 0.0f;
    const int frames = 11 * 60; /* four rounds */
    for (int i = 0; i < frames; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        const bool blinking = now.blinking[EYES_LEFT] || now.blinking[EYES_RIGHT];
        const float tall = left_height(&s_eyes) / EYES_HALF_HEIGHT_PX; /* 1: an eye at rest */
        up += now.look_y < -0.25f ? 1 : 0;
        wide += !blinking && tall > 1.2f ? 1 : 0;
        squinting += !blinking && tall < 0.8f ? 1 : 0;
        /* On its way up, at neither end of it. */
        rising += now.look_y < -0.58f && now.look_y > -0.72f ? 1 : 0;
        highest = fminf(highest, now.look_y);
        aside = fmaxf(aside, fabsf(now.look_x));
        const bool off_the_ground = dipped(&s_eyes) < -14.0f;
        hops += off_the_ground && !hopping ? 1 : 0;
        hopping = off_the_ground;
    }
    printf("     making: eyes wide %d %% of the time, on their way up %d %%, squinting %d %%\n",
           wide * 100 / frames, rising * 100 / frames, squinting * 100 / frames);
    CHECK(up * 100 > frames * 90);       /* on what is not there yet */
    CHECK(wide * 100 > frames * 40);     /* picturing it, eyes wide */
    CHECK(highest < -0.7f);
    /* They follow it up as it takes shape: a look of the ordinary kind would be through that
     * middle in three frames of a round (2 %). */
    CHECK(rising * 100 > frames * 5);
    CHECK(aside < 0.1f);                 /* straight up: a look up to a side is a thought */
    CHECK(squinting * 100 > frames * 8); /* the delight of an idea */
    CHECK(squinting * 100 < frames * 30);
    CHECK(hops >= 3 && hops <= 5);       /* and its hop, once a round */
}

/* What a beat of the conversation does to a face in a state, beside a twin that is given none. */
typedef struct {
    float up;        /* the furthest the face went above its twin's, pixels; below; to each side */
    float down;
    float left;
    float right;
    bool blink;      /* it blinked as the beat began, and its twin did not */
    int other_faces; /* frames on which its face was not its twin's */
    int lasted;      /* frames the beat lasted */
} beat_t;

static beat_t play_beat(eyes_state_t state, eyes_scene_id_t scene)
{
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        start(faces[i], 84, (options_t){0});
        eyes_set_state(faces[i], state);
        advance(faces[i], 2.5f);
    }
    /* A moment with open eyes on both, and none about to close. */
    for (int waited = 0; waited < 600; waited++) {
        const eyes_status_t now = status(&s_eyes);
        if (!now.blinking[EYES_LEFT] && !now.blinking[EYES_RIGHT] &&
            opening(&s_eyes, EYES_LEFT) > 60.0f) {
            break;
        }
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
    }
    eyes_play_scene(&s_eyes, scene);
    beat_t beat = {0};
    for (int i = 0; i < 90; i++) {
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        const eyes_status_t twin = status(&s_other);
        const float y = dipped(&s_eyes) - dipped(&s_other);
        const float x = aside_px(&s_eyes) - aside_px(&s_other);
        beat.up = fmaxf(beat.up, -y);
        beat.down = fmaxf(beat.down, y);
        beat.left = fmaxf(beat.left, -x);
        beat.right = fmaxf(beat.right, x);
        beat.blink = beat.blink || (i < 12 && now.blinking[EYES_LEFT] && now.blinking[EYES_RIGHT] &&
                                    !twin.blinking[EYES_LEFT]);
        beat.other_faces += now.expression != twin.expression ? 1 : 0;
        beat.lasted += now.reaction_scene == (int)scene ? 1 : 0;
    }
    return beat;
}

static void the_beats_of_a_conversation_are_played_over_the_face_of_the_state(void)
{
    /* A lookup that came back done (a little hop), prepared and awaiting a word (a nod), failed
     * (a shake of the head); a blink alone; while listening, a nod or the head tilted to a side.
     * Each is a motion over the face of the state, which stays the state's: a conversation is
     * read on that face, and nothing here wears the face of an error. */
    const eyes_state_t states[] = {EYES_ATTENTIVE, EYES_HEARING, EYES_THINKING, EYES_SPEAKING};
    for (unsigned s = 0; s < sizeof(states) / sizeof(states[0]); s++) {
        const beat_t done = play_beat(states[s], EYES_SCENE_LOOKUP_DONE);
        CHECK(done.other_faces == 0 && done.lasted > 20 && done.lasted < 45);
        CHECK(done.up > 17.0f && done.blink);               /* off the ground */
        CHECK(done.left < 3.0f && done.right < 3.0f);

        const beat_t ready = play_beat(states[s], EYES_SCENE_LOOKUP_READY);
        CHECK(ready.other_faces == 0 && ready.lasted > 20 && ready.lasted < 45);
        CHECK(ready.down > 9.0f && ready.up < 16.0f && !ready.blink); /* a nod, no hop */
        CHECK(ready.left < 3.0f && ready.right < 3.0f);

        const beat_t failed = play_beat(states[s], EYES_SCENE_LOOKUP_FAILED);
        CHECK(failed.other_faces == 0 && failed.lasted > 20 && failed.lasted < 45);
        CHECK(failed.left > 9.0f && failed.right > 9.0f && !failed.blink); /* « no » */
        CHECK(failed.up < 4.0f && failed.down < 4.0f);

        const beat_t blink = play_beat(states[s], EYES_SCENE_BLINK);
        CHECK(blink.other_faces == 0 && blink.blink);
        CHECK(blink.up < 4.0f && blink.down < 4.0f && blink.left < 3.0f && blink.right < 3.0f);

        const beat_t tilt = play_beat(states[s], EYES_SCENE_LISTEN_TILT);
        CHECK(tilt.other_faces == 0 && tilt.lasted > 30 && tilt.lasted < 45);
        CHECK(tilt.right > 8.0f && tilt.left < 3.0f && !tilt.blink); /* to one side, and back */
        CHECK(tilt.up < 4.0f && tilt.down < 4.0f);
    }
}

static void a_mark_goes_on_over_the_face_of_the_state_that_follows(void)
{
    /* A lookup comes back: its mark starts, and a tenth of a second later the state changes (the
     * eyes think, or LIA speaks). The mark is not cut short: the hop is played to its end, over
     * the new state's face. Only an offer of the turn ends with the state (its own test). */
    const eyes_state_t next[] = {EYES_THINKING, EYES_SPEAKING, EYES_ATTENTIVE};
    for (unsigned n = 0; n < sizeof(next) / sizeof(next[0]); n++) {
        start(&s_eyes, 88, (options_t){0});
        eyes_set_state(&s_eyes, EYES_LOOKUP_READING);
        advance(&s_eyes, 2.0f);
        eyes_play_scene(&s_eyes, EYES_SCENE_LOOKUP_DONE);
        advance(&s_eyes, 0.1f);
        const float before = dipped(&s_eyes);
        eyes_set_state(&s_eyes, next[n]);
        int played = 0;
        float highest = 0.0f;
        for (int i = 0; i < 40; i++) {
            frame(&s_eyes, FRAME_US);
            played += status(&s_eyes).reaction_scene == EYES_SCENE_LOOKUP_DONE ? 1 : 0;
            highest = fmaxf(highest, before - dipped(&s_eyes));
        }
        CHECK(played > 18);     /* the rest of its half second */
        CHECK(highest > 12.0f); /* off the ground */
        CHECK(status(&s_eyes).state == next[n]);
        CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
    }
}

static void handing_the_turn_over_is_the_listening_face_a_moment_early(void)
{
    /* « Over to you »: a blink, then the eyes lean in (bigger, further apart, the cheeks up) as
     * they will while the person speaks, for most of a second; then attentive again. Should the
     * person speak meanwhile, the face is already the one that hears. */
    start(&s_eyes, 85, (options_t){0});
    eyes_set_state(&s_eyes, EYES_ATTENTIVE);
    advance(&s_eyes, 2.5f);
    for (int waited = 0; waited < 600 && status(&s_eyes).blinking[EYES_LEFT]; waited++) {
        frame(&s_eyes, FRAME_US);
    }
    const eyes_pose_t *pose = eyes_pose(&s_eyes);
    const float cheeks_before = pose->eye[EYES_LEFT].lid_bottom;
    const float apart_before = pose->eye[EYES_RIGHT].cx - pose->eye[EYES_LEFT].cx;
    eyes_play_scene(&s_eyes, EYES_SCENE_HAND_OVER);
    int leaning = 0;
    bool blinked = false;
    float cheeks = 0.0f;
    float widest_apart = 0.0f;
    for (int i = 0; i < 120; i++) {
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        leaning += now.expression == EYES_EXPR_LISTENING ? 1 : 0;
        blinked = blinked || (i < 12 && now.blinking[EYES_LEFT] && now.blinking[EYES_RIGHT]);
        if (!now.blinking[EYES_LEFT]) {
            cheeks = fmaxf(cheeks, pose->eye[EYES_LEFT].lid_bottom);
            widest_apart = fmaxf(widest_apart, pose->eye[EYES_RIGHT].cx - pose->eye[EYES_LEFT].cx);
        }
    }
    printf("     over to you: the cheeks rise from %.2f to %.2f, the eyes part by %.1f px\n",
           (double)cheeks_before, (double)cheeks, (double)(widest_apart - apart_before));
    CHECK(blinked);
    CHECK(leaning > 30 && leaning < 60);
    CHECK(cheeks > cheeks_before + 0.2f); /* the eyes smile at the person */
    CHECK(widest_apart > apart_before + 0.5f);
    CHECK(status(&s_eyes).expression == EYES_EXPR_ATTENTIVE);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
    /* The person takes the turn while it is offered: hearing, the same face, nothing to undo;
     * and the offer ends there. The eyes open with the person's voice at once: beside a twin
     * that was offered the same turn and hears nobody, they are taller a fifth of a second on. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    for (int i = 0; i < 2; i++) {
        start(faces[i], 85, (options_t){0});
        eyes_set_state(faces[i], EYES_ATTENTIVE);
        advance(faces[i], 2.5f);
        eyes_play_scene(faces[i], EYES_SCENE_HAND_OVER);
        advance(faces[i], 0.3f);
        eyes_set_state(faces[i], EYES_HEARING);
        CHECK(status(faces[i]).reaction_scene == EYES_SCENE_NONE);
    }
    const eyes_inputs_t speaking = {.mic_level = 0.8f, .gravity_y = 1.0f};
    eyes_feed(&s_eyes, &speaking);
    int other = 0;
    for (int i = 0; i < 60; i++) {
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        other += status(&s_eyes).expression != EYES_EXPR_LISTENING ? 1 : 0;
        if (i == 12) {
            CHECK(left_height(&s_eyes) > left_height(&s_other) + 3.0f);
        }
    }
    CHECK(other == 0);
}

static void listening_is_shown_in_more_than_one_way_and_never_twice_the_same(void)
{
    /* While the person speaks the eyes follow: a nod, a blink, the head tilted; drawn so that
     * no two in a row are the same, and all over the listening face. */
    start(&s_eyes, 86, (options_t){0});
    eyes_set_state(&s_eyes, EYES_HEARING);
    int beats[EYES_SCENE_COUNT] = {0};
    int total = 0;
    int twice = 0;
    int other_faces = 0;
    int last = EYES_SCENE_NONE;
    int before = EYES_SCENE_NONE;
    for (int i = 0; i < 180 * 60; i++) {
        const float level = talker_level(i);
        const eyes_inputs_t inputs = {.mic_level = level, .gravity_y = 1.0f};
        eyes_feed(&s_eyes, &inputs);
        frame(&s_eyes, FRAME_US);
        const eyes_status_t now = status(&s_eyes);
        other_faces += i > 120 && now.expression != EYES_EXPR_LISTENING ? 1 : 0;
        if (now.reaction_scene != EYES_SCENE_NONE && now.reaction_scene != before) {
            beats[now.reaction_scene]++;
            total++;
            twice += now.reaction_scene == last ? 1 : 0;
            last = now.reaction_scene;
        }
        before = now.reaction_scene;
    }
    printf("     three minutes of listening: %d nods, %d blinks, %d tilts of the head\n",
           beats[EYES_SCENE_LISTEN_NOD], beats[EYES_SCENE_BLINK], beats[EYES_SCENE_LISTEN_TILT]);
    CHECK(total >= 30);
    CHECK(beats[EYES_SCENE_LISTEN_NOD] + beats[EYES_SCENE_BLINK] +
              beats[EYES_SCENE_LISTEN_TILT] == total);
    CHECK(beats[EYES_SCENE_LISTEN_NOD] >= 6 && beats[EYES_SCENE_BLINK] >= 6 &&
          beats[EYES_SCENE_LISTEN_TILT] >= 6);
    CHECK(twice == 0);
    CHECK(other_faces == 0);
}

/* How many frames of the second after a beat starts the display sends the listening face at,
 * by the rule of present.h (a change one can see, or one that has waited long enough): what the
 * beat costs to draw. EYES_SCENE_NONE: the same second with no beat. */
static int frames_sent_with(eyes_scene_id_t scene)
{
    start(&s_eyes, 87, (options_t){0});
    eyes_set_state(&s_eyes, EYES_HEARING);
    advance(&s_eyes, 2.5f);
    for (int waited = 0; waited < 600; waited++) {
        const eyes_status_t now = status(&s_eyes);
        if (!now.blinking[EYES_LEFT] && !now.blinking[EYES_RIGHT] &&
            opening(&s_eyes, EYES_LEFT) > 60.0f) {
            break;
        }
        frame(&s_eyes, FRAME_US);
    }
    eyes_play_scene(&s_eyes, scene); /* none: nothing is played */
    int sent = 0;
    float waited_ms = 0.0f;
    for (int i = 0; i < 60; i++) {
        eyes_update(&s_eyes, FRAME_US);
        waited_ms += (float)FRAME_US / 1000.0f;
        const float pending = eyes_pending_px(&s_eyes);
        if (pending >= DISPLAY_PRESENT_THRESHOLD_PX ||
            (pending > 0.0f && waited_ms >= (float)DISPLAY_PRESENT_HOLD_MAX_MS)) {
            eyes_presented(&s_eyes);
            waited_ms = 0.0f;
            sent++;
        }
    }
    return sent;
}

static void following_in_three_ways_costs_no_more_than_nodding_did(void)
{
    /* Listening is when frames are scarcest. A blink is sent at fewer frames than a nod, a tilt
     * of the head at about as many: drawn in turn, the three cost no more than the nods alone
     * that the face made before it had them. */
    const int quiet = frames_sent_with(EYES_SCENE_NONE);
    const int nod = frames_sent_with(EYES_SCENE_LISTEN_NOD);
    const int blink = frames_sent_with(EYES_SCENE_BLINK);
    const int tilt = frames_sent_with(EYES_SCENE_LISTEN_TILT);
    printf("     frames sent in a second of listening: %d quiet, %d with a nod, %d a blink, %d a "
           "tilt\n",
           quiet, nod, blink, tilt);
    CHECK(nod > quiet + 8 && blink > quiet + 4 && tilt > quiet + 8); /* each is seen */
    CHECK(blink < nod);
    CHECK(tilt <= nod + 6);
    CHECK(blink + tilt <= 2 * nod);
}

static void the_gaze_lingers_where_a_finger_was_then_goes_back(void)
{
    /* Eyes that snap away the instant a finger leaves were following a pointer. The finger
     * lifts: the gaze stays where it was for a moment, then goes back to its own looks. */
    eyes_t *faces[2] = {&s_eyes, &s_other};
    const eyes_inputs_t finger = {.finger_down = true, .finger_x = 20.0f, .finger_y = EYES_Y,
                                  .gravity_y = 1.0f};
    const eyes_inputs_t none = {.gravity_y = 1.0f};
    for (int i = 0; i < 2; i++) {
        start(faces[i], 89, (options_t){0});
        eyes_tunables(faces[i])->finger_linger_ms = i == 0 ? (float)EYES_FINGER_LINGER_MS : 0.0f;
        eyes_feed(faces[i], &finger);
        advance(faces[i], 1.0f);
    }
    const float there = status(&s_eyes).look_x;
    CHECK(there < -0.6f);
    eyes_feed(&s_eyes, &none);
    eyes_feed(&s_other, &none);
    const int lingering = EYES_FINGER_LINGER_MS * 60 / 1000;
    int stayed = 0;
    float twin_left = 0.0f; /* how far the gaze of a face that does not linger has gone by then */
    for (int i = 0; i < lingering - 2; i++) {
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        stayed += fabsf(status(&s_eyes).look_x - there) < 0.03f ? 1 : 0;
        twin_left = fmaxf(twin_left, fabsf(status(&s_other).look_x - there));
    }
    CHECK(stayed == lingering - 2);
    CHECK(twin_left > 0.25f);
    advance(&s_eyes, 1.2f);
    CHECK(fabsf(status(&s_eyes).look_x - there) > 0.25f); /* gone back to its own looks */
    /* A tap elsewhere meanwhile takes the gaze at once: nothing is owed to the finger. */
    start(&s_eyes, 90, (options_t){0});
    eyes_feed(&s_eyes, &finger);
    advance(&s_eyes, 1.0f);
    eyes_feed(&s_eyes, &none);
    frame(&s_eyes, FRAME_US);
    post(&s_eyes, EYES_EV_TAP, 350.0f, 30.0f);
    advance(&s_eyes, 0.25f);
    CHECK(status(&s_eyes).look_x > 0.3f);
    /* ... and once that look is over, the gaze does not go back to where the finger was: the
     * moment it had left to linger is not kept for later. */
    int waited = 0;
    while (status(&s_eyes).reaction_scene != EYES_SCENE_NONE && waited++ < 600) {
        frame(&s_eyes, FRAME_US);
    }
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
    float nearest = 10.0f;
    for (int i = 0; i < 30; i++) {
        frame(&s_eyes, FRAME_US);
        nearest = fminf(nearest, fabsf(status(&s_eyes).look_x - there));
    }
    CHECK(nearest > 0.25f);
    /* A setting out of all measure does not leave the gaze stuck there for ever. */
    start(&s_eyes, 91, (options_t){0});
    eyes_tunables(&s_eyes)->finger_linger_ms = 1.0e9f;
    eyes_feed(&s_eyes, &finger);
    advance(&s_eyes, 1.0f);
    eyes_feed(&s_eyes, &none);
    advance(&s_eyes, 4.0f);
    CHECK(fabsf(status(&s_eyes).look_x - there) > 0.25f);
}

static void every_state_is_of_a_conversation_or_is_not_knowingly(void)
{
    /* What a conversation changes (no mood on the face, no ornament, a touch that yields, a
     * breath held) holds for these states and for no other. Whoever adds a state says here
     * on which side it is: the tests of a conversation take their states from the engine. */
    static const bool converses[] = {
        [EYES_IDLE] = false,
        [EYES_CONNECTING] = true,
        [EYES_ATTENTIVE] = true,
        [EYES_HEARING] = true,
        [EYES_THINKING] = true,
        [EYES_LOOKUP_READING] = true,
        [EYES_LOOKUP_EXPLORING] = true,
        [EYES_LOOKUP_CALCULATING] = true,
        [EYES_LOOKUP_ORGANIZING] = true,
        [EYES_LOOKUP_COMMUNICATING] = true,
        [EYES_LOOKUP_CREATING] = true,
        [EYES_LOOKUP_GENERIC] = true,
        [EYES_SPEAKING] = true,
        [EYES_ENDING] = false,
        [EYES_ERROR] = false,
        [EYES_SLEEP] = false,
        [EYES_STARTING] = false,
    };
    _Static_assert(sizeof(converses) / sizeof(converses[0]) == EYES_STATE_COUNT,
                   "every state is said to be one or not");
    for (int state = 0; state < EYES_STATE_COUNT; state++) {
        CHECK(eyes_state_converses((eyes_state_t)state) == converses[state]);
    }
    CHECK(!eyes_state_converses(EYES_STATE_COUNT));
    CHECK(!eyes_state_converses((eyes_state_t)-1));
}

static void some_blinks_stop_short_of_closing(void)
{
    start(&s_eyes, 79, (options_t){0});
    int whole = 0;
    int partial = 0;
    int barely = 0;
    float least_open = 1000.0f;
    bool was_blinking = false;
    for (int i = 0; i < 600 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        const bool blinking = status(&s_eyes).blinking[EYES_LEFT];
        if (blinking) {
            least_open = fminf(least_open, opening(&s_eyes, EYES_LEFT));
        } else if (was_blinking) {
            whole += least_open < 10.0f ? 1 : 0;
            partial += least_open >= 10.0f ? 1 : 0;
            barely += least_open > 100.0f ? 1 : 0; /* a blink nobody would see */
            least_open = 1000.0f;
        }
        was_blinking = blinking;
    }
    CHECK(partial >= 5);
    CHECK(partial * 3 < whole);
    CHECK(barely == 0);
}

static eyes_frame_t s_fresh;

static void a_tool_can_soften_the_edges_while_the_face_runs(void)
{
    start(&s_eyes, 80, (options_t){0});
    advance(&s_eyes, 2.0f);
    eyes_render_band(&s_eyes, &k_screen, s_next, SCREEN_W);
    eyes_presented(&s_eyes);
    /* A microsecond later nothing has moved: only the softness changes, and both eyes are
     * redrawn with it. */
    eyes_tunables(&s_eyes)->edge_softness_px = 5.0f;
    eyes_update(&s_eyes, 1u);
    eyes_rect_t rects[EYES_MAX_FRAME_RECTS];
    CHECK(eyes_dirty_rects(&s_eyes, rects) == 2);
    CHECK_NEAR(eyes_pose(&s_eyes)->softness, 5.0f, 0.001f);
    eyes_render_band(&s_eyes, &k_screen, s_next, SCREEN_W);
    eyes_frame_build(eyes_pose(&s_eyes), &s_fresh);
    eyes_raster_band(&s_fresh, &k_screen, s_shown, SCREEN_W);
    CHECK(memcmp(s_next, s_shown, sizeof(s_shown)) == 0);
    eyes_presented(&s_eyes);
    /* A value that makes no sense is brought back to the nearest that does. */
    const float senseless[] = {-3.0f, 0.0f, 500.0f, NAN, INFINITY, -INFINITY};
    for (unsigned i = 0; i < sizeof(senseless) / sizeof(senseless[0]); i++) {
        eyes_tunables(&s_eyes)->edge_softness_px = senseless[i];
        eyes_tunables(&s_eyes)->fillet_px = senseless[i];
        CHECK(broken_frames(&s_eyes, 0.5f) == 0);
        const eyes_pose_t *pose = eyes_pose(&s_eyes);
        CHECK(pose->softness >= 1.0f && pose->softness <= 12.0f);
        CHECK(pose->eye[EYES_LEFT].fillet >= 0.0f && pose->eye[EYES_LEFT].fillet <= 32.0f);
        /* And the frame is still drawn: an eye of light, black around it. */
        eyes_render_band(&s_eyes, &k_screen, s_next, SCREEN_W);
        const eyes_shape_t *eye = &pose->eye[EYES_LEFT];
        CHECK(s_next[(int)eye->cy * SCREEN_W + (int)eye->cx] == 255);
        CHECK(s_next[4 * SCREEN_W + 4] == 0);
    }
}

/* --- Conversation states ------------------------------------------------------------------- */

static void a_conversation_state_stops_the_scenes_of_rest(void)
{
    start(&s_eyes, 35, (options_t){.scenes = true, .fast_scenes = true});
    int waited = 0;
    while (status(&s_eyes).rest_scene == EYES_SCENE_NONE && waited++ < 600) {
        frame(&s_eyes, FRAME_US);
    }
    eyes_set_state(&s_eyes, EYES_ATTENTIVE);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).rest_scene == EYES_SCENE_NONE);
    int scenes_seen = 0;
    for (int i = 0; i < 60 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        scenes_seen += status(&s_eyes).rest_scene != EYES_SCENE_NONE ? 1 : 0;
    }
    CHECK(scenes_seen == 0);
    CHECK(status(&s_eyes).expression == EYES_EXPR_ATTENTIVE);
}

static void every_state_shows_open_eyes_except_sleep(void)
{
    for (int state = 0; state < EYES_STATE_COUNT; state++) {
        start(&s_eyes, 40u + (uint32_t)state, (options_t){0});
        eyes_set_state(&s_eyes, (eyes_state_t)state);
        advance(&s_eyes, 3.0f);
        CHECK(status(&s_eyes).state == (eyes_state_t)state);
        if (state == EYES_SLEEP) {
            CHECK(status(&s_eyes).asleep);
            CHECK(left_height(&s_eyes) < 10.0f);
        } else {
            CHECK(left_height(&s_eyes) > 30.0f);
        }
        eyes_set_state(&s_eyes, EYES_IDLE);
        advance(&s_eyes, 3.0f);
        CHECK(!status(&s_eyes).asleep);
        CHECK(left_height(&s_eyes) > 50.0f);
    }
}

static void a_reaction_plays_over_a_conversation_state_and_gives_it_back(void)
{
    /* A shake while it speaks: dizzy, then the speaking face again. (A touch of the screen is
     * another matter in a conversation: the eyes yield, test_react.c.) */
    start(&s_eyes, 60, (options_t){0});
    eyes_set_state(&s_eyes, EYES_SPEAKING);
    advance(&s_eyes, 1.0f);
    post(&s_eyes, EYES_EV_SHAKE, 184.0f, EYES_Y);
    frame(&s_eyes, FRAME_US);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_DIZZY);
    CHECK(status(&s_eyes).state == EYES_SPEAKING);
    advance(&s_eyes, 6.0f);
    CHECK(status(&s_eyes).reaction_scene == EYES_SCENE_NONE);
    CHECK(status(&s_eyes).expression == EYES_EXPR_SPEAKING);
}

/* --- What the display relies on ------------------------------------------------------------ */

static uint32_t s_rng = 0xBADC0DE5u;

static uint32_t random_below(uint32_t bound)
{
    s_rng ^= s_rng << 13;
    s_rng ^= s_rng >> 17;
    s_rng ^= s_rng << 5;
    return s_rng % bound;
}

/* A minute of everything at once: random states, events, fingers, tilts and sound. */
static void disturb(eyes_t *eyes, int frame_index)
{
    if (frame_index % 43 == 0) {
        post(eyes, (eyes_event_kind_t)random_below(EYES_EV_KIND_COUNT),
             (float)random_below(SCREEN_W), (float)random_below(SCREEN_H));
    }
    if (frame_index % 181 == 0) {
        eyes_set_state(eyes, (eyes_state_t)random_below(EYES_STATE_COUNT));
    }
    if (frame_index % 7 == 0) {
        const eyes_inputs_t inputs = {
            .mic_level = (float)random_below(101) / 100.0f,
            .voice_level = (float)random_below(101) / 100.0f,
            .gravity_x = (float)random_below(201) / 100.0f - 1.0f,
            .gravity_y = (float)random_below(201) / 100.0f - 1.0f,
            .finger_down = random_below(4) == 0,
            .finger_x = (float)random_below(SCREEN_W),
            .finger_y = (float)random_below(SCREEN_H),
        };
        eyes_feed(eyes, &inputs);
    }
}

static void every_pixel_that_changes_is_declared_and_nothing_leaves_the_screen(void)
{
    start(&s_eyes, 61, (options_t){.scenes = true, .fast_scenes = true});
    memset(s_shown, 0, sizeof(s_shown));
    eyes_render_band(&s_eyes, &k_screen, s_shown, SCREEN_W);
    eyes_presented(&s_eyes);
    int escaped = 0;
    int misaligned = 0;
    int outside = 0;
    int not_finite = 0;
    long changed = 0;
    int most_rects = 0;
    for (int i = 0; i < 60 * 60; i++) {
        disturb(&s_eyes, i);
        eyes_update(&s_eyes, FRAME_US);
        eyes_rect_t rects[EYES_MAX_FRAME_RECTS];
        const int count = eyes_dirty_rects(&s_eyes, rects);
        most_rects = count > most_rects ? count : most_rects;
        eyes_render_band(&s_eyes, &k_screen, s_next, SCREEN_W);
        for (int r = 0; r < count; r++) {
            const eyes_rect_t b = rects[r];
            if ((b.x % 2) != 0 || (b.y % 2) != 0 || (b.w % 2) != 0 || (b.h % 2) != 0 ||
                b.w <= 0 || b.h <= 0 || b.x < 0 || b.y < 0 || b.x + b.w > SCREEN_W ||
                b.y + b.h > SCREEN_H) {
                misaligned++;
            }
        }
        for (int y = 0; y < SCREEN_H; y++) {
            for (int x = 0; x < SCREEN_W; x++) {
                if (s_next[y * SCREEN_W + x] == s_shown[y * SCREEN_W + x]) {
                    continue;
                }
                bool declared = false;
                for (int r = 0; r < count && !declared; r++) {
                    declared = x >= rects[r].x && x < rects[r].x + rects[r].w &&
                               y >= rects[r].y && y < rects[r].y + rects[r].h;
                }
                changed++;
                escaped += declared ? 0 : 1;
            }
        }
        const eyes_pose_t *pose = eyes_pose(&s_eyes);
        for (int side = 0; side < EYES_COUNT; side++) {
            const eyes_shape_t *eye = &pose->eye[side];
            if (!isfinite(eye->cx) || !isfinite(eye->cy) || !isfinite(eye->hw) ||
                !isfinite(eye->hh) || !isfinite(eye->lid_top) || !isfinite(eye->lid_bottom)) {
                not_finite++;
            }
            if (eye->hw > 0.0f && eye->hh > 0.0f &&
                (eye->cx - eye->hw < 0.0f || eye->cx + eye->hw > (float)SCREEN_W ||
                 eye->cy - eye->hh < 0.0f || eye->cy + eye->hh > (float)SCREEN_H)) {
                outside++;
            }
        }
        memcpy(s_shown, s_next, sizeof(s_shown));
        eyes_presented(&s_eyes);
    }
    CHECK(escaped == 0);
    CHECK(misaligned == 0);
    CHECK(outside == 0);
    CHECK(not_finite == 0);
    /* The minute really moved: eyes and the shapes of the gags, several rectangles at once. */
    CHECK(changed > 100000);
    CHECK(most_rects > EYES_MAX_DIRTY_RECTS && most_rects <= EYES_MAX_FRAME_RECTS);
}

static void what_is_drawn_is_always_the_pose_of_the_moment(void)
{
    /* The engine keeps what it prepared for an eye that has not moved. Whatever happens, and
     * however many frames go by undrawn, a frame must be the one a fresh start would draw. */
    static eyes_frame_t fresh;
    start(&s_eyes, 64, (options_t){.scenes = true, .fast_scenes = true});
    int stale = 0;
    int drawn = 0;
    for (int i = 0; i < 40 * 60; i++) {
        disturb(&s_eyes, i);
        if (i % 409 == 0) {
            eyes_tunables(&s_eyes)->edge_softness_px = 1.0f + (float)random_below(20) * 0.25f;
            eyes_tunables(&s_eyes)->fillet_px = (float)random_below(14);
        }
        eyes_update(&s_eyes, FRAME_US);
        if (random_below(3) != 0 || status(&s_eyes).sprite != EYES_SPRITE_NONE) {
            continue; /* nothing drawn this time; a shape of a gag would add its own light */
        }
        eyes_render_band(&s_eyes, &k_screen, s_next, SCREEN_W);
        eyes_frame_build(eyes_pose(&s_eyes), &fresh);
        eyes_raster_band(&fresh, &k_screen, s_shown, SCREEN_W);
        stale += memcmp(s_next, s_shown, sizeof(s_shown)) != 0 ? 1 : 0;
        drawn++;
        eyes_presented(&s_eyes);
    }
    CHECK(stale == 0);
    CHECK(drawn > 400);
}

/* How many of forty frames after a fit of anger (lids down and slanted, eyes squarer and shorter,
 * no blink to hide it) two faces differ, by their eyes' sizes and by their lids. */
typedef struct {
    int sizes;
    int lids;
} differences_t;

static differences_t differences_through_anger(void)
{
    differences_t differ = {0, 0};
    eyes_play_scene(&s_eyes, EYES_SCENE_ANGRY);
    eyes_play_scene(&s_other, EYES_SCENE_ANGRY);
    for (int i = 0; i < 40; i++) {
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        bool sizes = false;
        bool lids = false;
        for (int side = 0; side < EYES_COUNT; side++) {
            const eyes_shape_t *a = &eyes_pose(&s_eyes)->eye[side];
            const eyes_shape_t *b = &eyes_pose(&s_other)->eye[side];
            sizes = sizes || a->hw != b->hw || a->hh != b->hh || a->radius != b->radius;
            lids = lids || a->lid_top != b->lid_top || a->lid_top_tilt != b->lid_top_tilt ||
                   a->lid_bottom != b->lid_bottom;
        }
        differ.sizes += sizes ? 1 : 0;
        differ.lids += lids ? 1 : 0;
    }
    return differ;
}

static void each_spring_of_an_eye_drives_what_its_name_says(void)
{
    /* Two faces alike but for one spring's setting: the lids' spring moves the lids and nothing
     * else of an eye, the shape's spring its size and roundness and not its lids. */
    start(&s_eyes, 90, (options_t){0});
    start(&s_other, 90, (options_t){0});
    eyes_tunables(&s_other)->lid_spring.frequency_hz *= 0.5f;
    advance(&s_eyes, 3.0f);
    advance(&s_other, 3.0f);
    wait_for_open_eyes(&s_eyes);
    wait_for_open_eyes(&s_other);
    const differences_t slow_lids = differences_through_anger();
    CHECK(slow_lids.lids > 5);
    CHECK(slow_lids.sizes == 0);

    start(&s_eyes, 91, (options_t){0});
    start(&s_other, 91, (options_t){0});
    eyes_tunables(&s_other)->shape_spring.frequency_hz *= 0.5f;
    advance(&s_eyes, 3.0f);
    advance(&s_other, 3.0f);
    wait_for_open_eyes(&s_eyes);
    wait_for_open_eyes(&s_other);
    const differences_t slow_shape = differences_through_anger();
    CHECK(slow_shape.sizes > 5);
    CHECK(slow_shape.lids == 0);
}

static void a_band_shows_the_pose_of_the_moment_whatever_was_drawn_before(void)
{
    /* The display draws only the bands it sends, in any order, and may send nothing of an eye
     * for a while (a change too small to see waits; another layer is drawn beside it). Each
     * band is still the one a fresh start would draw, whether the face reaches it or not. */
    static eyes_frame_t fresh;
    start(&s_eyes, 66, (options_t){.scenes = true, .fast_scenes = true});
    int stale = 0;
    int drawn = 0;
    int beside = 0;
    for (int i = 0; i < 40 * 60; i++) {
        disturb(&s_eyes, i);
        eyes_update(&s_eyes, FRAME_US);
        if (status(&s_eyes).sprite != EYES_SPRITE_NONE) {
            continue; /* a shape of a gag would add its own light */
        }
        /* A band anywhere: across an eye, between the two, in a corner of the screen. */
        const int w = 2 * (1 + random_below(SCREEN_W / 4));
        const int h = 2 * (1 + random_below(SCREEN_H / 8));
        const eyes_rect_t band = {
            .x = (int16_t)(2 * random_below((SCREEN_W - w) / 2 + 1)),
            .y = (int16_t)(2 * random_below((SCREEN_H - h) / 2 + 1)),
            .w = (int16_t)w,
            .h = (int16_t)h,
        };
        eyes_render_band(&s_eyes, &band, s_next, band.w);
        eyes_frame_build(eyes_pose(&s_eyes), &fresh);
        eyes_raster_band(&fresh, &band, s_shown, band.w);
        stale += memcmp(s_next, s_shown, (size_t)w * (size_t)h) != 0 ? 1 : 0;
        drawn++;
        int lit = 0;
        for (int p = 0; p < w * h; p++) {
            lit += s_shown[p] != 0 ? 1 : 0;
        }
        beside += lit == 0 ? 1 : 0;
        if (random_below(5) == 0) {
            eyes_presented(&s_eyes);
        }
    }
    CHECK(stale == 0);
    CHECK(drawn > 1000);
    /* Both kinds were tried: bands that show an eye, bands that show none. */
    CHECK(beside > 200 && drawn - beside > 200);
}

static void a_band_the_face_cannot_reach_costs_no_outline(void)
{
    /* The listening dot is redrawn in its corner about every other frame, also at frames where
     * the eyes' own change waits: that band is black whatever the eyes do, and no outline is
     * worked out for it. A band an eye reaches works out what changed, once. */
    start(&s_eyes, 67, (options_t){0});
    advance(&s_eyes, 1.0f);
    wait_for_open_eyes(&s_eyes);
    const eyes_rect_t corner = {
        .x = (int16_t)(SCREEN_W - DISPLAY_DOT_MARGIN_PX - 12), .y = 24, .w = 24, .h = 28};
    const eyes_rect_t across = {.x = 0, .y = (int16_t)((int)EYES_Y & ~1), .w = SCREEN_W, .h = 16};
    eyes_render_band(&s_eyes, &k_screen, s_next, SCREEN_W);
    const uint32_t before = eyes_outlines_built(&s_eyes);
    CHECK(before >= EYES_COUNT);
    int lit = 0;
    int moved = 0;
    eyes_pose_t pose = *eyes_pose(&s_eyes);
    for (int i = 0; i < 120; i++) {
        eyes_update(&s_eyes, FRAME_US);
        moved += memcmp(&pose, eyes_pose(&s_eyes), sizeof(pose)) != 0 ? 1 : 0;
        pose = *eyes_pose(&s_eyes);
        memset(s_next, 0xFF, (size_t)corner.w * (size_t)corner.h);
        eyes_render_band(&s_eyes, &corner, s_next, corner.w);
        for (int p = 0; p < corner.w * corner.h; p++) {
            lit += s_next[p] != 0 ? 1 : 0;
        }
    }
    CHECK(moved > 60); /* the eyes did change meanwhile: they breathe */
    CHECK(lit == 0);
    CHECK(eyes_outlines_built(&s_eyes) == before);
    eyes_render_band(&s_eyes, &across, s_next, SCREEN_W);
    const uint32_t built = eyes_outlines_built(&s_eyes) - before;
    CHECK(built >= 1 && built <= EYES_COUNT);
    eyes_render_band(&s_eyes, &across, s_next, SCREEN_W);
    CHECK(eyes_outlines_built(&s_eyes) - before == built);
}

static void whatever_is_to_redraw_is_pending(void)
{
    /* The display may let a small change wait, on a measure of how far the screen is from the
     * frame to draw: that measure never reads a change as none, however long frames wait, and
     * reads none once the frame is on screen. */
    start(&s_eyes, 65, (options_t){.scenes = true, .fast_scenes = true});
    int with_rects = 0;
    int missed = 0;
    int left = 0;
    for (int i = 0; i < 60 * 60; i++) {
        disturb(&s_eyes, i);
        eyes_update(&s_eyes, FRAME_US);
        eyes_rect_t rects[EYES_MAX_FRAME_RECTS];
        const int count = eyes_dirty_rects(&s_eyes, rects);
        with_rects += count > 0 ? 1 : 0;
        missed += count > 0 && !(eyes_pending_px(&s_eyes) > 0.0f) ? 1 : 0;
        if (random_below(4) == 0) {
            eyes_presented(&s_eyes);
            left += eyes_pending_px(&s_eyes) != 0.0f ? 1 : 0;
        }
    }
    CHECK(with_rects > 2000);
    CHECK(missed == 0);
    CHECK(left == 0);
}

static void the_same_seed_plays_the_same_film(void)
{
    start(&s_eyes, 62, (options_t){.scenes = true, .fast_scenes = true});
    start(&s_other, 62, (options_t){.scenes = true, .fast_scenes = true});
    int different = 0;
    for (int i = 0; i < 30 * 60; i++) {
        if (i % 97 == 0) {
            post(&s_eyes, EYES_EV_TAP, 100.0f, 200.0f);
            post(&s_other, EYES_EV_TAP, 100.0f, 200.0f);
        }
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        different += memcmp(eyes_pose(&s_eyes), eyes_pose(&s_other), sizeof(eyes_pose_t)) != 0;
    }
    CHECK(different == 0);
    start(&s_other, 63, (options_t){.scenes = true, .fast_scenes = true});
    start(&s_eyes, 62, (options_t){.scenes = true, .fast_scenes = true});
    for (int i = 0; i < 30 * 60; i++) {
        frame(&s_eyes, FRAME_US);
        frame(&s_other, FRAME_US);
        different += memcmp(eyes_pose(&s_eyes), eyes_pose(&s_other), sizeof(eyes_pose_t)) != 0;
    }
    CHECK(different > 0);
}

/* What moves at a pace of its own (each kind of spring, the eye that trails, the mood) has its
 * step worked out when the time between two frames or a setting changes, not at every frame; and
 * a face that kept its steps plays the very film of one that works them out anew each time. */
static void the_same_step_is_worked_out_once(void)
{
    const options_t lively = {.scenes = true, .fast_scenes = true};
    start(&s_eyes, 20261222u, lively);
    advance(&s_eyes, 0.5f);
    const uint32_t before = eyes_steps_worked_out(&s_eyes);
    advance(&s_eyes, 20.0f);
    CHECK(eyes_steps_worked_out(&s_eyes) == before);
    /* Another time between frames: worked out once more, each part of it, then kept. */
    frame(&s_eyes, 2u * FRAME_US);
    const uint32_t after_a_long_frame = eyes_steps_worked_out(&s_eyes);
    CHECK(after_a_long_frame > before);
    frame(&s_eyes, 2u * FRAME_US);
    CHECK(eyes_steps_worked_out(&s_eyes) == after_a_long_frame);
    /* A setting changed while it runs (the simulator's sliders): followed at the next frame. */
    eyes_tunables(&s_eyes)->shape_spring.frequency_hz *= 1.5f;
    frame(&s_eyes, 2u * FRAME_US);
    CHECK(eyes_steps_worked_out(&s_eyes) > after_a_long_frame);
    const uint32_t after_a_setting = eyes_steps_worked_out(&s_eyes);
    eyes_tunables(&s_eyes)->mood_settle_ms.pleasure *= 2.0f;
    frame(&s_eyes, 2u * FRAME_US);
    CHECK(eyes_steps_worked_out(&s_eyes) > after_a_setting);
    const uint32_t after_the_mood = eyes_steps_worked_out(&s_eyes);
    eyes_tunables(&s_eyes)->second_eye_lag_ms *= 2.0f;
    frame(&s_eyes, 2u * FRAME_US);
    CHECK(eyes_steps_worked_out(&s_eyes) > after_the_mood);

    /* The same film: a face whose steps are forgotten before every frame is, bit for bit, the
     * face that kept them, through scenes, blinks, a poke and a change of the frames' time. */
    start(&s_eyes, 77u, lively);
    start(&s_other, 77u, lively);
    for (int i = 0; i < 1800; i++) {
        const uint32_t dt_us = i % 7 == 3    ? 2u * FRAME_US
                               : i % 11 == 5 ? FRAME_US + 400u
                                             : FRAME_US;
        if (i == 600) {
            const eyes_event_t poke = {.kind = EYES_EV_TAP, .x = LEFT_EYE_X, .y = EYES_Y};
            eyes_post_event(&s_eyes, &poke);
            eyes_post_event(&s_other, &poke);
        }
        memset(&s_other.kept, 0, sizeof(s_other.kept)); /* forgotten: worked out anew */
        frame(&s_eyes, dt_us);
        frame(&s_other, dt_us);
        CHECK(memcmp(eyes_pose(&s_eyes), eyes_pose(&s_other), sizeof(eyes_pose_t)) == 0);
        eyes_mood_t kept_mood;
        eyes_mood_t fresh_mood;
        eyes_get_mood(&s_eyes, &kept_mood);
        eyes_get_mood(&s_other, &fresh_mood);
        CHECK(memcmp(&kept_mood, &fresh_mood, sizeof(kept_mood)) == 0);
    }
}

/* What follows by a time of its own (the lids behind the gaze, the sound's envelopes, the
 * posture's rest, the bands kept clear) keeps its share of a step too, whatever their number: one
 * for each time in use, worked out when it is first met at that step, never again while the step
 * lasts; and a time changed while it runs is a time met for the first time. */
static void a_follower_s_share_is_worked_out_once_for_its_time(void)
{
    const options_t lively = {.scenes = true, .fast_scenes = true};
    start(&s_eyes, 20261222u, lively);
    advance(&s_eyes, 40.0f);
    const uint32_t met = eyes_follows_worked_out(&s_eyes);
    CHECK(met >= 2u && met <= EYES_KEPT_FOLLOWS); /* a few times, over 2 400 frames */
    advance(&s_eyes, 40.0f);
    CHECK(eyes_follows_worked_out(&s_eyes) - met <= 4u); /* one met late, at most */
    /* Another time between frames: each share once more, then kept. */
    const uint32_t before = eyes_follows_worked_out(&s_eyes);
    for (int i = 0; i < 2400; i++) {
        frame(&s_eyes, 2u * FRAME_US);
    }
    const uint32_t at_the_other_step = eyes_follows_worked_out(&s_eyes);
    CHECK(at_the_other_step > before && at_the_other_step - before <= EYES_KEPT_FOLLOWS);
    /* A follower's own time changed while it runs: worked out for the new time, once. */
    eyes_tunables(&s_eyes)->gaze_lid_lag_ms *= 1.5f;
    for (int i = 0; i < 1200; i++) {
        frame(&s_eyes, 2u * FRAME_US);
    }
    const uint32_t after = eyes_follows_worked_out(&s_eyes);
    CHECK(after > at_the_other_step && after - at_the_other_step <= 2u);
}

int main(void)
{
    eyes_sprites_bake(&s_sprites, 1.0f);
    RUN(the_same_step_is_worked_out_once);
    RUN(a_follower_s_share_is_worked_out_once_for_its_time);
    RUN(a_new_face_opens_its_eyes);
    RUN(a_new_face_has_two_open_eyes_side_by_side);
    RUN(the_eyes_blink_every_two_to_six_seconds);
    RUN(the_two_eyes_blink_25_to_40_ms_apart);
    RUN(a_blink_closes_the_eyes_to_a_line_never_to_nothing);
    RUN(a_lowered_lid_is_a_straight_cut);
    RUN(every_face_is_a_rectangle_cut_straight);
    RUN(some_blinks_are_doubled_but_not_most);
    RUN(a_big_change_of_face_comes_with_a_blink);
    RUN(a_small_change_of_face_comes_without_one);
    RUN(changes_of_face_in_a_row_blink_once);
    RUN(scenes_at_rest_vary_and_never_repeat_back_to_back);
    RUN(rest_redraws_no_more_than_the_eyes);
    RUN(the_eyes_fall_asleep_after_a_long_rest_and_wake_when_touched);
    RUN(a_finger_on_the_screen_keeps_the_eyes_awake);
    RUN(a_reaction_interrupts_the_scene_played_at_rest);
    RUN(a_shake_makes_the_eyes_dizzy_for_three_seconds);
    RUN(taps_on_an_eye_wink_then_annoy_then_anger);
    RUN(a_touch_is_placed_on_the_face_as_it_is_now);
    RUN(a_wink_closes_one_eye_only);
    RUN(the_other_wink_closes_the_other_eye);
    RUN(a_dozing_face_wakes_instead_of_reacting);
    RUN(sleep_comes_with_a_yawn);
    RUN(an_error_and_an_ending_are_shown_as_they_start);
    RUN(thinking_looks_one_way_then_the_other);
    RUN(the_cyclops_scene_brings_the_two_eyes_together);
    RUN(a_laugh_makes_the_eyes_hop);
    RUN(every_motion_reads_on_a_small_screen);
    RUN(a_scripted_motion_ends_without_a_jump);
    RUN(a_hop_flattens_the_eyes_as_they_land);
    RUN(a_hop_cut_short_lands_softly);
    RUN(a_daydream_glides_to_where_it_looks);
    RUN(between_two_moves_the_gaze_is_never_quite_still);
    RUN(dizzy_spirals_wander_while_they_turn);
    RUN(dizzy_spirals_keep_turning);
    RUN(each_event_has_its_reaction);
    RUN(every_scene_plays_and_ends_on_two_open_eyes);
    RUN(a_scene_that_does_not_exist_is_ignored);
    RUN(three_strokes_in_a_row_bring_hearts);
    RUN(events_do_not_wake_a_face_asked_to_sleep);
    RUN(lying_face_down_sleeps_until_turned_back);
    RUN(the_gaze_follows_a_finger);
    RUN(the_eye_on_the_side_of_the_gaze_is_bigger);
    RUN(the_face_breathes_and_drifts);
    RUN(the_eyes_travel_the_whole_screen);
    RUN(the_eyes_swell_as_they_breathe);
    RUN(breathing_is_never_a_metronome);
    RUN(breathing_in_is_quicker_than_breathing_out);
    RUN(a_conversation_holds_its_breath);
    RUN(the_posture_at_start_is_not_a_tilt);
    RUN(turned_on_a_side_the_eyes_fall_to_the_low_edge_one_onto_the_other);
    RUN(upside_down_the_eyes_fall_to_the_top_edge_side_by_side);
    RUN(standing_upright_or_lying_flat_nothing_pulls_the_eyes);
    RUN(a_slight_tilt_rolls_them_at_once_then_the_face_settles);
    RUN(a_push_leaves_the_eyes_behind_at_once);
    RUN(on_a_flat_tray_the_eyes_roll_across_and_keep_their_height);
    RUN(taken_in_hand_from_a_desk_the_eyes_keep_their_height);
    RUN(the_eyes_fall_to_the_top_only_once_well_upside_down);
    RUN(a_tilt_held_in_a_moving_hand_keeps_them_rolled);
    RUN(upright_a_lift_does_not_make_the_eyes_jump);
    RUN(twirled_the_eyes_are_flung_apart);
    RUN(twirled_the_pair_keeps_its_height);
    RUN(shaken_hard_the_eyes_stay_on_the_screen_and_apart);
    RUN(a_still_device_keeps_still_eyes);
    RUN(lying_almost_flat_they_barely_move);
    RUN(fallen_eyes_pushed_against_the_edge_never_overlap);
    RUN(turned_the_eyes_fall_faster_and_faster_and_bounce);
    RUN(the_eye_above_lands_after_the_one_below);
    RUN(upright_again_the_eyes_go_quickly_back_to_their_place);
    RUN(turned_back_from_upside_down_they_fall_back_down_and_bounce);
    RUN(fallen_eyes_look_from_where_they_are);
    RUN(a_reaction_s_shapes_appear_where_the_eyes_have_fallen);
    RUN(inputs_that_are_not_numbers_never_reach_the_pose);
    RUN(an_eye_pushed_too_far_stays_a_margin_inside_the_screen);
    RUN(a_stalled_clock_is_survived);
    RUN(speaking_opens_the_eyes_with_the_voice);
    RUN(hearing_opens_the_eyes_with_the_person_s_voice);
    RUN(a_voice_never_makes_the_eyes_flicker);
    RUN(a_loud_moment_of_speech_lifts_the_eyes);
    RUN(the_smile_follows_the_words);
    RUN(a_speaking_face_looks_at_the_person);
    RUN(speaking_lifts_the_face_with_the_voice);
    RUN(an_accent_of_the_voice_beats_the_face);
    RUN(a_speaker_blinks_at_the_end_of_its_phrases);
    RUN(waiting_looks_around_and_hops);
    RUN(starting_wakes_up_and_looks_around);
    RUN(a_listening_face_nods_while_the_person_speaks);
    RUN(the_lids_follow_the_gaze);
    RUN(the_two_eyes_are_never_quite_in_step);
    RUN(every_conversation_state_has_a_face_of_its_own);
    RUN(searching_is_looks_that_are_held_not_a_jitter);
    RUN(computing_is_a_gaze_held_up_that_steps_along_a_line);
    RUN(putting_in_order_is_three_places_in_a_row_each_with_a_nod);
    RUN(writing_to_someone_is_a_face_turned_aside_that_looks_back);
    RUN(making_is_eyes_up_and_wide_that_rise_then_a_hop_of_delight);
    RUN(the_gaze_lingers_where_a_finger_was_then_goes_back);
    RUN(every_state_is_of_a_conversation_or_is_not_knowingly);
    RUN(the_beats_of_a_conversation_are_played_over_the_face_of_the_state);
    RUN(a_mark_goes_on_over_the_face_of_the_state_that_follows);
    RUN(handing_the_turn_over_is_the_listening_face_a_moment_early);
    RUN(listening_is_shown_in_more_than_one_way_and_never_twice_the_same);
    RUN(following_in_three_ways_costs_no_more_than_nodding_did);
    RUN(some_blinks_stop_short_of_closing);
    RUN(a_tool_can_soften_the_edges_while_the_face_runs);
    RUN(a_conversation_state_stops_the_scenes_of_rest);
    RUN(every_state_shows_open_eyes_except_sleep);
    RUN(a_reaction_plays_over_a_conversation_state_and_gives_it_back);
    RUN(every_pixel_that_changes_is_declared_and_nothing_leaves_the_screen);
    RUN(what_is_drawn_is_always_the_pose_of_the_moment);
    RUN(each_spring_of_an_eye_drives_what_its_name_says);
    RUN(a_band_shows_the_pose_of_the_moment_whatever_was_drawn_before);
    RUN(a_band_the_face_cannot_reach_costs_no_outline);
    RUN(whatever_is_to_redraw_is_pending);
    RUN(the_same_seed_plays_the_same_film);
    return test_summary("test_director");
}
