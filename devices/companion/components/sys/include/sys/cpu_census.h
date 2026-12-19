/*
 * sys - each task's share of its core over a window (FreeRTOS's run-time counters read twice): a
 * budget is measured, never guessed. A conversation filled one core past its whole twice on
 * 2026-12-16 while the other idled.
 *
 * Pure code: the port reads the tasks' states; the counters are microseconds and may wrap round
 * (32 bits: every ~71 minutes), so a window stays shorter than that.
 */
#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define CPU_CENSUS_NAME_MAX 16
/** The core of a task that may run on either. */
#define CPU_CENSUS_ANY_CORE (-1)

/** One task, as one reading saw it. */
typedef struct {
    uintptr_t id; /**< Stable while the task lives (its handle). */
    int core;
    uint32_t run_us; /**< Its run-time counter. */
    char name[CPU_CENSUS_NAME_MAX];
} cpu_census_task_t;

typedef struct {
    char name[CPU_CENSUS_NAME_MAX];
    int core;
    unsigned permille; /**< Of one core's time over the window, at most 1000. */
} cpu_census_share_t;

/**
 * @brief The tasks' shares of their core between two readings `window_us` apart, the largest
 *        first, `out_max` at most. A task the first reading did not see was born in the window
 *        and counts from its birth; one the second does not see died and is left out.
 *
 * @return How many shares were written.
 */
int cpu_census_shares(const cpu_census_task_t *before, int before_count,
                      const cpu_census_task_t *now, int now_count, uint32_t window_us,
                      cpu_census_share_t *out, int out_max);

#ifdef __cplusplus
}
#endif
