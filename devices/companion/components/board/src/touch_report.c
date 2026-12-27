/* board - what a touch controller's report says (see touch_report.h). */
#include "board/touch_report.h"

#define CST8XX_FINGERS_MASK 0x0F
#define CST8XX_HIGH_BITS_MASK 0x0F
/** More fingers than either controller can report: a misread. */
#define CST8XX_FINGERS_MAX 5

#define CST9217_ACK_BYTE 6
#define CST9217_ACK 0xAB
#define CST9217_STATUS_MASK 0x0F
#define CST9217_TOUCHING 0x06
#define CST9217_FINGERS_MASK 0x7F

/* A finger on the very edge may be reported a step or more beyond it: kept on the screen, then
 * turned round on each axis that runs against the screen's. */
static void place(const touch_geometry_t *geometry, bool down, unsigned x, unsigned y,
                  board_touch_t *out)
{
    const unsigned last_x = geometry->width > 0 ? geometry->width - 1u : 0u;
    const unsigned last_y = geometry->height > 0 ? geometry->height - 1u : 0u;
    x = x < last_x ? x : last_x;
    y = y < last_y ? y : last_y;
    *out = (board_touch_t){
        .down = down,
        .x = (uint16_t)(geometry->mirror_x ? last_x - x : x),
        .y = (uint16_t)(geometry->mirror_y ? last_y - y : y),
    };
}

touch_report_t touch_report_cst8xx(const uint8_t data[TOUCH_CST8XX_BYTES],
                                   const touch_geometry_t *geometry, board_touch_t *out)
{
    const unsigned fingers = data[0] & CST8XX_FINGERS_MASK;
    if (fingers > CST8XX_FINGERS_MAX) {
        return TOUCH_REPORT_INVALID;
    }
    const unsigned x = ((data[1] & CST8XX_HIGH_BITS_MASK) << 8) | data[2];
    const unsigned y = ((data[3] & CST8XX_HIGH_BITS_MASK) << 8) | data[4];
    place(geometry, fingers > 0, x, y, out);
    return TOUCH_REPORT_READ;
}

touch_report_t touch_report_cst9217(const uint8_t data[TOUCH_CST9217_BYTES],
                                    const touch_geometry_t *geometry, board_touch_t *out)
{
    if (data[CST9217_ACK_BYTE] != CST9217_ACK) {
        return TOUCH_REPORT_NONE;
    }
    const bool down = (data[5] & CST9217_FINGERS_MASK) > 0 &&
                      (data[0] & CST9217_STATUS_MASK) == CST9217_TOUCHING;
    const unsigned x = ((unsigned)data[1] << 4) | (data[3] >> 4);
    const unsigned y = ((unsigned)data[2] << 4) | (data[3] & 0x0F);
    place(geometry, down, x, y, out);
    return TOUCH_REPORT_READ;
}
