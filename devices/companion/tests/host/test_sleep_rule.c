/* sources: components/sys/src */
/* When the device may sleep (sys/sleep_rule.h): on its cell, its eyes asleep, and at no other
 * time. Each « never » is a harm the sleep would do: a console that does not come back, a voice
 * that waits for a waking, a network given up while it is joined, a safe mode that starts more
 * than it should. */
#include <stdbool.h>

#include "sys/sleep_rule.h"
#include "test.h"

/* The one moment the device sleeps. */
static sleep_rule_reading_t asleep_on_its_cell(void)
{
    return (sleep_rule_reading_t){
        .normal_mode = true,
        .on_battery = true,
        .eyes_asleep = true,
        .in_conversation = false,
        .joining = false,
    };
}

static void on_its_cell_its_eyes_asleep_the_device_sleeps(void)
{
    const sleep_rule_reading_t reading = asleep_on_its_cell();
    CHECK(sleep_rule_lets(&reading));
}

static void never_plugged_in(void)
{
    sleep_rule_reading_t reading = asleep_on_its_cell();
    reading.on_battery = false;
    CHECK(!sleep_rule_lets(&reading));
}

static void never_while_the_eyes_are_awake(void)
{
    sleep_rule_reading_t reading = asleep_on_its_cell();
    reading.eyes_asleep = false;
    CHECK(!sleep_rule_lets(&reading));
}

static void never_in_a_conversation(void)
{
    sleep_rule_reading_t reading = asleep_on_its_cell();
    reading.in_conversation = true;
    CHECK(!sleep_rule_lets(&reading));
}

static void never_while_the_network_is_being_joined(void)
{
    sleep_rule_reading_t reading = asleep_on_its_cell();
    reading.joining = true;
    CHECK(!sleep_rule_lets(&reading));
}

static void never_in_the_safe_mode(void)
{
    sleep_rule_reading_t reading = asleep_on_its_cell();
    reading.normal_mode = false;
    CHECK(!sleep_rule_lets(&reading));
}

/* Of every moment there can be, that one alone: no two reasons not to sleep make one to. */
static void of_every_moment_there_can_be_that_one_alone(void)
{
    int let = 0;
    for (unsigned bits = 0; bits < 32u; bits++) {
        const sleep_rule_reading_t reading = {
            .normal_mode = (bits & 1u) != 0u,
            .on_battery = (bits & 2u) != 0u,
            .eyes_asleep = (bits & 4u) != 0u,
            .in_conversation = (bits & 8u) != 0u,
            .joining = (bits & 16u) != 0u,
        };
        let += sleep_rule_lets(&reading) ? 1 : 0;
    }
    CHECK(let == 1);
}

int main(void)
{
    RUN(on_its_cell_its_eyes_asleep_the_device_sleeps);
    RUN(never_plugged_in);
    RUN(never_while_the_eyes_are_awake);
    RUN(never_in_a_conversation);
    RUN(never_while_the_network_is_being_joined);
    RUN(never_in_the_safe_mode);
    RUN(of_every_moment_there_can_be_that_one_alone);
    return test_summary("test_sleep_rule");
}
