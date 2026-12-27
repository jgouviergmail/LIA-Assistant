/*
 * sys - the battery, watched: « battery low » once as it gets low, and the device turned off
 * cleanly before the power manager cuts it (its own floor, the power-off voltage, is lower and
 * abrupt). The voltage decides the turning off, held under its line over a few readings (a
 * conversation's draw makes it dip): never the gauge alone, which learns a new cell over its
 * first cycles. Plugged in, or without a battery, nothing is asked.
 *
 * Pure: the caller reads the power manager every BATTERY_READ_PERIOD_MS and does what is asked.
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/** One reading of what powers the device. */
typedef struct {
    bool external; /**< A supply on the USB connector. */
    bool battery;  /**< A battery connected. */
    int percent;   /**< The gauge's estimate, 0..100; -1 when unknown. */
    int mv;        /**< The cell's voltage, millivolts; 0 when not read. */
} battery_reading_t;

typedef struct {
    int low_percent;   /**< At or under it, on the battery: « battery low », once. */
    int rearm_percent; /**< Above it, or plugged in, it may be said again. */
    int empty_mv;      /**< At or under it ... */
    int empty_readings; /**< ... this many readings in a row: the device turns off. */
} battery_watch_config_t;

typedef struct {
    battery_watch_config_t cfg;
    bool warned;   /* « battery low » said, not re-armed since */
    int low_run;   /* readings in a row at or under the empty line */
    bool off_said; /* the turning off asked: once */
} battery_watch_t;

typedef enum {
    BATTERY_WATCH_NOTHING = 0,
    BATTERY_WATCH_WARN_LOW,  /**< Say it is low. */
    BATTERY_WATCH_POWER_OFF, /**< Turn the device off, cleanly. */
} battery_watch_action_t;

/** @brief Fill a configuration with the values of config/constants.h. */
void battery_watch_config_default(battery_watch_config_t *cfg);

void battery_watch_init(battery_watch_t *watch, const battery_watch_config_t *cfg);

/** @brief One reading: what to do now. */
battery_watch_action_t battery_watch_step(battery_watch_t *watch, const battery_reading_t *reading);

#ifdef __cplusplus
}
#endif
