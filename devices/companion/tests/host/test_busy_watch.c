/* sources: components/sys/src */
/*
 * A task that may block longer than the hardware watchdog allows (a call to LIA, a room's
 * closing) says when it starts a piece of work and when it is done; a piece of work that
 * outlives its own deadline names its task, and the device restarts (spec § 6.10).
 */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "sys/busy_watch.h"
#include "test.h"

static void nothing_is_overdue_at_rest(void)
{
    busy_watch_reset();
    const int door = busy_watch_add("door");
    CHECK(door >= 0);
    CHECK(busy_watch_overdue(0) == NULL);
    CHECK(busy_watch_overdue(UINT32_MAX) == NULL);
}

static void work_that_outlives_its_deadline_names_its_task(void)
{
    busy_watch_reset();
    const int door = busy_watch_add("door");
    const int link = busy_watch_add("link");
    busy_watch_begin(link, 1000, 30000);
    busy_watch_begin(door, 2000, 15000);
    CHECK(busy_watch_overdue(2000 + 15000 - 1) == NULL);
    const char *late = busy_watch_overdue(2000 + 15000);
    CHECK(late != NULL && strcmp(late, "door") == 0);
    /* Done: nothing more to say of it; the other one still runs within its own. */
    busy_watch_end(door);
    CHECK(busy_watch_overdue(1000 + 30000 - 1) == NULL);
    late = busy_watch_overdue(1000 + 30000);
    CHECK(late != NULL && strcmp(late, "link") == 0);
}

static void each_piece_of_work_has_its_own_deadline(void)
{
    busy_watch_reset();
    const int door = busy_watch_add("door");
    busy_watch_begin(door, 0, 10000);
    busy_watch_end(door);
    /* A longer piece of work next: measured from its own start, by its own deadline. */
    busy_watch_begin(door, 50000, 600000);
    CHECK(busy_watch_overdue(50000 + 600000 - 1) == NULL);
    CHECK(busy_watch_overdue(50000 + 600000) != NULL);
}

static void the_clock_wrapping_round_changes_nothing(void)
{
    busy_watch_reset();
    const int link = busy_watch_add("link");
    const uint32_t start = UINT32_MAX - 500;
    busy_watch_begin(link, start, 2000);
    CHECK(busy_watch_overdue(start + 1999u) == NULL);
    CHECK(busy_watch_overdue(start + 2000u) != NULL);
    /* Begun at the instant the clock reads 0: still work under way. */
    busy_watch_begin(link, 0, 2000);
    CHECK(busy_watch_overdue(1999) == NULL);
    CHECK(busy_watch_overdue(2000) != NULL);
}

static void the_table_holds_so_many_and_refuses_more(void)
{
    busy_watch_reset();
    for (int i = 0; i < BUSY_WATCH_MAX; i++) {
        CHECK(busy_watch_add("task") == i);
    }
    CHECK(busy_watch_add("one too many") < 0);
    /* An id it never gave changes nothing. */
    busy_watch_begin(-1, 0, 1);
    busy_watch_begin(BUSY_WATCH_MAX, 0, 1);
    busy_watch_end(-1);
    CHECK(busy_watch_overdue(10) == NULL);
    /* Not even the task given that id later: it has begun nothing. */
    busy_watch_reset();
    busy_watch_add("a");
    busy_watch_add("b");
    busy_watch_begin(2, 0, 1);
    CHECK(busy_watch_add("c") == 2);
    CHECK(busy_watch_overdue(10) == NULL);
}

int main(void)
{
    RUN(nothing_is_overdue_at_rest);
    RUN(work_that_outlives_its_deadline_names_its_task);
    RUN(each_piece_of_work_has_its_own_deadline);
    RUN(the_clock_wrapping_round_changes_nothing);
    RUN(the_table_holds_so_many_and_refuses_more);
    return test_summary("test_busy_watch");
}
