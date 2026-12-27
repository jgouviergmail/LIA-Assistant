/*
 * The processor's speed, and its sleep. With power management (sdkconfig: CONFIG_PM_ENABLE) the
 * processor runs at its full speed whenever either core runs anything, and slows down while both
 * rest: ESP-IDF holds a full-speed lock for each core from the interrupt that wakes it to its
 * idle task (pm_impl.c, "rtos0" and "rtos1"), so all the device's work, a frame's or a session's,
 * is done as fast as without it.
 *
 * The processor may also sleep between two things to do, both cores at rest for a few
 * milliseconds (sdkconfig: CONFIG_FREERTOS_USE_TICKLESS_IDLE, ESP-IDF's automatic light sleep),
 * until a timer, the radio or the touch controller's line wakes it. Held off unless the caller
 * lets it (power_let_sleep, on sys/sleep_rule.h's word): the device decides when nothing it does
 * can suffer from the time a waking takes. Never while a USB host is there, whatever the caller
 * says (CONFIG_USJ_NO_AUTO_LS_ON_CONNECTION): the console's link would not survive a sleep.
 *
 * While it sleeps the tick clock is no clock. ESP-IDF steps FreeRTOS's tick count by what each
 * call to sleep took, from the call to its return; but its own tick counter, stopped for the
 * sleep alone, ran while the chip entered it and left it, and its tick routine catches that up as
 * well: counted twice, the ticks run ahead of the time (6 % ahead while the eyes slept, measured
 * 2026-12-24, on a compensation its documentation gives for exact; no setting of ESP-IDF 5.5
 * changes it). What must come on time is counted on the timer (esp_timer), never in ticks: the
 * frames, the journal, the watches. What is paced in ticks (a task's round, a time-out) comes a
 * little early while the device sleeps, and the log's time stamps, which count ticks, no longer
 * tell the time since the start (power_slept says by how much).
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

/** What the processor slept since the device started. */
typedef struct {
    uint64_t slept_us;      /**< The time asleep, as ESP-IDF counts it: from each call to sleep to
                                 its return, what the chip takes to enter and to leave included. */
    uint32_t sleeps;        /**< How many times it slept. */
    uint32_t refused;       /**< How many times the chip refused to, something to wake for being
                                 there already: no part of the time above. */
    int32_t ticks_ahead_ms; /**< How far the tick clock ran ahead of the timer meanwhile. */
} power_slept_t;

/** Sets the two speeds, the full one and `low_mhz`, and logs them; the sleep is made possible
 *  and held off. Once, at the start. */
void power_start(int low_mhz);

/** Lets the processor sleep between two things to do, or holds it awake again. Said in the log
 *  when it changes. One task's alone to call. */
void power_let_sleep(bool may);

/** What the processor slept so far. From any task. */
void power_slept(power_slept_t *out);

/** In a measurement build (CONFIG_PM_PROFILING): the time spent at each speed and the time each
 *  lock was held (the Wi-Fi awake, the audio port running…), logged; nothing otherwise. */
void power_log(void);
