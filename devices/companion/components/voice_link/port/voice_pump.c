/* voice_link - the microphone of a WebSocket wire (see voice_pump.h). */
#include "voice_pump.h"

#include <stdatomic.h>
#include <string.h>

#include "constants.h"
#include "esp_ae_rate_cvt.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

static const char *TAG = "voice_pump";

_Static_assert(VOICE_PUMP_CORE != DISPLAY_RENDER_TASK_CORE ||
                   VOICE_PUMP_PRIORITY < DISPLAY_RENDER_TASK_PRIORITY,
               "beside the display, the microphone's sending runs below it");

/** The front end's rate: what the source gives. */
#define SOURCE_RATE AUDIO_SAMPLE_RATE_HZ
#define SOURCE_SAMPLES (SOURCE_RATE * VOICE_PUMP_CHUNK_MS / 1000)
/** The highest wire rate converted to (Realtime: 24 kHz), and the room for a chunk converted to
 *  it: twice the largest, for the converter announces more than it produces (measured
 *  2026-12-17: 448 samples for the 320 a 20 ms block at 24 kHz gives at 16 kHz). It is offered
 *  exactly what it announces for the pump's one chunk size, the use it was proven sound in. */
#define WIRE_RATE_MAX 48000
#define OUT_SAMPLES_MAX (2 * WIRE_RATE_MAX * VOICE_PUMP_CHUNK_MS / 1000)

static struct {
    esp_capture_audio_src_if_t *source;
    TaskHandle_t task;
    SemaphoreHandle_t stopped; /* given by the task once the source is stopped */
    atomic_bool running;       /* from voice_pump_start to the source stopped */
    atomic_bool stop_asked;
    uint32_t rate;
    voice_pump_chunk_t chunk;
    void *ctx;
    int16_t *in;
    int16_t *out;
    bool made;
} s_pump;

/* One session's microphone: started, read chunk after chunk, stopped, all on this task. */
static void pump(void)
{
    esp_capture_audio_src_if_t *src = s_pump.source;
    esp_ae_rate_cvt_handle_t cvt = NULL;
    uint32_t announced = 0; /* the room the converter announces for one chunk */
    if (s_pump.rate != SOURCE_RATE) {
        esp_ae_rate_cvt_cfg_t cfg = {
            .src_rate = SOURCE_RATE,
            .dest_rate = s_pump.rate,
            .channel = 1,
            .bits_per_sample = 16,
            .complexity = 2,
            .perf_type = ESP_AE_RATE_CVT_PERF_TYPE_SPEED,
        };
        if (esp_ae_rate_cvt_open(&cfg, &cvt) != ESP_AE_ERR_OK ||
            esp_ae_rate_cvt_get_max_out_sample_num(cvt, SOURCE_SAMPLES, &announced) !=
                ESP_AE_ERR_OK ||
            announced == 0 || announced > OUT_SAMPLES_MAX) {
            ESP_LOGE(TAG, "no converter to %u Hz: the microphone stays shut", (unsigned)s_pump.rate);
            if (cvt != NULL) {
                esp_ae_rate_cvt_close(cvt);
            }
            return;
        }
    }
    esp_capture_audio_info_t asked = {
        .format_id = ESP_CAPTURE_FMT_ID_PCM,
        .sample_rate = SOURCE_RATE,
        .channel = 1,
        .bits_per_sample = 16,
    };
    esp_capture_audio_info_t given = asked;
    if (src->negotiate_caps(src, &asked, &given) != ESP_CAPTURE_ERR_OK ||
        src->start(src) != ESP_CAPTURE_ERR_OK) {
        ESP_LOGE(TAG, "the microphone did not start");
        if (cvt != NULL) {
            esp_ae_rate_cvt_close(cvt);
        }
        return;
    }
    uint32_t chunks = 0;
    while (!atomic_load(&s_pump.stop_asked)) {
        esp_capture_stream_frame_t frame = {
            .stream_type = ESP_CAPTURE_STREAM_TYPE_AUDIO,
            .data = (uint8_t *)s_pump.in,
            .size = SOURCE_SAMPLES * (int)sizeof(int16_t),
        };
        if (src->read_frame(src, &frame) != ESP_CAPTURE_ERR_OK) {
            ESP_LOGW(TAG, "the microphone failed after %u chunks", (unsigned)chunks);
            break;
        }
        chunks++;
        if (cvt == NULL) {
            s_pump.chunk((const uint8_t *)s_pump.in, (size_t)frame.size, s_pump.ctx);
            continue;
        }
        uint32_t converted = announced;
        if (esp_ae_rate_cvt_process(cvt, s_pump.in, SOURCE_SAMPLES, s_pump.out, &converted) ==
                ESP_AE_ERR_OK &&
            converted <= announced) {
            s_pump.chunk((const uint8_t *)s_pump.out, converted * sizeof(int16_t), s_pump.ctx);
        }
    }
    src->stop(src);
    if (cvt != NULL) {
        esp_ae_rate_cvt_close(cvt);
    }
    ESP_LOGI(TAG, "microphone stopped after %u chunks at %u Hz", (unsigned)chunks,
             (unsigned)s_pump.rate);
}

static void pump_task(void *arg)
{
    (void)arg;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        pump();
        atomic_store(&s_pump.running, false);
        xSemaphoreGive(s_pump.stopped);
    }
}

esp_err_t voice_pump_init(esp_capture_audio_src_if_t *source)
{
    if (s_pump.made || source == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    s_pump.source = source;
    s_pump.stopped = xSemaphoreCreateBinary();
    s_pump.in = heap_caps_malloc(SOURCE_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    s_pump.out = heap_caps_malloc(OUT_SAMPLES_MAX * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    if (s_pump.stopped == NULL || s_pump.in == NULL || s_pump.out == NULL) {
        return ESP_ERR_NO_MEM;
    }
    if (xTaskCreatePinnedToCoreWithCaps(pump_task, "voice_pump", VOICE_PUMP_STACK_BYTES, NULL,
                                        VOICE_PUMP_PRIORITY, &s_pump.task, VOICE_PUMP_CORE,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    s_pump.made = true;
    return ESP_OK;
}

bool voice_pump_start(uint32_t rate, voice_pump_chunk_t chunk, void *ctx)
{
    if (!s_pump.made || chunk == NULL || rate == 0 || rate > WIRE_RATE_MAX) {
        return false;
    }
    voice_pump_stop(); /* a session before whose end was not waited out: its end, first */
    bool idle = false;
    if (!atomic_compare_exchange_strong(&s_pump.running, &idle, true)) {
        return false;
    }
    xSemaphoreTake(s_pump.stopped, 0); /* a stop's answer left over */
    s_pump.rate = rate;
    s_pump.chunk = chunk;
    s_pump.ctx = ctx;
    atomic_store(&s_pump.stop_asked, false);
    xTaskNotifyGive(s_pump.task);
    return true;
}

bool voice_pump_running(void)
{
    return atomic_load(&s_pump.running);
}

void voice_pump_stop(void)
{
    if (!atomic_load(&s_pump.running)) {
        return;
    }
    atomic_store(&s_pump.stop_asked, true);
    if (xSemaphoreTake(s_pump.stopped, pdMS_TO_TICKS(VOICE_PUMP_STOP_WAIT_MS)) != pdTRUE) {
        ESP_LOGW(TAG, "the microphone did not stop within %d ms", VOICE_PUMP_STOP_WAIT_MS);
    }
}
