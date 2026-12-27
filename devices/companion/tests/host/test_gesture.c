/* sources: components/inputs/src */
/* Touch gestures, from traces of samples as the touch controller gives them: one every 10 ms
 * while a finger is down, a last one when it lifts. */
#include "inputs/gesture.h"

#include <math.h>
#include <string.h>

#include "constants.h"
#include "test.h"

#define PI 3.14159265f
#define SAMPLE_MS 10u

static gesture_t s_gesture;

/* What a trace produced: every event, and when. */
typedef struct {
    inputs_event_t event[32];
    uint32_t at_ms[32];
    int count;
} heard_t;

static heard_t s_heard;

static void start(void)
{
    gesture_config_t cfg;
    gesture_config_default(&cfg);
    gesture_init(&s_gesture, &cfg);
    memset(&s_heard, 0, sizeof(s_heard));
}

static void keep(const inputs_event_t *events, int count, uint32_t t_ms)
{
    for (int i = 0; i < count && s_heard.count < 32; i++) {
        s_heard.event[s_heard.count] = events[i];
        s_heard.at_ms[s_heard.count] = t_ms;
        s_heard.count++;
    }
}

static void sample(uint32_t t_ms, bool down, float x, float y)
{
    inputs_event_t out[INPUTS_MAX_EVENTS];
    keep(out, gesture_feed(&s_gesture, (uint64_t)t_ms * 1000u, down, x, y, out), t_ms);
}

static void tick(uint32_t t_ms)
{
    inputs_event_t out[INPUTS_MAX_EVENTS];
    keep(out, gesture_tick(&s_gesture, (uint64_t)t_ms * 1000u, out), t_ms);
}

/* A finger that stays near (x, y) from `from` to `to`, with a little jitter, then lifts. */
static void touch_still(uint32_t from_ms, uint32_t to_ms, float x, float y, float jitter)
{
    int k = 0;
    for (uint32_t t = from_ms; t < to_ms; t += SAMPLE_MS, k++) {
        const float dx = jitter * sinf(1.7f * (float)k);
        const float dy = jitter * cosf(2.3f * (float)k);
        sample(t, true, x + dx, y + dy);
        tick(t + SAMPLE_MS / 2);
    }
    sample(to_ms, false, 0.0f, 0.0f);
}

/* A finger moving in a straight line at a steady speed, then lifting. */
static void touch_line(uint32_t from_ms, uint32_t to_ms, float x0, float y0, float x1, float y1)
{
    for (uint32_t t = from_ms; t < to_ms; t += SAMPLE_MS) {
        const float u = (float)(t - from_ms) / (float)(to_ms - from_ms);
        sample(t, true, x0 + (x1 - x0) * u, y0 + (y1 - y0) * u);
    }
    sample(to_ms, false, 0.0f, 0.0f);
}

static int count_of(inputs_kind_t kind)
{
    int count = 0;
    for (int i = 0; i < s_heard.count; i++) {
        count += s_heard.event[i].kind == kind ? 1 : 0;
    }
    return count;
}

static void a_short_still_touch_is_a_tap(void)
{
    start();
    touch_still(0, 120, 100.0f, 200.0f, 2.0f);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_TAP);
    CHECK_NEAR(s_heard.event[0].x, 100.0f, 3.0f);
    CHECK_NEAR(s_heard.event[0].y, 200.0f, 3.0f);
    /* Reported as the finger lifts, not later. */
    CHECK(s_heard.at_ms[0] == 120);
}

static void a_touch_held_still_is_a_long_press_while_it_is_held(void)
{
    start();
    touch_still(0, 1500, 180.0f, 240.0f, 3.0f);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_LONG_PRESS);
    CHECK(s_heard.at_ms[0] >= 700 && s_heard.at_ms[0] <= 720);
    CHECK_NEAR(s_heard.event[0].x, 180.0f, 4.0f);
}

static void a_finger_resting_a_moment_is_nothing(void)
{
    start();
    /* Too long for a tap, too short for a long press; its small tremor goes nowhere. */
    touch_still(0, 450, 150.0f, 200.0f, 2.0f);
    CHECK(s_heard.count == 0);
}

static void a_second_tap_right_after_a_first_is_a_double_tap(void)
{
    start();
    touch_still(0, 100, 150.0f, 210.0f, 1.0f);
    touch_still(220, 300, 152.0f, 212.0f, 1.0f);
    CHECK(s_heard.count == 2);
    CHECK(s_heard.event[0].kind == INPUTS_TAP);
    CHECK(s_heard.event[1].kind == INPUTS_DOUBLE_TAP);
    /* A third one, as quick, starts a new series: a tap again. */
    touch_still(330, 400, 150.0f, 210.0f, 1.0f);
    CHECK(s_heard.count == 3);
    CHECK(s_heard.event[2].kind == INPUTS_TAP);
}

static void taps_further_apart_are_two_taps(void)
{
    start();
    touch_still(0, 100, 150.0f, 210.0f, 1.0f);
    touch_still(600, 700, 150.0f, 210.0f, 1.0f);
    CHECK(count_of(INPUTS_TAP) == 2);
    CHECK(count_of(INPUTS_DOUBLE_TAP) == 0);
}

static void start_scaled(float scale)
{
    gesture_config_t cfg;
    gesture_config_default(&cfg);
    gesture_config_scale(&cfg, scale);
    gesture_init(&s_gesture, &cfg);
    memset(&s_heard, 0, sizeof(s_heard));
}

/* On another panel the same motion of a finger covers other pixels: its distances and speeds are
 * scaled by its pixels' size against the 1.8's (board_display_touch_scale), its times are not. */
static void the_same_motion_is_read_alike_on_larger_pixels(void)
{
    gesture_config_t base;
    gesture_config_default(&base);
    gesture_config_t same = base;
    gesture_config_scale(&same, 1.0f);
    CHECK(memcmp(&same, &base, sizeof(base)) == 0);
    gesture_config_t scaled = base;
    gesture_config_scale(&scaled, 0.8f);
    CHECK_NEAR(scaled.tap_max_move_px, 0.8f * base.tap_max_move_px, 1e-4f);
    CHECK_NEAR(scaled.stroke_min_move_px, 0.8f * base.stroke_min_move_px, 1e-4f);
    CHECK_NEAR(scaled.stroke_max_speed_px_s, 0.8f * base.stroke_max_speed_px_s, 1e-3f);
    CHECK_NEAR(scaled.circle_step_px, 0.8f * base.circle_step_px, 1e-4f);
    CHECK_NEAR(scaled.circle_min_size_px, 0.8f * base.circle_min_size_px, 1e-4f);
    CHECK_NEAR(scaled.flick_min_move_px, 0.8f * base.flick_min_move_px, 1e-4f);
    gesture_config_t times = scaled;
    times.tap_max_move_px = base.tap_max_move_px;
    times.stroke_min_move_px = base.stroke_min_move_px;
    times.stroke_max_speed_px_s = base.stroke_max_speed_px_s;
    times.circle_step_px = base.circle_step_px;
    times.circle_min_size_px = base.circle_min_size_px;
    times.flick_min_move_px = base.flick_min_move_px;
    CHECK(memcmp(&times, &base, sizeof(base)) == 0); /* nothing else moved */
    /* A scale that is no size leaves the configuration as it was. */
    const float odd[] = {0.0f, -0.5f, NAN, INFINITY};
    for (unsigned i = 0; i < sizeof(odd) / sizeof(odd[0]); i++) {
        gesture_config_t kept = base;
        gesture_config_scale(&kept, odd[i]);
        CHECK(memcmp(&kept, &base, sizeof(base)) == 0);
    }
    /* A caress of 62 pixels of the 1.8's is 51 of the 1.75C's: a caress on both, once scaled. */
    start_scaled(1.0f);
    touch_line(0, 500, 80.0f, 300.0f, 142.0f, 300.0f);
    CHECK(count_of(INPUTS_STROKE) == 1);
    start_scaled(1.0f);
    touch_line(0, 500, 80.0f, 300.0f, 131.3f, 300.0f);
    CHECK(count_of(INPUTS_STROKE) == 0); /* read with the 1.8's pixels, too short */
    start_scaled(0.827f);
    touch_line(0, 500, 80.0f, 300.0f, 131.3f, 300.0f);
    CHECK(count_of(INPUTS_STROKE) == 1);
}

static void a_slow_caress_is_a_stroke(void)
{
    start();
    touch_line(0, 500, 80.0f, 300.0f, 220.0f, 290.0f); /* 140 px in half a second */
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_STROKE);
    CHECK(s_heard.at_ms[0] == 500);
}

static void a_short_fast_swipe_is_a_flick_and_says_which_way(void)
{
    /* Shorter than a caress, going somewhere, straight: a flick, reported as the finger lifts,
     * where it started and which way it went. */
    start();
    touch_line(0, 90, 40.0f, 200.0f, 300.0f, 200.0f); /* 260 px in 90 ms, to the right */
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_FLICK);
    CHECK(s_heard.at_ms[0] == 90);
    CHECK_NEAR(s_heard.event[0].x, 40.0f, 3.0f);
    CHECK_NEAR(s_heard.event[0].y, 200.0f, 3.0f);
    CHECK_NEAR(s_heard.event[0].dx, 1.0f, 0.02f);
    CHECK_NEAR(s_heard.event[0].dy, 0.0f, 0.02f);
    /* Up and to the left. */
    start();
    touch_line(0, 120, 300.0f, 300.0f, 200.0f, 200.0f);
    CHECK(s_heard.count == 1 && s_heard.event[0].kind == INPUTS_FLICK);
    CHECK_NEAR(s_heard.event[0].dx, -0.707f, 0.03f);
    CHECK_NEAR(s_heard.event[0].dy, -0.707f, 0.03f);
    /* Just far enough, and just not: a slide of a few pixels too long to be a tap is nothing. */
    start();
    touch_line(0, 150, 100.0f, 100.0f, 100.0f + INPUTS_FLICK_MIN_MOVE_PX + 6.0f, 100.0f);
    CHECK(count_of(INPUTS_FLICK) == 1);
    start();
    touch_line(0, 150, 100.0f, 100.0f, 100.0f + INPUTS_FLICK_MIN_MOVE_PX - 4.0f, 100.0f);
    CHECK(s_heard.count == 0);
}

static void a_flick_is_a_straight_swipe_that_is_no_caress(void)
{
    /* As long as a caress takes but faster than any: a flick too, however far it goes (a swipe
     * across the whole screen in a third of a second). */
    start();
    touch_line(0, (uint32_t)INPUTS_STROKE_MIN_MS + 50, 20.0f, 40.0f, 340.0f, 420.0f);
    CHECK(s_heard.count == 1 && s_heard.event[0].kind == INPUTS_FLICK);
    CHECK_NEAR(s_heard.event[0].dx, 0.644f, 0.03f);
    CHECK_NEAR(s_heard.event[0].dy, 0.765f, 0.03f);
    /* As long and as slow as a caress: a caress, never both. */
    start();
    touch_line(0, 600, 60.0f, 200.0f, 300.0f, 200.0f);
    CHECK(s_heard.count == 1 && s_heard.event[0].kind == INPUTS_STROKE);
    /* A slow drag that goes too short a way for a caress is neither brief nor fast: nothing. */
    start();
    touch_line(0, 500, 100.0f, 200.0f, 100.0f + INPUTS_FLICK_MIN_MOVE_PX + 6.0f, 200.0f);
    CHECK(s_heard.count == 0);
    /* Out and back in a hook: the finger went nowhere. */
    start();
    for (uint32_t t = 0; t < 160; t += SAMPLE_MS) {
        const float out = t < 80 ? (float)t : 160.0f - (float)t; /* 80 px out, 70 back */
        sample(t, true, 100.0f + out, 200.0f);
    }
    sample(160, false, 0.0f, 0.0f);
    CHECK(s_heard.count == 0);
    /* A flick is no tap: a second one right after it is no double tap. */
    start();
    touch_line(0, 90, 40.0f, 200.0f, 200.0f, 200.0f);
    touch_still(200, 300, 200.0f, 200.0f, 1.0f);
    CHECK(count_of(INPUTS_FLICK) == 1 && count_of(INPUTS_TAP) == 1);
    CHECK(count_of(INPUTS_DOUBLE_TAP) == 0);
}

/* A finger scrubbing left and right around (x, y), `swings` times a second, `reach` pixels each
 * way; it does not lift. */
static void scrub(uint32_t from_ms, uint32_t to_ms, float x, float y, float reach, float swings)
{
    for (uint32_t t = from_ms; t < to_ms; t += SAMPLE_MS) {
        const float u = (float)(t - from_ms) / 1000.0f;
        sample(t, true, x + reach * sinf(2.0f * PI * swings * u), y);
    }
}

static void a_fast_scrub_is_a_tickle_while_it_goes_on(void)
{
    /* Small quick strokes back and forth, turning back again and again: a tickle, said as soon
     * as it is one, once, however long it goes on; and nothing more when the finger lifts. */
    start();
    scrub(0, 1500, 184.0f, 224.0f, 30.0f, 9.0f); /* 18 turns back a second */
    sample(1500, false, 0.0f, 0.0f);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_TICKLE);
    CHECK(s_heard.at_ms[0] > 100 && s_heard.at_ms[0] < 500);
    CHECK_NEAR(s_heard.event[0].x, 184.0f, 31.0f);
    /* A slow rub back and forth, a turn back a second, stays a caress; a fast straight swipe is
     * a flick: neither tickles. */
    start();
    scrub(0, 6000, 184.0f, 224.0f, 40.0f, 0.5f);
    sample(6000, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_TICKLE) == 0 && count_of(INPUTS_STROKE) == 1);
    start();
    touch_line(0, 90, 40.0f, 200.0f, 300.0f, 200.0f);
    CHECK(count_of(INPUTS_TICKLE) == 0);
    /* One turn back less than it takes: not yet. */
    start();
    scrub(0, (uint32_t)(1000.0f * ((float)INPUTS_TICKLE_REVERSALS - 0.5f) / 18.0f), 184.0f, 224.0f,
          30.0f, 9.0f);
    CHECK(count_of(INPUTS_TICKLE) == 0);
}

/* A tickle is how often the finger turns back, not how fast it goes: big sweeps across the
 * screen at the pace of a caress tickle when they turn back often enough (a tickle measured on
 * the device: 7 turns back in 3.4 s, at 781 px a second, taken for a caress by a rule of speed),
 * and a caress back and forth stays one below that pace. */
static void a_tickle_is_turning_back_often_however_fast_the_finger_goes(void)
{
    start();
    scrub(0, 3400, 184.0f, 224.0f, 160.0f, 1.18f); /* 755 px a second, 2.4 turns back */
    sample(3400, false, 0.0f, 0.0f);
    CHECK(s_heard.count == 1 && s_heard.event[0].kind == INPUTS_TICKLE);
    CHECK(s_heard.at_ms[0] < 2200); /* at its fourth turn back */
    /* On either side of the pace, the time a turn back takes from one to the other. */
    const float pace = INPUTS_TICKLE_TURNS_PER_S;
    start();
    scrub(0, 6000, 184.0f, 224.0f, 60.0f, 0.5f * 1.3f * pace);
    sample(6000, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_TICKLE) == 1 && count_of(INPUTS_STROKE) == 0);
    start();
    scrub(0, 6000, 184.0f, 224.0f, 60.0f, 0.5f * 0.7f * pace);
    sample(6000, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_TICKLE) == 0 && count_of(INPUTS_STROKE) == 1);
    /* A finger trembling where it landed turns back as often as any tickle, and goes nowhere: a
     * touch held still, never a tickle. */
    start();
    touch_still(0, 650, 184.0f, 224.0f, 3.0f);
    CHECK(count_of(INPUTS_TICKLE) == 0);
}

/* A tickle is the one gesture of its touch: a circle drawn after it in the same touch is not
 * said. */
static void a_circle_after_a_tickle_is_not_said(void)
{
    start();
    scrub(0, 600, 184.0f, 224.0f, 30.0f, 9.0f);
    for (uint32_t t = 600; t < 2600; t += SAMPLE_MS) {
        const float a = 2.0f * PI * (float)(t - 600) / 1000.0f; /* twice round */
        sample(t, true, 184.0f + 60.0f * sinf(a), 224.0f - 60.0f * cosf(a));
    }
    sample(2600, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_TICKLE) == 1);
    CHECK(count_of(INPUTS_CIRCLE) == 0);
    CHECK(s_heard.count == 1);
}

static void a_tickle_is_turns_back_within_one_touch_and_nothing_else(void)
{
    /* A tickle that slows into a rub before the finger lifts is still one gesture: no caress is
     * said after it. */
    start();
    scrub(0, 400, 184.0f, 224.0f, 30.0f, 9.0f);
    for (uint32_t t = 400; t < 1900; t += SAMPLE_MS) {
        const float u = (float)(t - 400) / 1000.0f;
        sample(t, true, 184.0f + 40.0f * sinf(2.0f * PI * 2.0f * u), 224.0f);
    }
    sample(1900, false, 0.0f, 0.0f);
    CHECK(s_heard.count == 1 && s_heard.event[0].kind == INPUTS_TICKLE);
    /* Sharp corners are not turns back: a square drawn fast, twice round, tickles nobody. */
    start();
    const float corners[4][2] = {{0.0f, 0.0f}, {50.0f, 0.0f}, {50.0f, 50.0f}, {0.0f, 50.0f}};
    for (uint32_t t = 0; t < 400; t += SAMPLE_MS) {
        const float along = (float)t / 50.0f; /* a side every 50 ms: 1000 px a second */
        const int from = (int)along % 4;
        const int to = (from + 1) % 4;
        const float u = along - floorf(along);
        sample(t, true, 150.0f + corners[from][0] + (corners[to][0] - corners[from][0]) * u,
               200.0f + corners[from][1] + (corners[to][1] - corners[from][1]) * u);
    }
    sample(400, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_TICKLE) == 0);
    /* The turns back of one touch are not owed to the next: three in a touch, lifted; two in
     * another. */
    start();
    scrub(0, 170, 184.0f, 224.0f, 30.0f, 9.0f);
    sample(170, false, 0.0f, 0.0f);
    scrub(1000, 1110, 184.0f, 224.0f, 30.0f, 9.0f);
    sample(1110, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_TICKLE) == 0);
}

static void a_long_press_that_goes_on_is_said_once_more(void)
{
    /* Each touch that stays is said: two in a row, twice. */
    start();
    touch_still(0, INPUTS_LONG_HOLD_MS + 500, 180.0f, 240.0f, 2.0f);
    touch_still(INPUTS_LONG_HOLD_MS + 1500, 2 * INPUTS_LONG_HOLD_MS + 2500, 180.0f, 240.0f, 2.0f);
    CHECK(count_of(INPUTS_LONG_HOLD) == 2 && count_of(INPUTS_LONG_PRESS) == 2);
    /* Held still well beyond a long press: said again, once, while it is still held. */
    start();
    touch_still(0, INPUTS_LONG_HOLD_MS + 2000, 180.0f, 240.0f, 2.0f);
    CHECK(s_heard.count == 2);
    CHECK(s_heard.event[0].kind == INPUTS_LONG_PRESS);
    CHECK(s_heard.event[1].kind == INPUTS_LONG_HOLD);
    CHECK(s_heard.at_ms[1] >= INPUTS_LONG_HOLD_MS && s_heard.at_ms[1] <= INPUTS_LONG_HOLD_MS + 20);
    CHECK_NEAR(s_heard.event[1].x, 180.0f, 4.0f);
    /* Lifted before: only the long press. */
    start();
    touch_still(0, INPUTS_LONG_HOLD_MS - 200, 180.0f, 240.0f, 2.0f);
    CHECK(s_heard.count == 1 && s_heard.event[0].kind == INPUTS_LONG_PRESS);
    /* A finger that wandered off after its long press is no longer holding still. */
    start();
    for (uint32_t t = 0; t < 800; t += SAMPLE_MS) {
        sample(t, true, 100.0f, 100.0f);
    }
    for (uint32_t t = 800; t < INPUTS_LONG_HOLD_MS + 1000; t += SAMPLE_MS) {
        sample(t, true, 160.0f, 100.0f);
        tick(t + SAMPLE_MS / 2);
    }
    sample(INPUTS_LONG_HOLD_MS + 1000, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_LONG_HOLD) == 0 && count_of(INPUTS_LONG_PRESS) == 1);
}

static void a_long_fast_swipe_is_a_flick_not_a_caress(void)
{
    start();
    touch_line(0, 300, 20.0f, 40.0f, 340.0f, 420.0f); /* about 500 px in 300 ms */
    CHECK(count_of(INPUTS_STROKE) == 0);
    CHECK(s_heard.count == 1 && count_of(INPUTS_FLICK) == 1);
    /* Fast but winding (a wide wave across the screen): it went nowhere straight. Nothing. */
    start();
    for (uint32_t t = 0; t < 400; t += SAMPLE_MS) {
        const float u = (float)t / 400.0f;
        sample(t, true, 40.0f + 280.0f * u, 220.0f + 90.0f * sinf(2.0f * PI * 1.5f * u));
    }
    sample(400, false, 0.0f, 0.0f);
    CHECK(s_heard.count == 0);
}

static void a_circle_is_a_circle_as_soon_as_it_is_one(void)
{
    start();
    const float cx = 184.0f;
    const float cy = 224.0f;
    uint32_t t = 0;
    for (; t <= 1000; t += SAMPLE_MS) {
        const float angle = 2.0f * PI * (float)t / 1000.0f; /* one turn a second */
        sample(t, true, cx + 60.0f * cosf(angle), cy + 60.0f * sinf(angle));
    }
    sample(t, false, 0.0f, 0.0f);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_CIRCLE);
    /* 300 degrees of the turn: at about 830 ms, before the finger lifts. */
    CHECK(s_heard.at_ms[0] >= 780 && s_heard.at_ms[0] <= 900);
}

static void a_circle_drawn_the_other_way_is_one_too(void)
{
    start();
    for (uint32_t t = 0; t <= 1200; t += SAMPLE_MS) {
        const float angle = -2.0f * PI * (float)t / 1200.0f;
        sample(t, true, 184.0f + 45.0f * cosf(angle), 224.0f + 45.0f * sinf(angle));
    }
    sample(1210, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_CIRCLE) == 1);
    CHECK(count_of(INPUTS_STROKE) == 0);
}

static void a_tiny_loop_is_not_a_circle(void)
{
    start();
    /* A finger wriggling in place, round and round: two turns of 10 px in a second. */
    for (uint32_t t = 0; t <= 1000; t += SAMPLE_MS) {
        const float angle = 4.0f * PI * (float)t / 1000.0f;
        sample(t, true, 184.0f + 10.0f * cosf(angle), 224.0f + 10.0f * sinf(angle));
    }
    sample(1010, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_CIRCLE) == 0);
}

static void rubbing_back_and_forth_is_a_caress_not_a_circle(void)
{
    /* Slowly, a turn back a second: a caress. */
    start();
    for (uint32_t t = 0; t < 6000; t += SAMPLE_MS) {
        const float u = (float)t / 6000.0f;
        sample(t, true, 184.0f + 40.0f * sinf(2.0f * PI * 3.0f * u), 224.0f + 4.0f * u);
    }
    sample(6000, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_CIRCLE) == 0);
    CHECK(count_of(INPUTS_STROKE) == 1);
}

static void a_sloppy_rub_is_not_a_circle(void)
{
    /* Rubbed back and forth, the hand drifting up and down: each turn back goes one way or the
     * other at random, and counted they would add up to a circle. Slowly, it is a caress ... */
    start();
    for (uint32_t t = 0; t <= 9000; t += SAMPLE_MS) {
        const float u = (float)t / 6000.0f;
        sample(t, true, 184.0f + 40.0f * sinf(2.0f * PI * 3.0f * u),
               224.0f + 16.0f * sinf(2.0f * PI * 1.1f * u));
    }
    sample(9010, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_CIRCLE) == 0);
    CHECK(count_of(INPUTS_STROKE) == 1);
    /* ... and three times a second, a tickle: never a circle either way. */
    start();
    for (uint32_t t = 0; t <= 1500; t += SAMPLE_MS) {
        const float u = (float)t / 1000.0f;
        sample(t, true, 184.0f + 40.0f * sinf(2.0f * PI * 3.0f * u),
               224.0f + 16.0f * sinf(2.0f * PI * 1.1f * u));
    }
    sample(1510, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_CIRCLE) == 0);
    CHECK(count_of(INPUTS_TICKLE) == 1 && count_of(INPUTS_STROKE) == 0);
}

static void a_long_press_that_then_moves_is_only_a_long_press(void)
{
    start();
    for (uint32_t t = 0; t < 800; t += SAMPLE_MS) {
        sample(t, true, 100.0f, 100.0f);
    }
    touch_line(800, 1400, 100.0f, 100.0f, 200.0f, 140.0f);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_LONG_PRESS);
}

static void a_finger_the_controller_forgets_is_lifted(void)
{
    start();
    for (uint32_t t = 0; t < 100; t += SAMPLE_MS) {
        sample(t, true, 60.0f, 60.0f);
    }
    float x;
    float y;
    CHECK(gesture_finger(&s_gesture, &x, &y));
    CHECK_NEAR(x, 60.0f, 0.01f);
    /* Then nothing: no sample, no lift. */
    tick(250);
    CHECK(gesture_finger(&s_gesture, &x, &y));
    tick(320);
    CHECK(!gesture_finger(&s_gesture, &x, &y));
    /* It was short and still: a tap. */
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_TAP);
}

static void a_trembling_finger_held_does_not_draw_a_circle(void)
{
    start();
    /* A shaky hand: up to 4 px of tremor in every direction for two seconds, twice what a touch
     * controller's own noise is. */
    for (uint32_t t = 0, k = 0; t < 2000; t += SAMPLE_MS, k++) {
        const float dx = 2.5f * sinf(0.9f * (float)k) + 1.5f * sinf(2.3f * (float)k);
        const float dy = 2.5f * cosf(1.1f * (float)k) + 1.5f * cosf(1.9f * (float)k);
        sample(t, true, 200.0f + dx, 200.0f + dy);
    }
    sample(2000, false, 0.0f, 0.0f);
    CHECK(count_of(INPUTS_CIRCLE) == 0);
    CHECK(count_of(INPUTS_LONG_PRESS) == 1);
}

static void a_lift_before_any_touch_says_nothing(void)
{
    start();
    sample(0, false, 0.0f, 0.0f);
    tick(500);
    sample(600, false, 0.0f, 0.0f);
    CHECK(s_heard.count == 0);
    float x;
    float y;
    CHECK(!gesture_finger(&s_gesture, &x, &y));
}

static void positions_that_are_not_numbers_are_not_kept(void)
{
    start();
    sample(0, true, 100.0f, 100.0f);
    sample(10, true, NAN, INFINITY);
    sample(20, true, 101.0f, 100.0f);
    sample(100, false, 0.0f, 0.0f);
    CHECK(s_heard.count == 1);
    CHECK(s_heard.event[0].kind == INPUTS_TAP);
    CHECK(isfinite(s_heard.event[0].x) && isfinite(s_heard.event[0].y));
}

static void every_kind_of_event_has_a_name_of_its_own(void)
{
    /* The logs name an event by its kind: one added without a name would be logged as nothing. */
    for (int a = 0; a < INPUTS_KIND_COUNT; a++) {
        const char *name = inputs_kind_name((inputs_kind_t)a);
        CHECK(name != NULL);
        if (name == NULL) {
            continue;
        }
        CHECK(name[0] != '\0' && strcmp(name, "unknown") != 0);
        for (int b = 0; b < a; b++) {
            const char *other = inputs_kind_name((inputs_kind_t)b);
            CHECK(other == NULL || strcmp(name, other) != 0);
        }
    }
    CHECK(strcmp(inputs_kind_name(INPUTS_KIND_COUNT), "unknown") == 0);
}

int main(void)
{
    RUN(a_short_still_touch_is_a_tap);
    RUN(a_touch_held_still_is_a_long_press_while_it_is_held);
    RUN(a_finger_resting_a_moment_is_nothing);
    RUN(a_second_tap_right_after_a_first_is_a_double_tap);
    RUN(taps_further_apart_are_two_taps);
    RUN(a_slow_caress_is_a_stroke);
    RUN(a_short_fast_swipe_is_a_flick_and_says_which_way);
    RUN(a_flick_is_a_straight_swipe_that_is_no_caress);
    RUN(a_fast_scrub_is_a_tickle_while_it_goes_on);
    RUN(a_tickle_is_turning_back_often_however_fast_the_finger_goes);
    RUN(a_circle_after_a_tickle_is_not_said);
    RUN(a_tickle_is_turns_back_within_one_touch_and_nothing_else);
    RUN(a_long_press_that_goes_on_is_said_once_more);
    RUN(a_long_fast_swipe_is_a_flick_not_a_caress);
    RUN(a_circle_is_a_circle_as_soon_as_it_is_one);
    RUN(a_circle_drawn_the_other_way_is_one_too);
    RUN(a_tiny_loop_is_not_a_circle);
    RUN(rubbing_back_and_forth_is_a_caress_not_a_circle);
    RUN(a_sloppy_rub_is_not_a_circle);
    RUN(a_long_press_that_then_moves_is_only_a_long_press);
    RUN(a_finger_the_controller_forgets_is_lifted);
    RUN(a_trembling_finger_held_does_not_draw_a_circle);
    RUN(a_lift_before_any_touch_says_nothing);
    RUN(positions_that_are_not_numbers_are_not_kept);
    RUN(every_kind_of_event_has_a_name_of_its_own);
    RUN(the_same_motion_is_read_alike_on_larger_pixels);
    return test_summary("test_gesture");
}
