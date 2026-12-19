/* voice_link - the voice's media, made once (see voice_media.h). */
#include "voice_link/voice_media.h"

#include <string.h>

#include "constants.h"
#include "esp_audio_dec_default.h"
#include "esp_audio_enc_default.h"
#include "esp_log.h"
#include "livekit.h"
#include "media_lib_os.h"
#include "voice_link/voice_capture.h"
#include "voice_link/voice_speaker.h"

static const char *TAG = "voice_media";

_Static_assert(VOICE_SDK_ENCODER_CORE != DISPLAY_RENDER_TASK_CORE ||
                   VOICE_SDK_ENCODER_PRIORITY < DISPLAY_RENDER_TASK_PRIORITY,
               "beside the display, the Opus encoder runs below it: the eyes come first");
_Static_assert(VOICE_SDK_ENCODER_CORE != VOICE_FEED_CORE,
               "the encoder and the feeding, the microphone's two works, on two cores");

/* --- The SDK's threads: where they run ------------------------------------------------------ */

typedef struct {
    const char *name;
    uint32_t stack; /* 0: the caller's */
    uint8_t priority;
    uint8_t core;
} placement_t;

/* LiveKit's own stacks and priorities (its core/system.c); the cores are the companion's. */
static const placement_t PLACEMENTS[] = {
    {"aenc_0", 40 * 1024, VOICE_SDK_ENCODER_PRIORITY, VOICE_SDK_ENCODER_CORE},
    {"AUD_SRC", 40 * 1024, 15, VOICE_SDK_AUDIO_CORE},
    {"buffer_in", 6 * 1024, 10, VOICE_SDK_AUDIO_CORE},
    {"lk_peer_sub", 25 * 1024, 18, VOICE_SDK_AUDIO_CORE},
    {"lk_peer_pub", 25 * 1024, 18, VOICE_SDK_AUDIO_CORE},
    {"lk_eng_stream", 4 * 1024, 15, VOICE_SDK_AUDIO_CORE},
    {"Adec", 40 * 1024, 15, VOICE_SDK_AUDIO_CORE},
    {"ARender", 0, 20, VOICE_SDK_AUDIO_CORE},
};

static const placement_t *placement_of(const char *name)
{
    for (size_t i = 0; i < sizeof(PLACEMENTS) / sizeof(PLACEMENTS[0]); i++) {
        if (strcmp(name, PLACEMENTS[i].name) == 0) {
            return &PLACEMENTS[i];
        }
    }
    return NULL;
}

static void place_media_thread(const char *name, media_lib_thread_cfg_t *cfg)
{
    const placement_t *place = placement_of(name);
    if (place == NULL) {
        ESP_LOGW(TAG, "thread %s left where the SDK put it", name);
        return;
    }
    cfg->stack_size = place->stack != 0 ? place->stack : cfg->stack_size;
    cfg->priority = place->priority;
    cfg->core_id = place->core;
}

static void place_capture_thread(const char *name, esp_capture_thread_schedule_cfg_t *cfg)
{
    media_lib_thread_cfg_t media = {
        .stack_size = cfg->stack_size,
        .priority = cfg->priority,
        .core_id = cfg->core_id,
    };
    place_media_thread(name, &media);
    cfg->stack_in_ext = true;
    cfg->stack_size = media.stack_size;
    cfg->priority = media.priority;
    cfg->core_id = media.core_id & 0x0F;
}

/* --- The agent's voice, decoded at the speaker's rate ------------------------------------------ */

int __real_av_render_add_audio_stream(av_render_handle_t render, av_render_audio_info_t *info);

/* Every stream the SDK opens on the renderer comes through here (the linker wraps the call, see
 * CMakeLists.txt): an Opus stream is decoded at the speaker's rate, in mono (the agent speaks in
 * one voice; the renderer spreads it on the speaker's two channels). */
int __wrap_av_render_add_audio_stream(av_render_handle_t render, av_render_audio_info_t *info)
{
    if (!VOICE_DECODE_AT_SPEAKER_RATE || info == NULL || info->codec != AV_RENDER_AUDIO_CODEC_OPUS) {
        return __real_av_render_add_audio_stream(render, info);
    }
    av_render_audio_info_t spoken = *info;
    spoken.sample_rate = AUDIO_SAMPLE_RATE_HZ;
    spoken.channel = 1;
    ESP_LOGI(TAG, "the agent's voice: Opus at %u Hz, %u channels, decoded at %u Hz in mono",
             (unsigned)info->sample_rate, (unsigned)info->channel, (unsigned)spoken.sample_rate);
    return __real_av_render_add_audio_stream(render, &spoken);
}

/* --- Making, once --------------------------------------------------------------------------- */

esp_err_t voice_media_make(voice_media_t *media, turn_gate_t *gate)
{
    /* First: it installs the media library's memory and task adapters the renderer uses. */
    if (livekit_system_init() != LIVEKIT_ERR_NONE) {
        return ESP_FAIL;
    }
    media_lib_thread_set_schedule_cb(place_media_thread);
    esp_capture_set_thread_scheduler(place_capture_thread);
    esp_audio_enc_register_default();
    esp_audio_dec_register_default();
    const esp_err_t board = board_audio_init(&media->audio);
    if (board != ESP_OK) {
        return board;
    }
    esp_capture_audio_src_if_t *source = voice_capture_new(gate);
    esp_capture_cfg_t capture = {.sync_mode = ESP_CAPTURE_SYNC_MODE_AUDIO, .audio_src = source};
    if (source == NULL || esp_capture_open(&capture, &media->capture) != ESP_CAPTURE_ERR_OK) {
        return ESP_ERR_NO_MEM;
    }
    media->source = source;
    /* The renderer closes the speaker when a stream ends; the codec it shares with the
     * microphone stays on until the microphone's own closing. */
    esp_codec_set_disable_when_closed(media->audio.playback, false);
    av_render_cfg_t render = {
        .audio_render = voice_speaker_new(media->audio.playback, gate),
        .audio_raw_fifo_size = VOICE_RENDER_RAW_FIFO_BYTES,
        .audio_render_fifo_size = VOICE_RENDER_FIFO_BYTES,
        .allow_drop_data = false,
    };
    media->render = render.audio_render != NULL ? av_render_open(&render) : NULL;
    if (media->render == NULL) {
        return ESP_ERR_NO_MEM;
    }
    /* The I2S port is shared with the microphone: what is heard is converted to its format. Its
     * answer is not read: it stores the format, then answers ESP_ERR_INVALID_STATE whatever
     * happened (av_render's src/av_render.c, av_render_set_fixed_frame_info). */
    av_render_audio_frame_info_t frame = {
        .sample_rate = AUDIO_SAMPLE_RATE_HZ,
        .channel = 2,
        .bits_per_sample = AUDIO_BITS_PER_SAMPLE,
    };
    (void)av_render_set_fixed_frame_info(media->render, &frame);
    return ESP_OK;
}
