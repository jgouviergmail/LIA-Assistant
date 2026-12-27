/*
 * sys - how the device's memory stands, said in one line: the internal memory (the scarce one:
 * DMA, the Wi-Fi, the many small allocations a session makes) and the PSRAM. For each, what is
 * free and the largest block (the most one allocation can have); for the internal memory, also
 * the lowest it fell to and in how many pieces its free part lies (the fragmentation:
 * COMPANION_QUALITY R4).
 *
 * The lowest is the sum of each internal region's own lowest, reached at moments that need not be
 * the same: a floor, below the true lowest (ESP-IDF's heap_caps_get_info). It is counted since
 * the start, or since a window was opened (a session's own: the figure to read); once a window
 * closes, the count since the start mixes the two and is a floor lower still. Since the start,
 * the memory ESP-IDF sets aside at boot (CONFIG_SPIRAM_MALLOC_RESERVE_INTERNAL) counts for
 * nothing in it, however much of it is free: a heap made after the start is given a lowest of
 * zero (heap_caps_init.c). A window counts it like the others.
 *
 * A build configured for it (CONFIG_HEAP_TRACING_STANDALONE: a measurement build, never the one
 * in use) also traces what a session allocates in internal memory and leaves allocated; in any
 * other build the two trace calls do nothing.
 */
#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t internal_free;
    uint32_t internal_largest; /**< The largest free block: the most one allocation can have. */
    uint32_t internal_lowest;  /**< The least ever free, or since the window opened. */
    uint32_t internal_pieces;  /**< How many free blocks the free memory lies in. */
    uint32_t psram_free;
    uint32_t psram_largest;
} memory_census_t;

/** @brief The memory as it stands. */
void memory_census_take(memory_census_t *out);

/** @brief The census in one line, under the caller's tag: "<moment>: internal_free=… ". */
void memory_census_log(const char *tag, const char *moment);

/** @brief From now, `internal_lowest` is the lowest since this call; one window at a time. */
void memory_census_window_open(void);

/** @brief From now, `internal_lowest` is counted since the start again, mixed with the window's
 *         (see above). */
void memory_census_window_close(void);

/** @brief A measurement build only: start recording the internal allocations that stay. */
void memory_census_trace_start(void);

/** @brief A measurement build only: stop, and log each internal allocation still held, with its
 *         callers' addresses (to read against the ELF). */
void memory_census_trace_dump(void);

#ifdef __cplusplus
}
#endif
