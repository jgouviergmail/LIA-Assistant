/*
 * voice_link - how loud a frame of sound is: the level the face hears (the microphone's as it is
 * sent, the agent's voice as it is played) and the one the conversation's turns are told
 * (turn_gate.h). Portable C: it runs unchanged in the host tests.
 *
 * The squares are summed in whole numbers, exactly. This processor has a single-precision unit
 * only: summed in double, the speaker's frames cost its thread a product, a sum and two
 * conversions in software for every sample, and that thread took 4.2 to 5.0 % of a core while
 * the agent spoke (read in the sessions' logs of 2026-12-22 and 23, `cpu: core 0: … ARender`).
 * One square root and one logarithm a frame remain.
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The level of silence, and of no sample at all: the floor of sixteen bits. */
#define PCM_LEVEL_SILENCE_DBFS (-96)

/**
 * @brief The level of `samples` 16-bit samples: their root mean square against full scale, in
 *        dBFS (0 for a full-scale square wave, never above it).
 *
 * @return PCM_LEVEL_SILENCE_DBFS when the frame is empty or its root mean square is under one
 *         step of the sixteen bits.
 */
double pcm_level_dbfs(const int16_t *pcm, size_t samples);

#ifdef __cplusplus
}
#endif
