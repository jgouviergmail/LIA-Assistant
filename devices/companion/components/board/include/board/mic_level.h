/*
 * board - the microphone's level the person sets on the status card (0..100), as a gain of the
 * board's own stage: the 1.8's ES8311 preamplifier, the 1.75C's ES7210 amplifier. 50 is the gain
 * the board was calibrated at (config/constants.h: AUDIO_1_8_MIC_PREAMP_DB,
 * AUDIO_1_75C_MIC_GAIN_DB), each point MIC_LEVEL_DB_PER_POINT more or less, on the stage's steps,
 * within its range. Pure: held by the host tests.
 */
#pragma once

#ifdef __cplusplus
extern "C" {
#endif

/** @brief The gain for `level`: the calibrated one moved by its share, on `step_db`'s, within
 *         `floor_db`..`ceiling_db`; a level off 0..100 is its nearest end. */
float mic_level_db(float calibrated_db, int level, float floor_db, float ceiling_db,
                   float step_db);

#ifdef __cplusplus
}
#endif
