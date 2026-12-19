/* inputs - jolts, measured (see jolt.h). */
#include "inputs/jolt.h"

#include <math.h>
#include <string.h>

#include "constants.h"

void jolt_config_default(jolt_config_t *cfg)
{
    *cfg = (jolt_config_t){
        .level_g = INPUTS_JOLT_LEVEL_G,
        .quiet_ms = INPUTS_JOLT_QUIET_MS,
    };
}

void jolt_init(jolt_trace_t *trace, const jolt_config_t *cfg)
{
    memset(trace, 0, sizeof(*trace));
    trace->cfg = *cfg;
}

bool jolt_feed(jolt_trace_t *trace, uint64_t t_us, const float moved[3], bool at_rest,
               jolt_t *out)
{
    if (!isfinite(moved[0]) || !isfinite(moved[1]) || !isfinite(moved[2])) {
        return false;
    }
    const float strength =
        sqrtf(moved[0] * moved[0] + moved[1] * moved[1] + moved[2] * moved[2]);
    if (strength >= trace->cfg.level_g) {
        if (!trace->on) {
            trace->on = true;
            trace->from_us = t_us;
            trace->now = (jolt_t){.rested = at_rest};
        }
        trace->last_us = t_us;
        for (int axis = 0; axis < 3; axis++) {
            if (fabsf(moved[axis]) > trace->now.peak_g) {
                trace->now.peak_g = fabsf(moved[axis]);
                trace->now.axis = axis;
            }
        }
        return false;
    }
    if (!trace->on || (float)(t_us - trace->last_us) * 0.001f < trace->cfg.quiet_ms) {
        return false;
    }
    trace->on = false;
    trace->now.duration_ms = (float)(trace->last_us - trace->from_us) * 0.001f;
    *out = trace->now;
    return true;
}
