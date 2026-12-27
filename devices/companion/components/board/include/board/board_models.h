/*
 * board - the boards the firmware knows: how each is recognised, and what it is made of that the
 * rest of the firmware reads (its screen, its touch controller, how its motion sensor sits).
 *
 * Pure (no ESP-IDF): the port probes the I2C bus and reads the sensors, this decides and maps; the
 * host tests hold the tables against what was measured on each board. The pins and the panel's
 * initialisation, which only the port uses, are its profiles' (port/, boards/).
 *
 * One binary for every board: only the I2C bus, on the same pins everywhere, is used before the
 * board is known, and on it the audio rail of an AXP2101 (identified by its chip id), the same on
 * every board that has one. A pin that is an output on one board is an output of another chip on
 * the other (the 1.8's display clock, GPIO 11, is the 1.75C's touch interrupt), so no pin is
 * driven until the answer is in.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The boards the firmware runs on. */
typedef enum {
    BOARD_MODEL_UNKNOWN = 0,
    BOARD_MODEL_AMOLED_1_8_V1, /**< Waveshare ESP32-S3-Touch-AMOLED-1.8: SH8601 panel, FT3168 touch. */
    BOARD_MODEL_AMOLED_1_8_V2, /**< The same board: CO5300 panel, CST820 touch. */
    BOARD_MODEL_AMOLED_1_75C,  /**< Waveshare ESP32-S3-Touch-AMOLED-1.75C: round CO5300, CST9217. */
    BOARD_MODEL_COUNT,
} board_model_t;

/** What can be told of a board before anything on it is reset. */
typedef enum {
    BOARD_FAMILY_UNKNOWN = 0,
    BOARD_FAMILY_AMOLED_1_8,
    BOARD_FAMILY_AMOLED_1_75C,
} board_family_t;

/** What answered on the I2C bus at start, before any reset. */
typedef struct {
    bool expander; /**< A TCA9554 at 0x20: the 1.8 has one, the 1.75C none. */
    bool es7210;   /**< An ES7210 at 0x40: the 1.75C's microphones' converter. */
    bool cst9217;  /**< A CST9217 at 0x5A: the 1.75C's touch controller. */
} board_signature_t;

/** I2C addresses the signature is read at. */
#define BOARD_SIGNATURE_ADDR_EXPANDER 0x20
#define BOARD_SIGNATURE_ADDR_ES7210 0x40
#define BOARD_SIGNATURE_ADDR_CST9217 0x5A

/** The touch controllers, by how they report. */
typedef enum {
    BOARD_TOUCH_CST8XX = 0, /**< CST820 and FT3168: register 0x02, five bytes. */
    BOARD_TOUCH_CST9217,    /**< Register 0xD000, ten bytes, acknowledged. */
} board_touch_kind_t;

/** One axis of the screen read from the motion sensor: which of its axes, which way. */
typedef struct {
    uint8_t axis; /**< 0, 1 or 2: the sensor's x, y or z. */
    int8_t sign;  /**< 1 or -1. */
} board_axis_t;

/**
 * How the motion sensor sits under the screen. The screen's axes: x to the right, y down, z out of
 * the screen. The turns, in the screen's words (board.h, board_motion_t): tip, the face turning
 * up (its top edge going away); turn, towards its right edge; spin, clockwise as seen.
 */
typedef struct {
    board_axis_t accel[3];
    board_axis_t tip;
    board_axis_t turn;
    board_axis_t spin;
} board_axes_t;

/** What the motion sensor measures, in the screen's words. */
typedef struct {
    float accel_g[3]; /**< The acceleration, in g, along the screen's axes: x to the right, y
                           down, z out of the screen. At rest it points up, away from the ground. */
    float tip_dps;    /**< Turning, degrees a second; positive, the face turns up (its top edge
                           going away from the person). */
    float turn_dps;   /**< Positive, the face turns towards its right edge. */
    float spin_dps;   /**< Positive, the screen turns clockwise as the person sees it. */
} board_motion_t;

/** What a board is made of that the rest of the firmware reads. */
typedef struct {
    const char *name;  /**< For logs. */
    uint16_t width;    /**< The screen's visible pixels across ... */
    uint16_t height;   /**< ... and down. */
    bool round;        /**< The visible area is the disc inscribed in that square. */
    int16_t x_gap;     /**< The first visible column of the panel's memory. */
    /** This panel's pixels for one pixel of the 1.8's, on which the gestures were tuned: the ratio
     *  of their sizes, so that a finger's motion is read alike on both. */
    float touch_scale;
    board_touch_kind_t touch_kind;
    uint8_t touch_address;
    bool touch_mirror_x; /**< The controller's x runs against the screen's. */
    bool touch_mirror_y;
    board_axes_t axes;
} board_model_facts_t;

/** @brief The family a signature tells: a contradiction, or nothing known, is no family. */
board_family_t board_family_of(const board_signature_t *seen);

/**
 * @brief The model, once a family's resets are done: the 1.8's revision is read from which touch
 *        controller answers (an unknown revision is taken as the one in production, the V2).
 */
board_model_t board_model_of(board_family_t family, bool cst820, bool ft3168);

/** @brief A model's facts; NULL for an unknown model. */
const board_model_facts_t *board_model_facts(board_model_t model);

/** @brief A short name for a model, for logs; never NULL. */
const char *board_model_name(board_model_t model);

/** @brief The sensor's reading in the screen's words. */
void board_axes_apply(const board_axes_t *axes, const float accel_g[3], const float gyro_dps[3],
                      board_motion_t *out);

#ifdef __cplusplus
}
#endif
