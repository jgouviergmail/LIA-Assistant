/* sources: components/livekit_trial/portable */
/* The bench's voice (livekit_trial/voice_like.h): held to what makes a sound like a voice for an
 * echo canceller and a voice detector, and to the level it is asked. */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "livekit_trial/sound_meter.h"
#include "livekit_trial/voice_like.h"
#include "test.h"

#define SECONDS 8
#define SAMPLES (SECONDS * VOICE_LIKE_RATE_HZ)
#define FRAME 320 /* 20 ms */
#define FRAMES (SAMPLES / FRAME)

static int16_t s_voice[SAMPLES];
static int16_t s_other[SAMPLES];

static int32_t largest(const int16_t *sound, int count)
{
    int32_t most = 0;
    for (int i = 0; i < count; i++) {
        const int32_t magnitude = abs((int32_t)sound[i]);
        most = magnitude > most ? magnitude : most;
    }
    return most;
}

static float frame_dbfs(const int16_t *frame)
{
    sound_level_t level = {0};
    sound_level_add(&level, frame, FRAME, 1);
    return sound_level_dbfs(&level);
}

/* How alike a frame is to itself a lag later, at its best over the lags of a voice's pitch
 * (80 to 320 Hz): near 1 for a sung vowel, near 0 for a hiss. */
static float pitched(const int16_t *frame)
{
    float energy = 0.0f;
    for (int i = 0; i < FRAME; i++) {
        energy += (float)frame[i] * (float)frame[i];
    }
    if (energy <= 0.0f) {
        return 0.0f;
    }
    float best = 0.0f;
    for (int lag = VOICE_LIKE_RATE_HZ / 320; lag <= VOICE_LIKE_RATE_HZ / 80; lag++) {
        float alike = 0.0f;
        float here = 0.0f;
        float there = 0.0f;
        for (int i = 0; i + lag < FRAME; i++) {
            alike += (float)frame[i] * (float)frame[i + lag];
            here += (float)frame[i] * (float)frame[i];
            there += (float)frame[i + lag] * (float)frame[i + lag];
        }
        const float scale = sqrtf(here * there);
        if (scale > 0.0f && alike / scale > best) {
            best = alike / scale;
        }
    }
    return best;
}

/* How often a frame's samples change sign, of all its samples: low for a vowel, high for a hiss. */
static float crossings(const int16_t *frame)
{
    int count = 0;
    for (int i = 1; i < FRAME; i++) {
        count += (frame[i - 1] < 0) != (frame[i] < 0) ? 1 : 0;
    }
    return (float)count / (float)FRAME;
}

static void the_same_seed_is_the_same_sound(void)
{
    voice_like_make(s_voice, SAMPLES, 7u, 12000);
    voice_like_make(s_other, SAMPLES, 7u, 12000);
    CHECK(memcmp(s_voice, s_other, sizeof s_voice) == 0);
    voice_like_make(s_other, SAMPLES, 8u, 12000);
    CHECK(memcmp(s_voice, s_other, sizeof s_voice) != 0);
    /* Nothing asked, nothing written. */
    int16_t kept[4] = {5, 6, 7, 8};
    voice_like_make(kept, 0, 7u, 12000);
    voice_like_make(kept, -4, 7u, 12000);
    CHECK(kept[0] == 5 && kept[3] == 8);
}

/* The loudest sample is the peak asked, whatever the peak, and the level a voice's under it. */
static void its_loudest_sample_is_the_peak_asked(void)
{
    static const int16_t k_peaks[] = {32767, 12000, 800, 1};
    for (size_t p = 0; p < sizeof k_peaks / sizeof k_peaks[0]; p++) {
        voice_like_make(s_voice, SAMPLES, 3u, k_peaks[p]);
        CHECK(largest(s_voice, SAMPLES) == k_peaks[p]);
    }
    voice_like_make(s_voice, SAMPLES, 3u, 20000);
    sound_level_t level = {0};
    sound_level_add(&level, s_voice, SAMPLES, 1);
    const float under_peak = sound_level_peak_dbfs(&level) - sound_level_dbfs(&level);
    printf("     its level is %.1f dB under its peak\n", (double)under_peak);
    CHECK(under_peak > 10.0f && under_peak < 22.0f);
    /* A peak off the sixteen bits' positive half is brought back into it. */
    voice_like_make(s_voice, SAMPLES, 3u, -5);
    CHECK(largest(s_voice, SAMPLES) == 1);
}

/* Syllables and silences: a good share of the frames are silent, most are not, and the silences
 * come as gaps between syllables, many times a second on average. */
static void it_is_made_of_syllables_and_silences(void)
{
    voice_like_make(s_voice, SAMPLES, 11u, 16000);
    const float peak_dbfs = 20.0f * log10f(16000.0f / 32768.0f);
    int silent = 0;
    int gaps = 0;
    int run = 0;
    int longest = 0;
    bool was_silent = true;
    for (int f = 0; f < FRAMES; f++) {
        const bool is_silent = frame_dbfs(s_voice + f * FRAME) < peak_dbfs - 40.0f;
        silent += is_silent ? 1 : 0;
        gaps += is_silent && !was_silent ? 1 : 0;
        run = is_silent ? run + 1 : 0;
        longest = run > longest ? run : longest;
        was_silent = is_silent;
    }
    printf("     its longest silence: %d ms\n", longest * 20);
    /* A pause between two runs of syllables, as between two phrases: longer than any gap between
     * two syllables, and never a hole. */
    CHECK(longest * 20 >= 300);
    CHECK(longest * 20 <= 600);
    printf("     %d of %d frames silent, %d gaps in %d s\n", silent, FRAMES, gaps, SECONDS);
    CHECK(silent > FRAMES * 15 / 100);
    CHECK(silent < FRAMES * 55 / 100);
    CHECK(gaps >= 2 * SECONDS);
    CHECK(gaps <= 6 * SECONDS);
}

/* Vowels on a pitch, and hisses: frames alike to themselves a pitch period later, loud; and
 * frames that are noise, changing sign at every other sample or so. */
static void it_has_sung_vowels_and_hisses(void)
{
    voice_like_make(s_voice, SAMPLES, 21u, 16000);
    const float peak_dbfs = 20.0f * log10f(16000.0f / 32768.0f);
    int loud = 0;
    int sung = 0;
    int hissed = 0;
    for (int f = 0; f < FRAMES; f++) {
        const int16_t *frame = s_voice + f * FRAME;
        const float level = frame_dbfs(frame);
        if (level < peak_dbfs - 40.0f) {
            continue;
        }
        if (level > peak_dbfs - 22.0f) {
            loud++;
            sung += pitched(frame) > 0.7f && crossings(frame) < 0.2f ? 1 : 0;
        }
        hissed += pitched(frame) < 0.35f && crossings(frame) > 0.3f ? 1 : 0;
    }
    printf("     %d loud frames of %d, %d of them sung; %d hissed\n", loud, FRAMES, sung, hissed);
    CHECK(loud > FRAMES / 5);
    CHECK(sung > loud * 6 / 10);
    CHECK(hissed >= SECONDS);
}

/* A window of a vowel long enough for three periods of the lowest pitch. */
#define PITCH_WINDOW (2 * FRAME)
/* The lags of the pitches the voice is made on, its glide included (85 to 240 Hz): shorter lags
 * are its formants', which ring within a period. */
#define PERIOD_SHORTEST (VOICE_LIKE_RATE_HZ / 250)
#define PERIOD_LONGEST (VOICE_LIKE_RATE_HZ / 80)

/* The period, in samples, of what is sung over a window: the shortest lag at which the sound is
 * nearly as alike to itself as at its best. A sound alike to itself a period later is as alike
 * two periods later: the best lag alone is often a multiple of the period. 0: none found. */
static int period_of(const int16_t *sound)
{
    static float alike[PERIOD_LONGEST + 2];
    float best = 0.0f;
    for (int lag = PERIOD_SHORTEST - 1; lag <= PERIOD_LONGEST + 1; lag++) {
        float together = 0.0f;
        float here = 0.0f;
        float there = 0.0f;
        for (int i = 0; i + lag < PITCH_WINDOW; i++) {
            together += (float)sound[i] * (float)sound[i + lag];
            here += (float)sound[i] * (float)sound[i];
            there += (float)sound[i + lag] * (float)sound[i + lag];
        }
        const float scale = sqrtf(here * there);
        alike[lag] = scale > 0.0f ? together / scale : 0.0f;
        if (lag >= PERIOD_SHORTEST && lag <= PERIOD_LONGEST && alike[lag] > best) {
            best = alike[lag];
        }
    }
    for (int lag = PERIOD_SHORTEST; lag <= PERIOD_LONGEST; lag++) {
        if (alike[lag] >= 0.9f * best && alike[lag] >= alike[lag - 1] &&
            alike[lag] >= alike[lag + 1]) {
            return lag;
        }
    }
    return 0;
}

typedef struct {
    int from; /* its period as it starts, samples */
    int to;   /* ... and as it ends */
} vowel_t;

#define VOWELS_MOST 64

/* The vowels of 100 ms or more in s_voice (runs of loud, sung frames), with the period each
 * starts and ends on. */
static int vowels_of(float peak_dbfs, vowel_t *vowels)
{
    int count = 0;
    int first = -1; /* the first frame of the run of sung frames under way */
    for (int f = 0; f <= FRAMES && count < VOWELS_MOST; f++) {
        const int16_t *frame = s_voice + f * FRAME;
        const bool sung = f < FRAMES && frame_dbfs(frame) > peak_dbfs - 22.0f &&
                          pitched(frame) > 0.7f;
        if (sung && first < 0) {
            first = f;
        }
        if (!sung && first >= 0) {
            const int last = f - 1;
            if (last - first >= 4) {
                vowels[count++] = (vowel_t){
                    .from = period_of(s_voice + first * FRAME),
                    .to = period_of(s_voice + (last - 1) * FRAME),
                };
            }
            first = -1;
        }
    }
    return count;
}

/* The vowels are not one note: each starts on a pitch of its own, over a voice's range. */
static void its_pitch_moves_from_a_vowel_to_the_next(void)
{
    static vowel_t vowels[VOWELS_MOST];
    voice_like_make(s_voice, SAMPLES, 5u, 16000);
    const int count = vowels_of(20.0f * log10f(16000.0f / 32768.0f), vowels);
    int lowest = VOICE_LIKE_RATE_HZ;
    int highest = 0;
    int found = 0;
    for (int v = 0; v < count; v++) {
        if (vowels[v].from == 0) {
            continue;
        }
        const int hertz = VOICE_LIKE_RATE_HZ / vowels[v].from;
        lowest = hertz < lowest ? hertz : lowest;
        highest = hertz > highest ? hertz : highest;
        found++;
    }
    printf("     %d vowels of 100 ms or more start between %d and %d Hz\n", found, lowest, highest);
    CHECK(found >= SECONDS);
    CHECK(lowest >= 85 && highest <= 240);
    CHECK(highest - lowest >= 60);
}

/* A vowel is not held on one note either: its pitch glides from its start to its end, as a
 * spoken one does (a canceller adapts badly on a sound that repeats itself exactly). */
static void its_pitch_glides_within_a_vowel(void)
{
    static vowel_t vowels[VOWELS_MOST];
    voice_like_make(s_voice, SAMPLES, 5u, 16000);
    const int count = vowels_of(20.0f * log10f(16000.0f / 32768.0f), vowels);
    int up = 0;
    int down = 0;
    for (int v = 0; v < count; v++) {
        if (vowels[v].from == 0 || vowels[v].to == 0) {
            continue;
        }
        /* A period two samples shorter at its end is a pitch that went up. */
        up += vowels[v].to <= vowels[v].from - 2 ? 1 : 0;
        down += vowels[v].to >= vowels[v].from + 2 ? 1 : 0;
    }
    printf("     %d vowels of 100 ms or more: %d glided up, %d down\n", count, up, down);
    CHECK(count >= SECONDS);
    CHECK((up + down) * 10 >= count * 6);
    /* Each its own way: a voice goes up as well as down. */
    CHECK(up >= 3 && down >= 3);
}

/* A syllable fades in from a silence and out into one: no sound begins or ends on a step, which
 * would be a click, and nothing a voice does. */
static void a_sound_fades_in_and_out_of_a_silence(void)
{
    enum { QUIET = 80 }; /* 5 ms of nothing: a gap, not one sample that happens to be nothing */
    voice_like_make(s_voice, SAMPLES, 11u, 16000);
    int32_t largest = 0;
    int edges = 0;
    int zeros = QUIET; /* the sound starts from a silence */
    int32_t last_heard = 0;
    for (int i = 0; i < SAMPLES; i++) {
        const int32_t magnitude = abs((int32_t)s_voice[i]);
        if (magnitude == 0) {
            zeros++;
            if (zeros == QUIET) { /* a silence has begun: what it began on */
                largest = last_heard > largest ? last_heard : largest;
                edges++;
            }
            continue;
        }
        if (zeros >= QUIET) { /* the first sample out of a silence */
            largest = magnitude > largest ? magnitude : largest;
            edges++;
        }
        zeros = 0;
        last_heard = magnitude;
    }
    printf("     %d edges of a silence, the largest step %d of a peak of 16000\n", edges,
           (int)largest);
    CHECK(edges >= 4 * SECONDS);
    CHECK(largest <= 16000 / 50);
}

int main(void)
{
    RUN(the_same_seed_is_the_same_sound);
    RUN(its_loudest_sample_is_the_peak_asked);
    RUN(it_is_made_of_syllables_and_silences);
    RUN(it_has_sung_vowels_and_hisses);
    RUN(its_pitch_moves_from_a_vowel_to_the_next);
    RUN(its_pitch_glides_within_a_vowel);
    RUN(a_sound_fades_in_and_out_of_a_silence);
    return test_summary("test_voice_like");
}
