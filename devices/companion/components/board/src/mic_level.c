/* board - the microphone's level, as a gain (see mic_level.h). */
#include "board/mic_level.h"

#include <math.h>

#include "constants.h"

/** The level the board's own gain stands at. */
#define LEVEL_CALIBRATED 50

float mic_level_db(float calibrated_db, int level, float floor_db, float ceiling_db,
                   float step_db)
{
    level = level < 0 ? 0 : level > 100 ? 100 : level;
    float db = calibrated_db + (float)(level - LEVEL_CALIBRATED) * MIC_LEVEL_DB_PER_POINT;
    if (step_db > 0.0f) {
        db = roundf(db / step_db) * step_db;
    }
    return fminf(fmaxf(db, floor_db), ceiling_db);
}
