/*
 * livekit_trial - can the voice be interrupted on this board (T9)? Free: nothing leaves the
 * device.
 *
 * The microphone is staged as audio_probe.c found best: preamplifier 15 dB (the analog input
 * clips 22 dB under digital full scale; at 15 dB the speaker's echo stays clear of it up to
 * volume 80), then 18 dB of digital gain (that ceiling lands just under full scale). The front
 * end's automatic gain is off so that levels compare. Four front-end settings are compared
 * (FRONT_ENDS: communication low cost or high performance, with or without noise suppression;
 * recognition high performance, linear): for each, the residual echo of a speech-like signal
 * at volume 70, then the person speaking over it; the first also measures the person alone and
 * over volume 50. Measured on the raw microphone and on the front end's output, with its voice
 * detection. The green dot asks the person to speak.
 */
#include <math.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "board/board_audio.h"
#include "constants.h"
#include "driver/gpio.h"
#include "esp_afe_config.h"
#include "esp_afe_sr_iface.h"
#include "esp_afe_sr_models.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "livekit_trial/livekit_trial.h"
#include "trial_board.h"
#include "voice_link/voice_capture.h"

static const char *TAG = "t9_aec";

#define AEC_CHANNELS 2
#define AEC_PREAMP_DB 15
#define AEC_DIGITAL_DB 18.0f
#define AEC_REG_PREAMP 0x14
#define AEC_PREAMP_INPUT 0x10
#define AEC_CHUNK_FRAMES 320 /* the player's chunk: 20 ms */
#define AEC_SYLLABLE_CHUNKS 15
#define AEC_SYLLABLE_ON_CHUNKS 10
#define AEC_SIGNAL_RMS 5000.0f
#define AEC_TASK_STACK 4096
#define AEC_FRONT_END_STACK (16 * 1024)
/* The speaker amplifier's enable, the 1.8's (its profile's amp_enable, private to the board
 * component; this probe goes with T9). */
#define AEC_AMP_PIN GPIO_NUM_46
#define AEC_PLAYER_PRIORITY 6
#define AEC_FEED_PRIORITY 6
#define AEC_FETCH_PRIORITY 5
/* The front ends compared: the same library, four settings. */
typedef struct {
    const char *name;
    afe_type_t type;
    afe_mode_t mode;
    bool noise_suppression;
} front_end_t;

static const front_end_t FRONT_ENDS[] = {
    {"communication, low cost, noise suppression", AFE_TYPE_VC, AFE_MODE_LOW_COST, true},
    {"communication, high performance, noise suppression", AFE_TYPE_VC, AFE_MODE_HIGH_PERF, true},
    {"communication, low cost, no noise suppression", AFE_TYPE_VC, AFE_MODE_LOW_COST, false},
    {"recognition, high performance (linear)", AFE_TYPE_SR, AFE_MODE_HIGH_PERF, false},
};

typedef struct {
    const char *name;
    int front_end;   /* FRONT_ENDS' index: a change makes the front end again */
    int volume;      /* 0: the speaker silent */
    bool speak;      /* the green dot on */
    int length_ms;
    int settle_ms;   /* not measured: the canceller adapting, the person starting */
} part_t;

static const part_t PARTS[] = {
    {"the person alone", 0, 0, true, 5000, 1500},
    {"echo at 70", 0, 70, false, 5000, 2500},
    {"the person over 70", 0, 70, true, 7000, 2000},
    {"the person over 50", 0, 50, true, 7000, 2000},
    {"echo at 70", 1, 70, false, 5000, 2500},
    {"the person over 70", 1, 70, true, 7000, 2000},
    {"echo at 70", 2, 70, false, 5000, 2500},
    {"the person over 70", 2, 70, true, 7000, 2000},
    {"echo at 70", 3, 70, false, 5000, 2500},
    {"the person over 70", 3, 70, true, 7000, 2000},
};
#define AEC_PARTS (int)(sizeof PARTS / sizeof PARTS[0])

typedef struct {
    double mic_squares;
    double ref_squares;
    uint32_t in_frames;
    double out_squares;
    int32_t out_peak;
    uint32_t out_frames;
    uint32_t speech_fetches;
    uint32_t fetches;
} part_stats_t;

static void (*s_cue)(bool speak);
static esp_afe_sr_iface_t *s_afe;
static esp_afe_sr_data_t *s_afe_data;
static board_audio_t s_audio;
static atomic_int s_part = -1;       /* the part being measured; -1: none */
static atomic_int s_playing_volume;  /* 0: silent */
static atomic_bool s_stop;
static atomic_int s_tasks_running;
static atomic_bool s_front_end_stop;
static atomic_int s_front_end_running;
static part_stats_t s_stats[AEC_PARTS];
static int16_t s_signal[AEC_CHUNK_FRAMES * AEC_CHANNELS];
static uint32_t s_seed = 1;

static float noise(void)
{
    s_seed = s_seed * 1664525u + 1013904223u;
    return (float)((int32_t)(s_seed >> 8) - (1 << 23)) / (float)(1 << 23);
}

/* Syllables of filtered noise: 200 ms on at a random loudness, 100 ms off. */
static void make_chunk(uint32_t chunk_index)
{
    static float lowpassed;
    static float loudness;
    const uint32_t within = chunk_index % AEC_SYLLABLE_CHUNKS;
    if (within == 0) {
        loudness = 0.5f + 0.5f * (noise() + 1.0f) / 2.0f;
    }
    const float gain = within < AEC_SYLLABLE_ON_CHUNKS ? loudness * AEC_SIGNAL_RMS / 0.24f : 0.0f;
    for (int frame = 0; frame < AEC_CHUNK_FRAMES; frame++) {
        lowpassed = 0.7f * lowpassed + 0.3f * noise();
        float value = lowpassed * gain;
        value = value > 32767.0f ? 32767.0f : value < -32767.0f ? -32767.0f : value;
        s_signal[frame * AEC_CHANNELS] = (int16_t)value;
        s_signal[frame * AEC_CHANNELS + 1] = (int16_t)value;
    }
}

static void player(void *arg)
{
    (void)arg;
    uint32_t chunk = 0;
    while (!atomic_load(&s_stop)) {
        const int volume = atomic_load(&s_playing_volume);
        if (volume == 0) {
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }
        make_chunk(chunk++);
        esp_codec_dev_write(s_audio.playback, s_signal, sizeof s_signal);
    }
    atomic_fetch_sub(&s_tasks_running, 1);
    vTaskDeleteWithCaps(NULL);
}

static void feeder(void *arg)
{
    (void)arg;
    const int frames = s_afe->get_feed_chunksize(s_afe_data);
    int16_t *chunk = heap_caps_malloc(frames * AEC_CHANNELS * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    while (chunk != NULL && !atomic_load(&s_front_end_stop)) {
        if (esp_codec_dev_read(s_audio.record, chunk, frames * AEC_CHANNELS * sizeof(int16_t)) !=
            ESP_CODEC_DEV_OK) {
            ESP_LOGW(TAG, "microphone refused a chunk");
            break;
        }
        const int part = atomic_load(&s_part);
        if (part >= 0) {
            for (int i = 0; i < frames; i++) {
                s_stats[part].mic_squares += (double)chunk[i * 2] * chunk[i * 2];
                s_stats[part].ref_squares += (double)chunk[i * 2 + 1] * chunk[i * 2 + 1];
            }
            s_stats[part].in_frames += (uint32_t)frames;
        }
        s_afe->feed(s_afe_data, chunk);
    }
    heap_caps_free(chunk);
    atomic_fetch_sub(&s_front_end_running, 1);
    vTaskDeleteWithCaps(NULL);
}

static void fetcher(void *arg)
{
    (void)arg;
    while (!atomic_load(&s_front_end_stop)) {
        afe_fetch_result_t *result = s_afe->fetch_with_delay(s_afe_data, pdMS_TO_TICKS(100));
        const int part = atomic_load(&s_part);
        if (result == NULL || result->ret_value != ESP_OK || part < 0) {
            continue;
        }
        const int frames = result->data_size / (int)sizeof(int16_t);
        for (int i = 0; i < frames; i++) {
            const int32_t sample = result->data[i];
            s_stats[part].out_squares += (double)sample * sample;
            const int32_t magnitude = sample < 0 ? -sample : sample;
            s_stats[part].out_peak =
                magnitude > s_stats[part].out_peak ? magnitude : s_stats[part].out_peak;
        }
        s_stats[part].out_frames += (uint32_t)frames;
        s_stats[part].fetches++;
        s_stats[part].speech_fetches += result->vad_state == VAD_SPEECH ? 1u : 0u;
    }
    atomic_fetch_sub(&s_front_end_running, 1);
    vTaskDeleteWithCaps(NULL);
}

static double dbfs(double squares, uint32_t frames)
{
    const double rms = frames > 0 ? sqrt(squares / frames) : 0.0;
    return rms < 1.0 ? -96.0 : 20.0 * log10(rms / 32768.0);
}

static void report(void)
{
    for (int i = 0; i < AEC_PARTS; i++) {
        const part_stats_t *s = &s_stats[i];
        ESP_LOGI(TAG, "[%s] %s: microphone %.1f dBFS, reference %.1f dBFS -> out %.1f dBFS (peak "
                      "%.1f dBFS), speech in %u of %u",
                 FRONT_ENDS[PARTS[i].front_end].name, PARTS[i].name,
                 dbfs(s->mic_squares, s->in_frames), dbfs(s->ref_squares, s->in_frames),
                 dbfs(s->out_squares, s->out_frames),
                 s->out_peak < 1 ? -96.0 : 20.0 * log10(s->out_peak / 32768.0),
                 (unsigned)s->speech_fetches, (unsigned)s->fetches);
    }
}

static bool make_front_end(const front_end_t *kind)
{
    afe_config_t *config = afe_config_init("MR", NULL, kind->type, kind->mode);
    if (config == NULL) {
        return false;
    }
    config->agc_init = false; /* levels must compare between parts */
    config->ns_init = kind->noise_suppression;
    config->vad_init = true;
    config->memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;
    config->afe_perferred_core = 1;
    config->afe_perferred_priority = AEC_FEED_PRIORITY - 1;
    s_afe = esp_afe_handle_from_config(config);
    s_afe_data = s_afe != NULL ? s_afe->create_from_config(config) : NULL;
    afe_config_free(config);
    if (s_afe_data != NULL) {
        s_afe->print_pipeline(s_afe_data);
    }
    return s_afe_data != NULL;
}

/* The front end is fed and read by two tasks of its own, made again for each setting. */
static bool start_front_end(const front_end_t *kind)
{
    if (!make_front_end(kind)) {
        ESP_LOGW(TAG, "front end not made: %s", kind->name);
        return false;
    }
    atomic_store(&s_front_end_stop, false);
    atomic_store(&s_front_end_running, 2);
    /* The front end works inside feed() and fetch(): deep stacks, in PSRAM (measured: 4 KB
     * overflows in feed()). */
    xTaskCreatePinnedToCoreWithCaps(feeder, "t9_feed", AEC_FRONT_END_STACK, NULL,
                                    AEC_FEED_PRIORITY, NULL, 1, MALLOC_CAP_SPIRAM);
    xTaskCreatePinnedToCoreWithCaps(fetcher, "t9_fetch", AEC_FRONT_END_STACK, NULL,
                                    AEC_FETCH_PRIORITY, NULL, 1, MALLOC_CAP_SPIRAM);
    return true;
}

static void stop_front_end(void)
{
    atomic_store(&s_front_end_stop, true);
    while (atomic_load(&s_front_end_running) > 0) {
        vTaskDelay(pdMS_TO_TICKS(20));
    }
    s_afe->destroy(s_afe_data);
    s_afe_data = NULL;
}

static void log_memory(const char *moment)
{
    ESP_LOGI(TAG, "%s: internal_free=%u internal_largest=%u psram_free=%u", moment,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
}

static void probe(void *arg)
{
    (void)arg;
    void (*cue)(bool) = s_cue;
    if (board_audio_init(&s_audio) != ESP_OK) {
        vTaskDelete(NULL);
        return;
    }
    esp_codec_dev_sample_info_t format = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = AEC_CHANNELS,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    log_memory("before the front end");
    if (esp_codec_dev_open(s_audio.record, &format) != ESP_CODEC_DEV_OK ||
        esp_codec_dev_open(s_audio.playback, &format) != ESP_CODEC_DEV_OK) {
        ESP_LOGW(TAG, "probe not started");
        vTaskDelete(NULL);
        return;
    }
    esp_codec_dev_set_in_gain(s_audio.record, AEC_DIGITAL_DB);
    esp_codec_dev_write_reg(s_audio.record, AEC_REG_PREAMP,
                            AEC_PREAMP_INPUT | (AEC_PREAMP_DB / 3));
    atomic_store(&s_tasks_running, 1);
    xTaskCreatePinnedToCoreWithCaps(player, "t9_play", AEC_TASK_STACK, NULL, AEC_PLAYER_PRIORITY,
                                    NULL, 1, MALLOC_CAP_SPIRAM);
    int running = -1;
    for (int i = 0; i < AEC_PARTS; i++) {
        const part_t *part = &PARTS[i];
        if (part->front_end != running) {
            if (running >= 0) {
                stop_front_end();
            }
            if (!start_front_end(&FRONT_ENDS[part->front_end])) {
                break;
            }
            running = part->front_end;
            log_memory(FRONT_ENDS[running].name);
            vTaskDelay(pdMS_TO_TICKS(1000)); /* the front end settles */
        }
        ESP_LOGI(TAG, "part %d: [%s] %s", i + 1, FRONT_ENDS[running].name, part->name);
        if (part->volume > 0) {
            esp_codec_dev_set_out_vol(s_audio.playback, part->volume);
        }
        atomic_store(&s_playing_volume, part->volume);
        if (part->speak) {
            cue(true);
        }
        vTaskDelay(pdMS_TO_TICKS(part->settle_ms));
        atomic_store(&s_part, i);
        vTaskDelay(pdMS_TO_TICKS(part->length_ms - part->settle_ms));
        atomic_store(&s_part, -1);
        atomic_store(&s_playing_volume, 0);
        if (part->speak) {
            cue(false);
        }
        vTaskDelay(pdMS_TO_TICKS(1500)); /* the room and the canceller quiet down */
    }
    if (running >= 0) {
        stop_front_end();
    }
    atomic_store(&s_stop, true);
    while (atomic_load(&s_tasks_running) > 0) {
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    report();
    esp_codec_dev_close(s_audio.playback);
    esp_codec_dev_close(s_audio.record);
    log_memory("after the probe");
    vTaskDelete(NULL);
}

/* --- Where is the microphone? ---------------------------------------------------------------
 * Two questions, no front end. 1: does the speaker's signal still reach the record with the
 * amplifier off (then it is electrical crosstalk, not sound)? 2: which of the codec's inputs
 * hears the person (each tried while the person speaks, then in silence)? */

typedef struct {
    const char *name;
    int reg14; /* bit 6: digital microphone; bits 5-4: the input; bits 3-0: 30 dB */
} input_t;

static const input_t INPUTS[] = {
    {"analog MIC1", 0x1A},
    {"analog MIC2", 0x2A},
    {"analog MIC1+MIC2", 0x3A},
    {"digital microphone", 0x5A},
};
#define INPUT_COUNT (int)(sizeof INPUTS / sizeof INPUTS[0])

static int16_t s_heard[AEC_CHUNK_FRAMES * AEC_CHANNELS];

/* The microphone channel's level over `ms`, the first `settle_ms` not counted. */
static double heard_dbfs(int ms, int settle_ms, int32_t *peak)
{
    double squares = 0.0;
    uint32_t frames = 0;
    *peak = 0;
    for (int elapsed = 0; elapsed < ms; elapsed += 20) {
        if (esp_codec_dev_read(s_audio.record, s_heard, sizeof s_heard) != ESP_CODEC_DEV_OK) {
            break;
        }
        if (elapsed < settle_ms) {
            continue;
        }
        for (int i = 0; i < AEC_CHUNK_FRAMES; i++) {
            const int32_t sample = s_heard[i * AEC_CHANNELS];
            squares += (double)sample * sample;
            const int32_t magnitude = sample < 0 ? -sample : sample;
            *peak = magnitude > *peak ? magnitude : *peak;
        }
        frames += AEC_CHUNK_FRAMES;
    }
    return dbfs(squares, frames);
}

static void mic_probe(void *arg)
{
    (void)arg;
    if (board_audio_init(&s_audio) != ESP_OK) {
        vTaskDelete(NULL);
        return;
    }
    esp_codec_dev_sample_info_t format = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = AEC_CHANNELS,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    if (esp_codec_dev_open(s_audio.record, &format) != ESP_CODEC_DEV_OK ||
        esp_codec_dev_open(s_audio.playback, &format) != ESP_CODEC_DEV_OK) {
        ESP_LOGW(TAG, "mic probe not started");
        vTaskDelete(NULL);
        return;
    }
    esp_codec_dev_set_in_gain(s_audio.record, 0.0f);
    esp_codec_dev_write_reg(s_audio.record, AEC_REG_PREAMP, INPUTS[0].reg14);
    atomic_store(&s_tasks_running, 1);
    xTaskCreatePinnedToCoreWithCaps(player, "t9_play", AEC_TASK_STACK, NULL, AEC_PLAYER_PRIORITY,
                                    NULL, 1, MALLOC_CAP_SPIRAM);
    int32_t peak = 0;

    esp_codec_dev_set_out_vol(s_audio.playback, 50);
    atomic_store(&s_playing_volume, 50);
    const double speaker_on = heard_dbfs(3000, 500, &peak);
    gpio_set_level(AEC_AMP_PIN, 0);
    const double speaker_off = heard_dbfs(3000, 500, &peak);
    atomic_store(&s_playing_volume, 0);
    gpio_set_level(AEC_AMP_PIN, 1);
    ESP_LOGI(TAG, "signal at volume 50, %s input: amplifier on %.1f dBFS, amplifier off %.1f dBFS",
             INPUTS[0].name, speaker_on, speaker_off);
    vTaskDelay(pdMS_TO_TICKS(1000));

    double speech[INPUT_COUNT];
    int32_t speech_peak[INPUT_COUNT];
    s_cue(true);
    vTaskDelay(pdMS_TO_TICKS(1500)); /* the person starts */
    for (int i = 0; i < INPUT_COUNT; i++) {
        esp_codec_dev_write_reg(s_audio.record, AEC_REG_PREAMP, INPUTS[i].reg14);
        speech[i] = heard_dbfs(4300, 300, &speech_peak[i]);
    }
    s_cue(false);
    vTaskDelay(pdMS_TO_TICKS(1500)); /* the person stops */
    for (int i = 0; i < INPUT_COUNT; i++) {
        esp_codec_dev_write_reg(s_audio.record, AEC_REG_PREAMP, INPUTS[i].reg14);
        int32_t quiet_peak = 0;
        const double quiet = heard_dbfs(2800, 300, &quiet_peak);
        ESP_LOGI(TAG, "%s: speaking %.1f dBFS (peak %d), silent %.1f dBFS (peak %d)",
                 INPUTS[i].name, speech[i], (int)speech_peak[i], quiet, (int)quiet_peak);
    }
    esp_codec_dev_write_reg(s_audio.record, AEC_REG_PREAMP, INPUTS[0].reg14);
    atomic_store(&s_stop, true);
    while (atomic_load(&s_tasks_running) > 0) {
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    esp_codec_dev_close(s_audio.playback);
    esp_codec_dev_close(s_audio.record);
    ESP_LOGI(TAG, "mic probe done");
    vTaskDelete(NULL);
}

void livekit_trial_mic_probe(void (*cue)(bool speak))
{
    if (!trial_on_the_1_8(TAG)) {
        return;
    }
    s_cue = cue;
    if (xTaskCreate(mic_probe, "t9_mic", AEC_TASK_STACK, NULL, 4, NULL) != pdPASS) {
        ESP_LOGW(TAG, "mic probe not started");
    }
}

/* --- The voice's capture source, as the link will use it (plan T10, step 3) -----------------
 * Its output measured part by part: the gains after the echo cancelling are tuned on it. */

typedef struct {
    const char *name;
    int volume;
    bool speak;
    int length_ms;
    int settle_ms;
} capture_part_t;

static const capture_part_t CAPTURE_PARTS[] = {
    {"silence", 0, false, 4000, 1000},
    {"the person at 25 cm", 0, true, 6000, 1500},
    {"the person at 1 m", 0, true, 6000, 1500},
    {"echo at 70", 70, false, 5000, 2500},
    {"the person over 70", 70, true, 7000, 2000},
};

static int16_t s_frame[AEC_CHUNK_FRAMES]; /* 20 ms, mono */

static void capture_probe(void *arg)
{
    (void)arg;
    esp_capture_audio_src_if_t *source = voice_capture_new(NULL);
    esp_codec_dev_sample_info_t format = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = AEC_CHANNELS,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    esp_capture_audio_info_t wanted = {
        .format_id = ESP_CAPTURE_FMT_ID_PCM,
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = 1,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    esp_capture_audio_info_t got = {0};
    if (source == NULL || board_audio_init(&s_audio) != ESP_OK ||
        source->open(source) != ESP_CAPTURE_ERR_OK ||
        source->negotiate_caps(source, &wanted, &got) != ESP_CAPTURE_ERR_OK ||
        source->start(source) != ESP_CAPTURE_ERR_OK ||
        esp_codec_dev_open(s_audio.playback, &format) != ESP_CODEC_DEV_OK) {
        ESP_LOGW(TAG, "capture probe not started");
        vTaskDelete(NULL);
        return;
    }
    log_memory("capture source started");
    atomic_store(&s_tasks_running, 1);
    xTaskCreatePinnedToCoreWithCaps(player, "t9_play", AEC_TASK_STACK, NULL, AEC_PLAYER_PRIORITY,
                                    NULL, 1, MALLOC_CAP_SPIRAM);
    esp_capture_stream_frame_t frame = {.data = (uint8_t *)s_frame, .size = sizeof(s_frame)};
    for (size_t p = 0; p < sizeof(CAPTURE_PARTS) / sizeof(CAPTURE_PARTS[0]); p++) {
        const capture_part_t *part = &CAPTURE_PARTS[p];
        if (part->volume > 0) {
            esp_codec_dev_set_out_vol(s_audio.playback, part->volume);
        }
        atomic_store(&s_playing_volume, part->volume);
        if (part->speak) {
            s_cue(true);
        }
        double squares = 0.0;
        uint32_t frames = 0;
        int32_t peak = 0;
        for (int elapsed = 0; elapsed < part->length_ms; elapsed += 20) {
            if (source->read_frame(source, &frame) != ESP_CAPTURE_ERR_OK) {
                ESP_LOGW(TAG, "the source stopped giving");
                break;
            }
            if (elapsed < part->settle_ms) {
                continue;
            }
            for (int i = 0; i < AEC_CHUNK_FRAMES; i++) {
                squares += (double)s_frame[i] * s_frame[i];
                const int32_t magnitude = s_frame[i] < 0 ? -s_frame[i] : s_frame[i];
                peak = magnitude > peak ? magnitude : peak;
            }
            frames += AEC_CHUNK_FRAMES;
        }
        atomic_store(&s_playing_volume, 0);
        if (part->speak) {
            s_cue(false);
        }
        ESP_LOGI(TAG, "[capture source] %s: out %.1f dBFS (peak %.1f dBFS), level now %.1f dBFS",
                 part->name, dbfs(squares, frames),
                 peak < 1 ? -96.0 : 20.0 * log10(peak / 32768.0),
                 (double)voice_capture_level_dbfs());
        vTaskDelay(pdMS_TO_TICKS(1500));
    }
    atomic_store(&s_stop, true);
    while (atomic_load(&s_tasks_running) > 0) {
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    source->stop(source);
    esp_codec_dev_close(s_audio.playback);
    log_memory("capture source stopped");
    vTaskDelete(NULL);
}

void livekit_trial_capture_probe(void (*cue)(bool speak))
{
    s_cue = cue;
    if (xTaskCreate(capture_probe, "t10_capture", 6144, NULL, 4, NULL) != pdPASS) {
        ESP_LOGW(TAG, "capture probe not started");
    }
}

void livekit_trial_aec_probe(void (*cue)(bool speak))
{
    if (!trial_on_the_1_8(TAG)) {
        return;
    }
    s_cue = cue;
    if (xTaskCreate(probe, "t9_aec", AEC_TASK_STACK, NULL, 4, NULL) != pdPASS) {
        ESP_LOGW(TAG, "probe not started");
    }
}
