/* eyes_core - damped spring: the motion primitive behind every animated parameter. */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/** One animated value chasing its target. */
typedef struct {
    float value;
    float velocity;
    float target;
} eyes_spring_t;

/**
 * How a spring moves. A damping ratio below 1 overshoots (the cartoon bounce); 1 settles
 * without overshoot.
 */
typedef struct {
    float frequency_hz;  /**< Natural frequency: higher is snappier. */
    float damping_ratio; /**< 0 never settles .. 1 critically damped. */
} eyes_spring_params_t;

/**
 * @brief Advance a spring by a time step.
 *
 * The state after the step is exact (closed-form solution), so the motion does not depend on
 * the frame rate and stays stable for any step.
 *
 * @param spring The spring; its value and velocity are updated in place.
 * @param params Frequency and damping.
 * @param dt_s Elapsed time, in seconds; zero or negative leaves the spring untouched.
 */
void eyes_spring_step(eyes_spring_t *spring, const eyes_spring_params_t *params, float dt_s);

/**
 * One step of a spring of given parameters over a given time, worked out once. The step is
 * linear in the spring's state (how far it is from its target, how fast it moves), so the same
 * gain moves every spring that shares its parameters: a face has some thirty springs and six
 * sets of parameters, and the exponential and the sine cost far more than the step itself.
 */
typedef struct {
    float xx;     /**< What is left of the distance... */
    float xv;     /**< ... and what the speed adds to it. */
    float vx;     /**< What the distance adds to the speed... */
    float vv;     /**< ... and what is left of the speed. */
    bool settles; /**< A stalled frame or a clock jump: the spring is where it was heading. */
} eyes_spring_gain_t;

/**
 * @brief Work out the step of every spring of these parameters over `dt_s`.
 *
 * @param dt_s Elapsed time, in seconds; zero, negative or not a number moves nothing.
 */
void eyes_spring_gain(const eyes_spring_params_t *params, float dt_s, eyes_spring_gain_t *gain);

/** @brief Advance a spring by a step worked out with eyes_spring_gain(); a spring at rest on its
 *  target is left alone. */
void eyes_spring_apply(eyes_spring_t *spring, const eyes_spring_gain_t *gain);

#ifdef __cplusplus
}
#endif
