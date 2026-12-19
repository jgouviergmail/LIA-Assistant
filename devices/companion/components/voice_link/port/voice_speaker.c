/* voice_link - the speaker as the agent's voice reaches it (see voice_speaker.h). */
#include "voice_link/voice_speaker.h"

#include <math.h>
#include <stdatomic.h>

#include "constants.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "media_lib_os.h"

static const char *TAG = "voice_speaker";

#define SILENCE_CENTI_DBFS (-9600)
#define SAMPLE_BITS 16

typedef struct {
    esp_codec_dev_handle_t playback;
    turn_gate_t *gate;
} speaker_cfg_t;

typedef struct {
    speaker_cfg_t cfg;
    av_render_audio_frame_info_t info;
} speaker_t;

/* Written for a cut answer, in pieces: what av_render hands over is never touched. */
static uint8_t s_zeros[512];
static atomic_int s_level_centi_dbfs = SILENCE_CENTI_DBFS;
static atomic_uint s_played_ms; /* when a frame was last played (milliseconds, wrapping) */

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}

static float level_dbfs(const uint8_t *data, int size)
{
    const int16_t *pcm = (const int16_t *)data;
    const int samples = size / (int)sizeof(int16_t);
    double squares = 0.0;
    for (int i = 0; i < samples; i++) {
        squares += (double)pcm[i] * pcm[i];
    }
    const double rms = samples > 0 ? sqrt(squares / samples) : 0.0;
    return rms < 1.0 ? -96.0f : (float)(20.0 * log10(rms / 32768.0));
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
    esp_codec_dev_sample_info_t format = {
        .bits_per_sample = info->bits_per_sample,
        .channel = info->channel,
        .sample_rate = info->sample_rate,
    };
    const int opened = esp_codec_dev_open(speaker->cfg.playback, &format);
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
    const uint32_t now = now_ms();
    const float dbfs = level_dbfs(frame->data, frame->size);
    const bool muted = turn_gate_play(speaker->cfg.gate, dbfs, now);
    atomic_store(&s_level_centi_dbfs, muted ? SILENCE_CENTI_DBFS : (int)lrintf(dbfs * 100.0f));
    atomic_store(&s_played_ms, now);
    return muted ? write_silence(speaker->cfg.playback, frame->size)
                 : esp_codec_dev_write(speaker->cfg.playback, frame->data, frame->size);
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

static int speaker_close(audio_render_handle_t render)
{
    speaker_t *speaker = render;
    if (speaker == NULL) {
        return -1;
    }
    esp_codec_dev_close(speaker->cfg.playback);
    return 0;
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
