/* sys - upkeep: the restarts the device makes on its own (see upkeep.h). */
#include "sys/upkeep.h"

#include "constants.h"

#define MINUTES_PER_DAY (24 * 60)

void upkeep_config_default(upkeep_config_t *cfg)
{
    *cfg = (upkeep_config_t){
        .free_floor_bytes = UPKEEP_INTERNAL_FREE_FLOOR_BYTES,
        .largest_floor_bytes = UPKEEP_INTERNAL_LARGEST_FLOOR_BYTES,
        .low_readings = UPKEEP_LOW_READINGS,
        .memory_after_ms = UPKEEP_MEMORY_AFTER_MS,
        .night_minute = UPKEEP_NIGHT_MINUTE,
        .night_window_minutes = UPKEEP_NIGHT_WINDOW_MINUTES,
        .night_after_ms = UPKEEP_NIGHT_AFTER_MS,
        .quiet_ms = UPKEEP_QUIET_MS,
    };
}

void upkeep_init(upkeep_t *upkeep, const upkeep_config_t *cfg)
{
    *upkeep = (upkeep_t){.cfg = *cfg};
}

/* Whether `minute` is within the window that opens at the maintenance hour (past midnight too). */
static bool within_night_window(const upkeep_config_t *cfg, int minute)
{
    const int after = ((minute - cfg->night_minute) % MINUTES_PER_DAY + MINUTES_PER_DAY) %
                      MINUTES_PER_DAY;
    return after < cfg->night_window_minutes;
}

upkeep_verdict_t upkeep_read(upkeep_t *upkeep, const upkeep_reading_t *reading)
{
    const upkeep_config_t *cfg = &upkeep->cfg;
    if (!reading->at_rest) {
        upkeep->low_in_a_row = 0; /* a session holds memory on purpose */
        return UPKEEP_STAY;
    }
    const bool low = reading->internal_free < cfg->free_floor_bytes ||
                     reading->internal_largest < cfg->largest_floor_bytes;
    upkeep->low_in_a_row = low ? upkeep->low_in_a_row + 1 : 0;
    if (reading->since_input_ms < cfg->quiet_ms) {
        return UPKEEP_STAY;
    }
    if (upkeep->low_in_a_row >= cfg->low_readings && reading->uptime_ms >= cfg->memory_after_ms) {
        return UPKEEP_MEMORY;
    }
    if (reading->minute_of_day >= 0 && within_night_window(cfg, reading->minute_of_day) &&
        reading->uptime_ms >= cfg->night_after_ms) {
        return UPKEEP_NIGHT;
    }
    return UPKEEP_STAY;
}
