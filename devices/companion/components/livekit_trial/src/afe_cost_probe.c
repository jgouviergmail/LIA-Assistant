/*
 * livekit_trial - what the microphone's front end costs when it carries the echo canceller,
 * setting by setting (full duplex study, 2026-12-22, step E4). The first session whose microphone
 * stayed open while the agent spoke (canceller, noise suppression and gain together, beside the
 * face on its core) showed the feeding take all the time that core had left: every chunk took its
 * whole period. Silent and free: no codec is opened, nothing plays, nothing leaves the device.
 * The face lives meanwhile, as in use.
 *
 * The front end is the one a session made until 2026-12-22 (ESP-SR's all-in-one audio front end,
 * its work done inside feed(); a session now calls its stages one by one, voice_link/front_end.h,
 * and this bench is what that choice was measured against), made as a session made it (on an
 * internal-RAM stack) and fed as a session fed it: from a task whose stack is in PSRAM, one chunk
 * a period, the frames laid out as the board gives them ("MN", or "RMNN" with the speaker's own
 * signal). The sounds are synthetic: the agent's voice as the reference, and at the microphone
 * that voice later and fainter, a person's voice under it and a little noise. Another task takes
 * the front end's output, as the SDK's capture thread does, and says its level.
 *
 * Measured for each setting: the time elapsed around a feed (mean, middle value, longest), the
 * chunks that took longer than their period, the memory the front end holds. Twice: on core 0,
 * where nothing else runs (free at 95 %: the time elapsed is the processor's own, the setting's
 * share of a core its middle value against the period), then on the face's core under it, the
 * face held at its slow rate as the trial holds it. Each phase ends with the census of each core
 * (cpu_census_log): on the face's core the share is read THERE, as the feeding task's.
 */
#include <math.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>

#include "constants.h"
#include "display_out/display_out.h"
#include "esp_afe_config.h"
#include "esp_afe_sr_iface.h"
#include "esp_afe_sr_models.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "livekit_trial/livekit_trial.h"
#include "livekit_trial/voice_like.h"
#include "sys/cpu_census_log.h"

static const char *TAG = "e4_afe";

#define START_AFTER_MS 25000
#define PHASE_MS 10000
#define SETTLE_CHUNKS 30                        /* the canceller's first chunks, left out */
#define CHUNKS_MAX (PHASE_MS / 10)              /* the shortest chunk is 10 ms */
#define LOOP_SAMPLES (4 * AUDIO_SAMPLE_RATE_HZ) /* four seconds of each sound, in a loop */
#define ECHO_DELAY_SAMPLES 80                   /* 5 ms: the speaker to the microphone */
#define AGENT_PEAK 23197                        /* the agent's voice, 3 dB under full scale */
#define AGENT_SEED 20261222u
#define ECHO_DIVISOR 4      /* ... heard by the microphone 12 dB under it (the sound bench) */
#define PERSON_PEAK 2900    /* the person's voice: 18 dB under the agent's own */
#define PERSON_SEED 19741222u
#define ROOM_PEAK 32        /* the room: some -60 dBFS */
#define DRAIN_STACK (6 * 1024)
#define DRAIN_PRIORITY 5
#define DRAIN_WAIT_MS 20
#define PROBE_STACK (8 * 1024)
#define PROBE_PRIORITY 4
#define HANDSHAKE_POLL_MS 5
#define HANDSHAKE_MAX_MS 2000
#define CONSOLE_DRAIN_MS 300

typedef struct {
    const char *name;
    afe_type_t type;
    const char *layout; /* the record device's frames: voice_capture.c */
    bool canceller;
    aec_mode_t mode;
    int filter;
    bool noise;
    bool gain;
    afe_memory_alloc_mode_t memory;
} afe_case_t;

#define PSRAM AFE_MEMORY_ALLOC_MORE_PSRAM
#define INTERNAL AFE_MEMORY_ALLOC_MORE_INTERNAL
#define TALK AEC_MODE_VOIP_LOW_COST
/* The all-in-one front end's own work, placed as a session placed it; its making and undoing in a
 * task whose stack is internal RAM, as Espressif's own source does (8 KB). */
#define FRONT_END_PRIORITY 7
#define FRONT_END_CORE 0
#define FRONT_END_JOB_STACK_BYTES 8192

/* The first was a session's front end; the second and the third the trial's first two settings
 * through the all-in-one front end. */
static const afe_case_t k_cases[] = {
    {"in use: noise suppression and gain, no canceller", AFE_TYPE_SR, "MN", false, TALK, 4, true,
     true, PSRAM},
    {"trial 1: canceller, noise suppression, gain", AFE_TYPE_VC, "RMNN", true, TALK, 4, true, true,
     PSRAM},
    {"trial 2: canceller alone", AFE_TYPE_VC, "RMNN", true, TALK, 4, false, false, PSRAM},
    {"canceller and gain", AFE_TYPE_VC, "RMNN", true, TALK, 4, false, true, PSRAM},
    {"canceller and noise suppression", AFE_TYPE_VC, "RMNN", true, TALK, 4, true, false, PSRAM},
    {"canceller alone, filter of 2", AFE_TYPE_VC, "RMNN", true, TALK, 2, false, false, PSRAM},
    {"canceller alone, more internal memory", AFE_TYPE_VC, "RMNN", true, TALK, 4, false, false,
     INTERNAL},
    {"trial 1, more internal memory", AFE_TYPE_VC, "RMNN", true, TALK, 4, true, true, INTERNAL},
    {"linear canceller, noise suppression, gain", AFE_TYPE_SR, "RMNN", true,
     AEC_MODE_SR_LOW_COST, 4, true, true, PSRAM},
};

typedef struct {
    int core;
    bool face_held_slow;
    const char *where;
} pass_case_t;

static const pass_case_t k_passes[] = {
    {0, false, "core 0, free"},
    {DISPLAY_RENDER_TASK_CORE, true, "the face's core, under the face held at its slow rate"},
};

typedef struct {
    const pass_case_t *pass;
    SemaphoreHandle_t done;
} pass_run_t;

typedef struct {
    const afe_case_t *setting;
    esp_afe_sr_iface_t *afe;
    esp_afe_sr_data_t *data;
    bool make; /* false: undo */
    SemaphoreHandle_t finished;
} front_end_job_t;

static int16_t *s_agent;      /* LOOP_SAMPLES of what the speaker plays: the reference */
static int16_t *s_microphone; /* ... and of what the microphone hears: its echo, a person, the room */
static uint16_t *s_took_us;   /* each chunk's time, for its middle value */

/* The taker of the front end's output: fetching while asked to, and saying so. */
static esp_afe_sr_iface_t *s_drain_afe;
static esp_afe_sr_data_t *s_drain_data;
static atomic_bool s_drain_asked;
static atomic_bool s_draining;
static atomic_bool s_drain_quit;
static double s_out_squares; /* written by the taker alone, read once it stopped */
static uint32_t s_out_samples;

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

/* The agent's voice; at the microphone that voice later and fainter, a person's under it, the
 * room's noise. */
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

static int compare_times(const void *a, const void *b)
{
    return (int)*(const uint16_t *)a - (int)*(const uint16_t *)b;
}

/* --- The front end, made and undone as a session does --------------------------------------- */

static bool make_front_end(front_end_job_t *job)
{
    const afe_case_t *setting = job->setting;
    afe_config_t *config = afe_config_init(setting->layout, NULL, setting->type, AFE_MODE_LOW_COST);
    if (config == NULL) {
        return false;
    }
    config->aec_init = setting->canceller;
    if (setting->canceller) {
        config->aec_mode = setting->mode;
        config->aec_filter_length = setting->filter;
    }
    config->se_init = false;
    config->wakenet_init = false;
    config->vad_init = false;
    config->ns_init = setting->noise;
    config->afe_ns_mode = AFE_NS_MODE_WEBRTC;
    config->agc_init = setting->gain;
    config->agc_mode = AFE_AGC_MODE_WEBRTC;
    config->agc_compression_gain_db = VOICE_AGC_COMPRESSION_DB;
    config->agc_target_level_dbfs = VOICE_AGC_TARGET_DBFS;
    config->afe_linear_gain = VOICE_FRONT_END_LINEAR_GAIN;
    config->memory_alloc_mode = setting->memory;
    config->afe_perferred_core = FRONT_END_CORE;
    config->afe_perferred_priority = FRONT_END_PRIORITY;
    job->afe = esp_afe_handle_from_config(config);
    job->data = job->afe != NULL ? job->afe->create_from_config(config) : NULL;
    afe_config_free(config);
    return job->data != NULL;
}

static void front_end_task(void *arg)
{
    front_end_job_t *job = arg;
    if (job->make) {
        if (!make_front_end(job)) {
            job->data = NULL;
        }
    } else {
        job->afe->destroy(job->data);
        job->data = NULL;
    }
    xSemaphoreGive(job->finished);
    vTaskDelete(NULL);
}

/* On an internal-RAM stack, as a session makes its own (voice_capture.c). */
static bool run_front_end_job(front_end_job_t *job, bool make)
{
    job->make = make;
    if (xTaskCreate(front_end_task, "e4_afe_job", FRONT_END_JOB_STACK_BYTES, job,
                    uxTaskPriorityGet(NULL), NULL) != pdPASS) {
        return false;
    }
    xSemaphoreTake(job->finished, portMAX_DELAY);
    return make ? job->data != NULL : true;
}

/* --- The taker of the front end's output ---------------------------------------------------- */

static void drain_task(void *arg)
{
    (void)arg;
    while (!atomic_load(&s_drain_quit)) {
        if (!atomic_load(&s_drain_asked)) {
            atomic_store(&s_draining, false);
            vTaskDelay(pdMS_TO_TICKS(HANDSHAKE_POLL_MS));
            continue;
        }
        atomic_store(&s_draining, true);
        afe_fetch_result_t *result =
            s_drain_afe->fetch_with_delay(s_drain_data, pdMS_TO_TICKS(DRAIN_WAIT_MS));
        if (result == NULL || result->ret_value != ESP_OK || result->data_size <= 0) {
            continue;
        }
        const int samples = result->data_size / (int)sizeof(int16_t);
        for (int i = 0; i < samples; i++) {
            s_out_squares += (double)result->data[i] * result->data[i];
        }
        s_out_samples += (uint32_t)samples;
    }
    atomic_store(&s_draining, false);
    vTaskDeleteWithCaps(NULL);
}

/* Ask the taker to fetch (or to stop) and wait until it says so: a front end is never undone
 * under a fetch. */
static bool drain_set(bool asked)
{
    atomic_store(&s_drain_asked, asked);
    for (int waited = 0; waited < HANDSHAKE_MAX_MS; waited += HANDSHAKE_POLL_MS) {
        if (atomic_load(&s_draining) == asked) {
            return true;
        }
        vTaskDelay(pdMS_TO_TICKS(HANDSHAKE_POLL_MS));
    }
    return false;
}

/* --- One setting, on the calling task's core ------------------------------------------------ */

static void feed_for_a_phase(const afe_case_t *setting, const pass_case_t *pass,
                             front_end_job_t *job, int16_t *chunk, int feed_frames, int places,
                             int internal_held, int psram_held)
{
    const int period_us = (int)((int64_t)feed_frames * 1000000 / AUDIO_SAMPLE_RATE_HZ);
    int chunks = PHASE_MS * 1000 / period_us;
    chunks = chunks > CHUNKS_MAX ? CHUNKS_MAX : chunks;
    int64_t total_us = 0;
    int longest_us = 0;
    int counted = 0;
    int late = 0;
    int behind = 0; /* late chunks in a row */
    int yields = 0;
    int at = 0;
    TickType_t due = xTaskGetTickCount();
    for (int c = 0; c < chunks; c++) {
        int16_t *sample = chunk;
        for (int i = 0; i < feed_frames; i++, at = (at + 1) % LOOP_SAMPLES) {
            for (int p = 0; p < places; p++) {
                const char place = setting->layout[p];
                *sample++ = place == 'M' ? s_microphone[at] : place == 'R' ? s_agent[at] : 0;
            }
        }
        const int64_t from_us = esp_timer_get_time();
        job->afe->feed(job->data, chunk);
        const int took_us = (int)(esp_timer_get_time() - from_us);
        if (c >= SETTLE_CHUNKS) {
            total_us += took_us;
            longest_us = took_us > longest_us ? took_us : longest_us;
            late += took_us > period_us ? 1 : 0;
            s_took_us[counted++] = (uint16_t)(took_us > UINT16_MAX ? UINT16_MAX : took_us);
        }
        /* Behind chunk after chunk: a tick for the tasks below, as a session's feeding gives
         * (voice_link/feed_pace.h), so that a setting too heavy for its core is measured to its
         * end instead of ending on the watchdog. */
        behind = took_us > period_us ? behind + 1 : 0;
        if (behind >= VOICE_FEED_BEHIND_CHUNKS) {
            vTaskDelay(1);
            yields++;
            behind = 0;
        }
        /* The next chunk at its real time: a microphone gives one every period. */
        vTaskDelayUntil(&due, pdMS_TO_TICKS(period_us / 1000));
    }
    const bool stopped = drain_set(false);
    qsort(s_took_us, (size_t)counted, sizeof(s_took_us[0]), compare_times);
    const int middle_us = counted > 0 ? s_took_us[counted / 2] : 0;
    const double rms = s_out_samples > 0 ? sqrt(s_out_squares / (double)s_out_samples) : 0.0;
    const int out_dbfs = rms < 1.0 ? -96 : (int)lrint(20.0 * log10(rms / 32768.0));
    ESP_LOGI(TAG,
             "%s; %s: chunks of %d us; a feed took %d us in the middle (%d.%d %% of the period), "
             "%d on average, %d at most, %d of %d late, %d ticks yielded; out at %d dBFS (%u "
             "samples%s); holds %d B internal, %d B of PSRAM",
             pass->where, setting->name, period_us, middle_us, middle_us * 100 / period_us,
             (middle_us * 1000 / period_us) % 10, counted > 0 ? (int)(total_us / counted) : 0,
             longest_us, late, counted, yields, out_dbfs, (unsigned)s_out_samples,
             stopped ? "" : ", THE TAKER DID NOT STOP", internal_held, psram_held);
}

static void measure(const afe_case_t *setting, const pass_case_t *pass)
{
    front_end_job_t job = {.setting = setting, .finished = xSemaphoreCreateBinary()};
    if (job.finished == NULL) {
        ESP_LOGE(TAG, "%s; %s: no room for its job", pass->where, setting->name);
        return;
    }
    const size_t internal_before = heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    const size_t psram_before = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    if (!run_front_end_job(&job, true)) {
        ESP_LOGE(TAG, "%s; %s: front end not made (%u B of internal memory free)", pass->where,
                 setting->name, (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
        vSemaphoreDelete(job.finished);
        return;
    }
    const int internal_held =
        (int)internal_before - (int)heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    const int psram_held = (int)psram_before - (int)heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    const int feed_frames = job.afe->get_feed_chunksize(job.data);
    const int places = (int)strlen(setting->layout);
    const int fed_places = job.afe->get_feed_channel_num(job.data);
    int16_t *chunk = feed_frames > 0
                         ? heap_caps_malloc((size_t)feed_frames * (size_t)places * sizeof(int16_t),
                                            MALLOC_CAP_SPIRAM)
                         : NULL;
    s_drain_afe = job.afe;
    s_drain_data = job.data;
    s_out_squares = 0.0;
    s_out_samples = 0;
    if (fed_places != places) {
        ESP_LOGW(TAG, "%s; %s: frames of %d places, the front end says %d", pass->where,
                 setting->name, places, fed_places);
    }
    if (chunk == NULL) {
        ESP_LOGE(TAG, "%s; %s: not fed (chunk of %d frames)", pass->where, setting->name,
                 feed_frames);
    } else if (!drain_set(true)) {
        ESP_LOGE(TAG, "%s; %s: nobody takes its output", pass->where, setting->name);
        drain_set(false);
    } else {
        feed_for_a_phase(setting, pass, &job, chunk, feed_frames, places, internal_held,
                         psram_held);
    }
    /* The census first: the shares since the last one are this phase's. */
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
    ESP_LOGI(TAG, "census after %s; %s:", pass->where, setting->name);
    cpu_census_log();
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
    if (!atomic_load(&s_draining)) {
        run_front_end_job(&job, false);
    } else {
        ESP_LOGE(TAG, "%s; %s: its taker still fetches: the front end is kept", pass->where,
                 setting->name);
    }
    heap_caps_free(chunk);
    vSemaphoreDelete(job.finished);
}

static void pass_task(void *arg)
{
    pass_run_t *run = arg;
    for (size_t c = 0; c < sizeof k_cases / sizeof k_cases[0]; c++) {
        measure(&k_cases[c], run->pass);
    }
    xSemaphoreGive(run->done);
    vTaskDeleteWithCaps(NULL);
}

static void probe(void *arg)
{
    (void)arg;
    vTaskDelay(pdMS_TO_TICKS(START_AFTER_MS));
    s_agent = heap_caps_malloc(LOOP_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    s_microphone = heap_caps_malloc(LOOP_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    s_took_us = heap_caps_malloc(CHUNKS_MAX * sizeof(uint16_t), MALLOC_CAP_SPIRAM);
    SemaphoreHandle_t done = xSemaphoreCreateBinary();
    const bool ready = s_agent != NULL && s_microphone != NULL && s_took_us != NULL &&
                       done != NULL && make_signals() &&
                       xTaskCreatePinnedToCoreWithCaps(drain_task, "e4_take", DRAIN_STACK, NULL,
                                                       DRAIN_PRIORITY, NULL, VOICE_SDK_AUDIO_CORE,
                                                       MALLOC_CAP_SPIRAM) == pdPASS;
    if (!ready) {
        ESP_LOGE(TAG, "not started: no room for its signals or its taker");
    } else {
        ESP_LOGI(TAG,
                 "the front end's cost, setting by setting, %d s each on each core; silent; %u B "
                 "of internal memory free",
                 PHASE_MS / 1000, (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
        ESP_LOGI(TAG, "census: the first reading");
        cpu_census_log();
        for (size_t p = 0; p < sizeof k_passes / sizeof k_passes[0]; p++) {
            const pass_case_t *pass = &k_passes[p];
            pass_run_t run = {.pass = pass, .done = done};
            /* The feeding's priority; on the face's core, just under the face. */
            const UBaseType_t priority = pass->core == DISPLAY_RENDER_TASK_CORE
                                             ? DISPLAY_RENDER_TASK_PRIORITY - 1
                                             : VOICE_FEED_PRIORITY;
            display_out_hold_slow_rate(pass->face_held_slow);
            if (xTaskCreatePinnedToCoreWithCaps(pass_task, "e4_feed", VOICE_FEED_STACK_BYTES, &run,
                                                priority, NULL, pass->core,
                                                MALLOC_CAP_SPIRAM) != pdPASS) {
                ESP_LOGE(TAG, "%s: its task not started", pass->where);
            } else {
                xSemaphoreTake(done, portMAX_DELAY);
            }
            display_out_hold_slow_rate(false);
        }
        atomic_store(&s_drain_quit, true);
        vTaskDelay(pdMS_TO_TICKS(4 * HANDSHAKE_POLL_MS + DRAIN_WAIT_MS));
        ESP_LOGI(TAG, "done");
    }
    if (done != NULL) {
        vSemaphoreDelete(done);
    }
    heap_caps_free(s_agent);
    heap_caps_free(s_microphone);
    heap_caps_free(s_took_us);
    vTaskDeleteWithCaps(NULL);
}

void livekit_trial_afe_cost_probe(void)
{
    if (xTaskCreatePinnedToCoreWithCaps(probe, "e4_probe", PROBE_STACK, NULL, PROBE_PRIORITY, NULL,
                                        0, MALLOC_CAP_SPIRAM) != pdPASS) {
        ESP_LOGW(TAG, "front end cost probe not started");
    }
}
