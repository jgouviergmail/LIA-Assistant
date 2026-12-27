/* board - whether the changes of a line are a panel's (sync_watch.h). */
#include "board/sync_watch.h"

#include "constants.h"

bool sync_watch_take(sync_watch_t *watch, uint32_t edges, int64_t since_us)
{
    /* A store's worth of edges or more, come faster than a store's worth in the bound's time:
     * edges / since above kept / within, worked out without a division. Fewer say nothing (two
     * frames back to back catch two edges a moment apart), and an instant that did not move
     * forward hides nothing: the edges came in no time at all. */
    const uint64_t within_us = (uint64_t)BOARD_SYNC_FULL_WITHIN_MS * 1000u;
    const bool fast =
        edges >= (uint32_t)BOARD_SYNC_EDGES_KEPT &&
        (since_us <= 0 ||
         (uint64_t)edges * within_us > (uint64_t)BOARD_SYNC_EDGES_KEPT * (uint64_t)since_us);
    if (!fast) {
        watch->fast_takes = 0;
    } else if (watch->fast_takes < BOARD_SYNC_FULL_TAKES_MAX) {
        watch->fast_takes++;
    }
    return watch->fast_takes >= BOARD_SYNC_FULL_TAKES_MAX;
}
