/* sources: components/inputs/src */
/* Turns of the device, from traces of gyroscope samples at 100 Hz, in degrees per second. A real
 * gyroscope reads a few degrees per second at rest (its offset) and a little noise. */
#include "inputs/rotation.h"

#include <math.h>
#include <string.h>

#include "constants.h"
#include "test.h"

#define SAMPLE_MS 10u

static rotation_t s_rotation;

typedef struct {
    inputs_event_t event[16];
    int count;
} heard_t;

static heard_t s_heard;
static uint32_t s_now_ms;

/* The gyroscope's own offset at rest, as a real one has: what the module must learn. */
static const float k_offset[3] = {2.6f, -1.9f, 0.8f};

static void start(void)
{
    rotation_config_t cfg;
    rotation_config_default(&cfg);
    rotation_init(&s_rotation, &cfg);
    memset(&s_heard, 0, sizeof(s_heard));
    s_now_ms = 0;
}

/* One sample: the device turning at these rates, read with the offset and a little noise. */
static void sample(const float turning[3], bool still)
{
    const float k = (float)(s_now_ms / SAMPLE_MS);
    const float noise[3] = {0.08f * sinf(1.3f * k), 0.08f * sinf(2.1f * k), 0.08f * cosf(1.7f * k)};
    float read[3];
    for (int axis = 0; axis < 3; axis++) {
        read[axis] = turning[axis] + k_offset[axis] + noise[axis];
    }
    inputs_event_t out[INPUTS_MAX_EVENTS];
    const int count = rotation_feed(&s_rotation, (uint64_t)s_now_ms * 1000u, read, still, out);
    for (int i = 0; i < count && s_heard.count < 16; i++) {
        s_heard.event[s_heard.count++] = out[i];
    }
    s_now_ms += SAMPLE_MS;
}

static void hold(const float turning[3], bool still, uint32_t duration_ms)
{
    for (uint32_t t = 0; t < duration_ms; t += SAMPLE_MS) {
        sample(turning, still);
    }
}

static int spins(void)
{
    int count = 0;
    for (int i = 0; i < s_heard.count; i++) {
        count += s_heard.event[i].kind == INPUTS_SPIN ? 1 : 0;
    }
    return count;
}

static const float k_none[3] = {0.0f, 0.0f, 0.0f};

/* Before the device has been still once, its offset is not known: no turn is told, rather than
 * a turn that is only the offset (the eyes would drift). A steady turn feels still to the
 * accelerometer: it is never taken for the offset. */
static void nothing_is_told_before_the_offset_is_known(void)
{
    start();
    const float moving[3] = {0.0f, 40.0f, 0.0f};
    hold(moving, false, 1000);
    hold(moving, true, 1000);
    float rates[3];
    rotation_rates(&s_rotation, rates);
    CHECK(rates[0] == 0.0f && rates[1] == 0.0f && rates[2] == 0.0f);
    CHECK(!rotation_ready(&s_rotation));
    hold(k_none, true, INPUTS_GYRO_FIRST_MS + 20u);
    CHECK(rotation_ready(&s_rotation));
}

/* Still for a moment, the offset is learned: at rest the rates read nothing, turning they read
 * the turn alone. */
static void the_offset_is_learned_while_the_device_is_still(void)
{
    start();
    hold(k_none, true, 1000);
    float rates[3];
    rotation_rates(&s_rotation, rates);
    CHECK(fabsf(rates[0]) < 0.01f && fabsf(rates[1]) < 0.01f && fabsf(rates[2]) < 0.01f);
    const float turning[3] = {-30.0f, 60.0f, 10.0f};
    hold(turning, false, 200);
    rotation_rates(&s_rotation, rates);
    for (int axis = 0; axis < 3; axis++) {
        const float expected = fabsf(turning[axis]) - INPUTS_GYRO_DEADBAND_DPS;
        CHECK(fabsf(fabsf(rates[axis]) - expected) < 0.5f);
        CHECK(rates[axis] * turning[axis] > 0.0f);
    }
}

/* A slow turn while the accelerometer feels nothing (a hand turning the device smoothly) is a
 * turn: it never becomes the offset. */
static void a_slow_turn_is_never_taken_for_the_offset(void)
{
    start();
    hold(k_none, true, 1000);
    const float slow[3] = {0.0f, 8.0f, 0.0f};
    hold(slow, true, 3000);
    float rates[3];
    rotation_rates(&s_rotation, rates);
    CHECK(rates[1] > 8.0f - INPUTS_GYRO_DEADBAND_DPS - 0.5f);
}

/* Below the noise of the sensor a rate is nothing, and the cut is soft: a rate just above it
 * reads just above nothing, never a jump. */
static void rates_below_the_noise_read_nothing(void)
{
    start();
    hold(k_none, true, 1000);
    const float creeping[3] = {0.5f * INPUTS_GYRO_DEADBAND_DPS, 0.0f, 0.0f};
    hold(creeping, false, 100);
    float rates[3];
    rotation_rates(&s_rotation, rates);
    CHECK(rates[0] == 0.0f);
    const float above[3] = {INPUTS_GYRO_DEADBAND_DPS + 0.3f, 0.0f, 0.0f};
    hold(above, false, 100);
    rotation_rates(&s_rotation, rates);
    CHECK(rates[0] > 0.1f && rates[0] < 0.6f);
}

/* Twirled in the hand, about any axis, the device spins: told once, then not again at once. */
static void a_twirl_is_a_spin(void)
{
    for (int axis = 0; axis < 3; axis++) {
        start();
        hold(k_none, true, 1000);
        float twirl[3] = {0.0f, 0.0f, 0.0f};
        twirl[axis] = axis == 1 ? -600.0f : 600.0f; /* nearly two turns a second */
        hold(twirl, false, 1500);
        CHECK(spins() == 1);
    }
}

/* A flick of the wrist turns fast but briefly: no spin. Nor does a slow, long turn. */
static void a_flick_or_a_slow_turn_is_no_spin(void)
{
    start();
    hold(k_none, true, 1000);
    const float flick[3] = {0.0f, 900.0f, 0.0f};
    hold(flick, false, 150);
    hold(k_none, false, 500);
    const float back[3] = {0.0f, -900.0f, 0.0f};
    hold(back, false, 150);
    hold(k_none, false, 500);
    const float slow[3] = {0.0f, 0.0f, 90.0f};
    hold(slow, false, 6000);
    CHECK(spins() == 0);
}

/* Spinning on, a second spin is told only once the first is long past. */
static void spins_are_told_apart(void)
{
    start();
    hold(k_none, true, 1000);
    const float twirl[3] = {0.0f, 0.0f, 700.0f};
    hold(twirl, false, INPUTS_SPIN_QUIET_MS / 2u);
    CHECK(spins() == 1);
    hold(twirl, false, INPUTS_SPIN_QUIET_MS);
    CHECK(spins() == 2);
}

/* Readings that are not numbers are ignored: neither the offset nor the rates take them. */
static void readings_that_are_not_numbers_are_ignored(void)
{
    start();
    hold(k_none, true, 1000);
    inputs_event_t out[INPUTS_MAX_EVENTS];
    const float broken[3] = {NAN, INFINITY, -INFINITY};
    for (int i = 0; i < 50; i++) {
        rotation_feed(&s_rotation, (uint64_t)s_now_ms * 1000u, broken, true, out);
        s_now_ms += SAMPLE_MS;
    }
    float rates[3];
    rotation_rates(&s_rotation, rates);
    CHECK(isfinite(rates[0]) && isfinite(rates[1]) && isfinite(rates[2]));
    const float turning[3] = {0.0f, 50.0f, 0.0f};
    hold(turning, false, 100);
    rotation_rates(&s_rotation, rates);
    CHECK(fabsf(rates[1] - (50.0f - INPUTS_GYRO_DEADBAND_DPS)) < 0.5f);
}

int main(void)
{
    RUN(nothing_is_told_before_the_offset_is_known);
    RUN(the_offset_is_learned_while_the_device_is_still);
    RUN(a_slow_turn_is_never_taken_for_the_offset);
    RUN(rates_below_the_noise_read_nothing);
    RUN(a_twirl_is_a_spin);
    RUN(a_flick_or_a_slow_turn_is_no_spin);
    RUN(spins_are_told_apart);
    RUN(readings_that_are_not_numbers_are_ignored);
    return test_summary("test_rotation");
}
