/* voice_link - how much of a voice is taken in before it is heard (see read_ahead.h). */
#include "voice_link/read_ahead.h"

bool read_ahead_takes(read_ahead_t *ahead, size_t waits, size_t step, bool rested)
{
    if (rested || waits < ahead->least) {
        ahead->least = waits;
    }
    return waits <= ahead->least + step;
}
