/*
 * inputs - what the person does to the device, as events.
 *
 * Four recognizers turn raw readings into events: touch gestures (gesture.h), motions of the
 * device (motion.h), its turns (rotation.h) and button presses (buttons.h). They are portable C,
 * fed with timestamped samples, and tested on a PC. The task that reads the hardware and feeds
 * them is sense.h.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** What happened. */
typedef enum {
    INPUTS_TAP = 0,      /**< A short touch that did not move. */
    INPUTS_DOUBLE_TAP,   /**< A second tap right after a first one (the first was reported). */
    INPUTS_LONG_PRESS,   /**< A touch held still; reported while it is still held. */
    INPUTS_STROKE,       /**< A slow caress across the screen. */
    INPUTS_CIRCLE,       /**< A finger drawing a circle; reported as soon as it is one. */
    INPUTS_FLICK,        /**< A straight swipe, brief or fast; where it began, which way it went. */
    INPUTS_TICKLE,       /**< A finger scrubbing, turning back often; reported once, while it
                              still scrubs. */
    INPUTS_LONG_HOLD,    /**< A long press that goes on; reported once more, still held. */
    INPUTS_SHAKE,        /**< The device shaken back and forth. */
    INPUTS_PICKUP,       /**< The device lifted or moved after a rest. */
    INPUTS_FREEFALL,     /**< The device falling. */
    INPUTS_FACE_DOWN,    /**< The device lying with its screen against the table. */
    INPUTS_FACE_UP,      /**< ... and turned back. */
    INPUTS_SPIN,         /**< The device twirled round, about any axis (the gyroscope). */
    INPUTS_UPSIDE_DOWN,  /**< The device kept upside down for a while; once a stay. */
    INPUTS_LANDED,       /**< The device lying still again after a fall. */
    INPUTS_BUTTON_SHORT, /**< A button pressed and released quickly. */
    INPUTS_BUTTON_LONG,  /**< A button held; reported while it is still held. */
    INPUTS_KIND_COUNT,
} inputs_kind_t;

/** The device's buttons. */
typedef enum {
    INPUTS_BUTTON_BOOT = 0,
    INPUTS_BUTTON_PWR,
    INPUTS_BUTTON_COUNT,
} inputs_button_t;

typedef struct {
    inputs_kind_t kind;
    float x;        /**< Where, in screen pixels, for a touch gesture. */
    float y;
    float dx;       /**< Which way, for a flick: a vector of length 1 (x right, y down). */
    float dy;
    uint8_t button; /**< Which, for a button event (inputs_button_t). */
} inputs_event_t;

/** Most events a recognizer reports for one sample. */
#define INPUTS_MAX_EVENTS 2

/** @brief A short name for an event, for logs. */
const char *inputs_kind_name(inputs_kind_t kind);

#ifdef __cplusplus
}
#endif
