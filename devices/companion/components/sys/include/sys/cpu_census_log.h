/*
 * sys - logs, for each core, the tasks that took the largest shares of it since the last call
 * (and its idle task's: what was left). One caller at a time (no lock): the main task (once a
 * minute, more often in a session), or the load probe in its place (APP_T12_LOAD_PROBE).
 */
#pragma once

#ifdef __cplusplus
extern "C" {
#endif

/** @brief Read the tasks and log each core's largest shares since the previous call. */
void cpu_census_log(void);

#ifdef __cplusplus
}
#endif
