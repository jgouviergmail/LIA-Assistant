/*
 * livekit_trial - what a stretch of sound measures on a bench: its level and its peak, how the
 * levels of its frames spread, how long a detector stays on. Pure (no ESP-IDF): the sound bench
 * of the full duplex study (echo_bench.c) reads its figures off these, and the host tests hold
 * them. Sixteen-bit samples; levels in decibels under full scale (dBFS).
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** What silence measures: no level is reported under it. */
#define SOUND_FLOOR_DBFS (-96.0f)

/** The level of what was added so far. Zeroed, it has heard nothing. */
typedef struct {
    uint64_t squares;
    uint32_t samples;
    int32_t peak;     /**< The largest magnitude met. */
    uint32_t clipped; /**< Samples at either end of the sixteen bits. */
} sound_level_t;

/**
 * @brief Add `count` samples, one every `stride` (1: a plain run of samples; the number of
 *        channels: one channel of interleaved frames, from its first sample).
 */
void sound_level_add(sound_level_t *level, const int16_t *samples, int count, int stride);

/** @brief The level (root mean square), SOUND_FLOOR_DBFS at least; a full-scale square is 0. */
float sound_level_dbfs(const sound_level_t *level);

/** @brief The largest sample's level, SOUND_FLOOR_DBFS at least. */
float sound_level_peak_dbfs(const sound_level_t *level);

/** One count a decibel, 0 dBFS down to the floor. */
#define SOUND_SPREAD_LEVELS 97

/** How the levels of frames spread. Zeroed, it holds none. */
typedef struct {
    uint32_t count[SOUND_SPREAD_LEVELS]; /**< [n]: frames at -n dBFS, to the nearest decibel. */
    uint32_t frames;
} sound_spread_t;

/** @brief Add a frame's level; one that is no number, or under the floor, counts as the floor. */
void sound_spread_add(sound_spread_t *spread, float dbfs);

/**
 * @brief The level that `share` of the frames stay at or under, to the decibel: 0.5 the median,
 *        1 the loudest frame, 0 the quietest. SOUND_FLOOR_DBFS when it holds no frame.
 */
float sound_spread_at(const sound_spread_t *spread, float share);

/**
 * @brief How many frames lie between two levels, both counted in, each read to the decibel as
 *        the frames are kept; the two in either order. A level that is no number counts none.
 */
uint32_t sound_spread_count(const sound_spread_t *spread, float one_dbfs, float other_dbfs);

/**
 * @brief The most gain, in whole steps of `step_db`, that brings a loudest sample measured at
 *        `peak_dbfs` up to `ceiling_dbfs` and no further: 0 at least, `most_db` at most.
 *
 * What is no number, a step of nothing or less, or a most under nothing: no gain.
 */
float sound_gain_under(float peak_dbfs, float ceiling_dbfs, float step_db, float most_db);

/** How long a detector stays on, frame after frame. Zeroed, it saw none. */
typedef struct {
    uint32_t frames;
    uint32_t voiced;  /**< Frames the detector called voice. */
    uint32_t run;     /**< Voiced frames in a row, up to the last one. */
    uint32_t longest; /**< The longest such run. */
} sound_runs_t;

/** @brief Add a frame's verdict. */
void sound_runs_add(sound_runs_t *runs, bool voiced);

/** How late a sound is looked for in another: up to this many samples (2 ms at 16 kHz). */
#define SOUND_ALIKE_LAGS 32

/** How alike a second sound is to a first one heard a little earlier: a microphone to what the
 *  speaker was given, as against the room's own noise, which is like nothing played. Zeroed, it
 *  has heard nothing. */
typedef struct {
    int64_t together[SOUND_ALIKE_LAGS]; /**< [lag]: each sample of the first times the second's
                                             `lag` samples later, summed. */
    uint64_t first_squares;
    uint64_t second_squares[SOUND_ALIKE_LAGS]; /**< [lag]: of the second's samples read at it. */
} sound_alike_t;

/**
 * @brief Add `count` samples of each, one every `stride` (as sound_level_add). What a lag would
 *        read past the end of a call is left out: the longer the calls, the less is lost.
 */
void sound_alike_add(sound_alike_t *alike, const int16_t *first, const int16_t *second, int count,
                     int stride);

/**
 * @brief How alike they are at the lag where they are most: 0, nothing in common, to 1, the same
 *        sound later (turned over or not).
 *
 * @param lag Out, may be NULL: that lag, in samples.
 */
float sound_alike_most(const sound_alike_t *alike, int *lag);

#ifdef __cplusplus
}
#endif
