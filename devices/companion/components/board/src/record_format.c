/* board - how the record device's frames are read (record_format.h). */
#include "board/record_format.h"

void record_format_for(board_record_t record, bool with_reference, record_format_t *out)
{
    /* Two plain channels, a microphone first: every converter known, and one that is not. */
    *out = (record_format_t){.channels = 2, .bits = 16, .places = 2, .layout = "MN"};
    if (!with_reference) {
        return;
    }
    switch (record) {
    case BOARD_RECORD_ES8311:
        /* Its second channel is the speaker's own signal whatever is asked. */
        out->layout = "MR";
        out->reference = true;
        break;
    case BOARD_RECORD_ES7210:
        /* Three inputs: its time-division mode, four samples a frame read as two wide channels,
         * in the order measured on the 1.75C (record_format.h). */
        out->bits = 32;
        out->places = 4;
        out->layout = "RMNN";
        out->reference = true;
        break;
    default:
        break;
    }
}
