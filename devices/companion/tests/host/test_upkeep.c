/* sources: components/sys/src */
/*
 * The restarts the device makes on its own, at rest (spec § 6.10): the internal memory under its
 * floor several readings in a row, and the maintenance hour of the night; never during a session,
 * the start or someone's touch, never sooner after a start than a bound.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "constants.h"
#include "sys/upkeep.h"
#include "test.h"

#define HOUR_MS (60LL * 60 * 1000)

static upkeep_t u;

/* A device started long ago, at rest, untouched, in the afternoon, its memory healthy. */
static upkeep_reading_t calm(void)
{
    return (upkeep_reading_t){
        .uptime_ms = 30 * HOUR_MS,
        .at_rest = true,
        .since_input_ms = HOUR_MS,
        .minute_of_day = 15 * 60,
        .internal_free = UPKEEP_INTERNAL_FREE_FLOOR_BYTES * 2u,
        .internal_largest = UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES * 2u,
    };
}

static void fresh(void)
{
    upkeep_config_t cfg;
    upkeep_config_default(&cfg);
    upkeep_init(&u, &cfg);
}

static upkeep_verdict_t read_times(const upkeep_reading_t *r, int times)
{
    upkeep_verdict_t verdict = UPKEEP_STAY;
    for (int i = 0; i < times; i++) {
        verdict = upkeep_read(&u, r);
    }
    return verdict;
}

static void the_defaults_are_the_constants(void)
{
    upkeep_config_t cfg;
    upkeep_config_default(&cfg);
    CHECK(cfg.free_floor_bytes == UPKEEP_INTERNAL_FREE_FLOOR_BYTES);
    CHECK(cfg.largest_floor_bytes == UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES);
    CHECK(cfg.low_readings == UPKEEP_LOW_READINGS);
    CHECK(cfg.memory_after_ms == UPKEEP_MEMORY_AFTER_MS);
    CHECK(cfg.night_minute == UPKEEP_NIGHT_MINUTE);
    CHECK(cfg.night_window_minutes == UPKEEP_NIGHT_WINDOW_MINUTES);
    CHECK(cfg.night_after_ms == UPKEEP_NIGHT_AFTER_MS);
    CHECK(cfg.quiet_ms == UPKEEP_QUIET_MS);
    /* A floor a session's own task stack fits under would restart a healthy device. */
    CHECK(UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES > VOICE_WS_TASK_STACK_BYTES);
    CHECK(UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES > VOICE_FRONT_END_JOB_STACK_BYTES);
    CHECK(UPKEEP_LOW_READINGS >= 2);
}

static void a_healthy_device_at_rest_stays(void)
{
    fresh();
    const upkeep_reading_t r = calm();
    CHECK(read_times(&r, 100) == UPKEEP_STAY);
}

static void the_free_memory_under_its_floor_restarts_after_readings_in_a_row(void)
{
    fresh();
    upkeep_reading_t r = calm();
    r.internal_free = UPKEEP_INTERNAL_FREE_FLOOR_BYTES - 1u;
    CHECK(read_times(&r, UPKEEP_LOW_READINGS - 1) == UPKEEP_STAY);
    CHECK(upkeep_read(&u, &r) == UPKEEP_MEMORY);
    /* At the floor itself the memory is enough. */
    fresh();
    r.internal_free = UPKEEP_INTERNAL_FREE_FLOOR_BYTES;
    CHECK(read_times(&r, 10 * UPKEEP_LOW_READINGS) == UPKEEP_STAY);
}

static void the_largest_piece_under_its_floor_restarts_too(void)
{
    fresh();
    upkeep_reading_t r = calm();
    r.internal_largest = UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES - 1u;
    CHECK(read_times(&r, UPKEEP_LOW_READINGS - 1) == UPKEEP_STAY);
    CHECK(upkeep_read(&u, &r) == UPKEEP_MEMORY);
    fresh();
    r.internal_largest = UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES;
    CHECK(read_times(&r, 10 * UPKEEP_LOW_READINGS) == UPKEEP_STAY);
}

/* The floor against figures measured on the device (2026-12-19, sys/memory_census.h): the level
 * a device rests at after its sessions stays; a level from which a session's lowest would reach
 * into the internal reserve restarts. */
static void the_floor_keeps_a_session_out_of_the_internal_reserve(void)
{
    fresh();
    upkeep_reading_t r = calm();
    r.internal_free = 84835u; /* free after two sessions */
    r.internal_largest = 31744u;
    CHECK(read_times(&r, 10 * UPKEEP_LOW_READINGS) == UPKEEP_STAY);
    fresh();
    r.internal_free = UPKEEP_SESSION_NEED_BYTES + UPKEEP_INTERNAL_RESERVE_BYTES - 1u;
    CHECK(read_times(&r, UPKEEP_LOW_READINGS - 1) == UPKEEP_STAY);
    CHECK(upkeep_read(&u, &r) == UPKEEP_MEMORY);
}

/* A memory that dips and comes back (a session's room being let go) is no reason. */
static void a_healthy_reading_starts_the_count_again(void)
{
    fresh();
    upkeep_reading_t low = calm();
    low.internal_free = UPKEEP_INTERNAL_FREE_FLOOR_BYTES - 1u;
    const upkeep_reading_t healthy = calm();
    for (int round = 0; round < 10; round++) {
        CHECK(read_times(&low, UPKEEP_LOW_READINGS - 1) == UPKEEP_STAY);
        CHECK(upkeep_read(&u, &healthy) == UPKEEP_STAY);
    }
}

/* A session holds memory on purpose: its readings count nothing, and they break a run of low
 * readings at rest. */
static void readings_during_a_session_count_nothing(void)
{
    fresh();
    upkeep_reading_t busy = calm();
    busy.at_rest = false;
    busy.internal_free = 0u;
    busy.internal_largest = 0u;
    CHECK(read_times(&busy, 10 * UPKEEP_LOW_READINGS) == UPKEEP_STAY);
    upkeep_reading_t low = calm();
    low.internal_free = UPKEEP_INTERNAL_FREE_FLOOR_BYTES - 1u;
    CHECK(read_times(&low, UPKEEP_LOW_READINGS - 1) == UPKEEP_STAY);
    CHECK(upkeep_read(&u, &busy) == UPKEEP_STAY);
    CHECK(read_times(&low, UPKEEP_LOW_READINGS - 1) == UPKEEP_STAY);
    CHECK(upkeep_read(&u, &low) == UPKEEP_MEMORY);
}

/* Someone at the device is not interrupted: the restart waits for quiet, the count goes on. */
static void the_memory_restart_waits_for_quiet(void)
{
    fresh();
    upkeep_reading_t r = calm();
    r.internal_free = UPKEEP_INTERNAL_FREE_FLOOR_BYTES - 1u;
    r.since_input_ms = UPKEEP_QUIET_MS - 1;
    CHECK(read_times(&r, 10 * UPKEEP_LOW_READINGS) == UPKEEP_STAY);
    r.since_input_ms = UPKEEP_QUIET_MS;
    CHECK(upkeep_read(&u, &r) == UPKEEP_MEMORY);
}

/* A floor set wrong restarts the device at most once per bound, never in a loop. */
static void no_memory_restart_soon_after_a_start(void)
{
    fresh();
    upkeep_reading_t r = calm();
    r.internal_free = 0u;
    r.uptime_ms = UPKEEP_MEMORY_AFTER_MS - 1;
    CHECK(read_times(&r, 10 * UPKEEP_LOW_READINGS) == UPKEEP_STAY);
    r.uptime_ms = UPKEEP_MEMORY_AFTER_MS;
    CHECK(upkeep_read(&u, &r) == UPKEEP_MEMORY);
}

static void the_maintenance_hour_restarts_a_device_at_rest(void)
{
    fresh();
    upkeep_reading_t r = calm();
    r.minute_of_day = UPKEEP_NIGHT_MINUTE - 1;
    CHECK(upkeep_read(&u, &r) == UPKEEP_STAY);
    r.minute_of_day = UPKEEP_NIGHT_MINUTE;
    CHECK(upkeep_read(&u, &r) == UPKEEP_NIGHT);
    /* Busy at the hour: the restart comes once at rest, within the window. */
    fresh();
    r.at_rest = false;
    CHECK(upkeep_read(&u, &r) == UPKEEP_STAY);
    r.at_rest = true;
    r.minute_of_day = UPKEEP_NIGHT_MINUTE + UPKEEP_NIGHT_WINDOW_MINUTES - 1;
    CHECK(upkeep_read(&u, &r) == UPKEEP_NIGHT);
    r.minute_of_day = UPKEEP_NIGHT_MINUTE + UPKEEP_NIGHT_WINDOW_MINUTES;
    CHECK(upkeep_read(&u, &r) == UPKEEP_STAY);
}

static void the_maintenance_hour_waits_for_quiet(void)
{
    fresh();
    upkeep_reading_t r = calm();
    r.minute_of_day = UPKEEP_NIGHT_MINUTE;
    r.since_input_ms = UPKEEP_QUIET_MS - 1;
    CHECK(upkeep_read(&u, &r) == UPKEEP_STAY);
    r.since_input_ms = UPKEEP_QUIET_MS;
    CHECK(upkeep_read(&u, &r) == UPKEEP_NIGHT);
}

/* A device started at night is not restarted the same night; the restart is once a night (the
 * start it makes is young). */
static void no_maintenance_restart_soon_after_a_start(void)
{
    fresh();
    upkeep_reading_t r = calm();
    r.minute_of_day = UPKEEP_NIGHT_MINUTE;
    r.uptime_ms = UPKEEP_NIGHT_AFTER_MS - 1;
    CHECK(upkeep_read(&u, &r) == UPKEEP_STAY);
    r.uptime_ms = UPKEEP_NIGHT_AFTER_MS;
    CHECK(upkeep_read(&u, &r) == UPKEEP_NIGHT);
}

static void no_maintenance_restart_while_the_time_is_unknown(void)
{
    fresh();
    upkeep_reading_t r = calm();
    r.minute_of_day = -1;
    CHECK(read_times(&r, 100) == UPKEEP_STAY);
    /* Not even with a window whose last minute an unknown time would wrap to. */
    upkeep_config_t cfg;
    upkeep_config_default(&cfg);
    cfg.night_minute = 23 * 60 + 30;
    cfg.night_window_minutes = 60;
    upkeep_init(&u, &cfg);
    CHECK(read_times(&r, 100) == UPKEEP_STAY);
}

/* A window that crosses midnight wraps (the hour is a constant: any value must work). */
static void a_window_across_midnight_wraps(void)
{
    upkeep_config_t cfg;
    upkeep_config_default(&cfg);
    cfg.night_minute = 23 * 60 + 30;
    cfg.night_window_minutes = 60;
    upkeep_init(&u, &cfg);
    upkeep_reading_t r = calm();
    const int inside[] = {23 * 60 + 30, 23 * 60 + 59, 0, 29};
    for (size_t i = 0; i < sizeof(inside) / sizeof(inside[0]); i++) {
        r.minute_of_day = inside[i];
        CHECK(upkeep_read(&u, &r) == UPKEEP_NIGHT);
    }
    const int outside[] = {23 * 60 + 29, 30, 12 * 60};
    for (size_t i = 0; i < sizeof(outside) / sizeof(outside[0]); i++) {
        r.minute_of_day = outside[i];
        CHECK(upkeep_read(&u, &r) == UPKEEP_STAY);
    }
}

int main(void)
{
    RUN(the_defaults_are_the_constants);
    RUN(a_healthy_device_at_rest_stays);
    RUN(the_free_memory_under_its_floor_restarts_after_readings_in_a_row);
    RUN(the_largest_piece_under_its_floor_restarts_too);
    RUN(the_floor_keeps_a_session_out_of_the_internal_reserve);
    RUN(a_healthy_reading_starts_the_count_again);
    RUN(readings_during_a_session_count_nothing);
    RUN(the_memory_restart_waits_for_quiet);
    RUN(no_memory_restart_soon_after_a_start);
    RUN(the_maintenance_hour_restarts_a_device_at_rest);
    RUN(the_maintenance_hour_waits_for_quiet);
    RUN(no_maintenance_restart_soon_after_a_start);
    RUN(no_maintenance_restart_while_the_time_is_unknown);
    RUN(a_window_across_midnight_wraps);
    return test_summary("test_upkeep");
}
