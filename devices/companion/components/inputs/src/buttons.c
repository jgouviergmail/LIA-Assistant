/* inputs - one button: debounced, short and long presses. */
#include "inputs/buttons.h"

#include <string.h>

#include "constants.h"

static float elapsed_ms(uint64_t now_us, uint64_t then_us)
{
    return now_us > then_us ? (float)(now_us - then_us) * 0.001f : 0.0f;
}

void button_config_default(button_config_t *cfg, inputs_button_t button)
{
    *cfg = (button_config_t){
        .debounce_ms = INPUTS_BUTTON_DEBOUNCE_MS,
        .short_max_ms = INPUTS_BUTTON_SHORT_MAX_MS,
        .long_ms = button == INPUTS_BUTTON_BOOT ? INPUTS_BUTTON_BOOT_LONG_MS
                                                : INPUTS_BUTTON_PWR_LONG_MS,
    };
}

void button_init(button_t *button, inputs_button_t id, const button_config_t *cfg)
{
    memset(button, 0, sizeof(*button));
    button->cfg = *cfg;
    button->id = (uint8_t)id;
}

int button_feed(button_t *button, uint64_t t_us, bool pressed, inputs_event_t *out)
{
    if (!button->started) {
        /* A button already held when the device starts is not a press of this session. */
        button->started = true;
        button->raw = pressed;
        button->raw_since = t_us;
        button->pressed = pressed;
        button->pressed_us = t_us;
        button->held_at_start = pressed;
        return 0;
    }
    if (pressed != button->raw || t_us < button->raw_since) {
        button->raw = pressed;
        button->raw_since = t_us;
    }
    /* The level counts once it has held for the debounce time; the press began when it did. */
    if (button->raw != button->pressed &&
        elapsed_ms(t_us, button->raw_since) >= button->cfg.debounce_ms) {
        button->pressed = button->raw;
        if (button->pressed) {
            button->pressed_us = button->raw_since;
            button->long_fired = false;
        } else {
            const bool meant = !button->held_at_start && !button->long_fired;
            const float held_ms = elapsed_ms(button->raw_since, button->pressed_us);
            button->held_at_start = false;
            if (meant && held_ms < button->cfg.short_max_ms) {
                *out = (inputs_event_t){.kind = INPUTS_BUTTON_SHORT, .button = button->id};
                return 1;
            }
            return 0;
        }
    }
    if (button->pressed && !button->held_at_start && !button->long_fired &&
        elapsed_ms(t_us, button->pressed_us) >= button->cfg.long_ms) {
        button->long_fired = true;
        *out = (inputs_event_t){.kind = INPUTS_BUTTON_LONG, .button = button->id};
        return 1;
    }
    return 0;
}
