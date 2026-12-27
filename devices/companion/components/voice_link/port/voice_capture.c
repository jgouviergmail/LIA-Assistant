/* voice_link - the microphone as the voice publishes it (see voice_capture.h). */
#include "voice_link/voice_capture.h"

#include <math.h>
#include <stdatomic.h>
#include <string.h>

#include "board/board_audio.h"
#include "constants.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"
#include "freertos/task.h"
#include "voice_link/feed_pace.h"
#include "voice_link/front_end.h"
#include "voice_link/pcm_level.h"

static const char *TAG = "voice_capture";

_Static_assert(VOICE_FEED_CORE != DISPLAY_RENDER_TASK_CORE ||
                   VOICE_FEED_PRIORITY < DISPLAY_RENDER_TASK_PRIORITY,
               "beside the display, the feeding runs below it: the eyes come first");
_Static_assert(VOICE_FEED_OPEN_CORE != DISPLAY_RENDER_TASK_CORE ||
                   VOICE_FEED_OPEN_PRIORITY < DISPLAY_RENDER_TASK_PRIORITY,
               "... with the microphone left open as well");

/* The record device's frames are the board's (board_audio_record_format): two samples, a
 * microphone first, the second not the front end's with no echo cancelling (layout "MN"); with
 * the microphone left open, on a board that gives the speaker's own signal beside its
 * microphones, the frame that carries it (the 1.75C's four samples, "RMNN").
 *
 * The front end's stages are called one by one (front_end.h), in the feeding task; what they give
 * waits in a ring for read_frame, VOICE_READY_MS of it at most: a reader that falls behind loses
 * the newest chunks (counted), the feeding never waits for it. Nothing here is made by a task of
 * its own: what a start made, a stop undoes in the task that asks, whatever memory is left. */
#define SILENCE_CENTI_DBFS (PCM_LEVEL_SILENCE_DBFS * 100)
#define STOP_POLL_MS 10

typedef struct {
    esp_capture_audio_src_if_t base;
    board_audio_t audio;
    record_format_t format; /* how the record device's frames are read */
    bool duplex;            /* the microphone stays open while the agent speaks */
    esp_capture_audio_info_t info;
    voice_front_end_t *front_end;
    RingbufHandle_t ready;   /* the front end's output, waiting for read_frame */
    const turn_gate_t *gate; /* NULL: always open */
    TaskHandle_t feeder;
    int feed_frames;
    uint64_t samples;
    bool started;
    atomic_bool stopping;
    atomic_bool feeding;
    atomic_bool feed_failed;
} voice_capture_t;

/* What the feeding did, over a session or since it last said so. */
typedef struct {
    int64_t from_us;
    int64_t us;           /* in the front end: its cost */
    int64_t echo_us;      /* ... of which the chunks the agent's voice sounded in */
    int64_t longest_us;
    uint32_t chunks;
    uint32_t echo_chunks; /* chunks the agent's voice sounded in: silenced, or cancelled */
    uint32_t yields;      /* the pace's count when the count began */
    uint32_t dropped;     /* chunks the reader left no room for */
} feed_count_t;

static atomic_int s_level_centi_dbfs = SILENCE_CENTI_DBFS;
static atomic_bool s_duplex;       /* a source is started with the microphone left open */
/* The microphone failed its session (a start that could not be done, a feeding that ended by
 * itself): not read yet. */
static atomic_bool s_failed;

static void count_chunk(feed_count_t *count, int64_t took_us, bool echo, bool dropped)
{
    count->us += took_us;
    count->longest_us = took_us > count->longest_us ? took_us : count->longest_us;
    count->chunks++;
    if (echo) {
        count->echo_us += took_us;
        count->echo_chunks++;
    }
    count->dropped += dropped ? 1u : 0u;
}

static int each_us(int64_t us, uint32_t chunks)
{
    return chunks > 0 ? (int)(us / chunks) : 0;
}

static void feeder(void *arg)
{
    voice_capture_t *src = arg;
    const size_t bytes = (size_t)src->feed_frames * (size_t)src->format.places * sizeof(int16_t);
    const size_t out_bytes = (size_t)src->feed_frames * sizeof(int16_t);
    int16_t *chunk = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM);
    int16_t *out = heap_caps_malloc(out_bytes, MALLOC_CAP_SPIRAM);
    if (chunk == NULL || out == NULL) {
        ESP_LOGE(TAG, "the feeding has no room for a chunk: it ends");
        atomic_store(&src->feed_failed, true);
        atomic_store(&s_failed, true);
    }
    feed_pace_t pace;
    feed_pace_init(&pace);
    feed_count_t whole = {.from_us = esp_timer_get_time()};
#if VOICE_FULL_DUPLEX_TRIAL
    feed_count_t since = whole;
#endif
    while (chunk != NULL && out != NULL && !atomic_load(&src->stopping)) {
        const int64_t asked_us = esp_timer_get_time();
        if (esp_codec_dev_read(src->audio.record, chunk, bytes) != ESP_CODEC_DEV_OK) {
            /* The record device gave nothing, a second waited (a port without its clock,
             * 2026-12-23): the session hears nobody from here, and whoever holds it is told
             * (voice_capture_failed), where it once stayed open and deaf. */
            ESP_LOGE(TAG, "the record device gave nothing: the feeding ends");
            atomic_store(&src->feed_failed, true);
            atomic_store(&s_failed, true);
            break;
        }
        /* Behind the voice, chunk after chunk: a tick for the tasks below (feed_pace.h). */
        if (feed_pace_after_read(&pace, esp_timer_get_time() - asked_us)) {
            vTaskDelay(1);
        }
        /* The agent speaking, its tail included (turn_gate.h). Half duplex: silence, so that it
         * never hears itself. The microphone left open: the chunk goes through the canceller,
         * which works then and only then (front_end.h). Silence too for the first chunks, the
         * codec's own start (feed_pace.h). */
        const bool echo = src->gate != NULL &&
                          !turn_gate_mic_open(src->gate, (uint32_t)(esp_timer_get_time() / 1000));
        if (feed_pace_settling(whole.chunks, src->feed_frames) || (echo && !src->duplex)) {
            memset(chunk, 0, bytes);
        }
        const int64_t fed_from_us = esp_timer_get_time();
        voice_front_end_process(src->front_end, chunk, echo, out);
        const int64_t took_us = esp_timer_get_time() - fed_from_us;
        /* A reader that is behind loses this chunk: the feeding keeps its pace. */
        const bool dropped = xRingbufferSend(src->ready, out, out_bytes, 0) != pdTRUE;
        count_chunk(&whole, took_us, echo, dropped);
#if VOICE_FULL_DUPLEX_TRIAL
        /* A trial's session may be short: where the feeding stands, every few seconds. */
        count_chunk(&since, took_us, echo, dropped);
        if (esp_timer_get_time() - since.from_us >= (int64_t)VOICE_TRIAL_REPORT_EVERY_MS * 1000) {
            const uint32_t quiet = since.chunks - since.echo_chunks;
            ESP_LOGI(TAG,
                     "microphone, the last %d ms: %u chunks fed, %d us each on average, %d at "
                     "most; %u ticks yielded behind it, %u chunks the reader had no room for; "
                     "%u under the agent's voice (%d us each), %u outside it (%d us each)",
                     (int)((esp_timer_get_time() - since.from_us) / 1000), (unsigned)since.chunks,
                     each_us(since.us, since.chunks), (int)since.longest_us,
                     (unsigned)(pace.yields - since.yields), (unsigned)since.dropped,
                     (unsigned)since.echo_chunks, each_us(since.echo_us, since.echo_chunks),
                     (unsigned)quiet, each_us(since.us - since.echo_us, quiet));
            since = (feed_count_t){.from_us = esp_timer_get_time(), .yields = pace.yields};
        }
#endif
    }
    /* The share of the voice's own time the feeding took: under 100 %, it keeps up. */
    const int64_t chunk_us = (int64_t)src->feed_frames * 1000000 / AUDIO_SAMPLE_RATE_HZ;
    const int average_us = each_us(whole.us, whole.chunks);
    ESP_LOGI(TAG,
             "microphone: %u chunks of %d us fed (%u %s while the agent spoke), %d us each "
             "on average (%d %% of the voice's time), %d us at most; %u ticks yielded behind it, "
             "%u chunks the reader had no room for",
             (unsigned)whole.chunks, (int)chunk_us, (unsigned)whole.echo_chunks,
             src->duplex ? "sent through the canceller" : "silenced", average_us,
             chunk_us > 0 ? (int)((int64_t)average_us * 100 / chunk_us) : 0,
             (int)whole.longest_us, (unsigned)pace.yields, (unsigned)whole.dropped);
    heap_caps_free(chunk);
    heap_caps_free(out);
    atomic_store(&src->feeding, false);
    /* Until undo_start deletes it: a task made WithCaps that deletes itself needs the memory of
     * one more, and restarts the device where there is none left. */
    for (;;) {
        vTaskSuspend(NULL);
    }
}

static void note_level(const int16_t *pcm, size_t samples)
{
    atomic_store(&s_level_centi_dbfs, (int)lrint(pcm_level_dbfs(pcm, samples) * 100.0));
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

/* Everything a start made, undone in the task that asks: no step of it takes memory. */
static void undo_start(voice_capture_t *src)
{
    if (src->feeder != NULL) {
        vTaskDeleteWithCaps(src->feeder);
        src->feeder = NULL;
    }
    voice_front_end_undo(src->front_end);
    src->front_end = NULL;
    if (src->ready != NULL) {
        vRingbufferDeleteWithCaps(src->ready);
        src->ready = NULL;
    }
    board_audio_close(src->audio.record);
}

/* Whether frames of `format` leave the microphone open while the agent speaks: the build's
 * choice, where the frames carry the speaker's own signal. */
static bool keeps_open(const record_format_t *format)
{
    return VOICE_FULL_DUPLEX_TRIAL != 0 && format->reference;
}

/* A start that could not be done is said to whoever holds the session (voice_capture.h): the
 * capture's own caller, the SDK's pipeline, goes on without a microphone. */
static esp_capture_err_t start_failed(esp_capture_err_t why)
{
    atomic_store(&s_failed, true);
    return why;
}

static esp_capture_err_t source_start(esp_capture_audio_src_if_t *h)
{
    voice_capture_t *src = (voice_capture_t *)h;
    if (src->started) {
        /* The pipeline starts its source once a session: the last one's stop could not wait for
         * its feeding to end (source_stop). Ended since, its work is undone now; still running,
         * nothing may be made again over what it uses. */
        if (atomic_load(&src->feeding)) {
            ESP_LOGE(TAG, "not started: the last session's feeding never ended");
            return start_failed(ESP_CAPTURE_ERR_NOT_SUPPORTED);
        }
        ESP_LOGW(TAG, "the last session's feeding ended after its stop: undone now");
        undo_start(src);
        src->started = false;
    }
    /* The board's frames, and whether this session leaves the microphone open: the trial's
     * build, on a board that gives the speaker's own signal beside its microphones. */
    board_audio_record_format(&src->format);
    src->duplex = keeps_open(&src->format);
    esp_codec_dev_sample_info_t format = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = (uint8_t)src->format.channels,
        .bits_per_sample = (uint8_t)src->format.bits,
    };
    if (board_audio_open(src->audio.record, &format) != ESP_CODEC_DEV_OK) {
        ESP_LOGE(TAG, "record device not opened");
        return start_failed(ESP_CAPTURE_ERR_NOT_SUPPORTED);
    }
    ESP_LOGI(TAG, "microphone: frames %s, %s", src->format.layout,
             src->duplex ? "left open, the agent's voice taken out of it while it sounds"
                         : "half duplex");
    /* On the 1.8 the driver set its 30 dB as the codec started: loud voices would clip at it. */
    const esp_err_t preamp = board_audio_mic_opened();
    if (preamp != ESP_OK) {
        ESP_LOGW(TAG, "microphone gain left at the driver's: %s", esp_err_to_name(preamp));
    }
    src->front_end = voice_front_end_make(
        src->duplex ? VOICE_FRONT_END_CANCELLED : VOICE_FRONT_END_SHAPED, &src->format);
    if (src->front_end == NULL) {
        ESP_LOGE(TAG, "front end not made");
        undo_start(src);
        return start_failed(ESP_CAPTURE_ERR_NO_MEM);
    }
    src->feed_frames = voice_front_end_frames(src->front_end);
    /* Whole chunks, and at least two of them. */
    const size_t chunk_bytes = (size_t)src->feed_frames * sizeof(int16_t);
    size_t ready_bytes =
        (size_t)AUDIO_SAMPLE_RATE_HZ / 1000 * VOICE_READY_MS * sizeof(int16_t) / chunk_bytes *
        chunk_bytes;
    ready_bytes = ready_bytes < 2 * chunk_bytes ? 2 * chunk_bytes : ready_bytes;
    src->ready = xRingbufferCreateWithCaps(ready_bytes, RINGBUF_TYPE_BYTEBUF, MALLOC_CAP_SPIRAM);
    src->samples = 0;
    atomic_store(&src->stopping, false);
    atomic_store(&src->feed_failed, false);
    atomic_store(&src->feeding, true);
    /* Before the feeding exists: what it says of itself from here on is this session's. */
    atomic_store(&s_failed, false);
    /* With the canceller the feeding runs beside the eyes, below them; without it, where the
     * half duplex has always run (constants.h). */
    const UBaseType_t priority = src->duplex ? VOICE_FEED_OPEN_PRIORITY : VOICE_FEED_PRIORITY;
    const BaseType_t core = src->duplex ? VOICE_FEED_OPEN_CORE : VOICE_FEED_CORE;
    if (src->ready == NULL ||
        xTaskCreatePinnedToCoreWithCaps(feeder, "voice_feed", VOICE_FEED_STACK_BYTES, src,
                                        priority, &src->feeder, core,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        ESP_LOGE(TAG, "feeding not started");
        atomic_store(&src->feeding, false);
        undo_start(src);
        return start_failed(ESP_CAPTURE_ERR_NO_MEM);
    }
    src->started = true;
    atomic_store(&s_duplex, src->duplex);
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
        size_t got = 0;
        uint8_t *piece = xRingbufferReceiveUpTo(src->ready, &got,
                                                pdMS_TO_TICKS(VOICE_FETCH_WAIT_MS), needed);
        if (piece == NULL) {
            if (!atomic_load(&src->feeding) || atomic_load(&src->feed_failed)) {
                return ESP_CAPTURE_ERR_INTERNAL;
            }
            continue; /* nothing yet: the feeding is checked again */
        }
        memcpy(out, piece, got);
        vRingbufferReturnItem(src->ready, piece);
        out += got;
        needed -= got;
    }
    note_level((const int16_t *)(const void *)frame->data, (size_t)frame->size / sizeof(int16_t));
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
    /* The feeding waits for nothing but the codec's next chunk: it ends within one. */
    for (int waited = 0; atomic_load(&src->feeding) && waited < VOICE_STOP_WAIT_MS;
         waited += STOP_POLL_MS) {
        vTaskDelay(pdMS_TO_TICKS(STOP_POLL_MS));
    }
    if (atomic_load(&src->feeding)) {
        /* Never undo what a running task still uses: kept, and said. */
        ESP_LOGE(TAG, "the feeding did not end; the front end is kept");
        return ESP_CAPTURE_ERR_INTERNAL;
    }
    undo_start(src);
    src->started = false;
    atomic_store(&s_duplex, false);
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

bool voice_capture_keeps_open(void)
{
    record_format_t format;
    board_audio_record_format(&format);
    return keeps_open(&format);
}

bool voice_capture_full_duplex(void)
{
    return atomic_load(&s_duplex);
}

bool voice_capture_failed(void)
{
    return atomic_exchange(&s_failed, false);
}
