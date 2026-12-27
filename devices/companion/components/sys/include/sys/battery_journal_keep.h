/*
 * sys - the battery's journal, kept (sys/battery_journal.h): its lines written to the flash's
 * memory, one place of the ring each, and said in the log at a start: on USB, restarting the
 * device is how the journal is read.
 *
 * One caller, the main task (the flash is written on its stack: sys/store.h).
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief At a start, once the memory is open: find where the ring stands, and log what it keeps,
 *        the oldest line first.
 * @return This start's number, for its lines (battery_journal_line): one more than the last
 *         start that kept a line.
 */
int battery_journal_keep_start(void);

/**
 * @brief Keep a line, and write what waits when the flash may be written.
 *
 * @param line     A line to keep (it waits for the flash), or NULL when there is none now.
 * @param to_flash Whether the flash may be written now: a write takes a few milliseconds, and now
 *                 and then the tens of them a page of it takes to clear, every task held the
 *                 while. Never while a conversation runs.
 */
void battery_journal_keep(const char *line, bool to_flash);

#ifdef __cplusplus
}
#endif
