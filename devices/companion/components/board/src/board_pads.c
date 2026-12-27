/* board - the pads a board leaves unused (see board_pads.h). */
#include "board/board_pads.h"

/* The chip's own, on an ESP32-S3: the pads it does not have, its USB link's (D- and D+), and
 * those of its flash and its extra memory. */
#define PADS_NOT_THERE_FIRST 22
#define PADS_NOT_THERE_LAST 25
#define PAD_USB_FIRST 19
#define PAD_USB_LAST 20
#define PADS_MEMORY_FIRST 26
#define PADS_MEMORY_LAST 37

static uint64_t pads_from(int first, int last)
{
    uint64_t pads = 0;
    for (int pad = first; pad <= last; pad++) {
        pads |= 1ULL << pad;
    }
    return pads;
}

uint64_t board_pads_unused(const int8_t *used, size_t count)
{
    uint64_t unused = pads_from(0, BOARD_PADS - 1) &
                      ~pads_from(PADS_NOT_THERE_FIRST, PADS_NOT_THERE_LAST) &
                      ~pads_from(PAD_USB_FIRST, PAD_USB_LAST) &
                      ~pads_from(PADS_MEMORY_FIRST, PADS_MEMORY_LAST);
    for (size_t i = 0; i < count; i++) {
        if (used[i] >= 0 && used[i] < BOARD_PADS) {
            unused &= ~(1ULL << used[i]);
        }
    }
    return unused;
}
