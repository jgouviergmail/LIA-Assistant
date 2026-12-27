/*
 * board - whether the changes of a line are a panel's (port/panel_sync.c).
 *
 * A panel changes its tearing line twice a redraw. A line that is not one's (noise, a panel that
 * pulses at every row) would call the interrupt without end, and is left alone. The store of
 * edges found full is no proof by itself: a drawing task that was held up finds it full too,
 * with a panel that did nothing wrong. What tells the two apart is how fast the edges came:
 * a store's worth of them (BOARD_SYNC_EDGES_KEPT) in less than BOARD_SYNC_FULL_WITHIN_MS is
 * more redraws a second than any panel makes.
 * Portable C.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int fast_takes; /**< Takes in a row whose edges came faster than a panel's. */
} sync_watch_t;

/**
 * @brief One take of the store, by the one task that takes.
 *
 * @param watch    Zeroed at the start.
 * @param edges    The edges the line made since the take before, those the full store lost
 *                 included.
 * @param since_us How long ago the take before was (the listening's start, for the first).
 * @return true when the line is no panel's: a store's worth of edges or more, at more than a
 *         store's worth in BOARD_SYNC_FULL_WITHIN_MS, BOARD_SYNC_FULL_TAKES_MAX takes in a row.
 */
bool sync_watch_take(sync_watch_t *watch, uint32_t edges, int64_t since_us);

#ifdef __cplusplus
}
#endif
