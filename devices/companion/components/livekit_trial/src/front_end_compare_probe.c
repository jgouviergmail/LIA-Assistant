/*
 * livekit_trial - whether the microphone's front end, its stages called one by one
 * (voice_link/front_end.h), gives what ESP-SR's all-in-one front end gave before it. Silent and
 * free: no codec is opened, nothing plays, nothing leaves the device. The face lives meanwhile.
 *
 * Each front end is made both ways, both are fed the same synthetic frames (the agent's voice as
 * the speaker's own signal; at the microphone that voice later and fainter, a person's under it,
 * a little noise), and what comes out is compared sample by sample:
 *
 *  - the half duplex, on each board's frames (the 1.8's converter and the 1.75C's): the
 *    all-in-one as every firmware made it until 2026-12-22 (noise suppression, gain);
 *  - the microphone left open, on the frames that carry the speaker's own signal: the all-in-one
 *    as the trial whose double talk a session judged made it (its canceller alone), against the
 *    canceller called directly at every chunk.
 *
 * Nothing of it is compiled in a build that does not run it: no other code refers to the
 * all-in-one front end, and the firmware links none of it.
 */
#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "board/record_format.h"
#include "constants.h"
#include "livekit_trial/livekit_trial.h"

#if APP_E6_FRONT_END_COMPARE_PROBE

#include "esp_afe_config.h"
#include "esp_afe_sr_iface.h"
#include "esp_afe_sr_models.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "livekit_trial/voice_like.h"
#include "voice_link/front_end.h"

static const char *TAG = "e6_compare";

#define START_AFTER_MS 20000
#define LOOP_SAMPLES (4 * AUDIO_SAMPLE_RATE_HZ) /* four seconds of each sound, in a loop */
#define ECHO_DELAY_SAMPLES 80                   /* 5 ms: the speaker to the microphone */
#define AGENT_PEAK 23197                        /* the agent's voice, 3 dB under full scale */
#define AGENT_SEED 20261222u
#define ECHO_DIVISOR 4   /* ... heard by the microphone 12 dB under it (the sound bench) */
#define PERSON_PEAK 2900 /* the person's voice: 18 dB under the agent's own */
#define PERSON_SEED 19741222u
#define ROOM_PEAK 32 /* the room: some -60 dBFS */
#define COMPARED_SAMPLES (6 * AUDIO_SAMPLE_RATE_HZ)
#define LAG_MAX 4096
#define SEARCH_FROM (2 * AUDIO_SAMPLE_RATE_HZ)
#define SEARCH_SAMPLES (AUDIO_SAMPLE_RATE_HZ / 2)
#define FETCH_WAIT_MS 200
#define PROBE_STACK (8 * 1024)
#define PROBE_PRIORITY 4

static int16_t *s_agent;      /* LOOP_SAMPLES of what the speaker plays: the reference */
static int16_t *s_microphone; /* ... and of what the microphone hears: its echo, a person, the room */

typedef struct {
    const char *name;
    board_record_t record;
    bool open; /* the microphone left open: the speaker's own signal asked for, the canceller */
} compared_t;

static const compared_t k_compared[] = {
    {"the half duplex on the 1.8's frames", BOARD_RECORD_ES8311, false},
    {"the half duplex on the 1.75C's frames", BOARD_RECORD_ES7210, false},
    {"the microphone left open on the 1.75C's frames", BOARD_RECORD_ES7210, true},
};

typedef struct {
    const compared_t *what;
    const record_format_t *format;
    const esp_afe_sr_iface_t *afe;
    esp_afe_sr_data_t *data;
    bool make; /* false: undo */
    SemaphoreHandle_t finished;
} all_in_one_job_t;

static uint32_t next_random(uint32_t *state)
{
    uint32_t x = *state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *state = x;
    return x;
}

static int16_t clipped(int32_t sample)
{
    return (int16_t)(sample > INT16_MAX ? INT16_MAX : sample < INT16_MIN ? INT16_MIN : sample);
}

static bool make_signals(void)
{
    int16_t *person = heap_caps_malloc(LOOP_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    if (person == NULL) {
        return false;
    }
    voice_like_make(s_agent, LOOP_SAMPLES, AGENT_SEED, AGENT_PEAK);
    voice_like_make(person, LOOP_SAMPLES, PERSON_SEED, PERSON_PEAK);
    uint32_t state = 0x2026E4E4u;
    for (int i = 0; i < LOOP_SAMPLES; i++) {
        const int from = (i + LOOP_SAMPLES - ECHO_DELAY_SAMPLES) % LOOP_SAMPLES;
        const int32_t room = (int32_t)(next_random(&state) % (2u * ROOM_PEAK + 1u)) - ROOM_PEAK;
        s_microphone[i] = clipped(s_agent[from] / ECHO_DIVISOR + person[i] + room);
    }
    heap_caps_free(person);
    return true;
}

/* A chunk of frames as the record device gives them, from the loop at `*at` on. */
static void fill_chunk(int16_t *chunk, int frames, const record_format_t *format, int *at)
{
    for (int i = 0; i < frames; i++, *at = (*at + 1) % LOOP_SAMPLES) {
        for (int p = 0; p < format->places; p++) {
            const char place = format->layout[p];
            *chunk++ = place == 'M' ? s_microphone[*at] : place == 'R' ? s_agent[*at] : 0;
        }
    }
}

static int level_dbfs(double squares, uint32_t samples)
{
    const double rms = samples > 0 ? sqrt(squares / (double)samples) : 0.0;
    return rms < 1.0 ? -96 : (int)lrint(20.0 * log10(rms / 32768.0));
}

/* The all-in-one front end as the firmware made it: the half duplex's of every build until
 * 2026-12-22, the open microphone's of the trial a session judged (its canceller alone). */
static void all_in_one_task(void *arg)
{
    all_in_one_job_t *job = arg;
    if (job->make) {
        const bool open = job->what->open;
        afe_config_t *config = afe_config_init(job->format->layout, NULL,
                                               open ? AFE_TYPE_VC : AFE_TYPE_SR, AFE_MODE_LOW_COST);
        if (config != NULL) {
            config->aec_init = open;
            if (open) {
                config->aec_mode = AEC_MODE_VOIP_LOW_COST;
                config->aec_filter_length = VOICE_DUPLEX_AEC_FILTER_LENGTH;
            }
            config->se_init = false;
            config->wakenet_init = false;
            config->vad_init = false;
            config->ns_init = !open;
            config->afe_ns_mode = AFE_NS_MODE_WEBRTC;
            config->agc_init = !open;
            config->agc_mode = AFE_AGC_MODE_WEBRTC;
            config->agc_compression_gain_db = VOICE_AGC_COMPRESSION_DB;
            config->agc_target_level_dbfs = VOICE_AGC_TARGET_DBFS;
            config->afe_linear_gain = VOICE_FRONT_END_LINEAR_GAIN;
            config->memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;
            config->afe_perferred_core = 0;
            config->afe_perferred_priority = PROBE_PRIORITY + 1;
            job->afe = esp_afe_handle_from_config(config);
            job->data = job->afe != NULL ? job->afe->create_from_config(config) : NULL;
            afe_config_free(config);
        }
    } else {
        job->afe->destroy(job->data);
        job->data = NULL;
    }
    xSemaphoreGive(job->finished);
    vTaskDelete(NULL);
}

/* On an internal-RAM stack, as the firmware made its own. */
static bool run_all_in_one_job(all_in_one_job_t *job, bool make)
{
    job->make = make;
    if (xTaskCreate(all_in_one_task, "e6_afe_job", PROBE_STACK, job, uxTaskPriorityGet(NULL),
                    NULL) != pdPASS) {
        return false;
    }
    xSemaphoreTake(job->finished, portMAX_DELAY);
    return make ? job->data != NULL : true;
}

/* The shift between the two outputs that leaves the fewest samples apart, and how far apart. */
static void compare(const char *name, const int16_t *all_in_one, int all_in_one_samples,
                    const int16_t *direct, int direct_samples)
{
    /* The shift is looked for on half a second taken well after the start, from no shift
     * outwards; the whole of what both hold is then compared at that shift. */
    int best_lag = 0;
    int best_apart = INT32_MAX;
    for (int step = 0; step <= 2 * LAG_MAX && best_apart > 0; step++) {
        const int lag = (step & 1) != 0 ? (step + 1) / 2 : -(step / 2);
        const int from = SEARCH_FROM; /* all_in_one[i + lag] against direct[i] */
        const int upto = SEARCH_FROM + SEARCH_SAMPLES;
        if (from + lag < 0 || upto + lag > all_in_one_samples || upto > direct_samples) {
            continue;
        }
        int apart = 0;
        for (int i = from; i < upto && apart < best_apart; i++) {
            apart += all_in_one[i + lag] != direct[i] ? 1 : 0;
        }
        if (apart < best_apart) {
            best_apart = apart;
            best_lag = lag;
        }
        if ((step & 0x3F) == 0) {
            vTaskDelay(1); /* a long search: the tasks below it run */
        }
    }
    const int from = best_lag < 0 ? -best_lag : 0;
    int upto = direct_samples;
    upto = all_in_one_samples - best_lag < upto ? all_in_one_samples - best_lag : upto;
    const int over = upto > from ? upto - from : 0;
    int apart = 0;
    int widest = 0;
    double squares_between = 0.0;
    double squares_direct = 0.0;
    double squares_all_in_one = 0.0;
    for (int i = from; i < from + over; i++) {
        const int between = (int)all_in_one[i + best_lag] - (int)direct[i];
        apart += between != 0 ? 1 : 0;
        widest = abs(between) > widest ? abs(between) : widest;
        squares_between += (double)between * between;
        squares_direct += (double)direct[i] * direct[i];
        squares_all_in_one += (double)all_in_one[i + best_lag] * all_in_one[i + best_lag];
    }
    ESP_LOGI(TAG,
             "%s: over %d samples in common (the all-in-one %d samples later), %d samples "
             "differ, by %d at most; levels %d and %d dBFS, what lies between them at %d dBFS: %s",
             name, over, best_lag, apart, widest, level_dbfs(squares_all_in_one, (uint32_t)over),
             level_dbfs(squares_direct, (uint32_t)over), level_dbfs(squares_between, (uint32_t)over),
             over > 0 && apart == 0 ? "THE SAME SAMPLES" : "NOT THE SAME");
}

static void compare_one(const compared_t *what)
{
    record_format_t format;
    record_format_for(what->record, what->open, &format);
    all_in_one_job_t job = {
        .what = what, .format = &format, .finished = xSemaphoreCreateBinary()};
    voice_front_end_t *direct = voice_front_end_make(
        what->open ? VOICE_FRONT_END_CANCELLED : VOICE_FRONT_END_SHAPED, &format);
    int16_t *from_all_in_one =
        heap_caps_malloc((COMPARED_SAMPLES + LAG_MAX) * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    int16_t *from_direct = heap_caps_malloc(COMPARED_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    const bool made = job.finished != NULL && direct != NULL && from_all_in_one != NULL &&
                      from_direct != NULL && run_all_in_one_job(&job, true);
    const int frames = direct != NULL ? voice_front_end_frames(direct) : 0;
    const int fed_frames = made ? job.afe->get_feed_chunksize(job.data) : 0;
    const int fetched_frames = made ? job.afe->get_fetch_chunksize(job.data) : 0;
    int16_t *chunk = made ? heap_caps_malloc((size_t)frames * (size_t)format.places *
                                                 sizeof(int16_t),
                                             MALLOC_CAP_SPIRAM)
                          : NULL;
    if (chunk == NULL || fed_frames != frames || fetched_frames <= 0) {
        ESP_LOGE(TAG, "%s: not compared (frames %s, chunks of %d and %d frames, made %d)",
                 what->name, format.layout, frames, fed_frames, (int)made);
    } else {
        int at = 0;
        int direct_samples = 0;
        int all_in_one_samples = 0;
        int fed = 0;
        while (direct_samples + frames <= COMPARED_SAMPLES) {
            fill_chunk(chunk, frames, &format, &at);
            job.afe->feed(job.data, chunk);
            fed += frames;
            voice_front_end_process(direct, chunk, true, from_direct + direct_samples);
            direct_samples += frames;
            /* Fetch what the all-in-one has ready, never more (an empty fetch waits and warns). */
            while (fed - all_in_one_samples >= fetched_frames &&
                   all_in_one_samples + fetched_frames <= COMPARED_SAMPLES + LAG_MAX) {
                afe_fetch_result_t *result =
                    job.afe->fetch_with_delay(job.data, pdMS_TO_TICKS(FETCH_WAIT_MS));
                if (result == NULL || result->ret_value != ESP_OK || result->data_size <= 0) {
                    break;
                }
                const int samples = result->data_size / (int)sizeof(int16_t);
                memcpy(from_all_in_one + all_in_one_samples, result->data,
                       (size_t)samples * sizeof(int16_t));
                all_in_one_samples += samples;
            }
            if ((direct_samples / frames) % 50 == 0) {
                vTaskDelay(1); /* faster than the real pace: the tasks below it run */
            }
        }
        compare(what->name, from_all_in_one, all_in_one_samples, from_direct, direct_samples);
    }
    if (made) {
        run_all_in_one_job(&job, false);
    }
    voice_front_end_undo(direct);
    heap_caps_free(chunk);
    heap_caps_free(from_all_in_one);
    heap_caps_free(from_direct);
    if (job.finished != NULL) {
        vSemaphoreDelete(job.finished);
    }
}

static void probe(void *arg)
{
    (void)arg;
    vTaskDelay(pdMS_TO_TICKS(START_AFTER_MS));
    s_agent = heap_caps_malloc(LOOP_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    s_microphone = heap_caps_malloc(LOOP_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    if (s_agent == NULL || s_microphone == NULL || !make_signals()) {
        ESP_LOGE(TAG, "not started: no room for its signals");
    } else {
        for (size_t i = 0; i < sizeof(k_compared) / sizeof(k_compared[0]); i++) {
            compare_one(&k_compared[i]);
        }
    }
    ESP_LOGI(TAG, "done");
    heap_caps_free(s_agent);
    heap_caps_free(s_microphone);
    vTaskDelete(NULL);
}

void livekit_trial_front_end_compare_probe(void)
{
    if (xTaskCreatePinnedToCore(probe, "e6_compare", PROBE_STACK, NULL, PROBE_PRIORITY, NULL, 0) !=
        pdPASS) {
        ESP_LOGE(TAG, "not started");
    }
}

#endif /* APP_E6_FRONT_END_COMPARE_PROBE */
