/*
 * inputs - turns of the device, from its gyroscope.
 *
 * A gyroscope at rest does not read zero: it has an offset of a few degrees per second, which
 * drifts slowly with its temperature. It is learned while the accelerometer finds the device
 * still: first as the mean of a still moment, then followed slowly, from readings close to it
 * only. Nothing is told before it is known: a turn that would only be the offset makes eyes
 * drift. What is left, the turn itself, is cut softly below the sensor's noise. Turned far in
 * little time, about any axis, the device spins.
 */
#include "inputs/rotation.h"

#include <math.h>
#include <string.h>

#include "constants.h"

/** A sample after a longer silence than this is taken as coming this long after the last. */
#define MAX_STEP_MS 1000.0f

void rotation_config_default(rotation_config_t *cfg)
{
    *cfg = (rotation_config_t){
        .first_ms = INPUTS_GYRO_FIRST_MS,
        .first_max_dps = INPUTS_GYRO_FIRST_MAX_DPS,
        .follow_ms = INPUTS_GYRO_FOLLOW_MS,
        .track_dps = INPUTS_GYRO_TRACK_DPS,
        .deadband_dps = INPUTS_GYRO_DEADBAND_DPS,
        .spin_deg = INPUTS_SPIN_DEG,
        .spin_memory_ms = INPUTS_SPIN_MEMORY_MS,
        .spin_quiet_ms = INPUTS_SPIN_QUIET_MS,
    };
}

void rotation_init(rotation_t *r, const rotation_config_t *cfg)
{
    memset(r, 0, sizeof(*r));
    r->cfg = *cfg;
    /* Durations the module divides by are never zero, whatever the configuration says. */
    r->cfg.follow_ms = r->cfg.follow_ms >= 1.0f ? r->cfg.follow_ms : 1.0f;
    r->cfg.spin_memory_ms = r->cfg.spin_memory_ms >= 1.0f ? r->cfg.spin_memory_ms : 1.0f;
}

/* The offset: the mean of a first still moment, then followed while still, never by a turn. */
static void learn_offset(rotation_t *r, const float dps[3], bool still, float dt_ms)
{
    const rotation_config_t *cfg = &r->cfg;
    if (!r->offset_known) {
        bool calm = still;
        for (int axis = 0; axis < 3; axis++) {
            calm = calm && fabsf(dps[axis]) < cfg->first_max_dps;
        }
        if (!calm) {
            r->calm_ms = 0.0f;
            memset(r->sum, 0, sizeof(r->sum));
            r->summed = 0;
            return;
        }
        for (int axis = 0; axis < 3; axis++) {
            r->sum[axis] += dps[axis];
        }
        r->summed++;
        r->calm_ms += dt_ms;
        if (r->calm_ms >= cfg->first_ms) {
            for (int axis = 0; axis < 3; axis++) {
                r->offset[axis] = r->sum[axis] / (float)r->summed;
            }
            r->offset_known = true;
        }
        return;
    }
    if (!still) {
        return;
    }
    for (int axis = 0; axis < 3; axis++) {
        if (fabsf(dps[axis] - r->offset[axis]) >= cfg->track_dps) {
            return; /* a slow turn, not the offset */
        }
    }
    const float share = 1.0f - expf(-dt_ms / cfg->follow_ms);
    for (int axis = 0; axis < 3; axis++) {
        r->offset[axis] += (dps[axis] - r->offset[axis]) * share;
    }
}

/* Below the noise, nothing; above it, the rate less the noise: no jump at the edge. */
static float cut_noise(float rate, float below)
{
    const float left = fabsf(rate) - below;
    return left > 0.0f ? copysignf(left, rate) : 0.0f;
}

int rotation_feed(rotation_t *r, uint64_t t_us, const float dps[3], bool still,
                  inputs_event_t out[INPUTS_MAX_EVENTS])
{
    if (!isfinite(dps[0]) || !isfinite(dps[1]) || !isfinite(dps[2])) {
        return 0;
    }
    const rotation_config_t *cfg = &r->cfg;
    float dt_ms = 0.0f;
    if (r->started && t_us > r->last_us) {
        dt_ms = (float)(t_us - r->last_us) * 0.001f;
        dt_ms = dt_ms < MAX_STEP_MS ? dt_ms : MAX_STEP_MS;
    }
    r->started = true;
    r->last_us = t_us > r->last_us ? t_us : r->last_us;

    learn_offset(r, dps, still, dt_ms);
    float squares = 0.0f;
    for (int axis = 0; axis < 3; axis++) {
        r->rate[axis] =
            r->offset_known ? cut_noise(dps[axis] - r->offset[axis], cfg->deadband_dps) : 0.0f;
        squares += r->rate[axis] * r->rate[axis];
    }

    /* The turns of the last moments, all axes together, fading: far enough is a spin. */
    const float fading = expf(-dt_ms / cfg->spin_memory_ms);
    r->spun_deg = r->spun_deg * fading + sqrtf(squares) * dt_ms * 0.001f;
    if (r->spun_deg >= cfg->spin_deg && t_us >= r->quiet_until) {
        r->spun_deg = 0.0f;
        r->quiet_until = t_us + (uint64_t)(cfg->spin_quiet_ms * 1000.0f);
        out[0] = (inputs_event_t){.kind = INPUTS_SPIN};
        return 1;
    }
    return 0;
}

void rotation_rates(const rotation_t *r, float dps[3])
{
    memcpy(dps, r->rate, sizeof(r->rate));
}

bool rotation_ready(const rotation_t *r)
{
    return r->offset_known;
}
