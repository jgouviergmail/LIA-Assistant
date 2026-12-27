/* sources: components/voice_link/src components/json_lite/src */
/*
 * How loud a frame of sound is: the level the face hears and the conversation's turns are told.
 * It is summed in whole numbers; what it gives is held to the plain definition, summed in double
 * as the speaker's side did until 2026-12-23, to the last bit.
 */
#include <math.h>
#include <stdint.h>
#include <string.h>

#include "test.h"
#include "voice_link/pcm_level.h"

#define FRAME_SAMPLES 640 /* 20 ms on two channels at the speaker's rate */

static int16_t frame[FRAME_SAMPLES];
static int16_t long_frame[200000];

/* The plain definition: every square summed in double, then the root and the logarithm. */
static double plain_level(const int16_t *pcm, size_t samples)
{
    double squares = 0;
    for (size_t i = 0; i < samples; i++) {
        squares += (double)pcm[i] * (double)pcm[i];
    }
    const double rms = samples > 0 ? sqrt(squares / (double)samples) : 0;
    return rms < 1 ? -96 : 20 * log10(rms / 32768);
}

static void fill(int16_t value)
{
    for (size_t i = 0; i < FRAME_SAMPLES; i++) {
        frame[i] = value;
    }
}

static void silence_and_no_sample_are_the_floor(void)
{
    fill(0);
    CHECK(pcm_level_dbfs(frame, FRAME_SAMPLES) == PCM_LEVEL_SILENCE_DBFS);
    CHECK(pcm_level_dbfs(frame, 0) == PCM_LEVEL_SILENCE_DBFS);
    CHECK(pcm_level_dbfs(NULL, 0) == PCM_LEVEL_SILENCE_DBFS);
    /* Under one step of the sixteen bits is silence too: one sample of 1 in four. */
    frame[0] = 1;
    CHECK(pcm_level_dbfs(frame, 4) == PCM_LEVEL_SILENCE_DBFS);
    /* One whole step is not: the quietest sound there is, some 90 dB under full scale. */
    fill(1);
    CHECK_NEAR(pcm_level_dbfs(frame, FRAME_SAMPLES), -90.31, 0.01);
    fill(-1);
    CHECK_NEAR(pcm_level_dbfs(frame, FRAME_SAMPLES), -90.31, 0.01);
}

static void full_scale_is_zero_and_nothing_is_above_it(void)
{
    fill(INT16_MIN);
    CHECK(pcm_level_dbfs(frame, FRAME_SAMPLES) == 0);
    fill(INT16_MAX);
    const double top = pcm_level_dbfs(frame, FRAME_SAMPLES);
    CHECK(top < 0 && top * 1000 > -1); /* a thousandth of a decibel under it at most */
    /* A long frame of the loudest sample there is: the sum still holds it. */
    for (size_t i = 0; i < sizeof(long_frame) / sizeof(long_frame[0]); i++) {
        long_frame[i] = INT16_MIN;
    }
    CHECK(pcm_level_dbfs(long_frame, sizeof(long_frame) / sizeof(long_frame[0])) == 0);
}

static void a_level_is_the_root_mean_square_against_full_scale(void)
{
    /* A tenth of full scale is 20 dB under it, a hundredth 40, whatever the sign. */
    fill(3277);
    CHECK_NEAR(pcm_level_dbfs(frame, FRAME_SAMPLES), -20.0, 0.01);
    fill(-328);
    CHECK_NEAR(pcm_level_dbfs(frame, FRAME_SAMPLES), -40.0, 0.01);
    /* Half the samples silent: half the power, 3 dB less. */
    fill(3277);
    for (size_t i = 0; i < FRAME_SAMPLES; i += 2) {
        frame[i] = 0;
    }
    CHECK_NEAR(pcm_level_dbfs(frame, FRAME_SAMPLES), -23.01, 0.01);
    /* A frame's length changes nothing of a steady sound's level, down to one sample. */
    fill(1000);
    CHECK(pcm_level_dbfs(frame, 16) == pcm_level_dbfs(frame, FRAME_SAMPLES));
    CHECK(pcm_level_dbfs(frame, 1) == pcm_level_dbfs(frame, FRAME_SAMPLES));
    CHECK_NEAR(pcm_level_dbfs(frame, 1), -30.31, 0.01);
}

/* Any sound, of any length: the very number the plain definition gives. The turns of a
 * conversation are decided on it (turn_gate.h): a level a hair off its threshold would close or
 * open the microphone on another frame than before. */
static void it_is_the_plain_definition_to_the_last_bit(void)
{
    uint32_t seed = 20261223u;
    for (int round = 0; round < 200; round++) {
        /* Loud, quiet and near-silent frames, of lengths around a real one. */
        const int shift = round % 16;
        seed = seed * 1664525u + 1013904223u;
        const size_t samples = 1u + (seed >> 8) % FRAME_SAMPLES;
        for (size_t i = 0; i < samples; i++) {
            seed = seed * 1664525u + 1013904223u;
            frame[i] = (int16_t)((int16_t)(seed >> 16) >> shift);
        }
        const double level = pcm_level_dbfs(frame, samples);
        const double plain = plain_level(frame, samples);
        CHECK(memcmp(&level, &plain, sizeof(level)) == 0);
    }
}

int main(void)
{
    RUN(silence_and_no_sample_are_the_floor);
    RUN(full_scale_is_zero_and_nothing_is_above_it);
    RUN(a_level_is_the_root_mean_square_against_full_scale);
    RUN(it_is_the_plain_definition_to_the_last_bit);
    return test_summary("test_pcm_level");
}
