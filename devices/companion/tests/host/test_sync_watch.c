/* sources: components/board/src */
/*
 * Whether the changes of the tearing line are a panel's (board/sync_watch.h): a line whose edges
 * come faster than any panel's is left alone, a drawing task that was held up is no reason to
 * leave a panel's.
 */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "board/sync_watch.h"
#include "constants.h"
#include "test.h"

#define FRAME_US ((int64_t)1000000 / DISPLAY_FRAME_RATE_HZ)
#define SLOW_FRAME_US ((int64_t)1000000 / DISPLAY_SLOW_FRAME_RATE_HZ)
#define WITHIN_US ((int64_t)BOARD_SYNC_FULL_WITHIN_MS * 1000)
#define STORE ((uint32_t)BOARD_SYNC_EDGES_KEPT)

static sync_watch_t s_watch;

static void start(void)
{
    memset(&s_watch, 0, sizeof(s_watch));
}

/* The edges a panel makes in a time: two a redraw. */
static uint32_t panel_edges(int redraws_per_s, int64_t in_us)
{
    return (uint32_t)((2 * (int64_t)redraws_per_s * in_us) / 1000000);
}

/* `count` takes in a row, each `since_us` after the one before, the line having made `edges`
 * meanwhile: how many of them said the line is to be left alone. */
static int takes(int count, uint32_t edges, int64_t since_us)
{
    int left = 0;
    for (int i = 0; i < count; i++) {
        left += sync_watch_take(&s_watch, edges, since_us) ? 1 : 0;
    }
    return left;
}

static void a_panel_taken_each_frame_is_kept(void)
{
    start();
    CHECK(takes(100000, panel_edges(59, FRAME_US), FRAME_US) == 0);
    CHECK(takes(100000, panel_edges(59, SLOW_FRAME_US), SLOW_FRAME_US) == 0);
    /* A fast panel as well, and one frame that caught three edges where another caught one. */
    CHECK(takes(100000, panel_edges(120, FRAME_US) + 1u, FRAME_US) == 0);
    CHECK(takes(100000, 0u, FRAME_US) == 0); /* a line that says nothing */
}

/* The store holds some eight redraws: a task held up longer finds it full, as long as it is
 * held up, with a panel that did nothing wrong (the risk of the first rule, which counted full
 * stores alone and left the line for good). */
static void a_drawing_task_held_up_is_no_reason_to_leave_a_panel_s_line(void)
{
    start();
    CHECK(takes(1000, panel_edges(59, 200000), 200000) == 0);
    CHECK(takes(1000, panel_edges(120, 200000), 200000) == 0);
    CHECK(takes(1000, panel_edges(59, 10000000), 10000000) == 0);
    /* The first take comes seconds after the listening started. */
    start();
    CHECK(!sync_watch_take(&s_watch, panel_edges(59, 4000000), 4000000));
    /* Two frames back to back after a wait: the few edges of the second say nothing. */
    start();
    CHECK(takes(1000, 2u, 500) == 0);
}

static void a_line_faster_than_any_panel_is_left_alone(void)
{
    /* A panel that pulses at every row: some 53 000 pulses a second. */
    const uint32_t storm = panel_edges(53000, FRAME_US);
    start();
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX - 1, storm, FRAME_US) == 0);
    CHECK(sync_watch_take(&s_watch, storm, FRAME_US));
    /* And it stays so for whoever asks again. */
    CHECK(sync_watch_take(&s_watch, storm, FRAME_US));
    /* Whatever the pace of the takes: the same storm seen by a task that was held up. */
    start();
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX, panel_edges(53000, 200000), 200000) == 1);
    /* An instant that did not move, or went back, hides nothing. */
    start();
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX, storm, 0) == 1);
    start();
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX, storm, -5) == 1);
    /* Nor does a count as large as a counter holds. */
    start();
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX, UINT32_MAX, FRAME_US) == 1);
}

static void the_bound_is_a_store_s_worth_within_its_time(void)
{
    /* A store's worth in exactly the time is a panel's still; one edge more is not. */
    start();
    CHECK(takes(1000, STORE, WITHIN_US) == 0);
    start();
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX, STORE + 1u, WITHIN_US) == 1);
    start();
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX, STORE, WITHIN_US - 1) == 1);
    /* Fewer edges than the store holds are never judged, however close together. */
    start();
    CHECK(takes(1000, STORE - 1u, 1) == 0);
    /* The same rate over a longer take is judged the same. */
    start();
    CHECK(takes(1000, 4u * STORE, 4 * WITHIN_US) == 0);
    start();
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX, 4u * STORE + 1u, 4 * WITHIN_US) == 1);
}

static void a_burst_that_stops_is_forgotten(void)
{
    const uint32_t storm = panel_edges(53000, FRAME_US);
    start();
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX - 1, storm, FRAME_US) == 0);
    CHECK(!sync_watch_take(&s_watch, panel_edges(59, FRAME_US), FRAME_US)); /* a panel's take */
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX - 1, storm, FRAME_US) == 0);
    CHECK(!sync_watch_take(&s_watch, 0u, FRAME_US)); /* a silent one */
    CHECK(takes(BOARD_SYNC_FULL_TAKES_MAX - 1, storm, FRAME_US) == 0);
    CHECK(sync_watch_take(&s_watch, storm, FRAME_US));
}

static void the_bound_is_one_no_panel_reaches(void)
{
    /* A store's worth within the bound is more redraws a second than any panel makes (two
     * edges a redraw). */
    const int redraws_per_s = (BOARD_SYNC_EDGES_KEPT / 2) * 1000 / BOARD_SYNC_FULL_WITHIN_MS;
    CHECK(redraws_per_s >= 144);
    /* And the store holds more than a slow frame's edges of the fastest panel followed. */
    CHECK(panel_edges(120, SLOW_FRAME_US) < STORE);
}

int main(void)
{
    RUN(a_panel_taken_each_frame_is_kept);
    RUN(a_drawing_task_held_up_is_no_reason_to_leave_a_panel_s_line);
    RUN(a_line_faster_than_any_panel_is_left_alone);
    RUN(the_bound_is_a_store_s_worth_within_its_time);
    RUN(a_burst_that_stops_is_forgotten);
    RUN(the_bound_is_one_no_panel_reaches);
    return test_summary("sync_watch");
}
