/*
 * livekit_trial - the codec's measurement (T9). Nothing joins a room; three parts:
 *  1. silence: how loud the microphone hears the room;
 *  2. a quiet 1 kHz tone for one second: which record channel carries the speaker's own signal
 *     (the echo canceller's reference, expected second: layout "MR");
 *  3. short bursts at -6 dBFS, the volume rising by steps: the first volume at which the
 *     microphone saturates on the speaker (an echo canceller cannot undo a clipped echo).
 */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>

#include "board/board_audio.h"
#include "constants.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "livekit_trial/livekit_trial.h"
#include "trial_board.h"

static const char *TAG = "t9_audio";

#define PROBE_CHANNELS 2
#define PROBE_CHUNK_FRAMES 320 /* 20 ms; 1 kHz at 16 kHz repeats every 16 frames: seamless */
#define PROBE_SETTLE_CHUNKS 10 /* the first 200 ms of each part are not measured */
#define PROBE_SILENCE_CHUNKS 60
#define PROBE_TONE_CHUNKS 50
#define PROBE_TONE_HZ 1000.0f
#define PROBE_QUIET_PEAK 3000.0f   /* about -21 dBFS */
#define PROBE_QUIET_VOLUME 40      /* of 100 */
#define PROBE_BURST_PEAK 16384.0f  /* -6 dBFS: below a voice's loudest peaks */
#define PROBE_BURST_CHUNKS 15      /* 300 ms, of which the last 100 ms are measured */
#define PROBE_BURST_SETTLE_CHUNKS 10
#define PROBE_SWEEP_FROM 30
#define PROBE_SWEEP_STEP 10
#define PROBE_SWEEP_TO 100
#define PROBE_CLIPPED 32000        /* a peak at or above this is a saturated microphone */
#define PROBE_CLIPPED_CREST 1.30   /* a sine's is 1.41: below this, clipped */
#define PROBE_REG_PREAMP 0x14
#define PROBE_PREAMP_INPUT 0x10    /* the analog microphone, the driver's selection */
#define PROBE_PREAMP_LOW_DB 15
#define PROBE_STACK_BYTES 4096
#define PROBE_PRIORITY 2

typedef struct {
    double sum[PROBE_CHANNELS];
    double sum_squares[PROBE_CHANNELS];
    int32_t peak[PROBE_CHANNELS];
    uint32_t frames;
} level_t;

typedef struct {
    esp_codec_dev_handle_t playback;
    TaskHandle_t listener;
    int chunks;
} player_t;

static int16_t s_tone[PROBE_CHUNK_FRAMES * PROBE_CHANNELS];
static int16_t s_heard[PROBE_CHUNK_FRAMES * PROBE_CHANNELS];

static void make_tone(float peak)
{
    for (int frame = 0; frame < PROBE_CHUNK_FRAMES; frame++) {
        const float phase = 2.0f * (float)M_PI * PROBE_TONE_HZ * (float)frame /
                            (float)AUDIO_SAMPLE_RATE_HZ;
        const int16_t sample = (int16_t)lrintf(peak * sinf(phase));
        s_tone[frame * PROBE_CHANNELS] = sample;
        s_tone[frame * PROBE_CHANNELS + 1] = sample;
    }
}

static void add_levels(level_t *level, const int16_t *pcm)
{
    for (uint32_t frame = 0; frame < PROBE_CHUNK_FRAMES; frame++) {
        for (int ch = 0; ch < PROBE_CHANNELS; ch++) {
            const int32_t sample = pcm[frame * PROBE_CHANNELS + ch];
            level->sum[ch] += sample;
            level->sum_squares[ch] += (double)sample * sample;
            const int32_t magnitude = sample < 0 ? -sample : sample;
            level->peak[ch] = magnitude > level->peak[ch] ? magnitude : level->peak[ch];
        }
    }
    level->frames += PROBE_CHUNK_FRAMES;
}

static double mean_of(const level_t *level, int ch)
{
    return level->frames == 0 ? 0.0 : level->sum[ch] / level->frames;
}

/* Around the mean: what is heard, an offset set apart. */
static double rms_of(const level_t *level, int ch)
{
    if (level->frames == 0) {
        return 0.0;
    }
    const double mean = mean_of(level, ch);
    const double power = level->sum_squares[ch] / level->frames - mean * mean;
    return power > 0.0 ? sqrt(power) : 0.0;
}

static double dbfs_of(double value)
{
    return value < 1.0 ? -96.0 : 20.0 * log10(value / 32768.0);
}

static void log_levels(const char *moment, const level_t *level)
{
    for (int ch = 0; ch < PROBE_CHANNELS; ch++) {
        const double rms = rms_of(level, ch);
        ESP_LOGI(TAG, "%s: channel %d rms %.1f (%.1f dBFS) peak %d offset %.1f", moment, ch + 1,
                 rms, dbfs_of(rms), (int)level->peak[ch], mean_of(level, ch));
    }
}

/* Plays the tone a little longer than it is listened to, then tells the listener. */
static void play_tone(void *arg)
{
    const player_t *player = arg;
    for (int chunk = 0; chunk < player->chunks; chunk++) {
        if (esp_codec_dev_write(player->playback, s_tone, sizeof s_tone) != ESP_CODEC_DEV_OK) {
            ESP_LOGW(TAG, "speaker refused a chunk");
            break;
        }
    }
    xTaskNotifyGive(player->listener);
    vTaskDelete(NULL);
}

static bool listen(esp_codec_dev_handle_t record, int chunks, int skipped, level_t *level)
{
    for (int chunk = 0; chunk < chunks; chunk++) {
        if (esp_codec_dev_read(record, s_heard, sizeof s_heard) != ESP_CODEC_DEV_OK) {
            ESP_LOGW(TAG, "microphone refused a chunk");
            return false;
        }
        if (chunk >= skipped) {
            add_levels(level, s_heard);
        }
    }
    return true;
}

/* Listens while the tone plays; false when the microphone failed or the player could not start. */
static bool listen_to_tone(const board_audio_t *audio, int chunks, int skipped, level_t *level)
{
    player_t player = {
        .playback = audio->playback,
        .listener = xTaskGetCurrentTaskHandle(),
        .chunks = chunks + PROBE_SETTLE_CHUNKS,
    };
    if (xTaskCreate(play_tone, "t9_tone", PROBE_STACK_BYTES, &player, PROBE_PRIORITY + 1, NULL) !=
        pdPASS) {
        return false;
    }
    const bool heard = listen(audio->record, chunks, skipped, level);
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY); /* the player is done with the speaker */
    return heard;
}

/* The reference is an electrical copy of what is played: silent with the speaker, loud with the
 * tone. The microphone hears the room in silence. */
static const char *verdict(const level_t *silence, const level_t *tone)
{
    const double quiet_first = rms_of(silence, 0);
    const double quiet_second = rms_of(silence, 1);
    const bool second_follows = rms_of(tone, 1) > 10.0 * quiet_second + 100.0;
    const bool first_follows = rms_of(tone, 0) > 10.0 * quiet_first + 100.0;
    if (second_follows && quiet_second < quiet_first) {
        return "reference on channel 2 (layout MR)";
    }
    if (first_follows && quiet_first < quiet_second) {
        return "reference on channel 1 (layout RM)";
    }
    return "no channel behaves as the reference";
}

/* The volume rises until the microphone saturates on the speaker, or the sweep's end. A sine's
 * peak is 1.41 times its rms; a clipped one's less: the analog stage's clipping shows there
 * even when the samples never reach full scale. */
static void sweep(const board_audio_t *audio, const char *setting)
{
    make_tone(PROBE_BURST_PEAK);
    for (int volume = PROBE_SWEEP_FROM; volume <= PROBE_SWEEP_TO; volume += PROBE_SWEEP_STEP) {
        esp_codec_dev_set_out_vol(audio->playback, volume);
        level_t burst = {0};
        if (!listen_to_tone(audio, PROBE_BURST_CHUNKS, PROBE_BURST_SETTLE_CHUNKS, &burst)) {
            return;
        }
        const int32_t peak = burst.peak[0];
        const double rms = rms_of(&burst, 0);
        const double crest = rms > 0.0 ? (double)peak / rms : 0.0;
        ESP_LOGI(TAG, "%s, volume %d, a -6 dBFS tone: microphone peak %d (%.1f dBFS), rms %.1f "
                      "dBFS, crest %.2f",
                 setting, volume, (int)peak, dbfs_of(peak), dbfs_of(rms), crest);
        if (peak >= PROBE_CLIPPED || crest < PROBE_CLIPPED_CREST) {
            ESP_LOGI(TAG, "%s: the microphone saturates from volume %d", setting, volume);
            return;
        }
        vTaskDelay(pdMS_TO_TICKS(200));
    }
    ESP_LOGI(TAG, "%s: no saturation up to volume %d", setting, PROBE_SWEEP_TO);
}

/* The analog preamplifier's gain: register 0x14, bits 3-0 in 3 dB steps (0 to 30 dB), the
 * microphone's input selection kept (the driver writes 0x1A: 30 dB). */
static void set_preamp(const board_audio_t *audio, int db)
{
    esp_codec_dev_write_reg(audio->record, PROBE_REG_PREAMP, PROBE_PREAMP_INPUT | (db / 3));
}

static void probe(void *arg)
{
    (void)arg;
    board_audio_t audio;
    if (board_audio_init(&audio) != ESP_OK) {
        vTaskDelete(NULL);
        return;
    }
    esp_codec_dev_sample_info_t format = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = PROBE_CHANNELS,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    if (esp_codec_dev_open(audio.record, &format) != ESP_CODEC_DEV_OK ||
        esp_codec_dev_open(audio.playback, &format) != ESP_CODEC_DEV_OK) {
        ESP_LOGW(TAG, "codec refused to open");
    } else {
        esp_codec_dev_set_out_vol(audio.playback, PROBE_QUIET_VOLUME);
        make_tone(PROBE_QUIET_PEAK);
        level_t silence = {0};
        level_t tone = {0};
        if (listen(audio.record, PROBE_SILENCE_CHUNKS, PROBE_SETTLE_CHUNKS, &silence) &&
            listen_to_tone(&audio, PROBE_TONE_CHUNKS, PROBE_SETTLE_CHUNKS, &tone)) {
            log_levels("silence", &silence);
            log_levels("tone", &tone);
            ESP_LOGI(TAG, "%s", verdict(&silence, &tone));
            /* No digital gain: what saturates is then the converter or the preamplifier. */
            esp_codec_dev_set_in_gain(audio.record, 0.0f);
            level_t floor = {0};
            if (listen(audio.record, PROBE_SILENCE_CHUNKS, PROBE_SETTLE_CHUNKS, &floor)) {
                log_levels("silence, preamp 30 dB, digital 0 dB", &floor);
            }
            sweep(&audio, "preamp 30 dB, digital 0 dB");
            set_preamp(&audio, PROBE_PREAMP_LOW_DB);
            vTaskDelay(pdMS_TO_TICKS(200));
            level_t quiet = {0};
            if (listen(audio.record, PROBE_SILENCE_CHUNKS, PROBE_SETTLE_CHUNKS, &quiet)) {
                log_levels("silence, preamp 15 dB, digital 0 dB", &quiet);
            }
            sweep(&audio, "preamp 15 dB, digital 0 dB");
        }
    }
    esp_codec_dev_close(audio.playback);
    esp_codec_dev_close(audio.record);
    vTaskDelete(NULL);
}

void livekit_trial_audio_probe(void)
{
    if (!trial_on_the_1_8(TAG)) {
        return;
    }
    if (xTaskCreate(probe, "t9_audio", PROBE_STACK_BYTES, NULL, PROBE_PRIORITY, NULL) != pdPASS) {
        ESP_LOGW(TAG, "probe not started");
    }
}
