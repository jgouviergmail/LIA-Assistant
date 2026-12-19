/*
 * inputs - one button: debounced, short and long presses.
 *
 * A press released before short_max_ms is a short press; one held to long_ms is a long press,
 * reported while it is still held. A press between the two is nothing: neither half-meant.
 * A button already held when the first sample comes is ignored until it is released.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "inputs/inputs.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float debounce_ms;
    float short_max_ms;
    float long_ms;
} button_config_t;

/* --- Private state: the caller allocates it, only buttons.c reads or writes it. ------------ */
typedef struct {
    button_config_t cfg;
    uint8_t id;
    bool started;
    bool raw;             /* the last level read */
    uint64_t raw_since;   /* since when it reads that */
    bool pressed;         /* the debounced level */
    uint64_t pressed_us;  /* when the press began */
    bool long_fired;
    bool held_at_start;   /* pressed before the first sample: ignored until released */
} button_t;

/** @brief Fill a configuration with the values of config/constants.h for one button. */
void button_config_default(button_config_t *cfg, inputs_button_t button);

void button_init(button_t *button, inputs_button_t id, const button_config_t *cfg);

/**
 * @brief One reading of the button.
 *
 * @param t_us When, in microseconds; never earlier than the previous reading.
 * @param pressed Its level, as read.
 * @param[out] out Room for one event.
 * @return 1 when an event was written, 0 otherwise.
 */
int button_feed(button_t *button, uint64_t t_us, bool pressed, inputs_event_t *out);

#ifdef __cplusplus
}
#endif
