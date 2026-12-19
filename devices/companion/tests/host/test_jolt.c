/* sources: components/inputs/src */
/* Jolts, measured: what the bring-up trace says of a knock, of a device set down, of a shake.
 * Samples at 100 Hz, what moves the device beyond gravity, in g. */
#include "inputs/jolt.h"

#include <math.h>
#include <string.h>

#include "constants.h"
#include "test.h"

#define SAMPLE_MS 10u

static jolt_trace_t s_trace;
static jolt_t s_heard[8];
static uint32_t s_at_ms[8];
static int s_count;
static uint32_t s_now_ms;

static void start(void)
{
    jolt_config_t cfg;
    jolt_config_default(&cfg);
    jolt_init(&s_trace, &cfg);
    memset(s_heard, 0, sizeof(s_heard));
    s_count = 0;
    s_now_ms = 0;
}

static void sample(float x, float y, float z, bool at_rest)
{
    const float moved[3] = {x, y, z};
    jolt_t jolt;
    if (jolt_feed(&s_trace, (uint64_t)s_now_ms * 1000u, moved, at_rest, &jolt) && s_count < 8) {
        s_heard[s_count] = jolt;
        s_at_ms[s_count] = s_now_ms;
        s_count++;
    }
    s_now_ms += SAMPLE_MS;
}

static void quiet(uint32_t duration_ms, bool at_rest)
{
    for (uint32_t t = 0; t < duration_ms; t += SAMPLE_MS) {
        sample(0.01f, -0.01f, 0.02f, at_rest);
    }
}

static void a_knock_is_one_short_jolt_with_its_figures(void)
{
    /* The device at rest; a knock on the table beside it: three samples, the hardest 1.2 g
     * along z. Said once it is over, and no sooner. */
    start();
    quiet(1000, true);
    sample(0.1f, 0.0f, 0.6f, true);
    sample(0.2f, 0.1f, -1.2f, false);
    sample(0.0f, 0.1f, 0.4f, false);
    CHECK(s_count == 0);
    quiet((uint32_t)INPUTS_JOLT_QUIET_MS + 50, false);
    CHECK(s_count == 1);
    CHECK_NEAR(s_heard[0].peak_g, 1.2f, 0.001f);
    CHECK(s_heard[0].axis == 2);
    CHECK_NEAR(s_heard[0].duration_ms, 20.0f, 0.5f);
    CHECK(s_heard[0].rested);
    CHECK(s_at_ms[0] >= 1020 + (uint32_t)INPUTS_JOLT_QUIET_MS);
    quiet(2000, true);
    CHECK(s_count == 1);
}

static void two_knocks_are_two_jolts_and_a_shake_is_one_long_one(void)
{
    start();
    quiet(500, true);
    sample(0.0f, 0.9f, 0.0f, true);
    quiet((uint32_t)INPUTS_JOLT_QUIET_MS + 100, false);
    sample(-0.7f, 0.0f, 0.0f, false);
    quiet((uint32_t)INPUTS_JOLT_QUIET_MS + 100, false);
    CHECK(s_count == 2);
    CHECK(s_heard[0].axis == 1 && s_heard[0].rested);
    CHECK(s_heard[1].axis == 0 && !s_heard[1].rested);
    CHECK_NEAR(s_heard[1].peak_g, 0.7f, 0.001f);
    /* Shaken for a second, with dips under the level shorter than a jolt's end: one jolt. */
    start();
    quiet(300, false);
    for (uint32_t t = 0; t < 1000; t += SAMPLE_MS) {
        sample(1.5f * sinf(0.02f * 3.14159f * (float)t), 0.0f, 0.0f, false);
    }
    quiet((uint32_t)INPUTS_JOLT_QUIET_MS + 50, false);
    CHECK(s_count == 1);
    CHECK(s_heard[0].duration_ms > 900.0f && s_heard[0].duration_ms < 1010.0f);
    CHECK_NEAR(s_heard[0].peak_g, 1.5f * 0.951f, 0.01f); /* its hardest sample */
}

static void what_stays_under_the_level_is_no_jolt_and_no_number_is_no_sample(void)
{
    start();
    for (uint32_t t = 0; t < 3000; t += SAMPLE_MS) {
        sample(0.9f * INPUTS_JOLT_LEVEL_G, 0.0f, 0.0f, true);
    }
    CHECK(s_count == 0);
    /* Just over it, on one sample: a jolt of no length. */
    sample(1.1f * INPUTS_JOLT_LEVEL_G, 0.0f, 0.0f, true);
    quiet((uint32_t)INPUTS_JOLT_QUIET_MS + 50, true);
    CHECK(s_count == 1);
    CHECK_NEAR(s_heard[0].duration_ms, 0.0f, 0.5f);
    /* Samples that are no numbers are not samples: they neither start a jolt nor end one. */
    start();
    quiet(200, true);
    sample(NAN, 0.0f, 0.0f, true);
    sample(0.0f, INFINITY, 0.0f, true);
    quiet(500, true);
    CHECK(s_count == 0);
    sample(0.0f, 0.0f, 0.8f, true);
    sample(NAN, NAN, NAN, false);
    quiet((uint32_t)INPUTS_JOLT_QUIET_MS + 50, false);
    CHECK(s_count == 1);
    CHECK_NEAR(s_heard[0].peak_g, 0.8f, 0.001f);
}

int main(void)
{
    RUN(a_knock_is_one_short_jolt_with_its_figures);
    RUN(two_knocks_are_two_jolts_and_a_shake_is_one_long_one);
    RUN(what_stays_under_the_level_is_no_jolt_and_no_number_is_no_sample);
    return test_summary("test_jolt");
}
