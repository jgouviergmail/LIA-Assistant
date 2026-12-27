/* voice_link - the microphone's front end, its stages called one by one (see front_end.h). */
#include "voice_link/front_end.h"

#include <string.h>

#include "constants.h"
#include "esp_aec.h"
#include "esp_agc.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_ns.h"

static const char *TAG = "front_end";

/* The noise suppression and the gain work on frames of 10 ms, and are set as ESP-SR's all-in-one
 * front end sets them (its code read on 2026-12-22: the hardest suppression, the fixed digital
 * gain, its limiter on). */
#define SHAPED_FRAME_MS 10
#define NOISE_SUPPRESSION_HARDEST 2
#define GAIN_LIMITER_ON 1
/* One microphone goes through the canceller. */
#define CANCELLED_CHANNELS 1
/* The canceller's buffers are aligned, as its interface asks. */
#define ALIGNMENT 16

struct voice_front_end {
    voice_front_end_kind_t kind;
    int frames;     /* a chunk */
    int places;     /* 16-bit samples in a frame of the record device */
    int microphone; /* the place of the microphone in a frame ... */
    int reference;  /* ... and of the speaker's own signal */
    ns_handle_t noise;
    void *gain;
    aec_handle_t *canceller;
    int16_t *mic;  /* a chunk of the microphone alone */
    int16_t *ref;  /* ... and of the speaker's own signal */
    int16_t *work; /* between two stages */
};

static int16_t *chunk_room(int frames)
{
    return heap_caps_aligned_alloc(ALIGNMENT, (size_t)frames * sizeof(int16_t), MALLOC_CAP_SPIRAM);
}

static int place_of(const record_format_t *format, char what)
{
    const char *at = strchr(format->layout, what);
    return at != NULL ? (int)(at - format->layout) : -1;
}

/* The fixed output gain, as the all-in-one front end applies it at its output: a float product,
 * cut towards zero, held within a sample's range. */
static int16_t raised(int16_t sample)
{
    const int32_t value = (int32_t)((float)sample * VOICE_FRONT_END_LINEAR_GAIN);
    return (int16_t)(value > INT16_MAX ? INT16_MAX : value < INT16_MIN ? INT16_MIN : value);
}

static bool make_shaped(voice_front_end_t *front_end)
{
    front_end->frames = AUDIO_SAMPLE_RATE_HZ / 1000 * SHAPED_FRAME_MS;
    front_end->noise =
        ns_pro_create(SHAPED_FRAME_MS, NOISE_SUPPRESSION_HARDEST, AUDIO_SAMPLE_RATE_HZ);
    front_end->gain = esp_agc_open(AGC_MODE_3, AUDIO_SAMPLE_RATE_HZ);
    if (front_end->noise == NULL || front_end->gain == NULL) {
        return false;
    }
    set_agc_config(front_end->gain, VOICE_AGC_COMPRESSION_DB, GAIN_LIMITER_ON,
                   VOICE_AGC_TARGET_DBFS);
    return true;
}

/* The canceller whose double talk a session judged (2026-12-22: three cuts by the voice out of
 * three, COMPANION_QUALITY.md § L), with the filter its cost was measured at. */
static bool make_cancelled(voice_front_end_t *front_end)
{
    if (front_end->reference < 0) {
        return false; /* nothing to cancel with */
    }
    front_end->canceller = aec_create(AUDIO_SAMPLE_RATE_HZ, VOICE_DUPLEX_AEC_FILTER_LENGTH,
                                      CANCELLED_CHANNELS, AEC_MODE_VOIP_LOW_COST);
    if (front_end->canceller == NULL) {
        return false;
    }
    front_end->frames = aec_get_chunksize(front_end->canceller);
    return front_end->frames > 0;
}

voice_front_end_t *voice_front_end_make(voice_front_end_kind_t kind, const record_format_t *format)
{
    voice_front_end_t *front_end = heap_caps_calloc(1, sizeof(*front_end), MALLOC_CAP_SPIRAM);
    if (front_end == NULL) {
        return NULL;
    }
    front_end->kind = kind;
    front_end->places = format->places;
    front_end->microphone = place_of(format, 'M');
    front_end->reference = place_of(format, 'R');
    const bool made =
        front_end->microphone >= 0 &&
        (kind == VOICE_FRONT_END_CANCELLED ? make_cancelled(front_end) : make_shaped(front_end));
    if (made) {
        front_end->mic = chunk_room(front_end->frames);
        front_end->ref = chunk_room(front_end->frames);
        front_end->work = chunk_room(front_end->frames);
    }
    if (!made || front_end->mic == NULL || front_end->ref == NULL || front_end->work == NULL) {
        ESP_LOGE(TAG, "not made (kind %d, frames %s)", (int)kind, format->layout);
        voice_front_end_undo(front_end);
        return NULL;
    }
    return front_end;
}

int voice_front_end_frames(const voice_front_end_t *front_end)
{
    return front_end->frames;
}

void voice_front_end_process(voice_front_end_t *front_end, const int16_t *chunk, bool echo,
                             int16_t *out)
{
    const int frames = front_end->frames;
    const int places = front_end->places;
    const bool cancel = echo && front_end->kind == VOICE_FRONT_END_CANCELLED;
    for (int i = 0; i < frames; i++) {
        front_end->mic[i] = chunk[i * places + front_end->microphone];
        if (cancel) {
            front_end->ref[i] = chunk[i * places + front_end->reference];
        }
    }
    const int16_t *done = front_end->mic;
    if (cancel) {
        aec_process(front_end->canceller, front_end->mic, front_end->ref, front_end->work);
        done = front_end->work;
    } else if (front_end->kind == VOICE_FRONT_END_SHAPED) {
        ns_process(front_end->noise, front_end->mic, front_end->work);
        esp_agc_process(front_end->gain, front_end->work, front_end->mic, frames,
                        AUDIO_SAMPLE_RATE_HZ);
    }
    for (int i = 0; i < frames; i++) {
        out[i] = raised(done[i]);
    }
}

void voice_front_end_undo(voice_front_end_t *front_end)
{
    if (front_end == NULL) {
        return;
    }
    if (front_end->canceller != NULL) {
        aec_destroy(front_end->canceller);
    }
    if (front_end->noise != NULL) {
        ns_destroy(front_end->noise);
    }
    if (front_end->gain != NULL) {
        esp_agc_close(front_end->gain);
    }
    heap_caps_free(front_end->mic);
    heap_caps_free(front_end->ref);
    heap_caps_free(front_end->work);
    heap_caps_free(front_end);
}
