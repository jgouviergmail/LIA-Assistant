/* What a stretch of sound measures on a bench (livekit_trial/sound_meter.h). */
#include "livekit_trial/sound_meter.h"

#include <math.h>
#include <stddef.h>

#define FULL_SCALE 32768.0f
/** A sample at either end of the sixteen bits: the converter had no more to give. */
#define AT_AN_END 32767

static float dbfs_of(float magnitude)
{
    if (!(magnitude > 0.0f)) {
        return SOUND_FLOOR_DBFS;
    }
    const float dbfs = 20.0f * log10f(magnitude / FULL_SCALE);
    return dbfs < SOUND_FLOOR_DBFS ? SOUND_FLOOR_DBFS : dbfs;
}

void sound_level_add(sound_level_t *level, const int16_t *samples, int count, int stride)
{
    for (int i = 0; i < count; i++) {
        const int32_t sample = samples[(ptrdiff_t)i * stride];
        const int32_t magnitude = sample < 0 ? -sample : sample;
        level->squares += (uint64_t)((uint32_t)magnitude * (uint32_t)magnitude);
        level->peak = magnitude > level->peak ? magnitude : level->peak;
        level->clipped += magnitude >= AT_AN_END ? 1u : 0u;
    }
    if (count > 0) {
        level->samples += (uint32_t)count;
    }
}

float sound_level_dbfs(const sound_level_t *level)
{
    if (level->samples == 0) {
        return SOUND_FLOOR_DBFS;
    }
    return dbfs_of(sqrtf((float)level->squares / (float)level->samples));
}

float sound_level_peak_dbfs(const sound_level_t *level)
{
    return dbfs_of((float)level->peak);
}

/* How many decibels under full scale a level is kept at: to the nearest, within the scale. What
 * is no number is the floor. */
static int kept_under(float dbfs)
{
    if (dbfs >= 0.0f) {
        return 0;
    }
    return dbfs > SOUND_FLOOR_DBFS ? (int)lroundf(-dbfs) : SOUND_SPREAD_LEVELS - 1;
}

void sound_spread_add(sound_spread_t *spread, float dbfs)
{
    spread->count[kept_under(dbfs)]++;
    spread->frames++;
}

uint32_t sound_spread_count(const sound_spread_t *spread, float one_dbfs, float other_dbfs)
{
    if (isnan(one_dbfs) || isnan(other_dbfs)) {
        return 0;
    }
    const int one = kept_under(one_dbfs);
    const int other = kept_under(other_dbfs);
    const int from = one < other ? one : other;
    const int to = one < other ? other : one;
    uint32_t frames = 0;
    for (int under = from; under <= to; under++) {
        frames += spread->count[under];
    }
    return frames;
}

float sound_spread_at(const sound_spread_t *spread, float share)
{
    if (spread->frames == 0) {
        return SOUND_FLOOR_DBFS;
    }
    const float within = share >= 0.0f ? (share <= 1.0f ? share : 1.0f) : 0.0f;
    /* That share of the frames, to the nearest frame, one at least. */
    uint32_t needed = (uint32_t)lroundf(within * (float)spread->frames);
    needed = needed < 1u ? 1u : needed;
    uint32_t met = 0;
    for (int under = SOUND_SPREAD_LEVELS - 1; under > 0; under--) {
        met += spread->count[under];
        if (met >= needed) {
            return -(float)under;
        }
    }
    return 0.0f;
}

float sound_gain_under(float peak_dbfs, float ceiling_dbfs, float step_db, float most_db)
{
    if (isnan(peak_dbfs) || isnan(ceiling_dbfs) || !(step_db > 0.0f) || !(most_db >= 0.0f)) {
        return 0.0f;
    }
    const float room = ceiling_dbfs - peak_dbfs;
    if (!(room > 0.0f)) {
        return 0.0f;
    }
    return floorf((room < most_db ? room : most_db) / step_db) * step_db;
}

void sound_alike_add(sound_alike_t *alike, const int16_t *first, const int16_t *second, int count,
                     int stride)
{
    /* The samples of the first that every lag can read the second after. */
    const int whole = count - (SOUND_ALIKE_LAGS - 1);
    if (whole <= 0) {
        return;
    }
    /* The second's samples a lag reads: the lag before's, less the first of them, plus one. */
    uint64_t second_squares = 0;
    for (int i = 0; i < whole; i++) {
        const int32_t a = first[(ptrdiff_t)i * stride];
        const int32_t b = second[(ptrdiff_t)i * stride];
        alike->first_squares += (uint64_t)(a * a);
        second_squares += (uint64_t)(b * b);
    }
    for (int lag = 0; lag < SOUND_ALIKE_LAGS; lag++) {
        int64_t together = 0;
        for (int i = 0; i < whole; i++) {
            together += (int32_t)first[(ptrdiff_t)i * stride] *
                        (int32_t)second[(ptrdiff_t)(i + lag) * stride];
        }
        alike->together[lag] += together;
        alike->second_squares[lag] += second_squares;
        if (lag + 1 < SOUND_ALIKE_LAGS) {
            const int32_t left = second[(ptrdiff_t)lag * stride];
            const int32_t met = second[(ptrdiff_t)(lag + whole) * stride];
            second_squares += (uint64_t)(met * met) - (uint64_t)(left * left);
        }
    }
}

float sound_alike_most(const sound_alike_t *alike, int *lag)
{
    float most = 0.0f;
    int at = 0;
    for (int i = 0; i < SOUND_ALIKE_LAGS && alike->first_squares > 0; i++) {
        if (alike->second_squares[i] == 0) {
            continue;
        }
        /* Never over 1: two runs of samples are no more alike than each is to itself. */
        const float alike_at =
            fabsf((float)alike->together[i]) /
            (sqrtf((float)alike->first_squares) * sqrtf((float)alike->second_squares[i]));
        if (alike_at > most) {
            most = alike_at;
            at = i;
        }
    }
    if (lag != NULL) {
        *lag = at;
    }
    return most > 1.0f ? 1.0f : most;
}

void sound_runs_add(sound_runs_t *runs, bool voiced)
{
    runs->frames++;
    if (!voiced) {
        runs->run = 0;
        return;
    }
    runs->voiced++;
    runs->run++;
    runs->longest = runs->run > runs->longest ? runs->run : runs->longest;
}
