/* display_out - how often the face is redrawn, from how busy its core is (see cadence.h). */
#include "display_out/cadence.h"

#include <math.h>

#include "constants.h"

_Static_assert(DISPLAY_SLOW_FRAME_RATE_HZ > 0 &&
                   DISPLAY_SLOW_FRAME_RATE_HZ <= DISPLAY_FRAME_RATE_HZ,
               "the slow rate is a rate, and no faster than the full one");

void cadence_config_default(cadence_config_t *cfg)
{
    cfg->full_rate_hz = DISPLAY_FRAME_RATE_HZ;
    cfg->slow_rate_hz = DISPLAY_SLOW_FRAME_RATE_HZ;
    cfg->tight_below = DISPLAY_CADENCE_TIGHT_BELOW;
    cfg->ease_above = DISPLAY_CADENCE_EASE_ABOVE;
    cfg->slow_below = DISPLAY_CADENCE_SLOW_BELOW;
    cfg->slow_after_ms = DISPLAY_CADENCE_SLOW_AFTER_MS;
    cfg->full_above = DISPLAY_CADENCE_FULL_ABOVE;
    cfg->slow_at_least_ms = DISPLAY_CADENCE_SLOW_AT_LEAST_MS;
}

void cadence_init(cadence_t *cadence, const cadence_config_t *cfg)
{
    *cadence = (cadence_t){.cfg = *cfg};
}

void cadence_update(cadence_t *cadence, uint32_t window_ms, float idle_share,
                    float drawing_share)
{
    if (window_ms == 0 || !isfinite(idle_share) || !isfinite(drawing_share)) {
        return;
    }
    const cadence_config_t *cfg = &cadence->cfg;
    if (!cadence->slow) {
        /* Larger changes wait under one bound and stop waiting above another: between the two,
         * as it was. */
        if (idle_share < cfg->tight_below) {
            cadence->tight = true;
        } else if (idle_share >= cfg->ease_above) {
            cadence->tight = false;
        }
        /* The rate falls once the core has been short of time for a while in a row: a change of
         * face takes it there for half a second, and passes (measured 2026-12-18). */
        if (!(idle_share < cfg->slow_below)) {
            cadence->short_ms = 0;
            return;
        }
        cadence->short_ms = window_ms > UINT32_MAX - cadence->short_ms
                                ? UINT32_MAX
                                : cadence->short_ms + window_ms;
        if (cadence->short_ms >= cfg->slow_after_ms) {
            cadence->slow = true;
            cadence->tight = true; /* whatever the bounds: never slowed without tightened */
            cadence->short_ms = 0;
            cadence->slow_ms = 0;
            cadence->changes += cadence->held ? 0u : 1u; /* held: drawn at that rate already */
        }
        return;
    }
    cadence->slow_ms += window_ms;
    /* At the full rate, the drawing would take at most its share times the ratio of the two
     * rates (less, now that small changes wait: the way back is the more careful for it). */
    const float more = drawing_share * ((float)cfg->full_rate_hz / (float)cfg->slow_rate_hz - 1.0f);
    if (cadence->slow_ms >= cfg->slow_at_least_ms && idle_share - more >= cfg->full_above) {
        cadence->slow = false;
        cadence->changes += cadence->held ? 0u : 1u; /* held: it stays at the slow rate */
    }
}

void cadence_hold(cadence_t *cadence, bool held)
{
    const bool was_slowed = cadence_slowed(cadence);
    cadence->held = held;
    cadence->changes += cadence_slowed(cadence) != was_slowed ? 1u : 0u;
}

bool cadence_slowed(const cadence_t *cadence)
{
    return cadence->slow || cadence->held;
}

uint32_t cadence_period_us(const cadence_t *cadence)
{
    const int rate_hz =
        cadence_slowed(cadence) ? cadence->cfg.slow_rate_hz : cadence->cfg.full_rate_hz;
    return 1000000u / (uint32_t)rate_hz;
}

uint32_t cadence_step_us(cadence_t *cadence, uint32_t elapsed_us, uint32_t period_us)
{
    /* What the face is owed: this frame's time, and what the last whole steps took or left. */
    const int64_t owed = (int64_t)elapsed_us + cadence->owed_us;
    if (period_us == 0u || owed <= 0 || owed > INT32_MAX) {
        cadence->owed_us = 0;
        return elapsed_us;
    }
    /* The whole number of periods nearest to it, and how far that is from it. */
    const int64_t periods = (owed + period_us / 2u) / period_us;
    const int64_t whole = periods * period_us;
    const int64_t apart = owed > whole ? owed - whole : whole - owed;
    if (periods >= 1 && apart <= DISPLAY_CADENCE_STEP_SLACK_US) {
        cadence->owed_us = (int32_t)(owed - whole);
        return (uint32_t)whole;
    }
    cadence->owed_us = 0;
    return (uint32_t)owed;
}
