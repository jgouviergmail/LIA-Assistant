/* voice_link - the microphone as the voice publishes it (see voice_capture.h). */
#include "voice_link/voice_capture.h"

#include <math.h>
#include <stdatomic.h>
#include <string.h>

#include "board/board_audio.h"
#include "constants.h"
#include "esp_afe_config.h"
#include "esp_afe_sr_iface.h"
#include "esp_afe_sr_models.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "voice_link/feed_pace.h"

static const char *TAG = "voice_capture";

_Static_assert(VOICE_FEED_CORE != DISPLAY_RENDER_TASK_CORE ||
                   VOICE_FEED_PRIORITY < DISPLAY_RENDER_TASK_PRIORITY,
               "beside the display, the feeding runs below it: the eyes come first");

/* The codec records two channels: the microphone, then the speaker's own signal (measured, T9).
 * With no echo cancelling the second is not the front end's: layout "MN" (N, unused). */
#define CHANNELS 2
#define INPUT_LAYOUT "MN"
#define SILENCE_CENTI_DBFS (-9600)
#define STOP_POLL_MS 10

typedef struct {
    esp_capture_audio_src_if_t base;
    board_audio_t audio;
    esp_capture_audio_info_t info;
    esp_afe_sr_iface_t *afe;
    esp_afe_sr_data_t *afe_data;
    const turn_gate_t *gate; /* NULL: always open */
    int feed_frames;
    int16_t *cache; /* the front end's last output, handed out by read_frame */
    size_t cache_size;
    size_t cache_fill;
    size_t cache_read;
    uint64_t samples;
    bool started;
    atomic_bool stopping;
    atomic_bool feeding;
    atomic_bool feed_failed;
} voice_capture_t;

typedef struct {
    voice_capture_t *src;
    bool make; /* false: undo */
    bool done;
    SemaphoreHandle_t finished;
} front_end_job_t;

static atomic_int s_level_centi_dbfs = SILENCE_CENTI_DBFS;

static bool make_front_end(voice_capture_t *src)
{
    /* The speech-recognition front end, as Espressif's capture source for LiveKit voice agents,
     * with no echo cancelling: half duplex (voice_capture.h). */
    afe_config_t *config = afe_config_init(INPUT_LAYOUT, NULL, AFE_TYPE_SR, AFE_MODE_LOW_COST);
    if (config == NULL) {
        return false;
    }
    config->aec_init = false;
    config->se_init = false;      /* one microphone: no array to steer */
    config->wakenet_init = false; /* the agent listens, not a wake word */
    config->ns_init = true;
    config->afe_ns_mode = AFE_NS_MODE_WEBRTC;
    config->vad_init = false; /* the agent finds the speech itself */
    config->agc_init = true;
    config->agc_mode = AFE_AGC_MODE_WEBRTC;
    config->agc_compression_gain_db = VOICE_AGC_COMPRESSION_DB;
    config->agc_target_level_dbfs = VOICE_AGC_TARGET_DBFS;
    config->afe_linear_gain = VOICE_FRONT_END_LINEAR_GAIN;
    config->memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;
    config->afe_perferred_core = VOICE_FRONT_END_CORE;
    config->afe_perferred_priority = VOICE_FRONT_END_PRIORITY;
    src->afe = esp_afe_handle_from_config(config);
    src->afe_data = src->afe != NULL ? src->afe->create_from_config(config) : NULL;
    afe_config_free(config);
    return src->afe_data != NULL;
}

static void front_end_task(void *arg)
{
    front_end_job_t *job = arg;
    if (job->make) {
        job->done = make_front_end(job->src);
    } else {
        job->src->afe->destroy(job->src->afe_data);
        job->src->afe_data = NULL;
        job->done = true;
    }
    xSemaphoreGive(job->finished);
    vTaskDelete(NULL);
}

/* The front end is made and undone on an internal-RAM stack, as Espressif's own source does. */
static bool run_front_end_job(voice_capture_t *src, bool make)
{
    front_end_job_t job = {.src = src, .make = make, .finished = xSemaphoreCreateBinary()};
    if (job.finished == NULL) {
        return false;
    }
    const bool started = xTaskCreate(front_end_task, "voice_afe", VOICE_FRONT_END_JOB_STACK_BYTES,
                                     &job, uxTaskPriorityGet(NULL), NULL) == pdPASS;
    if (started) {
        xSemaphoreTake(job.finished, portMAX_DELAY);
    }
    vSemaphoreDelete(job.finished);
    return started && job.done;
}

static void feeder(void *arg)
{
    voice_capture_t *src = arg;
    const size_t bytes = (size_t)src->feed_frames * CHANNELS * sizeof(int16_t);
    int16_t *chunk = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM);
    if (chunk == NULL) {
        atomic_store(&src->feed_failed, true);
    }
    feed_pace_t pace;
    feed_pace_init(&pace);
    uint32_t chunks = 0;
    uint32_t closed = 0;    /* chunks the gate turned to silence: the agent was speaking */
    int64_t feeding_us = 0; /* time spent in feed(): the front end's cost */
    int64_t longest_us = 0;
    while (chunk != NULL && !atomic_load(&src->stopping)) {
        const int64_t asked_us = esp_timer_get_time();
        if (esp_codec_dev_read(src->audio.record, chunk, bytes) != ESP_CODEC_DEV_OK) {
            atomic_store(&src->feed_failed, true);
            break;
        }
        /* Behind the voice, chunk after chunk: a tick for the tasks below (feed_pace.h). */
        if (feed_pace_after_read(&pace, esp_timer_get_time() - asked_us)) {
            vTaskDelay(1);
        }
        /* The agent speaking: silence, so that it never hears itself (voice_capture.h). */
        if (src->gate != NULL &&
            !turn_gate_mic_open(src->gate, (uint32_t)(esp_timer_get_time() / 1000))) {
            memset(chunk, 0, bytes);
            closed++;
        }
        const int64_t fed_from_us = esp_timer_get_time();
        src->afe->feed(src->afe_data, chunk);
        const int64_t took_us = esp_timer_get_time() - fed_from_us;
        feeding_us += took_us;
        longest_us = took_us > longest_us ? took_us : longest_us;
        chunks++;
    }
    /* The share of the voice's own time the feeding took: under 100 %, it keeps up. */
    const int64_t chunk_us = (int64_t)src->feed_frames * 1000000 / AUDIO_SAMPLE_RATE_HZ;
    const int64_t average_us = chunks > 0 ? feeding_us / chunks : 0;
    ESP_LOGI(TAG,
             "microphone: %u chunks of %d us fed (%u silenced while the agent spoke), %d us each "
             "on average (%d %% of the voice's time), %d us at most; %u ticks yielded behind it",
             (unsigned)chunks, (int)chunk_us, (unsigned)closed, (int)average_us,
             chunk_us > 0 ? (int)(average_us * 100 / chunk_us) : 0, (int)longest_us,
             (unsigned)pace.yields);
    heap_caps_free(chunk);
    atomic_store(&src->feeding, false);
    vTaskDeleteWithCaps(NULL);
}

static void note_level(const int16_t *pcm, size_t samples)
{
    double squares = 0.0;
    for (size_t i = 0; i < samples; i++) {
        squares += (double)pcm[i] * pcm[i];
    }
    const double rms = samples > 0 ? sqrt(squares / (double)samples) : 0.0;
    const double dbfs = rms < 1.0 ? -96.0 : 20.0 * log10(rms / 32768.0);
    atomic_store(&s_level_centi_dbfs, (int)lrint(dbfs * 100.0));
}

static esp_capture_err_t source_open(esp_capture_audio_src_if_t *h)
{
    (void)h;
    return ESP_CAPTURE_ERR_OK;
}

static esp_capture_err_t source_codecs(esp_capture_audio_src_if_t *h,
                                       const esp_capture_format_id_t **codecs, uint8_t *num)
{
    (void)h;
    static const esp_capture_format_id_t pcm[] = {ESP_CAPTURE_FMT_ID_PCM};
    *codecs = pcm;
    *num = 1;
    return ESP_CAPTURE_ERR_OK;
}

/* 16 kHz mono 16-bit PCM, whatever is asked: the front end works at the voice's rate. */
static esp_capture_err_t source_negotiate(esp_capture_audio_src_if_t *h,
                                          esp_capture_audio_info_t *in_caps,
                                          esp_capture_audio_info_t *out_caps)
{
    voice_capture_t *src = (voice_capture_t *)h;
    if (in_caps->format_id != ESP_CAPTURE_FMT_ID_PCM) {
        return ESP_CAPTURE_ERR_NOT_SUPPORTED;
    }
    out_caps->format_id = ESP_CAPTURE_FMT_ID_PCM;
    out_caps->sample_rate = AUDIO_SAMPLE_RATE_HZ;
    out_caps->channel = 1;
    out_caps->bits_per_sample = AUDIO_BITS_PER_SAMPLE;
    src->info = *out_caps;
    return ESP_CAPTURE_ERR_OK;
}

static void undo_start(voice_capture_t *src, bool front_end_made)
{
    if (front_end_made) {
        run_front_end_job(src, false);
    }
    heap_caps_free(src->cache);
    src->cache = NULL;
    esp_codec_dev_close(src->audio.record);
}

static esp_capture_err_t source_start(esp_capture_audio_src_if_t *h)
{
    voice_capture_t *src = (voice_capture_t *)h;
    esp_codec_dev_sample_info_t format = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = CHANNELS,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    if (src->started || esp_codec_dev_open(src->audio.record, &format) != ESP_CODEC_DEV_OK) {
        return ESP_CAPTURE_ERR_NOT_SUPPORTED;
    }
    /* The driver set its 30 dB as the codec started: loud voices would clip at it. */
    const esp_err_t preamp = board_audio_set_preamp(AUDIO_MIC_PREAMP_DB);
    if (preamp != ESP_OK) {
        ESP_LOGW(TAG, "microphone preamplifier left at the driver's: %s", esp_err_to_name(preamp));
    }
    if (!run_front_end_job(src, true)) {
        ESP_LOGE(TAG, "front end not made");
        undo_start(src, false);
        return ESP_CAPTURE_ERR_NO_MEM;
    }
    src->feed_frames = src->afe->get_feed_chunksize(src->afe_data);
    src->cache_size = (size_t)src->afe->get_fetch_chunksize(src->afe_data) * sizeof(int16_t);
    src->cache = heap_caps_malloc(src->cache_size, MALLOC_CAP_SPIRAM);
    src->cache_fill = src->cache_read = 0;
    src->samples = 0;
    atomic_store(&src->stopping, false);
    atomic_store(&src->feed_failed, false);
    atomic_store(&src->feeding, true);
    if (src->cache == NULL ||
        xTaskCreatePinnedToCoreWithCaps(feeder, "voice_feed", VOICE_FEED_STACK_BYTES, src,
                                        VOICE_FEED_PRIORITY, NULL, VOICE_FEED_CORE,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        atomic_store(&src->feeding, false);
        undo_start(src, true);
        return ESP_CAPTURE_ERR_NO_MEM;
    }
    src->started = true;
    return ESP_CAPTURE_ERR_OK;
}

static esp_capture_err_t source_read(esp_capture_audio_src_if_t *h,
                                     esp_capture_stream_frame_t *frame)
{
    voice_capture_t *src = (voice_capture_t *)h;
    if (!src->started) {
        return ESP_CAPTURE_ERR_NOT_SUPPORTED;
    }
    frame->pts = (uint32_t)(src->samples * 1000 / src->info.sample_rate);
    size_t needed = (size_t)frame->size;
    uint8_t *out = frame->data;
    while (needed > 0) {
        if (src->cache_read < src->cache_fill) {
            size_t take = src->cache_fill - src->cache_read;
            take = take < needed ? take : needed;
            memcpy(out, (uint8_t *)src->cache + src->cache_read, take);
            src->cache_read += take;
            out += take;
            needed -= take;
            continue;
        }
        if (!atomic_load(&src->feeding) || atomic_load(&src->feed_failed)) {
            return ESP_CAPTURE_ERR_INTERNAL;
        }
        afe_fetch_result_t *result =
            src->afe->fetch_with_delay(src->afe_data, pdMS_TO_TICKS(VOICE_FETCH_WAIT_MS));
        if (result == NULL || result->ret_value != ESP_OK || result->data_size <= 0) {
            continue; /* nothing yet: the feeding is checked again */
        }
        const size_t size = (size_t)result->data_size;
        src->cache_fill = size <= src->cache_size ? size : src->cache_size;
        src->cache_read = 0;
        memcpy(src->cache, result->data, src->cache_fill);
        note_level(src->cache, src->cache_fill / sizeof(int16_t));
    }
    src->samples += (uint64_t)frame->size / sizeof(int16_t);
    return ESP_CAPTURE_ERR_OK;
}

static esp_capture_err_t source_stop(esp_capture_audio_src_if_t *h)
{
    voice_capture_t *src = (voice_capture_t *)h;
    if (!src->started) {
        return ESP_CAPTURE_ERR_OK;
    }
    atomic_store(&src->stopping, true);
    /* The feeding may wait for room in the front end's ring: fetching makes it. */
    for (int waited = 0; atomic_load(&src->feeding) && waited < VOICE_STOP_WAIT_MS;
         waited += STOP_POLL_MS) {
        src->afe->fetch_with_delay(src->afe_data, pdMS_TO_TICKS(STOP_POLL_MS));
    }
    if (atomic_load(&src->feeding)) {
        /* Never undo what a running task still uses: kept, and said. */
        ESP_LOGE(TAG, "the feeding did not end; the front end is kept");
        return ESP_CAPTURE_ERR_INTERNAL;
    }
    undo_start(src, true);
    src->started = false;
    atomic_store(&s_level_centi_dbfs, SILENCE_CENTI_DBFS);
    return ESP_CAPTURE_ERR_OK;
}

static esp_capture_err_t source_close(esp_capture_audio_src_if_t *h)
{
    (void)h;
    return ESP_CAPTURE_ERR_OK;
}

esp_capture_audio_src_if_t *voice_capture_new(const turn_gate_t *gate)
{
    voice_capture_t *src = heap_caps_calloc(1, sizeof(*src), MALLOC_CAP_SPIRAM);
    if (src == NULL || board_audio_init(&src->audio) != ESP_OK) {
        heap_caps_free(src);
        return NULL;
    }
    src->gate = gate;
    src->base.open = source_open;
    src->base.get_support_codecs = source_codecs;
    src->base.negotiate_caps = source_negotiate;
    src->base.start = source_start;
    src->base.read_frame = source_read;
    src->base.stop = source_stop;
    src->base.close = source_close;
    return &src->base;
}

float voice_capture_level_dbfs(void)
{
    return (float)atomic_load(&s_level_centi_dbfs) / 100.0f;
}
