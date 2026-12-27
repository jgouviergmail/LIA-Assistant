/* sys - the battery, watched (see battery_watch.h). */
#include "sys/battery_watch.h"

#include <string.h>

#include "constants.h"

void battery_watch_config_default(battery_watch_config_t *cfg)
{
    *cfg = (battery_watch_config_t){
        .low_percent = BATTERY_LOW_PERCENT,
        .rearm_percent = BATTERY_REARM_PERCENT,
        .empty_mv = BATTERY_EMPTY_MV,
        .empty_readings = BATTERY_EMPTY_READINGS,
    };
}

void battery_watch_init(battery_watch_t *watch, const battery_watch_config_t *cfg)
{
    memset(watch, 0, sizeof(*watch));
    watch->cfg = *cfg;
}

battery_watch_action_t battery_watch_step(battery_watch_t *watch, const battery_reading_t *reading)
{
    const battery_watch_config_t *cfg = &watch->cfg;
    if (!reading->battery || reading->external) {
        /* Plugged in, or nothing to watch: everything starts again. */
        watch->warned = false;
        watch->low_run = 0;
        watch->off_said = false;
        return BATTERY_WATCH_NOTHING;
    }
    if (watch->off_said) {
        return BATTERY_WATCH_NOTHING; /* on its way off */
    }
    /* The voltage, held low: one dip under a conversation's draw is not the end. */
    watch->low_run = reading->mv > 0 && reading->mv <= cfg->empty_mv ? watch->low_run + 1 : 0;
    if (watch->low_run >= cfg->empty_readings) {
        watch->off_said = true;
        return BATTERY_WATCH_POWER_OFF;
    }
    if (reading->percent > cfg->rearm_percent) {
        watch->warned = false;
    }
    if (reading->percent >= 0 && reading->percent <= cfg->low_percent && !watch->warned) {
        watch->warned = true;
        return BATTERY_WATCH_WARN_LOW;
    }
    return BATTERY_WATCH_NOTHING;
}
