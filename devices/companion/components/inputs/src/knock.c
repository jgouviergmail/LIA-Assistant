/* inputs - a knock: a double tap on a screen left alone (see knock.h). */
#include "inputs/knock.h"

#include <math.h>
#include <string.h>

void knock_init(knock_t *knock, float calm_ms)
{
    memset(knock, 0, sizeof(*knock));
    knock->calm_ms = calm_ms >= 0.0f ? calm_ms : INFINITY;
}

void knock_finger(knock_t *knock, uint64_t t_us, bool down)
{
    if (down == knock->down) {
        return;
    }
    knock->down = down;
    if (!down) {
        knock->lifted_us = t_us;
        knock->touched = true;
        return;
    }
    /* A landing: left alone since the last lift for long enough, or never touched. Whole
     * milliseconds, so that the bound is exact; a clock that went back says no time has passed. */
    const uint64_t alone_ms = t_us > knock->lifted_us ? (t_us - knock->lifted_us) / 1000u : 0u;
    knock->calm[1] = knock->calm[0];
    knock->calm[0] = !knock->touched || (float)alone_ms >= knock->calm_ms;
}

bool knock_is(const knock_t *knock)
{
    return knock->calm[1];
}
