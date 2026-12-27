/* sources: components/sys/src */
/* The battery, watched: « battery low » once as it gets low, and the device turned off cleanly
 * before the power manager cuts it, decided on the cell's voltage, never on the gauge alone (it
 * learns a new cell over its first cycles). */
#include <stdbool.h>

#include "constants.h"
#include "sys/battery_watch.h"
#include "test.h"

static battery_watch_t s_watch;

static void start(void)
{
    battery_watch_config_t cfg;
    battery_watch_config_default(&cfg);
    battery_watch_init(&s_watch, &cfg);
}

static battery_watch_action_t on_battery(int percent, int mv)
{
    const battery_reading_t reading = {.battery = true, .percent = percent, .mv = mv};
    return battery_watch_step(&s_watch, &reading);
}

static battery_watch_action_t plugged(int percent, int mv)
{
    const battery_reading_t reading = {
        .battery = true, .external = true, .percent = percent, .mv = mv};
    return battery_watch_step(&s_watch, &reading);
}

static void a_full_battery_asks_nothing(void)
{
    start();
    for (int i = 0; i < 100; i++) {
        CHECK(on_battery(90, 4050) == BATTERY_WATCH_NOTHING);
    }
}

static void low_it_says_so_once(void)
{
    start();
    CHECK(on_battery(BATTERY_LOW_PERCENT + 1, 3700) == BATTERY_WATCH_NOTHING);
    CHECK(on_battery(BATTERY_LOW_PERCENT, 3650) == BATTERY_WATCH_WARN_LOW);
    for (int i = 0; i < 50; i++) {
        CHECK(on_battery(BATTERY_LOW_PERCENT - 1, 3640) == BATTERY_WATCH_NOTHING);
    }
    /* A gauge that wavers over the line does not say it again ... */
    CHECK(on_battery(BATTERY_LOW_PERCENT + 1, 3660) == BATTERY_WATCH_NOTHING);
    CHECK(on_battery(BATTERY_LOW_PERCENT, 3650) == BATTERY_WATCH_NOTHING);
    /* ... only once it has really come back (charged, or above the line again by a margin). */
    CHECK(on_battery(BATTERY_REARM_PERCENT + 1, 3750) == BATTERY_WATCH_NOTHING);
    CHECK(on_battery(BATTERY_LOW_PERCENT, 3650) == BATTERY_WATCH_WARN_LOW);
    start();
    CHECK(on_battery(BATTERY_LOW_PERCENT, 3650) == BATTERY_WATCH_WARN_LOW);
    CHECK(plugged(BATTERY_LOW_PERCENT, 3900) == BATTERY_WATCH_NOTHING);
    CHECK(on_battery(BATTERY_LOW_PERCENT, 3650) == BATTERY_WATCH_WARN_LOW);
}

static void empty_it_turns_off_on_the_voltage_held_low(void)
{
    /* The gauge still says 30 %: the voltage decides all the same. */
    start();
    /* One dip under load is not empty: the voltage must stay under the line. */
    for (int i = 0; i < BATTERY_EMPTY_READINGS - 1; i++) {
        CHECK(on_battery(30, BATTERY_EMPTY_MV - 10) == BATTERY_WATCH_NOTHING);
    }
    CHECK(on_battery(30, BATTERY_EMPTY_MV + 50) == BATTERY_WATCH_NOTHING);
    for (int i = 0; i < BATTERY_EMPTY_READINGS - 1; i++) {
        CHECK(on_battery(30, BATTERY_EMPTY_MV) == BATTERY_WATCH_NOTHING);
    }
    CHECK(on_battery(30, BATTERY_EMPTY_MV) == BATTERY_WATCH_POWER_OFF);
    /* Said once: the device is on its way off. */
    CHECK(on_battery(30, BATTERY_EMPTY_MV - 100) == BATTERY_WATCH_NOTHING);
    /* Low and empty together: it says low first, then turns off. */
    start();
    CHECK(on_battery(5, BATTERY_EMPTY_MV - 10) == BATTERY_WATCH_WARN_LOW);
    for (int i = 1; i < BATTERY_EMPTY_READINGS - 1; i++) {
        CHECK(on_battery(5, BATTERY_EMPTY_MV - 10) == BATTERY_WATCH_NOTHING);
    }
    CHECK(on_battery(5, BATTERY_EMPTY_MV - 10) == BATTERY_WATCH_POWER_OFF);
}

static void the_gauge_alone_never_turns_it_off(void)
{
    /* A new cell's gauge may read nothing at all before it has learnt it: the voltage decides. */
    start();
    for (int i = 0; i < 100; i++) {
        const battery_watch_action_t action = on_battery(0, 3950);
        CHECK(action != BATTERY_WATCH_POWER_OFF);
    }
    /* A voltage not read (0) neither. */
    start();
    for (int i = 0; i < 100; i++) {
        CHECK(on_battery(2, 0) != BATTERY_WATCH_POWER_OFF);
    }
}

static void plugged_in_or_without_a_battery_nothing_is_asked(void)
{
    start();
    for (int i = 0; i < 20; i++) {
        CHECK(plugged(1, BATTERY_EMPTY_MV - 300) == BATTERY_WATCH_NOTHING);
    }
    const battery_reading_t none = {.external = true, .percent = -1};
    CHECK(battery_watch_step(&s_watch, &none) == BATTERY_WATCH_NOTHING);
    /* A plug in the middle of an empty run starts the count again. */
    start();
    for (int i = 0; i < BATTERY_EMPTY_READINGS - 1; i++) {
        on_battery(5, BATTERY_EMPTY_MV - 10);
    }
    plugged(5, 3900);
    CHECK(on_battery(5, BATTERY_EMPTY_MV - 10) != BATTERY_WATCH_POWER_OFF);
    for (int i = 1; i < BATTERY_EMPTY_READINGS - 1; i++) {
        CHECK(on_battery(5, BATTERY_EMPTY_MV - 10) != BATTERY_WATCH_POWER_OFF);
    }
    CHECK(on_battery(5, BATTERY_EMPTY_MV - 10) == BATTERY_WATCH_POWER_OFF);
}

int main(void)
{
    RUN(a_full_battery_asks_nothing);
    RUN(low_it_says_so_once);
    RUN(empty_it_turns_off_on_the_voltage_held_low);
    RUN(the_gauge_alone_never_turns_it_off);
    RUN(plugged_in_or_without_a_battery_nothing_is_asked);
    return test_summary("test_battery_watch");
}
