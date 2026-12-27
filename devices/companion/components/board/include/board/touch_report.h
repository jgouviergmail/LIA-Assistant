/*
 * board - what a touch controller's report says, in the screen's pixels.
 *
 * Pure (no ESP-IDF): the port reads the bytes, this reads them. Two layouts:
 * - CST820 and FT3168 (the 1.8): from register 0x02, five bytes: the number of fingers in the low
 *   four bits, then x and y on twelve bits each, high byte first (the high bytes' upper bits carry
 *   an event flag, masked away). Their axes are the screen's.
 * - CST9217 (the 1.75C): from the sixteen-bit register 0xD000, ten bytes; byte 6 is 0xAB when the
 *   controller has a report, anything else between its reports (seen on the bench: such frames,
 *   while no finger was on, never carry it). The status of the first finger in the low four bits
 *   of byte 0 (6: touching), the number of fingers in byte 5's low seven bits, x and y on twelve
 *   bits: bytes 1 and 2 their high eight, byte 3 their low four each (x's in its upper half).
 *   Its axes run against the screen's on that board (the facts say so: board_models.h).
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** One reading of the touch screen, in display pixels. */
typedef struct {
    bool down; /**< A finger is on the screen. */
    uint16_t x;
    uint16_t y;
} board_touch_t;

/** The screen a report is read for: its size, and which of its axes the controller's run against. */
typedef struct {
    uint16_t width;
    uint16_t height;
    bool mirror_x;
    bool mirror_y;
} touch_geometry_t;

typedef enum {
    TOUCH_REPORT_READ = 0, /**< A reading: a finger, or none. */
    TOUCH_REPORT_NONE,     /**< No report this time (the CST9217 between its reports). */
    TOUCH_REPORT_INVALID,  /**< A misread. */
} touch_report_t;

#define TOUCH_CST8XX_REGISTER 0x02
#define TOUCH_CST8XX_BYTES 5
#define TOUCH_CST9217_REGISTER 0xD000
#define TOUCH_CST9217_BYTES 10

/** @brief A CST820's or FT3168's five bytes. */
touch_report_t touch_report_cst8xx(const uint8_t data[TOUCH_CST8XX_BYTES],
                                   const touch_geometry_t *geometry, board_touch_t *out);

/** @brief A CST9217's ten bytes. */
touch_report_t touch_report_cst9217(const uint8_t data[TOUCH_CST9217_BYTES],
                                    const touch_geometry_t *geometry, board_touch_t *out);

#ifdef __cplusplus
}
#endif
