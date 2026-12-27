/* A sound made like a voice, for a bench (livekit_trial/voice_like.h). */
#include "livekit_trial/voice_like.h"

#include <math.h>

#define RATE VOICE_LIKE_RATE_HZ
#define TWO_PI 6.2831853f
#define PI_F 3.1415927f
#define MS(ms) ((ms) * RATE / 1000)

/* A syllable: a hiss or none, a vowel, a gap; a longer pause closes a few of them. */
#define HISS_CHANCE 0.6f
#define HISS_MS_MIN 60
#define HISS_MS_MAX 100
#define HISS_ATTACK MS(5)
#define HISS_RELEASE MS(10)
#define HISS_LEVEL 0.16f
#define VOWEL_MS_MIN 120
#define VOWEL_MS_MAX 260
#define VOWEL_ATTACK MS(10)
#define VOWEL_RELEASE MS(25)
#define GAP_MS_MIN 60
#define GAP_MS_MAX 140
#define PAUSE_MS_MIN 300
#define PAUSE_MS_MAX 500
#define PAUSE_EVERY_MIN 5
#define PAUSE_EVERY_SPAN 5
/* The pitch a vowel starts on, and how far it has glided by its end. */
#define PITCH_HZ_MIN 100.0f
#define PITCH_HZ_MAX 220.0f
#define GLIDE_MIN 0.85f
#define GLIDE_MAX 1.10f
#define LOUD_MIN 0.5f

/* The first two formants of five vowels (a, e, i, o, u), hertz, and how wide each rings. */
static const float k_vowels[][2] = {
    {730.0f, 1090.0f}, {530.0f, 1840.0f}, {270.0f, 2290.0f}, {570.0f, 840.0f}, {300.0f, 870.0f},
};
static const float k_formant_width_hz[2] = {90.0f, 110.0f};
static const float k_formant_share[2] = {1.0f, 0.5f};

typedef enum { PART_GAP, PART_HISS, PART_VOWEL } part_t;

typedef struct {
    float feedback_1; /* what it keeps of its last value, and takes of the one before */
    float feedback_2;
    float share;
    float last_1;
    float last_2;
} formant_t;

typedef struct {
    uint32_t random;
    part_t part;
    int length;    /* of the part, in samples */
    int at;        /* the sample of the part to come */
    int syllables; /* before the next pause */
    float pitch;   /* cycles a sample, now */
    float pitch_step;
    float phase;
    float loud;
    formant_t formant[2];
    float hiss_last;
} voice_t;

static float uniform(voice_t *voice)
{
    uint32_t x = voice->random;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    voice->random = x;
    return (float)(x >> 8) * (1.0f / 16777216.0f);
}

static float between(voice_t *voice, float low, float high)
{
    return low + (high - low) * uniform(voice);
}

static int samples_between(voice_t *voice, int low_ms, int high_ms)
{
    return (int)between(voice, (float)MS(low_ms), (float)MS(high_ms));
}

static void begin(voice_t *voice, part_t part, int length)
{
    voice->part = part;
    voice->length = length;
    voice->at = 0;
}

static void begin_vowel(voice_t *voice)
{
    begin(voice, PART_VOWEL, samples_between(voice, VOWEL_MS_MIN, VOWEL_MS_MAX));
    const float from_hz = between(voice, PITCH_HZ_MIN, PITCH_HZ_MAX);
    const float to_hz = from_hz * between(voice, GLIDE_MIN, GLIDE_MAX);
    voice->pitch = from_hz / (float)RATE;
    voice->pitch_step = (to_hz - from_hz) / (float)RATE / (float)voice->length;
    voice->phase = 1.0f; /* its first pulse at once */
    voice->loud = between(voice, LOUD_MIN, 1.0f);
    const int vowel = (int)(uniform(voice) * (float)(sizeof k_vowels / sizeof k_vowels[0]));
    for (int f = 0; f < 2; f++) {
        const float turn = TWO_PI * k_vowels[vowel][f] / (float)RATE;
        const float kept = expf(-PI_F * k_formant_width_hz[f] / (float)RATE);
        /* A pulse rings as kept^n sin((n + 1) turn): no louder than its share, whatever the
         * formant. */
        voice->formant[f] = (formant_t){
            .feedback_1 = 2.0f * kept * cosf(turn),
            .feedback_2 = kept * kept,
            .share = k_formant_share[f] * sinf(turn),
        };
    }
}

static void begin_syllable(voice_t *voice)
{
    if (uniform(voice) < HISS_CHANCE) {
        begin(voice, PART_HISS, samples_between(voice, HISS_MS_MIN, HISS_MS_MAX));
        voice->hiss_last = 0.0f;
    } else {
        begin_vowel(voice);
    }
}

static void begin_gap(voice_t *voice)
{
    if (voice->syllables > 0) {
        voice->syllables--;
        begin(voice, PART_GAP, samples_between(voice, GAP_MS_MIN, GAP_MS_MAX));
        return;
    }
    voice->syllables = PAUSE_EVERY_MIN + (int)(uniform(voice) * (float)PAUSE_EVERY_SPAN);
    begin(voice, PART_GAP, samples_between(voice, PAUSE_MS_MIN, PAUSE_MS_MAX));
}

static void start(voice_t *voice, uint32_t seed)
{
    *voice = (voice_t){.random = seed * 2654435761u + 0x2026C0DEu};
    if (voice->random == 0u) {
        voice->random = 1u; /* the generator's one dead end */
    }
    voice->syllables = PAUSE_EVERY_MIN;
    begin_syllable(voice);
}

/* How open a part is at its sample `at`: it rises over `attack`, falls over `release`. */
static float opened(const voice_t *voice, int attack, int release)
{
    const int left = voice->length - voice->at;
    float open = 1.0f;
    if (voice->at < attack) {
        open = (float)voice->at / (float)attack;
    }
    if (left < release) {
        const float closing = (float)left / (float)release;
        open = closing < open ? closing : open;
    }
    return open;
}

static float next(voice_t *voice)
{
    while (voice->at >= voice->length) {
        if (voice->part == PART_HISS) {
            begin_vowel(voice);
        } else if (voice->part == PART_VOWEL) {
            begin_gap(voice);
        } else {
            begin_syllable(voice);
        }
    }
    float sample = 0.0f;
    if (voice->part == PART_HISS) {
        /* Noise with its low end taken out: each sample less the one before. */
        const float noise = 2.0f * uniform(voice) - 1.0f;
        sample = HISS_LEVEL * (noise - voice->hiss_last) * opened(voice, HISS_ATTACK, HISS_RELEASE);
        voice->hiss_last = noise;
    } else if (voice->part == PART_VOWEL) {
        float pulse = 0.0f;
        voice->phase += voice->pitch;
        if (voice->phase >= 1.0f) {
            voice->phase -= 1.0f;
            pulse = 1.0f;
        }
        voice->pitch += voice->pitch_step;
        for (int f = 0; f < 2; f++) {
            formant_t *formant = &voice->formant[f];
            const float rung = pulse + formant->feedback_1 * formant->last_1 -
                               formant->feedback_2 * formant->last_2;
            formant->last_2 = formant->last_1;
            formant->last_1 = rung;
            sample += formant->share * rung;
        }
        sample *= voice->loud * opened(voice, VOWEL_ATTACK, VOWEL_RELEASE);
    }
    voice->at++;
    return sample;
}

void voice_like_make(int16_t *out, int samples, uint32_t seed, int16_t peak)
{
    /* Made twice, the same: once to find its loudest sample, once to write it at the peak (no
     * sample asked: neither loop runs). */
    voice_t voice;
    start(&voice, seed);
    float largest = 0.0f;
    for (int i = 0; i < samples; i++) {
        const float magnitude = fabsf(next(&voice));
        largest = magnitude > largest ? magnitude : largest;
    }
    const float scale = largest > 0.0f ? (float)(peak < 1 ? 1 : peak) / largest : 0.0f;
    start(&voice, seed);
    for (int i = 0; i < samples; i++) {
        out[i] = (int16_t)lroundf(next(&voice) * scale);
    }
}
