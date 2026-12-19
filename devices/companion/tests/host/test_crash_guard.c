/* sources: components/sys/src */
/*
 * What the restarts say (spec § 6.10): three crashes in a row, each before its start survived its
 * window, and the device starts in a safe mode; a clean restart, power or the host start over.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "constants.h"
#include "sys/crash_guard.h"
#include "test.h"

static crash_memory_t m;

/* The memory as a power-on leaves it: whatever was there. */
static void power_on(void)
{
    memset(&m, 0xA5, sizeof(m));
    CHECK(crash_guard_start(&m, RESTART_POWER) == BOOT_NORMAL);
}

static void crashes_in_a_row_before_the_window_enter_the_safe_mode(void)
{
    power_on();
    for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_NORMAL);
    }
    CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_SAFE);
    /* Still crashing in the safe mode: it stays there. */
    CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_SAFE);
}

static void a_start_that_survived_its_window_counts_its_crash_alone(void)
{
    power_on();
    for (int round = 0; round < 3; round++) {
        for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
            CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_NORMAL);
        }
        crash_guard_survived(&m);
    }
    /* In the safe mode, once it survived: the next crash tries the normal mode again. */
    for (int i = 0; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        crash_guard_start(&m, RESTART_FAULT);
    }
    crash_guard_survived(&m);
    CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_NORMAL);
}

static void a_clean_restart_power_or_the_host_start_over(void)
{
    const restart_kind_t over[] = {RESTART_POWER, RESTART_HOST};
    for (size_t k = 0; k < sizeof(over) / sizeof(over[0]); k++) {
        power_on();
        for (int i = 0; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
            crash_guard_start(&m, RESTART_FAULT);
        }
        CHECK(crash_guard_start(&m, over[k]) == BOOT_NORMAL);
        for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
            CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_NORMAL);
        }
    }
    /* A restart asked on purpose leaves the safe mode too, and counts nothing. */
    for (int i = 0; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        crash_guard_start(&m, RESTART_FAULT);
    }
    crash_guard_clean_restart(&m, false);
    CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_NORMAL);
    for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_NORMAL);
    }
}

static void a_software_restart_nobody_asked_is_a_crash(void)
{
    power_on();
    for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_NORMAL);
    }
    CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_SAFE);
    /* A clean restart is asked once: the start after the next one counts again. */
    power_on();
    crash_guard_clean_restart(&m, false);
    crash_guard_start(&m, RESTART_SOFTWARE);
    for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_NORMAL);
    }
    CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_SAFE);
}

static void a_memory_that_is_not_the_guard_s_counts_nothing(void)
{
    /* After a power loss the memory holds anything, even a large count: it is not read. */
    memset(&m, 0xFF, sizeof(m));
    CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_NORMAL);
    for (int i = 2; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_NORMAL);
    }
    CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_SAFE);
    /* Nor is a clean mark it did not write. */
    memset(&m, 0xFF, sizeof(m));
    CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_NORMAL);
    for (int i = 2; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_NORMAL);
    }
    CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_SAFE);
}

/* A fault during a restart asked on purpose (a watchdog in the fade-out) stays a crash; a clean
 * mark that is not the guard's word (a bit flipped) is no request. */
static void only_the_software_restart_asked_is_clean(void)
{
    power_on();
    for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        crash_guard_start(&m, RESTART_FAULT);
    }
    crash_guard_clean_restart(&m, false);
    CHECK(crash_guard_start(&m, RESTART_FAULT) == BOOT_SAFE);
    power_on();
    for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        crash_guard_start(&m, RESTART_FAULT);
    }
    crash_guard_clean_restart(&m, false);
    m.clean_asked ^= 1u << 7;
    CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_SAFE);
}

/* An upkeep restart asks a quiet start: the start right after it, and only after the software
 * restart that was asked; never after a fault, power or the host, never from a mark that is not
 * the guard's word. A quiet restart is clean: it counts nothing. */
static void an_upkeep_restart_asks_a_quiet_start(void)
{
    power_on();
    CHECK(!crash_guard_quiet(&m));
    for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        crash_guard_start(&m, RESTART_FAULT);
    }
    crash_guard_clean_restart(&m, true);
    CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_NORMAL);
    CHECK(crash_guard_quiet(&m));
    /* Once: the next start is not quiet, nor is the person's restart. */
    crash_guard_clean_restart(&m, false);
    CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_NORMAL);
    CHECK(!crash_guard_quiet(&m));
    crash_guard_clean_restart(&m, true);
    crash_guard_start(&m, RESTART_SOFTWARE);
    CHECK(crash_guard_quiet(&m));
    crash_guard_start(&m, RESTART_SOFTWARE);
    CHECK(!crash_guard_quiet(&m));
    const restart_kind_t loud[] = {RESTART_FAULT, RESTART_POWER, RESTART_HOST};
    for (size_t k = 0; k < sizeof(loud) / sizeof(loud[0]); k++) {
        power_on();
        crash_guard_clean_restart(&m, true);
        crash_guard_start(&m, loud[k]);
        CHECK(!crash_guard_quiet(&m));
    }
    /* A quiet mark with a bit flipped asks nothing; the clean mark beside it still counts. */
    power_on();
    for (int i = 1; i < SYS_EARLY_CRASHES_FOR_SAFE_MODE; i++) {
        crash_guard_start(&m, RESTART_FAULT);
    }
    crash_guard_clean_restart(&m, true);
    m.quiet_asked ^= 1u << 3;
    CHECK(crash_guard_start(&m, RESTART_SOFTWARE) == BOOT_NORMAL);
    CHECK(!crash_guard_quiet(&m));
    /* A clean mark with a bit flipped: no request at all, the quiet one beside it neither. */
    power_on();
    crash_guard_clean_restart(&m, true);
    m.clean_asked ^= 1u << 5;
    crash_guard_start(&m, RESTART_SOFTWARE);
    CHECK(!crash_guard_quiet(&m));
    /* A memory the guard did not write says nothing quiet, before or after its start, nor once
     * its mark is gone. */
    memset(&m, 0xFF, sizeof(m));
    CHECK(!crash_guard_quiet(&m));
    crash_guard_start(&m, RESTART_SOFTWARE);
    CHECK(!crash_guard_quiet(&m));
    power_on();
    crash_guard_clean_restart(&m, true);
    crash_guard_start(&m, RESTART_SOFTWARE);
    m.magic ^= 1u;
    CHECK(!crash_guard_quiet(&m));
}

int main(void)
{
    RUN(only_the_software_restart_asked_is_clean);
    RUN(crashes_in_a_row_before_the_window_enter_the_safe_mode);
    RUN(a_start_that_survived_its_window_counts_its_crash_alone);
    RUN(a_clean_restart_power_or_the_host_start_over);
    RUN(a_software_restart_nobody_asked_is_a_crash);
    RUN(a_memory_that_is_not_the_guard_s_counts_nothing);
    RUN(an_upkeep_restart_asks_a_quiet_start);
    return test_summary("test_crash_guard");
}
