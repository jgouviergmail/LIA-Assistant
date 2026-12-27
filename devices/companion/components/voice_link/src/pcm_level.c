/* voice_link - how loud a frame of sound is (see pcm_level.h). */
#include "voice_link/pcm_level.h"

#include <math.h>

/** Full scale, in steps of the sixteen bits. */
#define FULL_SCALE 32768

double pcm_level_dbfs(const int16_t *pcm, size_t samples)
{
    /* A sample's square is at most 2^30: a sum of 64 bits holds eight thousand million of them,
     * hours of sound, exactly. */
    int64_t squares = 0;
    for (size_t i = 0; i < samples; i++) {
        squares += (int32_t)pcm[i] * (int32_t)pcm[i];
    }
    const double rms = samples > 0 ? sqrt((double)squares / (double)samples) : 0;
    return rms < 1 ? PCM_LEVEL_SILENCE_DBFS : 20 * log10(rms / FULL_SCALE);
}
