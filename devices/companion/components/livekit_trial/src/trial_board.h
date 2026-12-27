/*
 * livekit_trial - the board the T9 probes were measured on. They write the 1.8's ES8311 registers
 * themselves (its preamplifier, register 0x14): on another board those registers are another
 * chip's (the 1.75C records through an ES7210), and the probe does not run.
 */
#pragma once

#include <stdbool.h>

#include "board/board.h"
#include "esp_log.h"

static inline bool trial_on_the_1_8(const char *tag)
{
    const board_model_t model = board_caps()->model;
    if (model == BOARD_MODEL_AMOLED_1_8_V1 || model == BOARD_MODEL_AMOLED_1_8_V2) {
        return true;
    }
    ESP_LOGW(tag, "measured on the 1.8's codec: not run on the %s", board_model_name(model));
    return false;
}

/* The sound bench of the full duplex study reads the speaker's own signal as the 1.75C wires it
 * back to its microphones' converter: no other board has that wire there. */
static inline bool trial_on_the_1_75c(const char *tag)
{
    const board_model_t model = board_caps()->model;
    if (model == BOARD_MODEL_AMOLED_1_75C) {
        return true;
    }
    ESP_LOGW(tag, "the 1.75C's wiring: not run on the %s", board_model_name(model));
    return false;
}
