/* sources: components/inputs/src */
/* Motions of the device, from traces of accelerometer samples at 100 Hz, in g, in the screen's
 * axes. An accelerometer at rest reads 1 g pointing up. */
#include "inputs/motion.h"

#include <math.h>
#include <string.h>

#include "constants.h"
#include "test.h"

#define PI 3.14159265f
#define SAMPLE_MS 10u

static motion_t s_motion;

typedef struct {
    inputs_event_t event[32];
    uint32_t at_ms[32];
    int count;
} heard_t;

static heard_t s_heard;
static uint32_t s_now_ms;

static void start(void)
{
    motion_config_t cfg;
    motion_config_default(&cfg);
    motion_init(&s_motion, &cfg);
    memset(&s_heard, 0, sizeof(s_heard));
    s_now_ms = 0;
}

static void sample(float ax, float ay, float az)
{
    inputs_event_t out[INPUTS_MAX_EVENTS];
    const int count = motion_feed(&s_motion, (uint64_t)s_now_ms * 1000u, ax, ay, az, out);
    for (int i = 0; i < count && s_heard.count < 32; i++) {
        s_heard.event[s_heard.count] = out[i];
        s_heard.at_ms[s_heard.count] = s_now_ms;
        s_heard.count++;
    }
    s_now_ms += SAMPLE_MS;
}

/* The same posture for a while, with the sensor's own noise (about 0.01 g). */
static void hold(float ax, float ay, float az, uint32_t duration_ms)
{
    for (uint32_t t = 0; t < duration_ms; t += SAMPLE_MS) {
        const float k = (float)(s_now_ms / SAMPLE_MS);
        sample(ax + 0.01f * sinf(1.3f * k), ay + 0.01f * sinf(2.1f * k),
               az + 0.01f * cosf(1.7f * k));
    }
}

static int count_of(inputs_kind_t kind)
{
    int count = 0;
    for (int i = 0; i < s_heard.count; i++) {
        count += s_heard.event[i].kind == kind ? 1 : 0;
    }
    return count;
}

static uint32_t first(inputs_kind_t kind)
{
    for (int i = 0; i < s_heard.count; i++) {
        if (s_heard.event[i].kind == kind) {
            return s_heard.at_ms[i];
        }
    }
    return UINT32_MAX;
}

static void a_device_at_rest_says_nothing_and_knows_which_way_is_up(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 10000);
    CHECK(s_heard.count == 0);
    float gx;
    float gy;
    float gz;
    motion_gravity(&s_motion, &gx, &gy, &gz);
    CHECK_NEAR(gx, 0.0f, 0.02f);
    CHECK_NEAR(gy, 0.0f, 0.02f);
    CHECK_NEAR(gz, 1.0f, 0.02f);
}

static void standing_upright_gravity_follows_the_screen(void)
{
    /* Standing on its edge, the bottom of the screen down: up is towards the top of the screen. */
    start();
    hold(0.0f, -1.0f, 0.0f, 3000);
    float gx;
    float gy;
    float gz;
    motion_gravity(&s_motion, &gx, &gy, &gz);
    CHECK_NEAR(gy, -1.0f, 0.02f);
    /* Tilted to the right by 20 degrees, it follows within half a second, smoothly. */
    const float s = sinf(20.0f * PI / 180.0f);
    const float c = cosf(20.0f * PI / 180.0f);
    hold(-s, -c, 0.0f, 150);
    motion_gravity(&s_motion, &gx, &gy, &gz);
    CHECK(gx < -0.05f && gx > -0.30f);
    hold(-s, -c, 0.0f, 1500);
    motion_gravity(&s_motion, &gx, &gy, &gz);
    CHECK_NEAR(gx, -s, 0.02f);
}

static void the_posture_follows_a_turn_quickly_and_gravity_slowly(void)
{
    start();
    hold(0.0f, -1.0f, 0.0f, 2000);
    /* Turned on its side, the right edge down: up is now towards the left of the screen. */
    hold(-1.0f, 0.0f, 0.0f, 100);
    float px;
    float py;
    float pz;
    float gx;
    float gy;
    float gz;
    motion_posture(&s_motion, &px, &py, &pz);
    motion_gravity(&s_motion, &gx, &gy, &gz);
    /* A tenth of a second later the posture is there, what the eyes feel; gravity, smoothed for
     * tilts and rests, is still on its way. */
    CHECK(px < -0.85f);
    CHECK(gx > -0.5f);
}

static void a_shake_is_one_shake(void)
{
    start();
    hold(0.0f, -1.0f, 0.0f, 1000);
    /* Shaken left and right four times a second for a second and a half. */
    for (uint32_t t = 0; t < 1500; t += SAMPLE_MS) {
        sample(1.6f * sinf(2.0f * PI * 4.0f * (float)t / 1000.0f), -1.0f, 0.0f);
    }
    hold(0.0f, -1.0f, 0.0f, 1000);
    CHECK(count_of(INPUTS_SHAKE) == 1);
    /* Recognized within half a second of the first swing. */
    CHECK(first(INPUTS_SHAKE) >= 1000 && first(INPUTS_SHAKE) <= 1500);
}

static void a_long_shake_is_a_shake_now_and_then_not_at_every_swing(void)
{
    start();
    for (uint32_t t = 0; t < 8000; t += SAMPLE_MS) {
        sample(0.0f, -1.0f + 1.5f * sinf(2.0f * PI * 5.0f * (float)t / 1000.0f), 0.0f);
    }
    /* Eight seconds of shaking: one shake, then one after each quiet time. */
    CHECK(count_of(INPUTS_SHAKE) >= 2 && count_of(INPUTS_SHAKE) <= 4);
}

static void swinging_it_slowly_is_not_a_shake(void)
{
    start();
    /* Carried in a swinging hand: strong swings, but one each way per second. */
    for (uint32_t t = 0; t < 5000; t += SAMPLE_MS) {
        sample(1.2f * sinf(2.0f * PI * (float)t / 1000.0f), -1.0f, 0.0f);
    }
    CHECK(count_of(INPUTS_SHAKE) == 0);
}

static void walking_with_it_is_not_a_shake(void)
{
    start();
    /* Held in the hand of someone walking: quick, but light, jolts. */
    for (uint32_t t = 0; t < 5000; t += SAMPLE_MS) {
        sample(0.0f, -1.0f + 0.4f * sinf(2.0f * PI * 4.0f * (float)t / 1000.0f), 0.0f);
    }
    CHECK(count_of(INPUTS_SHAKE) == 0);
}

static void a_knock_is_not_a_shake(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 1000);
    for (int i = 0; i < 4; i++) {
        sample(0.1f, 0.0f, 3.0f); /* bumped once, hard */
    }
    hold(0.0f, 0.0f, 1.0f, 1000);
    CHECK(count_of(INPUTS_SHAKE) == 0);
}

static void a_gentle_sway_is_not_a_shake(void)
{
    start();
    for (uint32_t t = 0; t < 5000; t += SAMPLE_MS) {
        const float angle = 0.3f * sinf(2.0f * PI * (float)t / 1000.0f); /* rocked, once a second */
        sample(-sinf(angle), -cosf(angle), 0.0f);
    }
    CHECK(count_of(INPUTS_SHAKE) == 0);
}

static void a_fall_is_a_fall_and_a_dip_is_not(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 1000);
    /* A dip of 60 ms: a bump, not a fall. */
    hold(0.0f, 0.0f, 0.1f, 60);
    hold(0.0f, 0.0f, 1.0f, 500);
    CHECK(count_of(INPUTS_FREEFALL) == 0);
    /* Falling for a quarter of a second, then landing. */
    hold(0.02f, 0.03f, 0.05f, 250);
    for (int i = 0; i < 5; i++) {
        sample(0.5f, 0.3f, 3.5f); /* the landing */
    }
    hold(0.0f, 0.0f, 1.0f, 1000);
    CHECK(count_of(INPUTS_FREEFALL) == 1);
    CHECK(first(INPUTS_FREEFALL) >= 1680 && first(INPUTS_FREEFALL) <= 1720);
}

static void lying_face_down_for_two_seconds_then_turned_back(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 2000);
    hold(0.0f, 0.0f, -1.0f, 1500);
    CHECK(count_of(INPUTS_FACE_DOWN) == 0); /* not yet: it might be passing through */
    hold(0.0f, 0.0f, -1.0f, 2000);
    CHECK(count_of(INPUTS_FACE_DOWN) == 1);
    CHECK(count_of(INPUTS_FACE_UP) == 0);
    /* Turned back up. */
    hold(0.0f, 0.0f, 1.0f, 1500);
    CHECK(count_of(INPUTS_FACE_UP) == 1);
    CHECK(count_of(INPUTS_FACE_DOWN) == 1);
}

static void picked_up_after_a_rest(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 4000);
    /* Tilted up by 40 degrees over a quarter of a second: lifted from the table. */
    for (uint32_t t = 0; t < 250; t += SAMPLE_MS) {
        const float angle = 40.0f * PI / 180.0f * (float)t / 250.0f;
        sample(0.0f, -sinf(angle), cosf(angle));
    }
    hold(0.0f, -sinf(40.0f * PI / 180.0f), cosf(40.0f * PI / 180.0f), 500);
    CHECK(count_of(INPUTS_PICKUP) == 1);
    CHECK(first(INPUTS_PICKUP) <= 4250);
}

static void lifted_straight_up_is_picked_up(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 4000);
    /* Raised from the table without tilting it: pushed up, then slowed down. */
    hold(0.0f, 0.0f, 1.4f, 150);
    hold(0.0f, 0.0f, 0.7f, 150);
    hold(0.0f, 0.0f, 1.0f, 500);
    CHECK(count_of(INPUTS_PICKUP) == 1);
}

static void picked_up_slowly_is_still_picked_up(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 4000);
    /* Lifted gently: 40 degrees over two seconds, too slow to be felt as a jolt. */
    for (uint32_t t = 0; t < 2000; t += SAMPLE_MS) {
        const float angle = 40.0f * PI / 180.0f * (float)t / 2000.0f;
        sample(0.0f, -sinf(angle), cosf(angle));
    }
    CHECK(count_of(INPUTS_PICKUP) == 1);
}

static void a_tap_on_the_screen_is_not_a_pickup(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 4000);
    /* A finger tapping the screen jolts the device for a few hundredths of a second. */
    sample(0.05f, 0.02f, 1.6f);
    sample(-0.04f, 0.0f, 0.6f);
    sample(0.0f, 0.01f, 1.2f);
    hold(0.0f, 0.0f, 1.0f, 1000);
    CHECK(count_of(INPUTS_PICKUP) == 0);
}

static void no_pickup_without_a_rest_first(void)
{
    start();
    /* Carried around: it never rests, so being moved is nothing new. */
    for (uint32_t t = 0; t < 6000; t += SAMPLE_MS) {
        const float angle = 0.5f * sinf(2.0f * PI * 0.7f * (float)t / 1000.0f);
        sample(0.2f * sinf(2.0f * PI * 1.3f * (float)t / 1000.0f), -sinf(angle), cosf(angle));
    }
    CHECK(count_of(INPUTS_PICKUP) == 0);
}

/* What the gyroscope's offset is learned from: still while nothing moves the device, not while
 * it is carried or swung. */
static void the_device_is_still_while_nothing_moves_it(void)
{
    start();
    hold(0.0f, -1.0f, 0.0f, 1000); /* upright on a stand */
    CHECK(motion_still(&s_motion));
    for (int i = 0; i < 20; i++) {
        const float swing = 0.4f * sinf(2.0f * PI * (float)i / 20.0f);
        sample(swing, -1.0f, 0.0f);
    }
    CHECK(!motion_still(&s_motion));
    hold(0.0f, -1.0f, 0.0f, 1500);
    CHECK(motion_still(&s_motion));
}

/* A fall of a quarter of a second, and its landing. */
static void fall(void)
{
    hold(0.02f, 0.03f, 0.05f, 250);
    for (int i = 0; i < 5; i++) {
        sample(0.5f, 0.3f, 3.5f);
    }
}

static void at_rest_after_a_fall_is_a_landing_said_once(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 1000);
    fall();
    hold(0.0f, 0.0f, 1.0f, 4000);
    CHECK(count_of(INPUTS_FREEFALL) == 1);
    CHECK(count_of(INPUTS_LANDED) == 1);
    /* Not as it lands: once it has lain still for a while. */
    CHECK(first(INPUTS_LANDED) >= first(INPUTS_FREEFALL) + INPUTS_LANDED_MS);
    hold(0.0f, 0.0f, 1.0f, 20000);
    CHECK(count_of(INPUTS_LANDED) == 1);
    /* A second fall, a second landing. */
    fall();
    hold(0.0f, 0.0f, 1.0f, 4000);
    CHECK(count_of(INPUTS_LANDED) == 2);
    /* A rest that follows no fall is no landing; nor is a dip too short to be a fall. */
    start();
    hold(0.0f, 0.0f, 1.0f, 3000);
    hold(0.0f, 0.0f, 0.1f, 60);
    hold(0.0f, 0.0f, 1.0f, 8000);
    CHECK(count_of(INPUTS_LANDED) == 0);
}

static void a_fall_that_ends_in_a_hand_that_carries_it_off_is_no_landing(void)
{
    /* Caught, and carried about for longer than a landing is waited for: when it is put down at
     * last, the fall is an old story. */
    start();
    hold(0.0f, 0.0f, 1.0f, 1000);
    fall();
    for (uint32_t t = 0; t < (uint32_t)INPUTS_LANDED_WITHIN_MS + 2000; t += SAMPLE_MS) {
        const float sway = 0.25f * sinf(2.0f * PI * 2.0f * (float)t / 1000.0f);
        sample(sway, 0.1f * sway, 1.0f);
    }
    hold(0.0f, 0.0f, 1.0f, 6000);
    CHECK(count_of(INPUTS_FREEFALL) == 1);
    CHECK(count_of(INPUTS_LANDED) == 0);
    /* Carried a moment only, then put down: a landing. */
    start();
    hold(0.0f, 0.0f, 1.0f, 1000);
    fall();
    for (uint32_t t = 0; t < 1500; t += SAMPLE_MS) {
        const float sway = 0.25f * sinf(2.0f * PI * 2.0f * (float)t / 1000.0f);
        sample(sway, 0.1f * sway, 1.0f);
    }
    hold(0.0f, 0.0f, 1.0f, 3000);
    CHECK(count_of(INPUTS_LANDED) == 1);
}

static void kept_upside_down_for_a_while_is_said_once_a_stay(void)
{
    /* Standing, then turned over (up is towards the bottom of the screen). */
    start();
    hold(0.0f, -1.0f, 0.0f, 2000);
    hold(0.0f, 1.0f, 0.0f, (uint32_t)INPUTS_UPSIDE_MS - 500);
    CHECK(count_of(INPUTS_UPSIDE_DOWN) == 0); /* a moment upside down is nothing */
    hold(0.0f, 1.0f, 0.0f, 1500);
    CHECK(count_of(INPUTS_UPSIDE_DOWN) == 1);
    hold(0.0f, 1.0f, 0.0f, 30000);
    CHECK(count_of(INPUTS_UPSIDE_DOWN) == 1); /* once a stay, however long */
    hold(0.0f, -1.0f, 0.0f, 3000);
    hold(0.0f, 1.0f, 0.0f, (uint32_t)INPUTS_UPSIDE_MS + 1500);
    CHECK(count_of(INPUTS_UPSIDE_DOWN) == 2);
    /* Leaning thirty degrees from upside down, it still is; on a side, lying on its back or on
     * its face, standing, it is not. */
    start();
    hold(0.5f, 0.866f, 0.0f, (uint32_t)INPUTS_UPSIDE_MS + 2000);
    CHECK(count_of(INPUTS_UPSIDE_DOWN) == 1);
    const float others[][3] = {
        {1.0f, 0.0f, 0.0f}, {0.0f, 0.0f, 1.0f}, {0.0f, 0.0f, -1.0f}, {0.0f, -1.0f, 0.0f},
        {0.866f, 0.5f, 0.0f},
    };
    for (unsigned i = 0; i < sizeof(others) / sizeof(others[0]); i++) {
        start();
        hold(others[i][0], others[i][1], others[i][2], (uint32_t)INPUTS_UPSIDE_MS + 4000);
        CHECK(count_of(INPUTS_UPSIDE_DOWN) == 0);
    }
    /* Falling upside down is falling: which way is up is not known then. */
    start();
    hold(0.0f, 0.05f, 0.0f, (uint32_t)INPUTS_UPSIDE_MS + 4000);
    CHECK(count_of(INPUTS_UPSIDE_DOWN) == 0);
}

static void samples_that_are_not_numbers_are_ignored(void)
{
    start();
    hold(0.0f, 0.0f, 1.0f, 1000);
    for (int i = 0; i < 50; i++) {
        sample(NAN, INFINITY, -INFINITY);
    }
    hold(0.0f, 0.0f, 1.0f, 500);
    float gx;
    float gy;
    float gz;
    motion_gravity(&s_motion, &gx, &gy, &gz);
    CHECK(isfinite(gx) && isfinite(gy) && isfinite(gz));
    CHECK_NEAR(gz, 1.0f, 0.02f);
    CHECK(s_heard.count == 0);
}

int main(void)
{
    RUN(a_device_at_rest_says_nothing_and_knows_which_way_is_up);
    RUN(standing_upright_gravity_follows_the_screen);
    RUN(the_posture_follows_a_turn_quickly_and_gravity_slowly);
    RUN(a_shake_is_one_shake);
    RUN(a_long_shake_is_a_shake_now_and_then_not_at_every_swing);
    RUN(swinging_it_slowly_is_not_a_shake);
    RUN(walking_with_it_is_not_a_shake);
    RUN(a_knock_is_not_a_shake);
    RUN(a_gentle_sway_is_not_a_shake);
    RUN(a_fall_is_a_fall_and_a_dip_is_not);
    RUN(lying_face_down_for_two_seconds_then_turned_back);
    RUN(picked_up_after_a_rest);
    RUN(lifted_straight_up_is_picked_up);
    RUN(picked_up_slowly_is_still_picked_up);
    RUN(a_tap_on_the_screen_is_not_a_pickup);
    RUN(no_pickup_without_a_rest_first);
    RUN(the_device_is_still_while_nothing_moves_it);
    RUN(at_rest_after_a_fall_is_a_landing_said_once);
    RUN(a_fall_that_ends_in_a_hand_that_carries_it_off_is_no_landing);
    RUN(kept_upside_down_for_a_while_is_said_once_a_stay);
    RUN(samples_that_are_not_numbers_are_ignored);
    return test_summary("test_motion");
}
