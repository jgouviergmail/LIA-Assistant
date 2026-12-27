/*
 * livekit_trial - a sound made like a voice, for a bench that needs someone speaking through the
 * speaker without a recording: syllables (a hiss or not, then a vowel sung on a pitch through two
 * formants), gaps between them, a longer pause now and then. Not speech: what speech is made of,
 * as far as an echo canceller and a voice detector can tell (harmonics, formants, noise bursts,
 * silences). Pure (no ESP-IDF), the same for a seed.
 */
#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The rate the sound is made at. */
#define VOICE_LIKE_RATE_HZ 16000

/**
 * @brief Fill `out` with `samples` of it. Its loudest sample is `peak` (1 to 32767), its level
 *        some 15 dB under it, as a voice's is.
 *
 * @param seed The same seed gives the same sound.
 */
void voice_like_make(int16_t *out, int samples, uint32_t seed, int16_t peak);

#ifdef __cplusplus
}
#endif
