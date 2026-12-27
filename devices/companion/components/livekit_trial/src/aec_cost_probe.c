/*
 * livekit_trial - what cancelling the echo costs on this device (full duplex study, 2026-12-22,
 * step E0). Silent and free: no codec is opened, nothing plays, nothing leaves the device. The
 * face lives meanwhile, as in use.
 *
 * Each mode of the echo canceller the firmware links (ESP-SR 2.1.5: recognition low cost and high
 * performance, communication low cost and high performance) is made, then fed at its real pace for
 * PHASE_MS with a synthetic echo: a noise as the speaker's reference, and as the microphone that
 * same noise later and fainter under a little noise of its own. Measured: the time elapsed around
 * a frame, the frames that took longer than their period, and the memory the mode holds. Run on
 * each core in turn, at the microphone feeding's priority: on the drawing's core the face comes
 * first, as it would in a session. Each phase ends with the census of each core (cpu_census_log):
 * the mode's share of a core is read THERE, as its task's share. A task cannot read its own
 * processor time around a call: its run-time counter only moves when it is switched out (seen
 * 2026-12-22: a figure that did not agree with the census). Where nothing else runs (core 0,
 * free at 96 %), the time elapsed is the processor's own.
 */
#include <string.h>

#include "constants.h"
#include "esp_aec.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "livekit_trial/livekit_trial.h"
#include "sys/cpu_census_log.h"

static const char *TAG = "e0_aec";

#define START_AFTER_MS 25000
#define PHASE_MS 12000
#define SETTLE_FRAMES 8 /* the filter's first frames, left out as in the vendor's own figures */
#define FILTER_LENGTH 4
#define LOOP_SAMPLES AUDIO_SAMPLE_RATE_HZ /* one second of each signal, played in a loop */
#define ECHO_DELAY_SAMPLES 80             /* 5 ms: the speaker to the microphone */
#define TASK_STACK (16 * 1024)
#define CONSOLE_DRAIN_MS 300

typedef struct {
    aec_mode_t mode;
    const char *name;
} aec_case_t;

static const aec_case_t k_modes[] = {
    {AEC_MODE_SR_LOW_COST, "recognition low cost"},
    {AEC_MODE_SR_HIGH_PERF, "recognition high performance"},
    {AEC_MODE_VOIP_LOW_COST, "communication low cost"},
    {AEC_MODE_VOIP_HIGH_PERF, "communication high performance"},
};

typedef struct {
    int core;
    SemaphoreHandle_t done;
} pass_t;

static int16_t *s_reference; /* LOOP_SAMPLES of what the speaker would play */
static int16_t *s_microphone; /* ... and of what the microphone would hear of it */

static uint32_t next_random(uint32_t *state)
{
    uint32_t x = *state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *state = x;
    return x;
}

/* A loud noise as the reference; the microphone hears it later, at half its level, under a faint
 * noise of its own. */
static void make_signals(void)
{
    uint32_t state = 0x2026C0DEu;
    for (int i = 0; i < LOOP_SAMPLES; i++) {
        s_reference[i] = (int16_t)((int32_t)(next_random(&state) & 0x7FFF) - 0x4000);
    }
    for (int i = 0; i < LOOP_SAMPLES; i++) {
        const int from = (i + LOOP_SAMPLES - ECHO_DELAY_SAMPLES) % LOOP_SAMPLES;
        const int32_t own = (int32_t)(next_random(&state) & 0xFF) - 0x80;
        s_microphone[i] = (int16_t)(s_reference[from] / 2 + own);
    }
}

static void measure(const aec_case_t *mode, int core)
{
    const size_t internal_before = heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    const size_t psram_before = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    aec_handle_t *aec = aec_create(AUDIO_SAMPLE_RATE_HZ, FILTER_LENGTH, 1, mode->mode);
    if (aec == NULL) {
        ESP_LOGE(TAG, "core %d, %s: not made", core, mode->name);
        return;
    }
    const int internal_held = (int)internal_before - (int)heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    const int psram_held = (int)psram_before - (int)heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    const int chunk = aec_get_chunksize(aec);
    const size_t bytes = (size_t)chunk * sizeof(int16_t);
    int16_t *mic = heap_caps_aligned_alloc(16, bytes, MALLOC_CAP_INTERNAL);
    int16_t *ref = heap_caps_aligned_alloc(16, bytes, MALLOC_CAP_INTERNAL);
    int16_t *out = heap_caps_aligned_alloc(16, bytes, MALLOC_CAP_INTERNAL);
    if (chunk <= 0 || mic == NULL || ref == NULL || out == NULL) {
        ESP_LOGE(TAG, "core %d, %s: no room for its frames (chunk %d)", core, mode->name, chunk);
    } else {
        const int period_us = (int)((int64_t)chunk * 1000000 / AUDIO_SAMPLE_RATE_HZ);
        const int frames = PHASE_MS * 1000 / period_us;
        int64_t wall_us = 0;
        int64_t wall_longest_us = 0;
        int counted = 0;
        int late = 0;
        int at = 0;
        TickType_t due = xTaskGetTickCount();
        for (int f = 0; f < frames; f++) {
            for (int i = 0; i < chunk; i++, at = (at + 1) % LOOP_SAMPLES) {
                mic[i] = s_microphone[at];
                ref[i] = s_reference[at];
            }
            const int64_t from_us = esp_timer_get_time();
            aec_process(aec, mic, ref, out);
            const int64_t took_us = esp_timer_get_time() - from_us;
            if (f >= SETTLE_FRAMES) {
                wall_us += took_us;
                wall_longest_us = took_us > wall_longest_us ? took_us : wall_longest_us;
                late += took_us > period_us ? 1 : 0;
                counted++;
            }
            /* The next frame at its real time: a microphone gives one every period. */
            vTaskDelayUntil(&due, pdMS_TO_TICKS(period_us / 1000));
        }
        ESP_LOGI(TAG,
                 "core %d, %s: frames of %d ms; elapsed %d us a frame on average, %d at most, "
                 "%d of %d late; holds %d B internal, %d B of PSRAM",
                 core, mode->name, period_us / 1000,
                 counted > 0 ? (int)(wall_us / counted) : 0, (int)wall_longest_us, late, counted,
                 internal_held, psram_held);
    }
    heap_caps_free(mic);
    heap_caps_free(ref);
    heap_caps_free(out);
    aec_destroy(aec);
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
    ESP_LOGI(TAG, "census after core %d, %s:", core, mode->name);
    cpu_census_log();
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
}

static void pass_task(void *arg)
{
    pass_t *pass = arg;
    for (size_t m = 0; m < sizeof k_modes / sizeof k_modes[0]; m++) {
        measure(&k_modes[m], pass->core);
    }
    xSemaphoreGive(pass->done);
    vTaskDeleteWithCaps(NULL);
}

static void probe(void *arg)
{
    (void)arg;
    vTaskDelay(pdMS_TO_TICKS(START_AFTER_MS));
    s_reference = heap_caps_malloc(LOOP_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    s_microphone = heap_caps_malloc(LOOP_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    SemaphoreHandle_t done = xSemaphoreCreateBinary();
    if (s_reference == NULL || s_microphone == NULL || done == NULL) {
        ESP_LOGE(TAG, "not started: no room for the signals");
        heap_caps_free(s_reference);
        heap_caps_free(s_microphone);
        if (done != NULL) {
            vSemaphoreDelete(done);
        }
        vTaskDeleteWithCaps(NULL);
        return;
    }
    make_signals();
    ESP_LOGI(TAG, "the echo canceller's cost, mode by mode, %d s each, filter of %d; silent",
             PHASE_MS / 1000, FILTER_LENGTH);
    ESP_LOGI(TAG, "census: the first reading");
    cpu_census_log();
    for (int core = 0; core < 2; core++) {
        pass_t pass = {.core = core, .done = done};
        /* The microphone feeding's priority; on the drawing's core, just under the drawing. */
        const UBaseType_t priority = core == DISPLAY_RENDER_TASK_CORE
                                         ? DISPLAY_RENDER_TASK_PRIORITY - 1
                                         : VOICE_FEED_PRIORITY;
        if (xTaskCreatePinnedToCoreWithCaps(pass_task, "e0_aec", TASK_STACK, &pass, priority,
                                            NULL, core, MALLOC_CAP_SPIRAM) != pdPASS) {
            ESP_LOGE(TAG, "core %d: its task not started", core);
            continue;
        }
        xSemaphoreTake(done, portMAX_DELAY);
    }
    ESP_LOGI(TAG, "done");
    vSemaphoreDelete(done);
    heap_caps_free(s_reference);
    heap_caps_free(s_microphone);
    vTaskDeleteWithCaps(NULL);
}

void livekit_trial_aec_cost_probe(void)
{
    if (xTaskCreatePinnedToCoreWithCaps(probe, "e0_probe", TASK_STACK, NULL, 4, NULL, 0,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        ESP_LOGW(TAG, "echo cost probe not started");
    }
}
