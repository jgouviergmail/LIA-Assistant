/*
 * sys - when the device may sleep (sys/power.h): on its cell, its eyes asleep, it sleeps too. The
 * processor then sleeps between two things to do, and whatever it is asked takes the time of a
 * waking longer. Never plugged in: nothing is spared there, and the console's USB link would not
 * survive a sleep. Never in a conversation: a voice cannot wait for a waking. Never while the
 * network is being searched or joined: the radio is kept awake through a join (the joins given
 * up of 2026-12-19), and so is the processor. Never in the safe mode, which starts as little as
 * it can.
 *
 * Pure: the caller reads the device and lets the processor sleep, or holds it awake.
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The device, as the rule reads it. */
typedef struct {
    bool normal_mode;     /**< Started as usual: not the safe mode. */
    bool on_battery;      /**< A cell, and no cable; false when the supply is not known. */
    bool eyes_asleep;     /**< The face sleeps, by night or dozed off at rest. */
    bool in_conversation; /**< A conversation runs. */
    bool joining;         /**< The network is being searched or joined. */
} sleep_rule_reading_t;

/** @brief Whether the processor may sleep between two things to do. */
bool sleep_rule_lets(const sleep_rule_reading_t *reading);

#ifdef __cplusplus
}
#endif
