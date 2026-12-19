/* sources: components/eyes_core/src */
/* The damped spring: it reaches its target, bounces by its damping and no more, settles fast,
 * and moves the same whatever the frame time. */
#include "eyes/eyes_spring.h"

#include "test.h"

#define PI 3.14159265f
#define DAMPING 0.6f

static const eyes_spring_params_t k_params = {.frequency_hz = 4.0f, .damping_ratio = DAMPING};

typedef struct {
    float peak;
    float last_outside_band_s;
    float final;
} run_t;

/* Overshoot of an under-damped second-order system, as a share of the step. */
static float analytic_overshoot(float damping)
{
    return expf(-PI * damping / sqrtf(1.0f - damping * damping));
}

static run_t run_from_zero_to_one(float dt_s, float duration_s)
{
    eyes_spring_t spring = {.value = 0.0f, .velocity = 0.0f, .target = 1.0f};
    run_t run = {.peak = 0.0f, .last_outside_band_s = 0.0f, .final = 0.0f};
    for (float t = dt_s; t <= duration_s; t += dt_s) {
        eyes_spring_step(&spring, &k_params, dt_s);
        if (spring.value > run.peak) {
            run.peak = spring.value;
        }
        if (fabsf(spring.value - 1.0f) > 0.001f) {
            run.last_outside_band_s = t;
        }
    }
    run.final = spring.value;
    return run;
}

static void spring_reaches_its_target(void)
{
    const run_t run = run_from_zero_to_one(1.0f / 60.0f, 2.0f);
    CHECK_NEAR(run.final, 1.0f, 0.001f);
}

static void spring_overshoots_by_its_damping_and_no_more(void)
{
    const run_t run = run_from_zero_to_one(1.0f / 60.0f, 2.0f);
    CHECK(run.peak > 1.0f);
    CHECK_NEAR(run.peak - 1.0f, analytic_overshoot(DAMPING), 0.01f);
}

static void spring_settles_within_600_ms(void)
{
    const run_t run = run_from_zero_to_one(1.0f / 60.0f, 2.0f);
    CHECK(run.final > 0.5f);
    CHECK(run.last_outside_band_s < 0.6f);
}

static void spring_motion_does_not_depend_on_the_frame_time(void)
{
    const float steps_ms[] = {1.0f, 4.0f, 8.0f, 16.6667f, 33.0f};
    for (unsigned i = 0; i < sizeof(steps_ms) / sizeof(steps_ms[0]); i++) {
        const run_t run = run_from_zero_to_one(steps_ms[i] / 1000.0f, 2.0f);
        CHECK_NEAR(run.final, 1.0f, 0.001f);
        CHECK_NEAR(run.peak - 1.0f, analytic_overshoot(DAMPING), 0.01f);
    }
}

static void spring_ignores_a_step_that_is_not_positive(void)
{
    eyes_spring_t spring = {.value = 0.3f, .velocity = 2.0f, .target = 1.0f};
    eyes_spring_step(&spring, &k_params, 0.0f);
    eyes_spring_step(&spring, &k_params, -1.0f);
    CHECK_NEAR(spring.value, 0.3f, 0.0f);
    CHECK_NEAR(spring.velocity, 2.0f, 0.0f);
}

static void critically_damped_spring_does_not_overshoot(void)
{
    const eyes_spring_params_t critical = {.frequency_hz = 4.0f, .damping_ratio = 1.0f};
    eyes_spring_t spring = {.value = 0.0f, .velocity = 0.0f, .target = 1.0f};
    float peak = 0.0f;
    for (int i = 0; i < 120; i++) {
        eyes_spring_step(&spring, &critical, 1.0f / 60.0f);
        if (spring.value > peak) {
            peak = spring.value;
        }
    }
    CHECK(peak <= 1.001f);
    CHECK_NEAR(spring.value, 1.0f, 0.001f);
}

static void over_damped_spring_creeps_to_its_target_without_overshoot(void)
{
    const eyes_spring_params_t heavy = {.frequency_hz = 4.0f, .damping_ratio = 2.0f};
    eyes_spring_t spring = {.value = 0.0f, .velocity = 0.0f, .target = 1.0f};
    float peak = 0.0f;
    for (int i = 0; i < 300; i++) {
        eyes_spring_step(&spring, &heavy, 1.0f / 60.0f);
        if (spring.value > peak) {
            peak = spring.value;
        }
    }
    CHECK(peak <= 1.0005f);
    CHECK_NEAR(spring.value, 1.0f, 0.001f);
}

static void two_half_steps_equal_one_whole_step(void)
{
    eyes_spring_t whole = {.value = 0.0f, .velocity = 3.0f, .target = 1.0f};
    eyes_spring_t halves = whole;
    eyes_spring_step(&whole, &k_params, 0.02f);
    eyes_spring_step(&halves, &k_params, 0.01f);
    eyes_spring_step(&halves, &k_params, 0.01f);
    CHECK_NEAR(halves.value, whole.value, 0.0001f);
    CHECK_NEAR(halves.velocity, whole.velocity, 0.001f);
}

static void a_very_long_step_lands_on_the_target(void)
{
    /* A stalled frame or a clock jump: the spring is simply where it was going. */
    eyes_spring_t spring = {.value = 0.0f, .velocity = 5.0f, .target = 1.0f};
    eyes_spring_step(&spring, &k_params, 3600.0f);
    CHECK_NEAR(spring.value, 1.0f, 0.001f);
    CHECK_NEAR(spring.velocity, 0.0f, 0.001f);
}

static void a_spring_comes_to_a_complete_rest(void)
{
    /* A value that decays for ever ends in denormal floats, which a microcontroller computes
     * slowly: within a hair of its target, a spring is simply at rest. */
    eyes_spring_t spring = {.value = 1.0f, .velocity = 0.0f, .target = 0.0f};
    for (int i = 0; i < 300; i++) {
        eyes_spring_step(&spring, &k_params, 1.0f / 60.0f);
    }
    CHECK(spring.value == 0.0f);
    CHECK(spring.velocity == 0.0f);
}

static void a_gain_moves_each_spring_as_its_own_step(void)
{
    /* One gain serves every spring of a kind in a frame: worked out from the parameters and the
     * time alone, it leaves each spring exactly where a step of its own would. */
    const eyes_spring_params_t kinds[] = {
        {.frequency_hz = 4.0f, .damping_ratio = DAMPING},
        {.frequency_hz = 4.0f, .damping_ratio = 1.0f},
        {.frequency_hz = 4.0f, .damping_ratio = 2.0f},
    };
    const eyes_spring_t states[] = {
        {.value = 0.0f, .velocity = 0.0f, .target = 1.0f},
        {.value = 0.3f, .velocity = 2.0f, .target = 1.0f},
        {.value = -5.0f, .velocity = -40.0f, .target = 12.0f},
        {.value = 7.0f, .velocity = 0.0f, .target = 7.0f},
    };
    for (unsigned k = 0; k < sizeof(kinds) / sizeof(kinds[0]); k++) {
        eyes_spring_gain_t gain;
        eyes_spring_gain(&kinds[k], 1.0f / 60.0f, &gain);
        for (unsigned s = 0; s < sizeof(states) / sizeof(states[0]); s++) {
            eyes_spring_t stepped = states[s];
            eyes_spring_t gained = states[s];
            eyes_spring_step(&stepped, &kinds[k], 1.0f / 60.0f);
            eyes_spring_apply(&gained, &gain);
            CHECK(gained.value == stepped.value);
            CHECK(gained.velocity == stepped.velocity);
            CHECK(gained.target == states[s].target);
        }
    }
}

static void a_gain_for_a_stalled_frame_settles_on_the_target(void)
{
    eyes_spring_gain_t gain;
    eyes_spring_gain(&k_params, 3600.0f, &gain);
    eyes_spring_t spring = {.value = 0.0f, .velocity = 5.0f, .target = 1.0f};
    eyes_spring_apply(&spring, &gain);
    CHECK(spring.value == 1.0f);
    CHECK(spring.velocity == 0.0f);
}

static void a_gain_for_no_time_moves_nothing(void)
{
    const float no_time[] = {0.0f, -1.0f, NAN};
    for (unsigned i = 0; i < sizeof(no_time) / sizeof(no_time[0]); i++) {
        eyes_spring_gain_t gain;
        eyes_spring_gain(&k_params, no_time[i], &gain);
        eyes_spring_t spring = {.value = 0.3f, .velocity = 2.0f, .target = 1.0f};
        eyes_spring_apply(&spring, &gain);
        CHECK(spring.value == 0.3f);
        CHECK(spring.velocity == 2.0f);
    }
}

int main(void)
{
    RUN(a_gain_moves_each_spring_as_its_own_step);
    RUN(a_gain_for_a_stalled_frame_settles_on_the_target);
    RUN(a_gain_for_no_time_moves_nothing);
    RUN(a_spring_comes_to_a_complete_rest);
    RUN(a_very_long_step_lands_on_the_target);
    RUN(two_half_steps_equal_one_whole_step);
    RUN(over_damped_spring_creeps_to_its_target_without_overshoot);
    RUN(spring_reaches_its_target);
    RUN(spring_overshoots_by_its_damping_and_no_more);
    RUN(spring_settles_within_600_ms);
    RUN(spring_motion_does_not_depend_on_the_frame_time);
    RUN(spring_ignores_a_step_that_is_not_positive);
    RUN(critically_damped_spring_does_not_overshoot);
    return test_summary("test_spring");
}
