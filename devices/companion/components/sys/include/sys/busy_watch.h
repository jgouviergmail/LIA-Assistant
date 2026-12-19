/*
 * sys - the watch over tasks that may block longer than the hardware watchdog allows (a call to
 * LIA, a room's closing): such a task says when a piece of work starts, with its own deadline, and
 * when it is done; the main task, itself under the hardware watchdog, asks each second whether one
 * outlived its deadline, and restarts the device naming it (spec § 6.10). Waiting for work is no
 * work: a task at rest is never late.
 *
 * Any task may begin and end its own entry; the clock is the caller's, in milliseconds, and may
 * wrap round. Pure code, run in the host tests.
 */
#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** Tasks watched at most. */
#define BUSY_WATCH_MAX 4

/** @brief Watch a task, by a name the log will give; its id, or -1 once the table is full. */
int busy_watch_add(const char *name);

/** @brief The task `id` starts a piece of work at `now_ms`, done by `deadline_ms` at the latest. */
void busy_watch_begin(int id, uint32_t now_ms, uint32_t deadline_ms);

/** @brief The task `id` is done: at rest again. */
void busy_watch_end(int id);

/** @brief The name of a task whose work outlived its deadline at `now_ms`, or NULL. */
const char *busy_watch_overdue(uint32_t now_ms);

/** @brief Forget every task (the host tests). */
void busy_watch_reset(void);

#ifdef __cplusplus
}
#endif
