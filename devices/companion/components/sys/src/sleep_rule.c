/* sys - when the device may sleep (see sleep_rule.h). */
#include "sys/sleep_rule.h"

bool sleep_rule_lets(const sleep_rule_reading_t *reading)
{
    return reading->normal_mode && reading->on_battery && reading->eyes_asleep &&
           !reading->in_conversation && !reading->joining;
}
