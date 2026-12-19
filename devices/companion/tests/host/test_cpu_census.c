/* sources: components/sys/src */
/*
 * Each task's share of its core between two readings of the tasks' run-time counters: what a
 * conversation costs, measured (a core filled past its whole twice on 2026-12-16).
 */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "sys/cpu_census.h"
#include "test.h"

#define SECOND_US 1000000u

static cpu_census_task_t task(uintptr_t id, const char *name, int core, uint32_t run_us)
{
    cpu_census_task_t t = {.id = id, .core = core, .run_us = run_us};
    strncpy(t.name, name, sizeof(t.name) - 1);
    return t;
}

static void shares_are_each_task_s_part_of_its_core_the_largest_first(void)
{
    const cpu_census_task_t before[] = {
        task(1, "IDLE0", 0, 0), task(2, "render", 1, 100000), task(3, "lk_peer", 0, 0)};
    const cpu_census_task_t now[] = {
        task(1, "IDLE0", 0, 700000), task(2, "render", 1, 600000), task(3, "lk_peer", 0, 300000)};
    cpu_census_share_t out[8];
    const int n = cpu_census_shares(before, 3, now, 3, SECOND_US, out, 8);
    CHECK(n == 3);
    CHECK(strcmp(out[0].name, "IDLE0") == 0 && out[0].permille == 700 && out[0].core == 0);
    CHECK(strcmp(out[1].name, "render") == 0 && out[1].permille == 500 && out[1].core == 1);
    CHECK(strcmp(out[2].name, "lk_peer") == 0 && out[2].permille == 300);
}

static void a_task_born_in_the_window_counts_from_its_birth_and_a_dead_one_is_gone(void)
{
    const cpu_census_task_t before[] = {task(1, "old", 0, 500000), task(2, "dying", 1, 10)};
    const cpu_census_task_t now[] = {task(1, "old", 0, 600000), task(3, "voice_feed", 1, 250000)};
    cpu_census_share_t out[8];
    const int n = cpu_census_shares(before, 2, now, 2, SECOND_US, out, 8);
    CHECK(n == 2);
    CHECK(strcmp(out[0].name, "voice_feed") == 0 && out[0].permille == 250);
    CHECK(strcmp(out[1].name, "old") == 0 && out[1].permille == 100);
}

static void the_counter_wrapping_round_changes_nothing(void)
{
    const cpu_census_task_t before[] = {task(1, "aenc_0", 0, UINT32_MAX - 99999)};
    const cpu_census_task_t now[] = {task(1, "aenc_0", 0, 200000)};
    cpu_census_share_t out[2];
    CHECK(cpu_census_shares(before, 1, now, 1, SECOND_US, out, 2) == 1);
    CHECK(out[0].permille == 300);
}

static void no_window_no_room_or_an_overfull_reading_say_nothing_wrong(void)
{
    const cpu_census_task_t before[] = {task(1, "a", 0, 0), task(2, "b", 1, 0), task(3, "c", 0, 0)};
    const cpu_census_task_t now[] = {task(1, "a", 0, 100), task(2, "b", 1, 900000),
                                     task(3, "c", 0, 2 * SECOND_US)};
    cpu_census_share_t out[2];
    CHECK(cpu_census_shares(before, 3, now, 3, 0, out, 2) == 0);
    /* Only the largest kept; a share never reads above the whole core. */
    CHECK(cpu_census_shares(before, 3, now, 3, SECOND_US, out, 2) == 2);
    CHECK(strcmp(out[0].name, "c") == 0 && out[0].permille == 1000);
    CHECK(strcmp(out[1].name, "b") == 0 && out[1].permille == 900);
    CHECK(cpu_census_shares(before, 3, now, 3, SECOND_US, out, 0) == 0);
}

int main(void)
{
    RUN(shares_are_each_task_s_part_of_its_core_the_largest_first);
    RUN(a_task_born_in_the_window_counts_from_its_birth_and_a_dead_one_is_gone);
    RUN(the_counter_wrapping_round_changes_nothing);
    RUN(no_window_no_room_or_an_overfull_reading_say_nothing_wrong);
    return test_summary("test_cpu_census");
}
