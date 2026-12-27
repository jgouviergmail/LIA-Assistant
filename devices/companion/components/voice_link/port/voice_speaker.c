/* voice_link - the speaker as the agent's voice reaches it (see voice_speaker.h). */
#include "voice_link/voice_speaker.h"

#include <math.h>
#include <stdatomic.h>

#include "board/board_audio.h"
#include "constants.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "media_lib_os.h"
#include "voice_link/pcm_level.h"

static const char *TAG = "voice_speaker";

#define SILENCE_CENTI_DBFS (PCM_LEVEL_SILENCE_DBFS * 100)
#define SAMPLE_BITS 16

typedef struct {
    esp_codec_dev_handle_t playback;
    turn_gate_t *gate;
} speaker_cfg_t;

typedef struct {
    speaker_cfg_t cfg;
    av_render_audio_frame_info_t info;
} speaker_t;

/* The codec's playback device: opened for a session's voice, closed by the session's end
 * (voice_speaker_rest), never between.
 *
 * The port it shares with the microphone is kept by the codec's library (esp_codec_dev,
 * platform/audio_codec_data_i2s.c). A speaker closed while the microphone runs is only marked
 * « to be disabled »; opened again, it keeps the mark; and when the microphone stops, the mark
 * makes the library switch the port's clock off under a speaker it still counts as open. The next
 * microphone then opens on a port believed driven, and reads nothing: its first read gives up
 * after a second (2026-12-23: the third session after a start heard nobody, COMPANION_QUALITY.md
 * § O). The renderer closes and opens its speaker at every stream's first packet, the microphone
 * running: its close is therefore not the device's.
 *
 * Opened, written and rested from two tasks (the renderer's, the link's): one at a time. */
static struct {
    SemaphoreHandle_t lock;
    esp_codec_dev_handle_t device;
    esp_codec_dev_sample_info_t format;
    bool open;
} s_device;

/* Written for a cut answer, in pieces: what av_render hands over is never touched. */
static uint8_t s_zeros[512];
static atomic_int s_level_centi_dbfs = SILENCE_CENTI_DBFS;
static atomic_uint s_played_ms; /* when a frame was last played (milliseconds, wrapping) */

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}

/* The level of a frame about to be played, summed in whole numbers (pcm_level.h): the same figure
 * to the last bit as when every sample's square was summed in double here, which cost this
 * thread three calls into the software arithmetic a sample. */
static float level_dbfs(const uint8_t *data, int size)
{
    const size_t samples = size > 0 ? (size_t)size / sizeof(int16_t) : 0;
    return (float)pcm_level_dbfs((const int16_t *)(const void *)data, samples);
}

static audio_render_handle_t speaker_init(void *cfg, int cfg_size)
{
    if (cfg == NULL || cfg_size != (int)sizeof(speaker_cfg_t)) {
        return NULL;
    }
    speaker_t *speaker = media_lib_calloc(1, sizeof(*speaker));
    if (speaker != NULL) {
        speaker->cfg = *(const speaker_cfg_t *)cfg;
    }
    return speaker;
}

static int speaker_open(audio_render_handle_t render, av_render_audio_frame_info_t *info)
{
    speaker_t *speaker = render;
    if (speaker == NULL || info == NULL) {
        return -1;
    }
    if (info->bits_per_sample != SAMPLE_BITS) {
        ESP_LOGE(TAG, "%d-bit frames refused: the level is read on 16-bit samples",
                 (int)info->bits_per_sample);
        return -1;
    }
    const esp_codec_dev_sample_info_t format = {
        .bits_per_sample = info->bits_per_sample,
        .channel = info->channel,
        .sample_rate = info->sample_rate,
    };
    xSemaphoreTake(s_device.lock, portMAX_DELAY);
    int opened = ESP_CODEC_DEV_OK;
    const bool as_asked = s_device.open && s_device.format.sample_rate == format.sample_rate &&
                          s_device.format.channel == format.channel &&
                          s_device.format.bits_per_sample == format.bits_per_sample;
    if (!as_asked) {
        if (s_device.open) {
            /* Another format within a session: the port's library is put right by the session's
             * end, which closes both devices. */
            board_audio_close(s_device.device);
        }
        esp_codec_dev_sample_info_t asked = format;
        opened = board_audio_open(s_device.device, &asked);
        s_device.open = opened == ESP_CODEC_DEV_OK;
        s_device.format = format;
    }
    xSemaphoreGive(s_device.lock);
    if (opened == ESP_CODEC_DEV_OK) {
        speaker->info = *info;
    }
    return opened;
}

static int write_silence(esp_codec_dev_handle_t playback, int size)
{
    while (size > 0) {
        const int piece = size < (int)sizeof(s_zeros) ? size : (int)sizeof(s_zeros);
        const int written = esp_codec_dev_write(playback, s_zeros, piece);
        if (written != ESP_CODEC_DEV_OK) {
            return written;
        }
        size -= piece;
    }
    return ESP_CODEC_DEV_OK;
}

static int speaker_write(audio_render_handle_t render, av_render_audio_frame_t *frame)
{
    speaker_t *speaker = render;
    if (speaker == NULL || frame == NULL) {
        return -1;
    }
    if (frame->data == NULL || frame->size <= 0) {
        return 0; /* an end of stream carries nothing to play */
    }
    xSemaphoreTake(s_device.lock, portMAX_DELAY);
    int written = 0;
    if (s_device.open) {
        const uint32_t now = now_ms();
        const float dbfs = level_dbfs(frame->data, frame->size);
        const bool muted = turn_gate_play(speaker->cfg.gate, dbfs, now);
        atomic_store(&s_level_centi_dbfs,
                     muted ? SILENCE_CENTI_DBFS : (int)lrintf(dbfs * 100.0f));
        atomic_store(&s_played_ms, now);
        written = muted ? write_silence(s_device.device, frame->size)
                        : esp_codec_dev_write(s_device.device, frame->data, frame->size);
    }
    /* Closed: the session is over, what the renderer still held of its voice is let go. */
    xSemaphoreGive(s_device.lock);
    return written;
}

static int speaker_latency(audio_render_handle_t render, uint32_t *latency)
{
    if (render == NULL || latency == NULL) {
        return -1;
    }
    *latency = 0; /* as av_render's own I2S renderer: the codec's DMA is not counted */
    return 0;
}

static int speaker_frame_info(audio_render_handle_t render, av_render_audio_frame_info_t *info)
{
    const speaker_t *speaker = render;
    if (speaker == NULL || info == NULL) {
        return -1;
    }
    *info = speaker->info;
    return 0;
}

/* The voice is played at its own speed: nothing else is asked of it. */
static int speaker_set_speed(audio_render_handle_t render, float speed)
{
    return render != NULL && speed == 1.0f ? 0 : -1;
}

/* The renderer's close is not the device's (s_device): the session's end closes it. */
static int speaker_close(audio_render_handle_t render)
{
    return render != NULL ? 0 : -1;
}

static void speaker_deinit(audio_render_handle_t render)
{
    media_lib_free(render);
}

audio_render_handle_t voice_speaker_new(esp_codec_dev_handle_t playback, turn_gate_t *gate)
{
    if (playback == NULL || gate == NULL) {
        return NULL;
    }
    if (s_device.lock == NULL) {
        s_device.lock = xSemaphoreCreateMutex();
    }
    if (s_device.lock == NULL) {
        return NULL;
    }
    s_device.device = playback;
    speaker_cfg_t cfg = {.playback = playback, .gate = gate};
    audio_render_cfg_t render = {
        .ops =
            {
                .init = speaker_init,
                .open = speaker_open,
                .write = speaker_write,
                .get_latency = speaker_latency,
                .get_frame_info = speaker_frame_info,
                .set_speed = speaker_set_speed,
                .close = speaker_close,
                .deinit = speaker_deinit,
            },
        .cfg = &cfg,
        .cfg_size = sizeof(cfg),
    };
    return audio_render_alloc_handle(&render);
}

float voice_speaker_level_dbfs(void)
{
    if (now_ms() - atomic_load(&s_played_ms) > VOICE_LEVEL_FRESH_MS) {
        return (float)SILENCE_CENTI_DBFS / 100.0f; /* nothing played lately: silence */
    }
    return (float)atomic_load(&s_level_centi_dbfs) / 100.0f;
}

void voice_speaker_quiet(void)
{
    atomic_store(&s_level_centi_dbfs, SILENCE_CENTI_DBFS);
}

void voice_speaker_rest(void)
{
    if (s_device.lock == NULL) {
        return; /* no speaker was made */
    }
    xSemaphoreTake(s_device.lock, portMAX_DELAY);
    if (s_device.open) {
        board_audio_close(s_device.device);
        s_device.open = false;
    }
    xSemaphoreGive(s_device.lock);
}
