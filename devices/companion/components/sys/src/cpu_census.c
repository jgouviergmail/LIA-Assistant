/* sys - each task's share of its core over a window (see cpu_census.h). */
#include "sys/cpu_census.h"

#include <string.h>

static const cpu_census_task_t *seen_before(const cpu_census_task_t *before, int count,
                                            uintptr_t id)
{
    for (int i = 0; i < count; i++) {
        if (before[i].id == id) {
            return &before[i];
        }
    }
    return NULL;
}

int cpu_census_shares(const cpu_census_task_t *before, int before_count,
                      const cpu_census_task_t *now, int now_count, uint32_t window_us,
                      cpu_census_share_t *out, int out_max)
{
    if (window_us == 0 || out_max <= 0) {
        return 0;
    }
    int written = 0;
    for (int i = 0; i < now_count; i++) {
        const cpu_census_task_t *earlier = seen_before(before, before_count, now[i].id);
        /* Unsigned: right across the counter wrapping round; born in the window: from 0. */
        const uint32_t ran_us = earlier != NULL ? now[i].run_us - earlier->run_us : now[i].run_us;
        uint64_t permille = (uint64_t)ran_us * 1000u / window_us;
        permille = permille > 1000u ? 1000u : permille;
        cpu_census_share_t share = {.core = now[i].core, .permille = (unsigned)permille};
        memcpy(share.name, now[i].name, sizeof(share.name));
        share.name[sizeof(share.name) - 1] = '\0';
        /* Insert in place, the largest first; past the room, the smallest falls off. */
        int place = written;
        while (place > 0 && out[place - 1].permille < share.permille) {
            if (place < out_max) {
                out[place] = out[place - 1];
            }
            place--;
        }
        if (place < out_max) {
            out[place] = share;
            written += written < out_max ? 1 : 0;
        }
    }
    return written;
}
