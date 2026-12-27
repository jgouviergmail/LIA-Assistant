/*
 * livekit_trial - what the voice's encoder costs on this device, setting by setting (full duplex
 * study, 2026-12-22: the owner's third way to make room, after the trial of a session whose
 * microphone stays open ended on the task watchdog, the encoder holding its core). Silent and
 * free: no codec is opened, nothing plays, nothing leaves the device. The face lives meanwhile.
 *
 * A session's encoder is Opus as the SDK's pipeline makes it (esp_gmf_audio_enc: the library's
 * defaults, complexity 0, 20 ms frames, the voice application). Each setting below is opened in
 * turn and encodes, one frame after the other, three sounds of a few seconds: a voice (the
 * bench's own, as the person's comes out of the front end), a faint noise (what a canceller
 * leaves of the room, raised by the automatic gain) and silence (the gate's, in half duplex).
 * Measured around each frame: the time elapsed. On core 0, free at 95 % with no session, that
 * time is the processor's own (a task cannot read its own run time around a call, seen
 * 2026-12-22); its middle value is kept beside the mean, so that a frame the radio or the
 * sensing cut into does not count. A setting's cost is that time against the frame's length:
 * the share of a core it takes at its real pace.
 *
 * Two passes, the same settings: on a stack in PSRAM, where the companion places the encoder's
 * thread in a session (voice_media.c, stack_in_ext: internal memory is the scarce one), then on
 * a stack in internal memory. The encoder keeps its working arrays on its stack: what the place
 * of that stack costs is read off the two. Each pass says how much of its stack was used.
 */
#include <string.h>

#include "constants.h"
#include "encoder/esp_audio_enc.h"
#include "encoder/impl/esp_opus_enc.h"
#include "esp_audio_enc_default.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "livekit_trial/livekit_trial.h"
#include "livekit_trial/voice_like.h"

static const char *TAG = "e3_opus";

#define START_AFTER_MS 25000
#define SOUND_SECONDS 6
#define LOOP_SAMPLES (4 * AUDIO_SAMPLE_RATE_HZ) /* four seconds of each sound, in a loop */
#define SETTLE_FRAMES 5                         /* an encoder's first frames, left out */
#define FRAMES_MAX 320                          /* six seconds of the shortest frames measured */
#define VOICE_PEAK 23197                        /* 3 dB under full scale, as the bench's voice */
#define VOICE_SEED 20261222u
#define NOISE_PEAK 400 /* some -43 dBFS: a room's noise through the automatic gain */
#define TASK_STACK (40 * 1024) /* the encoder's own thread is given as much by the SDK */
#define INTERNAL_STACK_MARGIN 3072u /* over what the first pass used of its stack */
#define INTERNAL_LEFT_FREE 4096u    /* of the largest piece of internal memory, kept free */
#define TASK_PRIORITY 4
#define CONSOLE_DRAIN_MS 300

typedef struct {
    const char *name;
    int rate;
    int bitrate;
    esp_opus_enc_application_t application;
    esp_opus_enc_frame_duration_t frame;
    int frame_ms;
    int complexity;
    bool dtx;
    bool vbr;
} opus_case_t;

#define VOIP ESP_OPUS_ENC_APPLICATION_VOIP
#define MS20 ESP_OPUS_ENC_FRAME_DURATION_20_MS

/* The first is what the load probe measured on 2026-12-18 (44-48 % of a core on a voice); the
 * second what the library's defaults give with the bitrate left to them. */
static const opus_case_t k_cases[] = {
    {"voice 32 kbit/s, 20 ms (the load probe's)", 16000, 32000, VOIP, MS20, 20, 0, false, false},
    {"voice 90 kbit/s, 20 ms (the library's default)", 16000, 90000, VOIP, MS20, 20, 0, false,
     false},
    {"voice 64 kbit/s, 20 ms", 16000, 64000, VOIP, MS20, 20, 0, false, false},
    {"voice 24 kbit/s, 20 ms", 16000, 24000, VOIP, MS20, 20, 0, false, false},
    {"voice 16 kbit/s, 20 ms", 16000, 16000, VOIP, MS20, 20, 0, false, false},
    {"voice 12 kbit/s, 20 ms", 16000, 12000, VOIP, MS20, 20, 0, false, false},
    {"voice 24 kbit/s, 40 ms", 16000, 24000, VOIP, ESP_OPUS_ENC_FRAME_DURATION_40_MS, 40, 0,
     false, false},
    {"voice 24 kbit/s, 60 ms", 16000, 24000, VOIP, ESP_OPUS_ENC_FRAME_DURATION_60_MS, 60, 0,
     false, false},
    {"voice 24 kbit/s, 20 ms, variable rate", 16000, 24000, VOIP, MS20, 20, 0, false, true},
    {"voice 24 kbit/s, 20 ms, silence not sent", 16000, 24000, VOIP, MS20, 20, 0, true, false},
    {"voice 24 kbit/s, 20 ms, complexity 3", 16000, 24000, VOIP, MS20, 20, 3, false, false},
    {"audio 32 kbit/s, 20 ms", 16000, 32000, ESP_OPUS_ENC_APPLICATION_AUDIO, MS20, 20, 0, false,
     false},
    {"low delay 32 kbit/s, 20 ms", 16000, 32000, ESP_OPUS_ENC_APPLICATION_LOWDELAY, MS20, 20, 0,
     false, false},
    {"low delay 24 kbit/s, 20 ms", 16000, 24000, ESP_OPUS_ENC_APPLICATION_LOWDELAY, MS20, 20, 0,
     false, false},
    {"voice 16 kbit/s, 20 ms, 8 kHz", 8000, 16000, VOIP, MS20, 20, 0, false, false},
    {"voice 12 kbit/s, 20 ms, 8 kHz", 8000, 12000, VOIP, MS20, 20, 0, false, false},
};

typedef enum { SOUND_VOICE = 0, SOUND_NOISE, SOUND_SILENCE, SOUNDS } sound_t;

static const char *const k_sound_names[SOUNDS] = {"a voice", "a faint noise", "silence"};

/* The three sounds at the voice's rate, and at half of it (every other sample of a pair's mean). */
static int16_t *s_sounds[SOUNDS];
static int16_t *s_sounds_half[SOUNDS];
static uint16_t *s_took_us; /* each measured frame's time, to find the middle one */

static uint32_t next_random(uint32_t *state)
{
    uint32_t x = *state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *state = x;
    return x;
}

static bool make_sounds(void)
{
    for (int s = 0; s < SOUNDS; s++) {
        s_sounds[s] = heap_caps_calloc(LOOP_SAMPLES, sizeof(int16_t), MALLOC_CAP_SPIRAM);
        s_sounds_half[s] = heap_caps_calloc(LOOP_SAMPLES / 2, sizeof(int16_t), MALLOC_CAP_SPIRAM);
        if (s_sounds[s] == NULL || s_sounds_half[s] == NULL) {
            return false;
        }
    }
    s_took_us = heap_caps_malloc(FRAMES_MAX * sizeof(uint16_t), MALLOC_CAP_SPIRAM);
    if (s_took_us == NULL) {
        return false;
    }
    voice_like_make(s_sounds[SOUND_VOICE], LOOP_SAMPLES, VOICE_SEED, VOICE_PEAK);
    uint32_t state = 0x2026E3E3u;
    for (int i = 0; i < LOOP_SAMPLES; i++) {
        s_sounds[SOUND_NOISE][i] =
            (int16_t)((int32_t)(next_random(&state) % (2u * NOISE_PEAK + 1u)) - NOISE_PEAK);
    }
    for (int s = 0; s < SOUNDS; s++) {
        for (int i = 0; i < LOOP_SAMPLES / 2; i++) {
            s_sounds_half[s][i] =
                (int16_t)(((int32_t)s_sounds[s][2 * i] + (int32_t)s_sounds[s][2 * i + 1]) / 2);
        }
    }
    return true;
}

/* The middle value of the `count` first times: they are sorted in place. */
static int middle_us(int count)
{
    for (int i = 1; i < count; i++) {
        const uint16_t value = s_took_us[i];
        int at = i;
        for (; at > 0 && s_took_us[at - 1] > value; at--) {
            s_took_us[at] = s_took_us[at - 1];
        }
        s_took_us[at] = value;
    }
    return count > 0 ? s_took_us[count / 2] : 0;
}

/* One setting on one sound: the frames' mean and middle times, and the packets' mean size.
 * False when the frames could not be encoded. */
static bool encode_sound(esp_audio_enc_handle_t encoder, const opus_case_t *setting, sound_t sound,
                         int in_bytes, uint8_t *packet, int room, int *mean_us, int *mid_us,
                         int *packet_bytes)
{
    const int16_t *pcm = setting->rate == AUDIO_SAMPLE_RATE_HZ ? s_sounds[sound]
                                                                 : s_sounds_half[sound];
    const int loop = setting->rate == AUDIO_SAMPLE_RATE_HZ ? LOOP_SAMPLES : LOOP_SAMPLES / 2;
    const int frame_samples = in_bytes / (int)sizeof(int16_t);
    int frames = SOUND_SECONDS * 1000 / setting->frame_ms;
    frames = frames > FRAMES_MAX ? FRAMES_MAX : frames;
    int64_t total_us = 0;
    int64_t bytes = 0;
    int counted = 0;
    int at = 0;
    for (int f = 0; f < frames; f++) {
        if (at + frame_samples > loop) {
            at = 0; /* a frame is never read across the loop's end */
        }
        esp_audio_enc_in_frame_t in = {.buffer = (uint8_t *)&pcm[at], .len = (uint32_t)in_bytes};
        esp_audio_enc_out_frame_t out = {.buffer = packet, .len = (uint32_t)room};
        at += frame_samples;
        const int64_t from_us = esp_timer_get_time();
        const esp_audio_err_t err = esp_audio_enc_process(encoder, &in, &out);
        const int64_t took_us = esp_timer_get_time() - from_us;
        if (err != ESP_AUDIO_ERR_OK) {
            return false;
        }
        if (f >= SETTLE_FRAMES) {
            total_us += took_us;
            bytes += out.encoded_bytes;
            s_took_us[counted++] = took_us > UINT16_MAX ? UINT16_MAX : (uint16_t)took_us;
        }
        if (f % 16 == 15) {
            vTaskDelay(1); /* the tasks below, and the watchdog's own */
        }
    }
    *mean_us = counted > 0 ? (int)(total_us / counted) : 0;
    *packet_bytes = counted > 0 ? (int)(bytes / counted) : 0;
    *mid_us = middle_us(counted);
    return counted > 0;
}

static void measure(const opus_case_t *setting)
{
    esp_opus_enc_config_t opus = ESP_OPUS_ENC_CONFIG_DEFAULT();
    opus.sample_rate = setting->rate;
    opus.channel = 1;
    opus.bitrate = setting->bitrate;
    opus.application_mode = setting->application;
    opus.frame_duration = setting->frame;
    opus.complexity = setting->complexity;
    opus.enable_dtx = setting->dtx;
    opus.enable_vbr = setting->vbr;
    esp_audio_enc_config_t config = {.type = ESP_AUDIO_TYPE_OPUS, .cfg = &opus,
                                     .cfg_sz = sizeof(opus)};
    const size_t internal_before = heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    const size_t psram_before = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    esp_audio_enc_handle_t encoder = NULL;
    if (esp_audio_enc_open(&config, &encoder) != ESP_AUDIO_ERR_OK || encoder == NULL) {
        ESP_LOGW(TAG, "%s: the encoder refuses it", setting->name);
        return;
    }
    const int internal_held = (int)internal_before - (int)heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    const int psram_held = (int)psram_before - (int)heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    int in_bytes = 0;
    int room = 0;
    uint8_t *packet = NULL;
    if (esp_audio_enc_get_frame_size(encoder, &in_bytes, &room) == ESP_AUDIO_ERR_OK &&
        in_bytes > 0 && room > 0) {
        packet = heap_caps_malloc((size_t)room, MALLOC_CAP_SPIRAM);
    }
    const int expected = setting->rate * setting->frame_ms / 1000 * (int)sizeof(int16_t);
    if (packet == NULL || in_bytes != expected) {
        ESP_LOGW(TAG, "%s: frames of %d bytes where %d were expected, or no room", setting->name,
                 in_bytes, expected);
    } else {
        for (int s = 0; s < SOUNDS; s++) {
            int mean_us = 0;
            int mid_us = 0;
            int packet_bytes = 0;
            if (!encode_sound(encoder, setting, (sound_t)s, in_bytes, packet, room, &mean_us,
                              &mid_us, &packet_bytes)) {
                ESP_LOGW(TAG, "%s, %s: not encoded", setting->name, k_sound_names[s]);
                continue;
            }
            const int frame_us = setting->frame_ms * 1000;
            ESP_LOGI(TAG,
                     "%s, %s: %d us a frame at the middle (%d on average) = %d.%d %% of a core; "
                     "packets of %d bytes (%d bit/s)",
                     setting->name, k_sound_names[s], mid_us, mean_us, mid_us * 100 / frame_us,
                     (mid_us * 1000 / frame_us) % 10, packet_bytes,
                     packet_bytes * 8 * 1000 / setting->frame_ms);
            vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
        }
        ESP_LOGI(TAG, "%s: holds %d B internal, %d B of PSRAM", setting->name, internal_held,
                 psram_held);
    }
    heap_caps_free(packet);
    esp_audio_enc_close(encoder);
    vTaskDelay(pdMS_TO_TICKS(CONSOLE_DRAIN_MS));
}

typedef struct {
    bool internal_stack;
    uint32_t stack_bytes;
    uint32_t unused_bytes; /* said by the pass as it ends */
    SemaphoreHandle_t done;
} pass_t;

static void pass_task(void *arg)
{
    pass_t *pass = arg;
    const char *where = pass->internal_stack ? "internal memory" : "PSRAM";
    ESP_LOGI(TAG, "pass: the encoder's stack in %s, %u bytes", where,
             (unsigned)pass->stack_bytes);
    for (size_t c = 0; c < sizeof k_cases / sizeof k_cases[0]; c++) {
        measure(&k_cases[c]);
    }
    pass->unused_bytes = (uint32_t)uxTaskGetStackHighWaterMark(NULL);
    ESP_LOGI(TAG, "pass over (stack in %s): %u bytes of %u never used", where,
             (unsigned)pass->unused_bytes, (unsigned)pass->stack_bytes);
    xSemaphoreGive(pass->done);
    vTaskDeleteWithCaps(NULL);
}

/* One pass, waited for; false when its task could not be made. */
static bool run_pass(pass_t *pass)
{
    if (xTaskCreatePinnedToCoreWithCaps(pass_task, "e3_opus", pass->stack_bytes, pass,
                                        TASK_PRIORITY, NULL, 0,
                                        pass->internal_stack ? MALLOC_CAP_INTERNAL
                                                             : MALLOC_CAP_SPIRAM) != pdPASS) {
        return false;
    }
    xSemaphoreTake(pass->done, portMAX_DELAY);
    return true;
}

static void probe(void *arg)
{
    (void)arg;
    vTaskDelay(pdMS_TO_TICKS(START_AFTER_MS));
    SemaphoreHandle_t done = xSemaphoreCreateBinary();
    if (done == NULL || !make_sounds()) {
        ESP_LOGE(TAG, "not started: no room for the sounds");
        vTaskDeleteWithCaps(NULL);
        return;
    }
    esp_audio_enc_register_default();
    ESP_LOGI(TAG, "the voice's encoder, setting by setting, %d s of each sound, on core 0; silent",
             SOUND_SECONDS);
    pass_t external = {.internal_stack = false, .stack_bytes = TASK_STACK, .done = done};
    if (!run_pass(&external)) {
        ESP_LOGE(TAG, "the pass on a stack in PSRAM was not started");
    } else {
        /* The second pass on what the first one used of its stack, and a margin: internal
         * memory has no 40 KB in one piece at rest. */
        const uint32_t used = TASK_STACK - external.unused_bytes;
        pass_t internal = {.internal_stack = true,
                           .stack_bytes = (used + INTERNAL_STACK_MARGIN + 1023u) & ~1023u,
                           .done = done};
        const size_t largest = heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL);
        if (internal.stack_bytes + INTERNAL_LEFT_FREE > largest) {
            ESP_LOGW(TAG, "no pass on a stack in internal memory: %u bytes wanted, %u in one piece",
                     (unsigned)internal.stack_bytes, (unsigned)largest);
        } else if (!run_pass(&internal)) {
            ESP_LOGE(TAG, "the pass on a stack in internal memory was not started");
        }
    }
    ESP_LOGI(TAG, "done");
    vTaskDeleteWithCaps(NULL);
}

void livekit_trial_opus_cost_probe(void)
{
    if (xTaskCreatePinnedToCoreWithCaps(probe, "e3_probe", 8192, NULL, TASK_PRIORITY, NULL, 0,
                                        MALLOC_CAP_SPIRAM) != pdPASS) {
        ESP_LOGW(TAG, "encoder cost probe not started");
    }
}
