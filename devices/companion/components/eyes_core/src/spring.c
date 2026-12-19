/*
 * eyes_core - damped spring.
 *
 * The step uses the closed-form solution of the damped harmonic oscillator rather than a
 * numerical integrator: the state after `dt` is exact, so the motion is the same at any frame
 * time, stays stable for any step, and costs a constant handful of operations.
 *
 * That solution is linear in the spring's state: after `dt`, the distance to the target and the
 * speed are each a weighted sum of what they were. The four weights (the gain) depend on the
 * parameters and on `dt` alone, so they are worked out once for all the springs of a kind.
 */
#include "eyes/eyes_spring.h"

#include <math.h>

#define TWO_PI 6.2831853f
/** Within this distance of 1 the damping ratio is treated as critical. */
#define CRITICAL_BAND 0.001f
/** Past this decay exponent the spring is at rest to float precision. */
#define REST_EXPONENT 20.0f
/**
 * This close to its target and this slow, a spring is at rest. Without it the value would
 * decay for ever into denormal floats, which a microcontroller computes slowly.
 */
#define REST_DISTANCE 1.0e-5f
#define REST_SPEED 1.0e-4f

void eyes_spring_gain(const eyes_spring_params_t *params, float dt_s, eyes_spring_gain_t *gain)
{
    /* No time: nothing moves. */
    *gain = (eyes_spring_gain_t){.xx = 1.0f, .xv = 0.0f, .vx = 0.0f, .vv = 1.0f, .settles = false};
    if (!(dt_s > 0.0f)) {
        return;
    }
    const float omega = TWO_PI * params->frequency_hz;
    const float zeta = params->damping_ratio;
    const float decay_rate = zeta * omega;
    if (!(omega > 0.0f) || decay_rate * dt_s > REST_EXPONENT) {
        gain->settles = true;
        return;
    }
    if (zeta < 1.0f - CRITICAL_BAND) {
        /* Under-damped: an oscillation inside a decaying envelope (the cartoon bounce). */
        const float omega_d = omega * sqrtf(1.0f - zeta * zeta);
        const float envelope = expf(-decay_rate * dt_s);
        const float c = cosf(omega_d * dt_s);
        const float s = sinf(omega_d * dt_s);
        gain->xx = envelope * (c + decay_rate / omega_d * s);
        gain->xv = envelope * s / omega_d;
        gain->vx = -envelope * omega * omega / omega_d * s;
        gain->vv = envelope * (c - decay_rate / omega_d * s);
    } else if (zeta <= 1.0f + CRITICAL_BAND) {
        /* Critically damped: the fastest approach without overshoot. */
        const float envelope = expf(-omega * dt_s);
        gain->xx = envelope * (1.0f + omega * dt_s);
        gain->xv = envelope * dt_s;
        gain->vx = -envelope * omega * omega * dt_s;
        gain->vv = envelope * (1.0f - omega * dt_s);
    } else {
        /* Over-damped: two decaying exponentials. */
        const float root = omega * sqrtf(zeta * zeta - 1.0f);
        const float r1 = -decay_rate + root;
        const float r2 = -decay_rate - root;
        const float e1 = expf(r1 * dt_s);
        const float e2 = expf(r2 * dt_s);
        const float span = r1 - r2;
        gain->xx = (r1 * e2 - r2 * e1) / span;
        gain->xv = (e1 - e2) / span;
        gain->vx = r1 * r2 * (e2 - e1) / span;
        gain->vv = (r1 * e1 - r2 * e2) / span;
    }
}

void eyes_spring_apply(eyes_spring_t *spring, const eyes_spring_gain_t *gain)
{
    if (gain->settles) {
        spring->value = spring->target;
        spring->velocity = 0.0f;
        return;
    }
    const float x0 = spring->value - spring->target;
    const float v0 = spring->velocity;
    if (x0 == 0.0f && v0 == 0.0f) {
        return; /* at rest on its target: most springs of a face, most of the time */
    }
    float x = gain->xx * x0 + gain->xv * v0;
    float v = gain->vx * x0 + gain->vv * v0;
    if (fabsf(x) < REST_DISTANCE && fabsf(v) < REST_SPEED) {
        x = 0.0f;
        v = 0.0f;
    }
    spring->value = spring->target + x;
    spring->velocity = v;
}

void eyes_spring_step(eyes_spring_t *spring, const eyes_spring_params_t *params, float dt_s)
{
    if (!(dt_s > 0.0f)) {
        return;
    }
    eyes_spring_gain_t gain;
    eyes_spring_gain(params, dt_s, &gain);
    eyes_spring_apply(spring, &gain);
}
