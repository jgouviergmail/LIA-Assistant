/*
 * sys - upkeep: the restarts the device makes on its own, at rest (spec § 6.10). Two reasons: its
 * internal memory under a floor several readings in a row (what a session needs might no longer
 * be found, in one piece), and the maintenance hour of the night. Never while a session or the
 * start is under way, never soon after the person touched, moved or pressed something, and never
 * sooner after a start than a bound: a floor set wrong cannot make a restart loop.
 *
 * Pure code: the port reads the memory, the hour and the rest, then restarts quietly.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    UPKEEP_STAY = 0, /**< Nothing to do. */
    UPKEEP_MEMORY,   /**< Restart: the internal memory stayed under its floor. */
    UPKEEP_NIGHT,    /**< Restart: the maintenance hour of the night. */
} upkeep_verdict_t;

typedef struct {
    uint32_t free_floor_bytes;    /**< Internal memory free, all pieces together. */
    uint32_t largest_floor_bytes; /**< Internal memory free in one piece. */
    int low_readings;             /**< Readings in a row, at rest, under a floor. */
    int64_t memory_after_ms;      /**< Since the start, before a restart for memory. */
    int night_minute;             /**< Of the local day: when the maintenance restart comes. */
    int night_window_minutes;     /**< How long after it the restart may still come. */
    int64_t night_after_ms;       /**< Since the start, before a maintenance restart. */
    int64_t quiet_ms;             /**< Since the last touch, move or press. */
} upkeep_config_t;

/** What the port reads, every UPKEEP_READ_PERIOD_MS. */
typedef struct {
    int64_t uptime_ms;
    bool at_rest;            /**< No session, the start over. */
    int64_t since_input_ms;  /**< Since the last touch, move or press. */
    int minute_of_day;       /**< Local; -1 while the time is not known. */
    uint32_t internal_free;
    uint32_t internal_largest;
} upkeep_reading_t;

typedef struct {
    upkeep_config_t cfg;
    int low_in_a_row;
} upkeep_t;

/** @brief The values of config/constants.h (UPKEEP_*). */
void upkeep_config_default(upkeep_config_t *cfg);

void upkeep_init(upkeep_t *upkeep, const upkeep_config_t *cfg);

/** @brief One reading: whether the device restarts now, and why. */
upkeep_verdict_t upkeep_read(upkeep_t *upkeep, const upkeep_reading_t *reading);

#ifdef __cplusplus
}
#endif
