/*
 * net - times of day: "HH:MM" read into minutes since midnight, and windows of the day that may
 * wrap past midnight (the night hours). Portable C: it runs unchanged in the host tests.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define DAYTIME_MINUTES 1440

/**
 * @brief Seconds since 1970-01-01 00:00:00 UTC of a date read in UTC (a clock's), whatever the
 * time zone: month 1..12, day 1..31.
 */
int64_t daytime_epoch(int year, int month, int day, int hour, int minute, int second);

/** @brief Minutes since midnight of "HH:MM" (or "H:MM"), 0..1439; -1 when it is not one. */
int daytime_parse(const char *hhmm);

/**
 * @brief Whether a minute of the day lies in [start, end): a window whose end comes before its
 * start wraps past midnight; one that starts where it ends, or with a bound that is not a
 * minute of the day, holds nothing.
 */
bool daytime_within(int start, int end, int minute);

#ifdef __cplusplus
}
#endif
