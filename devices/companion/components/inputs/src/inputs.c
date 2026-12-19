/* inputs - names of the events, for logs. */
#include "inputs/inputs.h"

static const char *const k_names[] = {
    [INPUTS_TAP] = "tap",
    [INPUTS_DOUBLE_TAP] = "double_tap",
    [INPUTS_LONG_PRESS] = "long_press",
    [INPUTS_STROKE] = "stroke",
    [INPUTS_CIRCLE] = "circle",
    [INPUTS_FLICK] = "flick",
    [INPUTS_TICKLE] = "tickle",
    [INPUTS_LONG_HOLD] = "long_hold",
    [INPUTS_SHAKE] = "shake",
    [INPUTS_PICKUP] = "pickup",
    [INPUTS_FREEFALL] = "freefall",
    [INPUTS_FACE_DOWN] = "face_down",
    [INPUTS_FACE_UP] = "face_up",
    [INPUTS_SPIN] = "spin",
    [INPUTS_UPSIDE_DOWN] = "upside_down",
    [INPUTS_LANDED] = "landed",
    [INPUTS_BUTTON_SHORT] = "button_short",
    [INPUTS_BUTTON_LONG] = "button_long",
};

_Static_assert(sizeof(k_names) / sizeof(k_names[0]) == INPUTS_KIND_COUNT, "a name per event");

const char *inputs_kind_name(inputs_kind_t kind)
{
    return (unsigned)kind < INPUTS_KIND_COUNT ? k_names[kind] : "unknown";
}
