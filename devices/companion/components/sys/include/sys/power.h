/*
 * The processor's speed. With power management (sdkconfig: CONFIG_PM_ENABLE) the processor runs
 * at its full speed whenever either core runs anything, and slows down while both rest: ESP-IDF
 * holds a full-speed lock for each core from the interrupt that wakes it to its idle task
 * (pm_impl.c, "rtos0" and "rtos1"), so all the device's work, a frame's or a session's, is done
 * as fast as without it. Without power management, nothing here does anything.
 */
#pragma once

/** Sets the two speeds, the full one and `low_mhz`, and logs them. Once, at the start. */
void power_start(int low_mhz);

/** In a measurement build (CONFIG_PM_PROFILING): the time spent at each speed and the time each
 *  lock was held (the Wi-Fi awake, the audio port running…), logged; nothing otherwise. */
void power_log(void);
